const $ = (id) => document.getElementById(id);

const video = $("video");
const startBtn = $("startBtn");
const stopBtn = $("stopBtn");
const switchBtn = $("switchBtn");
const clearBtn = $("clearBtn");
const canvas = $("canvas");
const ctx = canvas.getContext("2d", { willReadFrequently: true });

let stream = null;
let detectorInterval = null;
let runtimeInterval = null;
let previousFrame = null;
let photoCount = 0;
let lastSnapshotTime = 0;
let startTime = null;
let currentCamera = "environment";
let selectedPhoto = null;
let activeCategory = "all";
let selectedFiles = new Set();
let currentGalleryPhotos = [];
let captureMode = "motion";
let timerCaptureInterval = null;
let captureInProgress = false;

document.addEventListener("DOMContentLoaded", () => {
    $("todayLabel").textContent = new Date().toLocaleDateString("ru-RU", {
        day: "numeric", month: "long", year: "numeric"
    });
    bindNavigation();
    bindCameraControls();
    bindGalleryControls();
    loadDashboard();
    loadGallery();
});

function bindNavigation() {
    document.querySelectorAll("[data-view]").forEach(button => {
        button.addEventListener("click", () => openView(button.dataset.view));
    });
    document.querySelectorAll("[data-open-view]").forEach(button => {
        button.addEventListener("click", () => openView(button.dataset.openView));
    });
}

function openView(name) {
    document.querySelectorAll(".view").forEach(view => view.classList.remove("active"));
    document.querySelectorAll(".nav-link").forEach(button => button.classList.toggle("active", button.dataset.view === name));
    $(`${name}View`).classList.add("active");
    $("pageTitle").textContent = ({
        dashboard: "Панель управления",
        gallery: "Галерея фотографий",
        analytics: "Аналитика"
    })[name] || "Sport Capture AI";
    if (name === "gallery") loadGallery();
    if (name === "analytics") loadStatistics();
}

function bindCameraControls() {
    startBtn.addEventListener("click", startCapture);
    stopBtn.addEventListener("click", stopCapture);
    switchBtn.addEventListener("click", switchCamera);
    $("sensitivity").addEventListener("input", event => {
        $("sensValue").textContent = Number(event.target.value).toLocaleString("ru-RU");
    });
    $("captureMode").addEventListener("change", event => {
        captureMode = event.target.value;
        $("sensitivity").disabled = captureMode !== "motion";
        $("lastMotion").parentElement.querySelector(".info-label").textContent =
            captureMode === "timer" ? "Последний снимок" : "Последнее движение";
    });
}

async function startCamera() {
    if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error("Браузер не поддерживает доступ к камере. Открой сайт через localhost или HTTPS.");
    }
    stopMediaTracks();
    stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: currentCamera } }
    });
    video.srcObject = stream;
    await video.play();
    // Front-camera streams on some phones arrive mirrored. Flip the preview and
    // the captured canvas independently so both appear in natural orientation.
    video.classList.toggle("front-camera-preview", currentCamera === "user");
    video.style.objectFit = "contain";
    // Use the camera's native aspect ratio so portrait previews are not cropped.
    const videoWrap = video.closest(".video-wrap");
    if (videoWrap && video.videoWidth && video.videoHeight) {
        videoWrap.style.aspectRatio = `${video.videoWidth} / ${video.videoHeight}`;
    }
    $("videoPlaceholder").hidden = true;
    $("cameraState").textContent = "Активна";
    $("cameraState").classList.add("active");
    startBtn.disabled = true;
    stopBtn.disabled = false;
    switchBtn.disabled = false;
    previousFrame = null; // Не сравниваем кадр старой камеры с новой.
}

