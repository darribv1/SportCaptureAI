import os, base64, binascii, logging, io, zipfile, re
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, render_template, request, jsonify, send_file, redirect, url_for, flash, abort
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash

from services.image_quality import analyze_image
from services.photo_enhancer import enhance_photo
from services.pose_analyzer import analyze_pose
from services.scoring import calculate_final_score
from services.database import (initialize_database, create_user, get_user_by_id, get_user_by_login,
    save_analysis, save_pose_analysis, save_final_analysis, get_photos, get_photo,
    get_photo_path, set_photo_favorite, get_statistics, delete_photo)

BASE_DIR = Path(__file__).resolve().parent
PHOTOS_DIR = BASE_DIR / "All_Photos"
PHOTOS_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-this-secret-before-deploying"),
    MAX_CONTENT_LENGTH=15 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1" if os.environ.get("RENDER") else "0") == "1",
    REMEMBER_COOKIE_HTTPONLY=True,
    REMEMBER_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1" if os.environ.get("RENDER") else "0") == "1",
    REMEMBER_COOKIE_DURATION=timedelta(days=30),
)
csrf = CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Войди в аккаунт, чтобы открыть Sport Capture AI."
login_manager.login_message_category = "info"
logging.basicConfig(level=logging.INFO)
initialize_database()


@app.after_request
def prevent_private_page_caching(response):
    # Prevent browsers and intermediary caches from retaining authenticated pages.
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


class User(UserMixin):
    def __init__(self, record):
        self.id = str(record["id"])
        self.username = record["username"]
        self.email = record["email"]
        self.password_hash = record["password_hash"]


@login_manager.user_loader
def load_user(user_id):
    try:
        record = get_user_by_id(int(user_id))
        return User(record) if record else None
    except (TypeError, ValueError):
        return None


def user_photo_dir():
    folder = (PHOTOS_DIR / str(current_user.id)).resolve()
    if folder.parent != PHOTOS_DIR.resolve():
        abort(400)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def valid_filename(filename):
    return isinstance(filename, str) and filename and Path(filename).name == filename


