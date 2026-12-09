import cv2
import mediapipe as mp
import numpy as np
from pathlib import Path

mp_pose = mp.solutions.pose


def analyze_pose(image_path):
    """
    Находит человека и ключевые точки его тела на фотографии.

    Возвращает:
    - факт обнаружения человека;
    - количество видимых ключевых точек;
    - среднюю видимость точек;
    - видимость основных суставов;
    - границы фигуры;
    - положение фигуры относительно кадра;
    - координаты 33 ключевых точек для последующего анализа позы.

    Модуль определяет положение тела, но не делает вывод
    о художественной ценности или успешности спортивного момента.
    """

    image_path = Path(image_path)

    if not image_path.exists():
        raise FileNotFoundError(
            f"Файл не найден: {image_path}"
        )

    # Читаем изображение с поддержкой русских путей Windows.
    image_data = np.fromfile(
        str(image_path),
        dtype=np.uint8
    )

    image = cv2.imdecode(
        image_data,
        cv2.IMREAD_COLOR
    )

    if image is None:
        raise ValueError(
            "Не удалось открыть изображение."
        )

    height, width = image.shape[:2]

    # MediaPipe принимает изображение в формате RGB.
    rgb_image = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2RGB
    )

    with mp_pose.Pose(
            static_image_mode=True,
            model_complexity=1,
            enable_segmentation=False,
            min_detection_confidence=0.5
    ) as pose:

        results = pose.process(rgb_image)

    # Если человек не найден.
    if results.pose_landmarks is None:
        return {
            "pose_detected": False,
            "visible_landmarks": 0,
            "total_landmarks": 33,
            "landmark_visibility": 0.0,
            "core_visibility": 0.0,
            "body_center_x": None,
            "body_center_y": None,
            "body_width_percent": None,
            "body_height_percent": None,
            "body_bbox": None,
            "landmarks": []

        }

    landmarks = results.pose_landmarks.landmark

    # Видимость каждой ключевой точки.
    visibility_values = [
        float(point.visibility)
        for point in landmarks
    ]

    visible_threshold = 0.5

    visible_points = [
        point
        for point in landmarks
        if point.visibility >= visible_threshold
    ]

    visible_count = len(visible_points)

    average_visibility = float(
        np.mean(visibility_values)
    )

    # Основные суставы и части тела:
    # плечи, локти, запястья, таз, колени и лодыжки.
    core_indices = [
        11, 12,
        13, 14,
        15, 16,
        23, 24,
        25, 26,
        27, 28
    ]

    core_visible = sum(
        1
        for index in core_indices
        if landmarks[index].visibility >= visible_threshold
    )

    core_visibility = (
                              core_visible / len(core_indices)
                      ) * 100.0

    # Определяем границы фигуры по видимым точкам.
    if visible_points:
        x_values = [
            float(point.x)
            for point in visible_points
        ]

        y_values = [
            float(point.y)
            for point in visible_points
        ]

        x_min = max(0.0, min(x_values))
        x_max = min(1.0, max(x_values))
        y_min = max(0.0, min(y_values))
        y_max = min(1.0, max(y_values))

        body_center_x = (x_min + x_max) / 2
        body_center_y = (y_min + y_max) / 2

        body_width_percent = (x_max - x_min) * 100
        body_height_percent = (y_max - y_min) * 100

        body_bbox = {
            "x_min": round(x_min, 4),
            "y_min": round(y_min, 4),
            "x_max": round(x_max, 4),
            "y_max": round(y_max, 4)
        }

    else:
        body_center_x = None
        body_center_y = None
        body_width_percent = None
        body_height_percent = None
        body_bbox = None

    framing = analyze_framing(
        landmarks,
        width,
        height
    )

    return {
        "pose_detected": True,
        "visible_landmarks": visible_count,
        "total_landmarks": len(landmarks),
        "landmark_visibility": round(
            average_visibility * 100, 2
        ),
        "core_visibility": round(
            core_visibility, 2
        ),
        "body_center_x": (
            round(body_center_x, 4)
            if body_center_x is not None
            else None
        ),
        "body_center_y": (
            round(body_center_y, 4)
            if body_center_y is not None
            else None
        ),
        "body_width_percent": (
            round(body_width_percent, 2)
            if body_width_percent is not None
            else None
        ),
        "body_height_percent": (
            round(body_height_percent, 2)
            if body_height_percent is not None
            else None
        ),
        "body_bbox": body_bbox,
        # Координаты ключевых точек нужны отдельному модулю
        # для расчёта углов в локтях и коленях.
        "landmarks": [
            {
                "x": round(float(point.x), 5),
                "y": round(float(point.y), 5),
                "visibility": round(float(point.visibility), 4)
            }
            for point in landmarks
        ],
        "framing_score": framing["framing_score"],
        "crop_risk": framing["crop_risk"],
        "edge_flags": framing["edge_flags"],
        "expanded_bbox": framing["expanded_bbox"]
    }