async function startCapture() {
    try {
        await startCamera();
        startTime = Date.now();
        $("status").textContent = "Статус: камера запущена";
        $("status").classList.add("success-text");
        $("status").classList.remove("error-text");
        if (detectorInterval) clearInterval(detectorInterval);
        if (timerCaptureInterval) clearInterval(timerCaptureInterval);
        if (captureMode === "timer") {
            const seconds = Number($("captureInterval").value);
            timerCaptureInterval = setInterval(() => {
                if (stream && !captureInProgress) {
                    $("lastMotion").textContent = new Date().toLocaleTimeString("ru-RU");
                    makeSnapshot();
                }
            }, seconds * 1000);
            $("motion").textContent = "Таймер активен";
        } else {
            detectorInterval = setInterval(checkMotion, 500);
        }
        if (runtimeInterval) clearInterval(runtimeInterval);
        runtimeInterval = setInterval(updateRuntime, 1000);
    } catch (error) {
        setStatus(`Не удалось запустить камеру: ${error.message}`, true);
    }
}

function stopMediaTracks() {
    if (stream) {
        stream.getTracks().forEach(track => track.stop());
        stream = null;
    }
}

function stopCapture() {
    stopMediaTracks();
    if (detectorInterval) clearInterval(detectorInterval);
    if (runtimeInterval) clearInterval(runtimeInterval);
    if (timerCaptureInterval) clearInterval(timerCaptureInterval);
    detectorInterval = null;
    timerCaptureInterval = null;
    captureInProgress = false;
    runtimeInterval = null;
    previousFrame = null;
    video.srcObject = null;
    video.classList.remove("front-camera-preview");
    const videoWrap = video.closest(".video-wrap");
    if (videoWrap) videoWrap.style.aspectRatio = "";
    $("videoPlaceholder").hidden = false;
    $("cameraState").textContent = "Остановлена";
    $("cameraState").classList.remove("active");
    startBtn.disabled = false;
    stopBtn.disabled = true;
    switchBtn.disabled = true;
    setStatus("Статус: съёмка остановлена");
}

async function switchCamera() {
    if (!stream) return;
    currentCamera = currentCamera === "environment" ? "user" : "environment";
    try {
        await startCamera();
        setStatus("Камера переключена");
    } catch (error) {
        setStatus(`Не удалось переключить камеру: ${error.message}`, true);
    }
}

function checkMotion() {
    if (!stream || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA || !video.videoWidth) return;

    canvas.width = 64;
    canvas.height = 48;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const frame = ctx.getImageData(0, 0, canvas.width, canvas.height).data;

    if (previousFrame) {
        let difference = 0;
        for (let i = 0; i < frame.length; i += 4) {
            // Сравниваем яркость уменьшенного изображения, чтобы снизить нагрузку.
            const currentGray = (frame[i] + frame[i + 1] + frame[i + 2]) / 3;
            const previousGray = (previousFrame[i] + previousFrame[i + 1] + previousFrame[i + 2]) / 3;
            difference += Math.abs(currentGray - previousGray);
        }

        const sensitivity = Number($("sensitivity").value);
        // Пересчитываем старый порог под уменьшенное изображение 64x48.
        // Так чувствительность остаётся сопоставимой с прежним алгоритмом.
        const originalPixels = Math.max(1, video.videoWidth * video.videoHeight);
        const threshold = sensitivity * (canvas.width * canvas.height) / originalPixels;
        if (difference > threshold) {
            $("motion").textContent = "Обнаружено";
            $("motion").classList.add("success-text");
            $("lastMotion").textContent = new Date().toLocaleTimeString("ru-RU");
            makeSnapshot();
        } else {
            $("motion").textContent = "Нет";
            $("motion").classList.remove("success-text");
        }
    }
    previousFrame = new Uint8ClampedArray(frame);
}

