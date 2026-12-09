
import cv2
import numpy as np
from pathlib import Path


def _score_sharpness(laplacian_variance, tenengrad):
    """
    Оценивает выраженность деталей по двум признакам:
    - дисперсия Лапласиана;
    - средняя сила градиента (Tenengrad).

    Это эвристическая оценка, а не точное измерение смаза.
    """

    laplacian_score = 100.0 * (
        1.0 - np.exp(-laplacian_variance / 300.0)
    )

    tenengrad_score = 100.0 * (
        1.0 - np.exp(-tenengrad / 1200.0)
    )

    score = (
        laplacian_score * 0.6
        + tenengrad_score * 0.4
    )

    return round(float(np.clip(score, 0, 100)), 2)



def _score_exposure(brightness, clipped_fraction):
    """
    Оценивает общую освещённость и долю потерянных
    в тенях и светах деталей.

    clipped_fraction передаётся как доля от 0 до 1,
    а не как процент от 0 до 100.
    """

    brightness_penalty = abs(brightness - 125.0) * 0.7
    clipping_penalty = clipped_fraction * 500.0

    score = 100.0 - brightness_penalty - clipping_penalty

    return round(float(np.clip(score, 0, 100)), 2)



def _score_contrast(contrast):
    """
    Оценивает контраст.
    Предпочтительный диапазон стандартного отклонения яркости:
    примерно 40-70.
    """

    if contrast < 40:
        score = 60.0 + (contrast / 40.0) * 40.0

    elif contrast <= 70:
        score = 100.0

    else:
        score = 100.0 - (contrast - 70.0) * 1.5

    return round(float(np.clip(score, 0, 100)), 2)


def _score_resolution(megapixels):
    """
    Оценивает разрешение изображения.
    2 мегапикселя и выше дают 100 баллов.
    """

    score = (megapixels / 2.0) * 100.0

    return round(float(np.clip(score, 0, 100)), 2)


def analyze_image(image_path):
    """
    Выполняет технический анализ фотографии.

    Рассчитывает:
    - резкость;
    - общую экспозицию;
    - контраст;
    - разрешение;
    - итоговую техническую оценку.

    Возвращает словарь с показателями.
    """

    image_path = Path(image_path)

    if not image_path.exists():
        raise FileNotFoundError(
            f"Файл не найден: {image_path}"
        )

    # Чтение через NumPy позволяет работать с путями,
    # содержащими русские буквы в Windows.
    try:
        image_data = np.fromfile(
            str(image_path),
            dtype=np.uint8
        )
    except OSError as error:
        raise ValueError(
            f"Не удалось прочитать файл: {image_path}"
        ) from error

    image = cv2.imdecode(
        image_data,
        cv2.IMREAD_COLOR
    )

    if image is None:
        raise ValueError(
            "Не удалось открыть изображение. "
            "Проверьте формат и целостность файла."
        )

    height, width = image.shape[:2]

    if height < 2 or width < 2:
        raise ValueError(
            "Изображение имеет слишком маленький размер."
        )

    gray = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2GRAY
    )

    # 1. Резкость: дисперсия Лапласиана.
    laplacian = cv2.Laplacian(
        gray,
        cv2.CV_64F
    )

    laplacian_variance = float(
        laplacian.var()
    )

    # 2. Выраженность границ: метод Tenengrad.
    gradient_x = cv2.Sobel(
        gray,
        cv2.CV_64F,
        1,
        0,
        ksize=3
    )

    gradient_y = cv2.Sobel(
        gray,
        cv2.CV_64F,
        0,
        1,
        ksize=3
    )

    gradient_magnitude = np.sqrt(
        gradient_x ** 2 + gradient_y ** 2
    )

    tenengrad = float(
        np.mean(gradient_magnitude ** 2)
    )

    sharpness_score = _score_sharpness(
        laplacian_variance,
        tenengrad
    )

    # 3. Экспозиция.
    brightness = float(np.mean(gray))

    dark_pixels = float(
        np.mean(gray <= 10)
    )

    bright_pixels = float(
        np.mean(gray >= 245)
    )

    clipped_fraction = dark_pixels + bright_pixels

    exposure_score = _score_exposure(
        brightness,
        clipped_fraction
    )

    # 4. Контраст.
    contrast = float(np.std(gray))

    contrast_score = _score_contrast(
        contrast
    )

    # 5. Разрешение.
    total_pixels = width * height
    megapixels = total_pixels / 1_000_000

    resolution_score = _score_resolution(
        megapixels
    )

    # 6. Общая техническая оценка.
    technical_score = (
        sharpness_score * 0.35
        + exposure_score * 0.30
        + contrast_score * 0.20
        + resolution_score * 0.15
    )

    technical_score = round(
        technical_score,
        2
    )

    return {
        "file_name": image_path.name,
        "width": width,
        "height": height,
        "megapixels": round(megapixels, 2),

        "brightness": round(brightness, 2),
        "laplacian_variance": round(
            laplacian_variance, 2
        ),
        "tenengrad": round(tenengrad, 2),
        "contrast": round(contrast, 2),

        "dark_pixels_percent": round(
            dark_pixels * 100, 2
        ),
        "bright_pixels_percent": round(
            bright_pixels * 100, 2
        ),

        "sharpness_score": sharpness_score,
        "exposure_score": exposure_score,
        "contrast_score": contrast_score,
        "resolution_score": resolution_score,

        "technical_score": technical_score,
    }