def visualize_pose(image_path, output_dir=None):
    """
    Распознаёт позу человека, рисует скелет и рамку
    вокруг обнаруженной фигуры.

    Исходное изображение не изменяется.
    Результат сохраняется в отдельной папке.
    """

    image_path = Path(image_path)

    if not image_path.exists():
        raise FileNotFoundError(
            f"Файл не найден: {image_path}"
        )

    # Чтение изображения с поддержкой кириллицы в пути.
    image_data = np.fromfile(
        str(image_path),
        dtype=np.uint8
    )

    image = cv2.imdecode(
        image_data,
        cv2.IMREAD_COLOR
    )

    if image is None:
        raise ValueError(
            "Не удалось открыть изображение."
        )

    height, width = image.shape[:2]

    rgb_image = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2RGB
    )

    with mp_pose.Pose(
            static_image_mode=True,
            model_complexity=1,
            enable_segmentation=False,
            min_detection_confidence=0.5
    ) as pose:

        results = pose.process(rgb_image)

    if results.pose_landmarks is None:
        return None

    landmarks = results.pose_landmarks.landmark

    # Рисуем соединения между ключевыми точками тела.
    mp.solutions.drawing_utils.draw_landmarks(
        image,
        results.pose_landmarks,
        mp_pose.POSE_CONNECTIONS,
        landmark_drawing_spec=
        mp.solutions.drawing_utils.DrawingSpec(
            color=(0, 255, 0),
            thickness=3,
            circle_radius=4
        ),
        connection_drawing_spec=
        mp.solutions.drawing_utils.DrawingSpec(
            color=(255, 180, 0),
            thickness=3
        )
    )

    # Рассчитываем качество кадрирования.
    framing = analyze_framing(
        landmarks,
        width,
        height
    )

    bbox = framing["expanded_bbox"]

    if bbox is not None:
        x_min = int(bbox["x_min"] * width)
        y_min = int(bbox["y_min"] * height)
        x_max = int(bbox["x_max"] * width)
        y_max = int(bbox["y_max"] * height)

        # Рисуем расширенную рамку.
        cv2.rectangle(
            image,
            (x_min, y_min),
            (x_max, y_max),
            (0, 0, 255),
            2
        )

        # Показываем оценку кадрирования.
        label = (
            f"Framing: {framing['framing_score']}/100"
        )

        cv2.putText(
            image,
            label,
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 0, 255),
            2
        )

        cv2.putText(
            image,
            f"Crop risk: {framing['crop_risk']}",
            (10, 58),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (0, 0, 255),
            2
        )

    # Папка для результатов визуализации.
    if output_dir is None:
        output_dir = (
                Path(__file__).resolve().parents[1]
                / "Analysis"
                / "Pose_Visualizations"
        )
    else:
        output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    output_path = output_dir / (
            image_path.stem + "_pose.jpg"
    )

    # Кодируем изображение и сохраняем с поддержкой кириллицы.
    success, encoded_image = cv2.imencode(
        ".jpg",
        image
    )

    if not success:
        raise ValueError(
            "Не удалось подготовить изображение к сохранению."
        )

    encoded_image.tofile(str(output_path))

    return str(output_path)