function makeSnapshot() {
    const now = Date.now();
    const minGap = captureMode === "timer" ? 0 : 3000;
    if (captureInProgress || now - lastSnapshotTime < minGap || !video.videoWidth) return;
    lastSnapshotTime = now;
    captureInProgress = true;

    const captureCanvas = document.createElement("canvas");
    captureCanvas.width = video.videoWidth;
    captureCanvas.height = video.videoHeight;
    const captureContext = captureCanvas.getContext("2d");

    // Some devices provide a mirrored front-camera stream. Normalize the saved
    // pixels as well; CSS transforms on the preview do not affect drawImage().
    if (currentCamera === "user") {
        captureContext.translate(captureCanvas.width, 0);
        captureContext.scale(-1, 1);
    }
    captureContext.drawImage(video, 0, 0, captureCanvas.width, captureCanvas.height);
    const image = captureCanvas.toDataURL("image/jpeg", 0.9);

    $("snapshot").src = image;
    $("snapshot").hidden = false;
    $("snapshotEmpty").hidden = true;
    photoCount += 1;
    $("counter").textContent = `${photoCount} снимков`;
    $("latestAnalysis").textContent = "Фотография отправлена на анализ…";
    uploadPhoto(image).finally(() => { captureInProgress = false; });
}

async function uploadPhoto(image) {
    try {
        const response = await fetch("/api/upload-photo", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content },
            body: JSON.stringify({ image })
        });
        const result = await response.json();
        if (!response.ok || !result.success) {
            throw new Error(result.error || "Не удалось сохранить фотографию.");
        }
        const analysis = result.analysis || {};
        $("latestAnalysis").innerHTML = "";
        const score = document.createElement("strong");
        score.textContent = analysis.final_score == null
            ? "Итоговая оценка не определена"
            : `Итоговая оценка: ${Number(analysis.final_score).toFixed(1)} / 100`;
        const recommendation = document.createElement("span");
        recommendation.textContent = analysis.recommendation_text || "Результат анализа сохранён.";
        $("latestAnalysis").append(score, recommendation);
        await loadDashboard();
        await loadGallery();
    } catch (error) {
        $("latestAnalysis").textContent = `Ошибка: ${error.message}`;
        console.error(error);
    }
}

function updateRuntime() {
    if (!startTime) return;
    const seconds = Math.floor((Date.now() - startTime) / 1000);
    $("runtime").textContent = `${seconds} сек`;
}

function setStatus(message, isError = false) {
    $("status").textContent = `Статус: ${message}`;
    $("status").classList.toggle("error-text", isError);
    $("status").classList.toggle("success-text", !isError);
}

function bindGalleryControls() {
    $("categoryFilters").querySelectorAll("[data-category]").forEach(button => {
        button.addEventListener("click", () => {
            activeCategory = button.dataset.category;
            $("categoryFilters").querySelectorAll("button").forEach(item => {
                item.classList.toggle("active", item === button);
            });
            loadGallery();
        });
    });
    $("sortSelect").addEventListener("change", loadGallery);
    $("refreshGalleryBtn").addEventListener("click", loadGallery);
    $("selectAllPhotos").addEventListener("change", event => {
        selectedFiles = new Set(event.target.checked ? currentGalleryPhotos.map(photo => photo.file_name) : []);
        updateBulkControls();
        renderPhotoGrid($("gallery"), currentGalleryPhotos, false);
    });
    $("downloadSelectedBtn").addEventListener("click", downloadSelectedPhotos);
    $("deleteSelectedBtn").addEventListener("click", deleteSelectedPhotos);
    $("closeModalBtn").addEventListener("click", closePhotoModal);
    document.querySelectorAll("[data-close-modal]").forEach(el => el.addEventListener("click", closePhotoModal));
    $("modalFavoriteBtn").addEventListener("click", toggleModalFavorite);
    $("enhancePhotoBtn").addEventListener("click", enhanceSelectedPhoto);
    $("showOriginalBtn").addEventListener("click", showOriginalPhoto);
    document.addEventListener("keydown", event => {
        if (event.key === "Escape") closePhotoModal();
    });
}

async function loadDashboard() {
    await loadStatistics();
    const data = await fetchJson("/api/photos?sort=recent&limit=6");
    renderPhotoGrid($("recentGallery"), data.photos || [], true);
    photoCount = (await fetchJson("/api/statistics")).statistics.total || 0;
    $("counter").textContent = `${photoCount} снимков`;
}