@app.route("/")
def index():
    if not current_user.is_authenticated:
        return redirect(url_for("login"))
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if not re.fullmatch(r"[A-Za-zА-Яа-яЁё0-9_.-]{3,30}", username):
            flash("Логин: от 3 до 30 символов, только буквы, цифры, точка, дефис и _. ", "error")
        elif not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or len(email) > 254:
            flash("Укажи корректный адрес электронной почты.", "error")
        elif len(password) < 10 or len(password) > 128:
            flash("Пароль должен содержать от 10 до 128 символов.", "error")
        elif password != confirm:
            flash("Пароли не совпадают.", "error")
        else:
            try:
                user_id = create_user(username, email, generate_password_hash(password))
                login_user(User(get_user_by_id(user_id)))
                return redirect(url_for("index"))
            except Exception as exc:
                if "UNIQUE constraint failed" in str(exc) or "UniqueViolation" in type(exc).__name__ or "duplicate key" in str(exc).lower():
                    flash("Такой логин или email уже зарегистрирован.", "error")
                else:
                    logging.exception("Registration failed")
                    flash("Не удалось создать аккаунт. Попробуй ещё раз.", "error")
    return render_template("auth.html", mode="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    if request.method == "POST":
        login_value = request.form.get("login", "").strip()
        password = request.form.get("password", "")
        record = get_user_by_login(login_value)
        if record and check_password_hash(record["password_hash"], password):
            login_user(User(record), remember=bool(request.form.get("remember")))
            return redirect(url_for("index"))
        flash("Неверный логин/email или пароль.", "error")
    return render_template("auth.html", mode="login")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


@app.route("/api/session-status", methods=["GET"])
def api_session_status():
    response = jsonify({"authenticated": bool(current_user.is_authenticated)})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/photos/<filename>")
@login_required
def photo_file(filename):
    if not valid_filename(filename):
        abort(404)
    path = get_photo_path(filename, int(current_user.id))
    if not path:
        abort(404)
    file_path = Path(path).resolve()
    if file_path.parent != user_photo_dir().resolve() or not file_path.is_file():
        abort(404)
    return send_file(file_path, mimetype="image/jpeg", conditional=True)


@app.route("/download/<filename>")
@login_required
def download_photo(filename):
    if not valid_filename(filename):
        return jsonify({"success": False, "error": "Некорректное имя файла."}), 400
    path = get_photo_path(filename, int(current_user.id))
    if not path or not Path(path).is_file():
        return jsonify({"success": False, "error": "Фотография не найдена."}), 404
    return send_file(path, as_attachment=True, download_name=filename, mimetype="image/jpeg")


@app.route("/api/upload-photo", methods=["POST"])
@login_required
def upload_photo():
    data = request.get_json(silent=True)
    if not data or "image" not in data:
        return jsonify({"success": False, "error": "Фотография не получена."}), 400
    image_data = data["image"]
    prefix = "data:image/jpeg;base64,"
    if not isinstance(image_data, str) or not image_data.startswith(prefix):
        return jsonify({"success": False, "error": "Некорректный формат фотографии."}), 400
    try:
        image_bytes = base64.b64decode(image_data.split(",", 1)[1], validate=True)
    except (ValueError, binascii.Error):
        return jsonify({"success": False, "error": "Не удалось прочитать фотографию."}), 400
    if not image_bytes.startswith(b"\xff\xd8\xff"):
        return jsonify({"success": False, "error": "Полученные данные не являются JPEG."}), 400
    filename = datetime.now().strftime("photo_%Y%m%d_%H%M%S_%f.jpg")
    folder = user_photo_dir()
    file_path = folder / filename
    file_path.write_bytes(image_bytes)
    try:
        technical_result = analyze_image(file_path)
        pose_result = analyze_pose(file_path)
        final_result = calculate_final_score(technical_result, pose_result)
        uid = int(current_user.id)
        save_analysis(file_path, technical_result, uid)
        save_pose_analysis(file_path, pose_result, uid)
        save_final_analysis(file_path, final_result, uid)
        return jsonify({"success": True, "message": "Фотография сохранена и проанализирована.",
            "filename": filename, "photo_url": f"/photos/{filename}", "analysis": final_result}), 200
    except Exception:
        logging.exception("Photo analysis failed: %s", filename)
        # Do not leave an unregistered file behind after a failed analysis.
        try: file_path.unlink(missing_ok=True)
        except OSError: pass
        return jsonify({"success": False, "error": "При сохранении или анализе фотографии произошла ошибка."}), 500


@app.route("/api/photos", methods=["GET"])
@login_required
def api_photos():
    sort=request.args.get("sort","recent"); category=request.args.get("category","all")
    try: limit=max(1,min(int(request.args.get("limit",100)),500))
    except (TypeError,ValueError): limit=100
    if sort not in {"recent","best"}: sort="recent"
    if category not in {"all","favorites","recommended","review"}: category="all"
    photos=get_photos(int(current_user.id),sort=sort,category=category,limit=limit)
    for photo in photos: photo["photo_url"]=f"/photos/{photo['file_name']}"
    return jsonify({"success":True,"photos":photos,"count":len(photos)})


@app.route("/api/photos/<filename>", methods=["GET"])
@login_required
def api_photo_detail(filename):
    if not valid_filename(filename): return jsonify({"success":False,"error":"Некорректное имя файла."}),400
    photo=get_photo(filename,int(current_user.id))
    if photo is None: return jsonify({"success":False,"error":"Фотография не найдена."}),404
    photo["photo_url"]=f"/photos/{photo['file_name']}"
    return jsonify({"success":True,"photo":photo})


@app.route("/api/photos/<filename>/favorite", methods=["PATCH"])
@login_required
def api_photo_favorite(filename):
    if not valid_filename(filename): return jsonify({"success":False,"error":"Некорректное имя файла."}),400
    favorite=(request.get_json(silent=True) or {}).get("is_favorite")
    if not isinstance(favorite,bool): return jsonify({"success":False,"error":"Передайте is_favorite: true или false."}),400
    if not set_photo_favorite(filename,favorite,int(current_user.id)):
        return jsonify({"success":False,"error":"Фотография не найдена."}),404
    return jsonify({"success":True,"is_favorite":favorite})


@app.route("/api/photos/<filename>", methods=["DELETE"])
@login_required
def api_delete_photo(filename):
    if not valid_filename(filename): return jsonify({"success":False,"error":"Некорректное имя файла."}),400
    path=delete_photo(filename,int(current_user.id))
    if not path: return jsonify({"success":False,"error":"Фотография не найдена."}),404
    resolved=Path(path).resolve()
    if resolved.parent != user_photo_dir().resolve():
        logging.error("Unsafe photo deletion path: %s",resolved)
        return jsonify({"success":False,"error":"Путь к фотографии не прошёл проверку безопасности."}),500
    try:
        resolved.unlink(missing_ok=True)
        return jsonify({"success":True,"message":"Фотография и результаты анализа удалены."})
    except OSError:
        logging.exception("Photo delete failed")
        return jsonify({"success":False,"error":"Не удалось удалить файл фотографии."}),500


@app.route("/api/photos/bulk-delete", methods=["POST"])
@login_required
def api_bulk_delete_photos():
    filenames=(request.get_json(silent=True) or {}).get("filenames")
    if not isinstance(filenames,list) or not filenames: return jsonify({"success":False,"error":"Выберите хотя бы одну фотографию."}),400
    filenames=list(dict.fromkeys(filenames))
    if len(filenames)>200 or any(not valid_filename(n) for n in filenames): return jsonify({"success":False,"error":"Некорректный список фотографий."}),400
    deleted=[]; failed=[]; root=user_photo_dir().resolve()
    for name in filenames:
        path=delete_photo(name,int(current_user.id))
        if not path: failed.append(name); continue
        resolved=Path(path).resolve()
        if resolved.parent != root: failed.append(name); continue
        try: resolved.unlink(missing_ok=True); deleted.append(name)
        except OSError: logging.exception("Bulk delete failed"); failed.append(name)
    return jsonify({"success":True,"deleted":deleted,"failed":failed,"deleted_count":len(deleted),"failed_count":len(failed)})


@app.route("/api/photos/download-selected", methods=["POST"])
@login_required
def api_download_selected_photos():
    filenames=(request.get_json(silent=True) or {}).get("filenames")
    if not isinstance(filenames,list) or not filenames: return jsonify({"success":False,"error":"Выберите хотя бы одну фотографию."}),400
    filenames=list(dict.fromkeys(filenames))
    if len(filenames)>200 or any(not valid_filename(n) for n in filenames): return jsonify({"success":False,"error":"Некорректный список фотографий."}),400
    memory_file=io.BytesIO(); added=0; root=user_photo_dir().resolve()
    with zipfile.ZipFile(memory_file,"w",compression=zipfile.ZIP_DEFLATED) as archive:
        for name in filenames:
            path=get_photo_path(name,int(current_user.id))
            if path:
                resolved=Path(path).resolve()
                if resolved.parent==root and resolved.is_file(): archive.write(resolved,arcname=name); added+=1
    if not added: return jsonify({"success":False,"error":"Не найдено фотографий для скачивания."}),404
    memory_file.seek(0)
    archive_name=datetime.now().strftime("sport_capture_photos_%Y%m%d_%H%M%S.zip")
    return send_file(memory_file,as_attachment=True,download_name=archive_name,mimetype="application/zip")



@app.route("/api/photos/<filename>/enhance", methods=["POST"])
@login_required
def api_enhance_photo(filename):
    if not valid_filename(filename) or not filename.lower().endswith((".jpg", ".jpeg")):
        return jsonify({"success": False, "error": "Некорректное имя фотографии."}), 400
    source = get_photo_path(filename, int(current_user.id))
    if not source or not Path(source).is_file():
        return jsonify({"success": False, "error": "Фотография не найдена."}), 404
    root = user_photo_dir().resolve()
    source_path = Path(source).resolve()
    if source_path.parent != root:
        return jsonify({"success": False, "error": "Путь к фотографии не прошёл проверку безопасности."}), 400
    enhanced_name = Path(filename).stem + "_enhanced.jpg"
    enhanced_path = (root / enhanced_name).resolve()
    if enhanced_path.parent != root:
        return jsonify({"success": False, "error": "Некорректный путь результата."}), 400
    try:
        enhance_photo(source_path, enhanced_path)
        enhanced_url = url_for("enhanced_photo_file", filename=enhanced_name)
        return jsonify({"success": True, "message": "Создана улучшенная копия. Оригинал не изменён.",
                        "enhanced_url": enhanced_url, "download_url": enhanced_url + "?download=1"})
    except Exception:
        logging.exception("Photo enhancement failed: %s", filename)
        return jsonify({"success": False, "error": "Не удалось улучшить фотографию."}), 500


@app.route("/enhanced/<filename>")
@login_required
def enhanced_photo_file(filename):
    if not valid_filename(filename) or not filename.endswith("_enhanced.jpg"):
        abort(404)
    root = user_photo_dir().resolve()
    path = (root / filename).resolve()
    if path.parent != root or not path.is_file():
        abort(404)
    return send_file(path, mimetype="image/jpeg", as_attachment=request.args.get("download") == "1",
                     download_name=filename, conditional=True)

@app.route("/api/statistics",methods=["GET"])
@login_required
def api_statistics():
    return jsonify({"success":True,"statistics":get_statistics(int(current_user.id))})


@app.errorhandler(413)
def request_too_large(error): return jsonify({"success":False,"error":"Размер фотографии превышает допустимый предел."}),413


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"): return jsonify({"success":False,"error":"Запрашиваемый объект не найден."}),404
    return error


if __name__ == "__main__":
    app.run(debug=True)