def analyze_framing(landmarks, width, height):
    """
    Оценивает кадрирование спортсмена по ключевым точкам MediaPipe.

    Проверяет:
    - близость важных частей тела к краям фотографии;
    - примерные границы фигуры;
    - наличие свободного пространства вокруг спортсмена.

    Оценка предварительная и эвристическая.
    """

    # Основные точки тела:
    # нос, плечи, локти, запястья, таз, колени, лодыжки.
    important_indices = [
        0,
        11, 12,
        13, 14,
        15, 16,
        23, 24,
        25, 26,
        27, 28
    ]

    visible_threshold = 0.5
    edge_margin = 0.03

    important_points = []

    for index in important_indices:
        point = landmarks[index]

        if point.visibility >= visible_threshold:
            important_points.append({
                "index": index,
                "x": float(point.x),
                "y": float(point.y),
                "visibility": float(point.visibility)
            })

    if not important_points:
        return {
            "framing_score": 0.0,
            "crop_risk": "high",
            "edge_flags": ["Ключевые точки не обнаружены"],
            "expanded_bbox": None
        }

    # Проверяем близость важных точек к границам кадра.
    edge_flags = []

    for point in important_points:
        if point["x"] <= edge_margin:
            edge_flags.append("Слева")

        if point["x"] >= 1.0 - edge_margin:
            edge_flags.append("Справа")

        if point["y"] <= edge_margin:
            edge_flags.append("Сверху")

        if point["y"] >= 1.0 - edge_margin:
            edge_flags.append("Снизу")

    edge_flags = sorted(set(edge_flags))

    # Рассчитываем примерные границы тела.
    x_values = [point["x"] for point in important_points]
    y_values = [point["y"] for point in important_points]

    x_min = min(x_values)
    x_max = max(x_values)
    y_min = min(y_values)
    y_max = max(y_values)

    body_width = x_max - x_min
    body_height = y_max - y_min

    # Добавляем запас вокруг обнаруженных точек.
    horizontal_padding = max(body_width * 0.12, 0.025)
    top_padding = max(body_height * 0.12, 0.04)
    bottom_padding = max(body_height * 0.05, 0.02)

    expanded_bbox = {
        "x_min": round(max(0.0, x_min - horizontal_padding), 4),
        "y_min": round(max(0.0, y_min - top_padding), 4),
        "x_max": round(min(1.0, x_max + horizontal_padding), 4),
        "y_max": round(min(1.0, y_max + bottom_padding), 4)
    }

    # Рассчитываем штраф за близость точек к границам.
    # Чем ближе точка к краю, тем выше риск обрезания.
    penalty = 0.0

    for point in important_points:
        distances = [
            point["x"],
            1.0 - point["x"],
            point["y"],
            1.0 - point["y"]
        ]

        nearest_edge = min(distances)

        if nearest_edge < 0.08:
            penalty += (0.08 - nearest_edge) * 35

    # Дополнительный штраф за точки непосредственно у границы.
    penalty += len(edge_flags) * 8

    framing_score = max(
        0.0,
        min(100.0, 100.0 - penalty)
    )

    framing_score = round(framing_score, 2)

    if len(edge_flags) >= 2:
        crop_risk = "high"
    elif len(edge_flags) == 1:
        crop_risk = "medium"
    else:
        crop_risk = "low"

    return {
        "framing_score": framing_score,
        "crop_risk": crop_risk,
        "edge_flags": edge_flags,
        "expanded_bbox": expanded_bbox
    }