async function loadStatistics() {
    try {
        const data = await fetchJson("/api/statistics");
        const stats = data.statistics;
        $("statTotal").textContent = stats.total;
        $("statFavorites").textContent = stats.favorites;
        $("statRecommended").textContent = stats.recommended;
        $("statAverage").textContent = stats.average_score == null ? "—" : stats.average_score;
        $("analyticsTotal").textContent = stats.total;
        $("analyticsFavorites").textContent = stats.favorites;
        $("analyticsRecommended").textContent = stats.recommended;
        $("analyticsAverage").textContent = stats.average_score == null ? "—" : stats.average_score;
    } catch (error) {
        console.error("Не удалось загрузить статистику:", error);
    }
}

async function loadGallery() {
    const grid = $("gallery");
    if (!grid) return;
    grid.innerHTML = '<div class="empty-inline">Загружаем фотографии…</div>';
    try {
        const sort = $("sortSelect").value;
        const data = await fetchJson(`/api/photos?sort=${encodeURIComponent(sort)}&category=${encodeURIComponent(activeCategory)}&limit=300`);
        currentGalleryPhotos = data.photos || [];
        const visibleNames = new Set(currentGalleryPhotos.map(photo => photo.file_name));
        selectedFiles = new Set([...selectedFiles].filter(name => visibleNames.has(name)));
        $("selectAllPhotos").checked = currentGalleryPhotos.length > 0 &&
            currentGalleryPhotos.every(photo => selectedFiles.has(photo.file_name));
        renderPhotoGrid(grid, currentGalleryPhotos, false);
        updateBulkControls();
        $("galleryCount").textContent = `Показано фотографий: ${data.count || 0}`;
    } catch (error) {
        grid.innerHTML = `<div class="empty-inline">Не удалось загрузить галерею: ${escapeHtml(error.message)}</div>`;
    }
}

async function fetchJson(url, options = {}) {
    options.headers = { ...(options.headers || {}), "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content };
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok || data.success === false) throw new Error(data.error || "Ошибка запроса");
    return data;
}

function renderPhotoGrid(container, photos, compact) {
    container.innerHTML = "";
    if (!photos.length) {
        container.innerHTML = '<div class="empty-inline">Фотографий пока нет. Запусти камеру или проверь выбранный фильтр.</div>';
        return;
    }
    photos.forEach(photo => {
        const card = document.createElement("article");
        card.className = "photo-card";
        const image = document.createElement("img");
        image.src = photo.photo_url;
        image.alt = photo.file_name;
        image.loading = "lazy";
        image.addEventListener("click", () => openPhoto(photo.file_name));

        const body = document.createElement("div");
        body.className = "photo-card-body";
        const top = document.createElement("div");
        top.className = "photo-card-top";
        const score = document.createElement("strong");
        score.className = "photo-score";
        score.textContent = photo.final_score == null ? "Без оценки" : `${Number(photo.final_score).toFixed(1)} / 100`;
        const favorite = document.createElement("button");
        favorite.className = `favorite-button ${photo.is_favorite ? "selected" : ""}`;
        favorite.textContent = photo.is_favorite ? "★" : "☆";
        favorite.title = photo.is_favorite ? "Убрать из избранного" : "Добавить в избранное";
        favorite.addEventListener("click", async () => {
            await changeFavorite(photo.file_name, !photo.is_favorite);
        });
        top.append(score, favorite);

        const status = document.createElement("span");
        status.className = `recommendation-tag ${recommendationClass(photo.recommendation)}`;
        status.textContent = recommendationLabel(photo.recommendation);
        const date = document.createElement("small");
        date.textContent = formatDate(photo.analyzed_at);
        body.append(top, status, date);

        const actions = document.createElement("div");
        actions.className = "photo-card-actions";

        if (!compact) {
            const selectLabel = document.createElement("label");
            selectLabel.className = "photo-select-label";
            const selectCheckbox = document.createElement("input");
            selectCheckbox.type = "checkbox";
            selectCheckbox.checked = selectedFiles.has(photo.file_name);
            selectCheckbox.setAttribute("aria-label", `Выбрать ${photo.file_name}`);
            selectCheckbox.addEventListener("change", () => {
                if (selectCheckbox.checked) selectedFiles.add(photo.file_name);
                else selectedFiles.delete(photo.file_name);
                updateBulkControls();
            });
            selectLabel.append(selectCheckbox, document.createTextNode(" Выбрать"));
            actions.appendChild(selectLabel);
        }

        const downloadLink = document.createElement("a");
        downloadLink.className = "photo-action-button download-action";
        downloadLink.href = `/download/${encodeURIComponent(photo.file_name)}`;
        downloadLink.textContent = "↓ Скачать";
        downloadLink.setAttribute("download", photo.file_name);

        const deleteButton = document.createElement("button");
        deleteButton.className = "photo-action-button delete-action";
        deleteButton.type = "button";
        deleteButton.textContent = "Удалить";
        deleteButton.addEventListener("click", async () => {
            await deletePhoto(photo.file_name);
        });

        actions.append(downloadLink, deleteButton);
        body.append(top, status, date, actions);
        card.append(image, body);
        container.appendChild(card);
    });
}

