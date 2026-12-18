"""SQLite data layer with per-user ownership for Sport Capture AI."""
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
DATABASE_PATH = PROJECT_DIR / "Analysis" / "sport_capture.db"



DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"): ]

class _PostgresConnection:
    """Small compatibility wrapper so existing parameterized queries work on SQLite and PostgreSQL."""
    def __init__(self, conn):
        self.conn = conn
    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace("?", "%s"), params)
    def __enter__(self):
        self.conn.__enter__()
        return self
    def __exit__(self, exc_type, exc, tb):
        return self.conn.__exit__(exc_type, exc, tb)


def _connect():
    if DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row
        conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        return _PostgresConnection(conn)
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    if DATABASE_URL:
        schema = [
        """CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY, username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS photo_analysis (
            id BIGSERIAL PRIMARY KEY, file_path TEXT NOT NULL UNIQUE, file_name TEXT NOT NULL,
            user_id BIGINT REFERENCES users(id) ON DELETE CASCADE, analyzed_at TEXT NOT NULL,
            width INTEGER, height INTEGER, megapixels DOUBLE PRECISION, brightness DOUBLE PRECISION,
            laplacian_variance DOUBLE PRECISION, contrast DOUBLE PRECISION, dark_pixels_percent DOUBLE PRECISION,
            bright_pixels_percent DOUBLE PRECISION, sharpness_score DOUBLE PRECISION, exposure_score DOUBLE PRECISION,
            contrast_score DOUBLE PRECISION, resolution_score DOUBLE PRECISION, technical_score DOUBLE PRECISION)""",
        """CREATE TABLE IF NOT EXISTS pose_analysis (
            id BIGSERIAL PRIMARY KEY, file_path TEXT NOT NULL UNIQUE, analyzed_at TEXT NOT NULL,
            pose_detected INTEGER NOT NULL, visible_landmarks INTEGER, total_landmarks INTEGER,
            landmark_visibility DOUBLE PRECISION, core_visibility DOUBLE PRECISION, body_center_x DOUBLE PRECISION,
            body_center_y DOUBLE PRECISION, body_width_percent DOUBLE PRECISION, body_height_percent DOUBLE PRECISION,
            bbox_x_min DOUBLE PRECISION, bbox_y_min DOUBLE PRECISION, bbox_x_max DOUBLE PRECISION, bbox_y_max DOUBLE PRECISION)""",
        """CREATE TABLE IF NOT EXISTS final_analysis (
            id BIGSERIAL PRIMARY KEY, file_path TEXT NOT NULL UNIQUE, analyzed_at TEXT NOT NULL,
            final_score DOUBLE PRECISION, technical_score DOUBLE PRECISION, athlete_score DOUBLE PRECISION,
            framing_score DOUBLE PRECISION, crop_risk TEXT, recommendation TEXT, recommendation_text TEXT,
            reasons TEXT, is_favorite INTEGER NOT NULL DEFAULT 0)""",
        "ALTER TABLE photo_analysis ADD COLUMN IF NOT EXISTS user_id BIGINT REFERENCES users(id) ON DELETE CASCADE",
        "CREATE INDEX IF NOT EXISTS idx_photos_user_date ON photo_analysis(user_id, analyzed_at)",
        "CREATE INDEX IF NOT EXISTS idx_photos_user_name ON photo_analysis(user_id, file_name)"
        ]
        import psycopg
        with psycopg.connect(DATABASE_URL) as conn:
            for statement in schema:
                conn.execute(statement)
        return
    with _connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL COLLATE NOCASE UNIQUE,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS photo_analysis (
            id INTEGER PRIMARY KEY AUTOINCREMENT, file_path TEXT NOT NULL UNIQUE, file_name TEXT NOT NULL,
            user_id INTEGER, analyzed_at TEXT NOT NULL, width INTEGER, height INTEGER, megapixels REAL,
            brightness REAL, laplacian_variance REAL, contrast REAL, dark_pixels_percent REAL,
            bright_pixels_percent REAL, sharpness_score REAL, exposure_score REAL, contrast_score REAL,
            resolution_score REAL, technical_score REAL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE)""")
        c.execute("""CREATE TABLE IF NOT EXISTS pose_analysis (
            id INTEGER PRIMARY KEY AUTOINCREMENT, file_path TEXT NOT NULL UNIQUE, analyzed_at TEXT NOT NULL,
            pose_detected INTEGER NOT NULL, visible_landmarks INTEGER, total_landmarks INTEGER,
            landmark_visibility REAL, core_visibility REAL, body_center_x REAL, body_center_y REAL,
            body_width_percent REAL, body_height_percent REAL, bbox_x_min REAL, bbox_y_min REAL,
            bbox_x_max REAL, bbox_y_max REAL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS final_analysis (
            id INTEGER PRIMARY KEY AUTOINCREMENT, file_path TEXT NOT NULL UNIQUE, analyzed_at TEXT NOT NULL,
            final_score REAL, technical_score REAL, athlete_score REAL, framing_score REAL, crop_risk TEXT,
            recommendation TEXT, recommendation_text TEXT, reasons TEXT, is_favorite INTEGER NOT NULL DEFAULT 0)""")
        cols = {r["name"] for r in c.execute("PRAGMA table_info(photo_analysis)")}
        if "user_id" not in cols:
            c.execute("ALTER TABLE photo_analysis ADD COLUMN user_id INTEGER REFERENCES users(id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_photos_user_date ON photo_analysis(user_id, analyzed_at)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_photos_user_name ON photo_analysis(user_id, file_name)")

def create_user(username, email, password_hash):
    with _connect() as c:
        params = (username, email, password_hash, datetime.now().astimezone().isoformat(timespec="seconds"))
        if DATABASE_URL:
            return c.execute("INSERT INTO users(username,email,password_hash,created_at) VALUES(?,?,?,?) RETURNING id", params).fetchone()["id"]
        cur = c.execute("INSERT INTO users(username,email,password_hash,created_at) VALUES(?,?,?,?)", params)
        return cur.lastrowid


def get_user_by_id(user_id):
    with _connect() as c:
        row = c.execute("SELECT id, username, email, password_hash FROM users WHERE id=?", (user_id,)).fetchone()
    return dict(row) if row else None


def get_user_by_login(login):
    with _connect() as c:
        row = c.execute("SELECT id, username, email, password_hash FROM users WHERE LOWER(username)=LOWER(?) OR LOWER(email)=LOWER(?)", (login, login)).fetchone()
    return dict(row) if row else None


def save_analysis(file_path, result, user_id):
    analyzed_at = datetime.now().astimezone().isoformat(timespec="seconds")
    values = (str(Path(file_path).resolve()), result["file_name"], user_id, analyzed_at,
        result["width"], result["height"], result["megapixels"], result["brightness"],
        result["laplacian_variance"], result["contrast"], result["dark_pixels_percent"],
        result["bright_pixels_percent"], result["sharpness_score"], result["exposure_score"],
        result["contrast_score"], result["resolution_score"], result["technical_score"])
    with _connect() as c:
        c.execute("""INSERT INTO photo_analysis(file_path,file_name,user_id,analyzed_at,width,height,megapixels,brightness,laplacian_variance,contrast,dark_pixels_percent,bright_pixels_percent,sharpness_score,exposure_score,contrast_score,resolution_score,technical_score)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(file_path) DO UPDATE SET
        file_name=excluded.file_name,user_id=excluded.user_id,analyzed_at=excluded.analyzed_at,width=excluded.width,height=excluded.height,megapixels=excluded.megapixels,brightness=excluded.brightness,laplacian_variance=excluded.laplacian_variance,contrast=excluded.contrast,dark_pixels_percent=excluded.dark_pixels_percent,bright_pixels_percent=excluded.bright_pixels_percent,sharpness_score=excluded.sharpness_score,exposure_score=excluded.exposure_score,contrast_score=excluded.contrast_score,resolution_score=excluded.resolution_score,technical_score=excluded.technical_score""", values)


def save_pose_analysis(file_path, result, user_id=None):
    bbox = result.get("body_bbox") or {}
    values = (str(Path(file_path).resolve()), datetime.now().astimezone().isoformat(timespec="seconds"),
        int(bool(result.get("pose_detected"))), result.get("visible_landmarks"), result.get("total_landmarks"),
        result.get("landmark_visibility"), result.get("core_visibility"), result.get("body_center_x"),
        result.get("body_center_y"), result.get("body_width_percent"), result.get("body_height_percent"),
        bbox.get("x_min"), bbox.get("y_min"), bbox.get("x_max"), bbox.get("y_max"))
    with _connect() as c:
        c.execute("""INSERT INTO pose_analysis(file_path,analyzed_at,pose_detected,visible_landmarks,total_landmarks,landmark_visibility,core_visibility,body_center_x,body_center_y,body_width_percent,body_height_percent,bbox_x_min,bbox_y_min,bbox_x_max,bbox_y_max)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(file_path) DO UPDATE SET analyzed_at=excluded.analyzed_at,pose_detected=excluded.pose_detected,visible_landmarks=excluded.visible_landmarks,total_landmarks=excluded.total_landmarks,landmark_visibility=excluded.landmark_visibility,core_visibility=excluded.core_visibility,body_center_x=excluded.body_center_x,body_center_y=excluded.body_center_y,body_width_percent=excluded.body_width_percent,body_height_percent=excluded.body_height_percent,bbox_x_min=excluded.bbox_x_min,bbox_y_min=excluded.bbox_y_min,bbox_x_max=excluded.bbox_x_max,bbox_y_max=excluded.bbox_y_max""", values)


def save_final_analysis(file_path, result, user_id=None):
    path = str(Path(file_path).resolve())
    values = (path, datetime.now().astimezone().isoformat(timespec="seconds"), result.get("final_score"),
        result.get("technical_score"), result.get("athlete_score"), result.get("framing_score"),
        result.get("crop_risk"), result.get("recommendation"), result.get("recommendation_text"),
        json.dumps(result.get("reasons", []), ensure_ascii=False))
    with _connect() as c:
        c.execute("""INSERT INTO final_analysis(file_path,analyzed_at,final_score,technical_score,athlete_score,framing_score,crop_risk,recommendation,recommendation_text,reasons)
        VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(file_path) DO UPDATE SET analyzed_at=excluded.analyzed_at,final_score=excluded.final_score,technical_score=excluded.technical_score,athlete_score=excluded.athlete_score,framing_score=excluded.framing_score,crop_risk=excluded.crop_risk,recommendation=excluded.recommendation,recommendation_text=excluded.recommendation_text,reasons=excluded.reasons""", values)


def _photo_query(user_id, where_sql="", order_sql="p.analyzed_at DESC", limit=100, params=()):
    sql = f"""SELECT p.file_name,p.analyzed_at,p.width,p.height,p.megapixels,p.brightness,p.sharpness_score,p.exposure_score,p.contrast_score,p.resolution_score,p.technical_score,
    f.final_score,f.athlete_score,f.framing_score,f.crop_risk,f.recommendation,f.recommendation_text,f.reasons,COALESCE(f.is_favorite,0) AS is_favorite,
    COALESCE(s.pose_detected,0) AS pose_detected,s.visible_landmarks,s.landmark_visibility
    FROM photo_analysis p LEFT JOIN final_analysis f ON f.file_path=p.file_path LEFT JOIN pose_analysis s ON s.file_path=p.file_path
    WHERE p.user_id=? {where_sql} ORDER BY {order_sql} LIMIT ?"""
    with _connect() as c:
        rows = c.execute(sql, (user_id, *params, limit)).fetchall()
    result=[]
    for row in rows:
        item=dict(row)
        try: item["reasons"] = json.loads(item["reasons"] or "[]")
        except (TypeError, json.JSONDecodeError): item["reasons"]=[]
        item["is_favorite"]=bool(item["is_favorite"]); item["pose_detected"]=bool(item["pose_detected"])
        result.append(item)
    return result


def get_photos(user_id, sort="recent", category="all", limit=100):
    where=[]
    if category == "favorites": where.append("COALESCE(f.is_favorite,0)=1")
    elif category == "recommended": where.append("f.recommendation='favorite_candidate'")
    elif category == "review": where.append("f.recommendation='manual_review'")
    order = "CASE WHEN f.final_score IS NULL THEN -1 ELSE f.final_score END DESC,p.analyzed_at DESC" if sort=="best" else "p.analyzed_at DESC"
    return _photo_query(user_id, (" AND " + " AND ".join(where)) if where else "", order, limit)


def get_photo(file_name, user_id):
    rows=_photo_query(user_id, "AND p.file_name=?", "p.analyzed_at DESC", 1, (file_name,))
    return rows[0] if rows else None


def get_photo_path(file_name, user_id):
    with _connect() as c:
        row=c.execute("SELECT file_path FROM photo_analysis WHERE file_name=? AND user_id=?",(file_name,user_id)).fetchone()
    return row["file_path"] if row else None


def set_photo_favorite(file_name, is_favorite, user_id):
    with _connect() as c:
        row=c.execute("SELECT p.file_path FROM photo_analysis p WHERE p.file_name=? AND p.user_id=?",(file_name,user_id)).fetchone()
        if row is None: return False
        c.execute("UPDATE final_analysis SET is_favorite=? WHERE file_path=?",(int(is_favorite),row["file_path"]))
    return True


def get_statistics(user_id):
    with _connect() as c:
        row=c.execute("""SELECT COUNT(*) total,SUM(CASE WHEN COALESCE(f.is_favorite,0)=1 THEN 1 ELSE 0 END) favorites,
        SUM(CASE WHEN f.recommendation='favorite_candidate' THEN 1 ELSE 0 END) recommended,AVG(f.final_score) average_score
        FROM photo_analysis p LEFT JOIN final_analysis f ON f.file_path=p.file_path WHERE p.user_id=?""",(user_id,)).fetchone()
    return {"total":row["total"] or 0,"favorites":row["favorites"] or 0,"recommended":row["recommended"] or 0,
            "average_score":round(row["average_score"],1) if row["average_score"] is not None else None}


def delete_photo(file_name, user_id):
    with _connect() as c:
        row=c.execute("SELECT file_path FROM photo_analysis WHERE file_name=? AND user_id=?",(file_name,user_id)).fetchone()
        if row is None: return None
        path=row["file_path"]
        c.execute("DELETE FROM final_analysis WHERE file_path=?",(path,)); c.execute("DELETE FROM pose_analysis WHERE file_path=?",(path,)); c.execute("DELETE FROM photo_analysis WHERE file_path=? AND user_id=?",(path,user_id))
    return path