function recommendationLabel(value) {
    return ({
        favorite_candidate: "Кандидат в лучшие",
        manual_review: "Требует проверки",
        not_recommended: "Не рекомендовано"
    })[value] || "Нет рекомендации";
}
function recommendationClass(value) {
    return value === "favorite_candidate" ? "tag-good" :
        value === "manual_review" ? "tag-review" : "tag-muted";
}
function formatDate(value) {
    if (!value) return "";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString("ru-RU");
}
function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
    })[char]);
}

async function changeFavorite(filename, isFavorite) {
    try {
        await fetchJson(`/api/photos/${encodeURIComponent(filename)}/favorite`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json", "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content },
            body: JSON.stringify({ is_favorite: isFavorite })
        });
        await loadGallery();
        await loadDashboard();
    } catch (error) {
        alert(`Не удалось изменить избранное: ${error.message}`);
    }
}

function updateBulkControls() {
    const count = selectedFiles.size;
    $("selectedCount").textContent = `Выбрано: ${count}`;
    $("downloadSelectedBtn").disabled = count === 0;
    $("deleteSelectedBtn").disabled = count === 0;
    $("selectAllPhotos").checked = currentGalleryPhotos.length > 0 &&
        currentGalleryPhotos.every(photo => selectedFiles.has(photo.file_name));
}

async function downloadSelectedPhotos() {
    const filenames = [...selectedFiles];
    if (!filenames.length) return;
    try {
        const response = await fetch("/api/photos/download-selected", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content },
            body: JSON.stringify({ filenames })
        });
        if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            throw new Error(data.error || "Не удалось подготовить архив.");
        }
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "sport_capture_selected_photos.zip";
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
    } catch (error) {
        alert(`Ошибка скачивания: ${error.message}`);
    }
}

async function deleteSelectedPhotos() {
    const filenames = [...selectedFiles];
    if (!filenames.length) return;
    const confirmed = window.confirm(
        `Удалить выбранные фотографии (${filenames.length} шт.)?\n\nФайлы и результаты их анализа будут удалены без возможности восстановления.`
    );
    if (!confirmed) return;
    try {
        const result = await fetchJson("/api/photos/bulk-delete", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content },
            body: JSON.stringify({ filenames })
        });
        selectedFiles.clear();
        await loadGallery();
        await loadDashboard();
        await loadStatistics();
        if (result.failed_count) {
            alert(`Удалено: ${result.deleted_count}. Не удалось удалить: ${result.failed_count}.`);
        }
    } catch (error) {
        alert(`Ошибка массового удаления: ${error.message}`);
    }
}

async function deletePhoto(filename) {
    const confirmed = window.confirm(
        `Удалить фотографию «${filename}»?\\n\\nФайл и результаты его анализа будут удалены с этого компьютера. Это действие нельзя отменить.`
    );
    if (!confirmed) return;

    try {
        await fetchJson(`/api/photos/${encodeURIComponent(filename)}`, {
            method: "DELETE"
        });
        if (selectedPhoto && selectedPhoto.file_name === filename) {
            closePhotoModal();
            selectedPhoto = null;
        }
        await loadGallery();
        await loadDashboard();
        await loadStatistics();
    } catch (error) {
        alert(`Не удалось удалить фотографию: ${error.message}`);
    }
}

async function openPhoto(filename) {
    try {
        const data = await fetchJson(`/api/photos/${encodeURIComponent(filename)}`);
        selectedPhoto = data.photo;
        $("modalTitle").textContent = filename;
        $("modalImage").src = selectedPhoto.photo_url;
        $("showOriginalBtn").hidden = true;
        $("downloadEnhancedBtn").hidden = true;
        $("enhanceStatus").textContent = "Оригинал всегда сохраняется без изменений.";
        $("modalScore").textContent = selectedPhoto.final_score == null
            ? "Оценка не определена"
            : `${Number(selectedPhoto.final_score).toFixed(1)} / 100`;
        $("modalRecommendation").textContent = selectedPhoto.recommendation_text || "Рекомендация отсутствует.";
        $("modalFavoriteBtn").textContent = selectedPhoto.is_favorite ? "★ В избранном" : "☆ В избранное";
        buildPhotoReport(selectedPhoto);

        const metrics = [
            ["Техническое качество", selectedPhoto.technical_score],
            ["Оценка спортсмена", selectedPhoto.athlete_score],
            ["Кадрирование", selectedPhoto.framing_score],
            ["Резкость", selectedPhoto.sharpness_score],
            ["Экспозиция", selectedPhoto.exposure_score],
            ["Контраст", selectedPhoto.contrast_score],
        ];
        $("modalMetrics").innerHTML = "";
        metrics.forEach(([label, value]) => {
            const item = document.createElement("div");
            item.className = "metric-item";
            const strong = document.createElement("strong");
            strong.textContent = value == null ? "—" : `${Number(value).toFixed(1)}`;
            const small = document.createElement("small");
            small.textContent = label;
            item.append(strong, small);
            $("modalMetrics").appendChild(item);
        });
        $("modalReasons").innerHTML = "";
        (selectedPhoto.reasons || []).forEach(reason => {
            const li = document.createElement("li");
            li.textContent = reason;
            $("modalReasons").appendChild(li);
        });
        $("photoModal").classList.add("open");
        $("photoModal").setAttribute("aria-hidden", "false");
    } catch (error) {
        alert(`Не удалось открыть фотографию: ${error.message}`);
    }
}

function buildPhotoReport(photo) {
    const report = $("photoReport"); report.innerHTML = "";
    const addSection = (title, items) => {
        const section = document.createElement("section"); section.className = "report-section";
        const heading = document.createElement("h4"); heading.textContent = title; section.appendChild(heading);
        const list = document.createElement("ul");
        items.forEach(text => { const li = document.createElement("li"); li.textContent = text; list.appendChild(li); });
        section.appendChild(list); report.appendChild(section);
    };
    const good = [], improve = [];
    const checks = [
        ["sharpness_score",75,"Хорошая выраженность деталей: основные контуры читаются.","Резкость можно улучшить: проверь фокус и смаз движения."],
        ["exposure_score",75,"Освещённость в целом сбалансирована.","Экспозиция неидеальна: детали могут теряться в тенях или светах."],
        ["contrast_score",75,"Контраст помогает отделить объект от окружения.","Контраст выглядит слабым или чрезмерным."],
        ["framing_score",75,"Расположение спортсмена и границы кадра выглядят удачно.","Попробуй оставить больше пространства вокруг спортсмена и проверить края кадра."]
    ];
    checks.forEach(item => { const value=Number(photo[item[0]]); if(Number.isFinite(value)) (value>=item[1]?good:improve).push(value>=item[1]?item[2]:item[3]); });
    if(photo.pose_detected) good.push("Спортсмен обнаружен системой, поза распознана.");
    else improve.push("Спортсмен не распознан: автоматическая оценка позы недоступна.");
    if(photo.crop_risk==="high") improve.push("Высокий риск обрезки частей тела границами снимка.");
    else if(photo.crop_risk==="medium") improve.push("Некоторые части фигуры находятся близко к краю кадра.");
    if(!good.length) good.push("Пока недостаточно данных для уверенной положительной оценки.");
    if(!improve.length) improve.push("По доступным автоматическим метрикам критичных проблем не обнаружено.");
    addSection("Что получилось хорошо",good); addSection("Что можно улучшить",improve);
    const note=document.createElement("p"); note.className="report-disclaimer";
    note.textContent="Отчёт сформирован по измеримым признакам изображения и распознаванию позы. Это не нейросетевая эстетическая оценка и не заключение профессионального фотографа.";
    report.appendChild(note);
}
async function enhanceSelectedPhoto() {
    if(!selectedPhoto) return;
    const button=$("enhancePhotoBtn"); button.disabled=true; button.textContent="Обрабатываем…";
    $("enhanceStatus").textContent="Корректируем свет, локальный контраст и резкость…";
    try {
        const result=await fetchJson("/api/photos/"+encodeURIComponent(selectedPhoto.file_name)+"/enhance",{method:"POST"});
        $("modalImage").src=result.enhanced_url+"?t="+Date.now();
        $("showOriginalBtn").hidden=false; $("downloadEnhancedBtn").href=result.download_url; $("downloadEnhancedBtn").hidden=false;
        $("enhanceStatus").textContent="Готово! Это обработанная копия; исходная фотография не изменена.";
    } catch(error) { $("enhanceStatus").textContent="Не удалось улучшить фото: "+error.message; }
    finally { button.disabled=false; button.textContent="✦ Улучшить фото"; }
}
function showOriginalPhoto() {
    if(!selectedPhoto) return;
    $("modalImage").src=selectedPhoto.photo_url; $("enhanceStatus").textContent="Показан оригинал.";
}

function closePhotoModal() {
    $("photoModal").classList.remove("open");
    $("photoModal").setAttribute("aria-hidden", "true");
}
async function toggleModalFavorite() {
    if (!selectedPhoto) return;
    const next = !selectedPhoto.is_favorite;
    try {
        await fetchJson(`/api/photos/${encodeURIComponent(selectedPhoto.file_name)}/favorite`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json", "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content },
            body: JSON.stringify({ is_favorite: next })
        });
        selectedPhoto.is_favorite = next;
        $("modalFavoriteBtn").textContent = next ? "★ В избранном" : "☆ В избранное";
        await loadGallery();
        await loadDashboard();
        await loadStatistics();
    } catch (error) {
        alert(`Не удалось изменить избранное: ${error.message}`);
    }
}

// Browsers may restore a page from the back-forward cache after logout.
// Re-check the server session before allowing the restored page to remain visible.
window.addEventListener("pageshow", async event => {
    if (!event.persisted) return;

    try {
        const response = await fetch("/api/session-status", {
            method: "GET",
            credentials: "same-origin",
            cache: "no-store",
            headers: { "Accept": "application/json" }
        });
        const status = await response.json();

        if (!response.ok || !status.authenticated) {
            window.location.replace("/login");
        }
    } catch (error) {
        // If session status cannot be verified, fail closed rather than show stale data.
        window.location.replace("/login");
    }
});

// Stop camera capture when navigating away, including when the browser keeps
// this page in its back-forward cache.
window.addEventListener("pagehide", stopCapture);
window.addEventListener("beforeunload", stopMediaTracks);
