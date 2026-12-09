"""Анализ положения тела и изменения позы между последовательными кадрами.

Важно: модуль оценивает только наблюдаемое изменение положения ключевых точек.
Он не распознаёт конкретный вид спорта и не определяет автоматически,
является ли движение художественно удачным моментом.
"""

import math
from statistics import mean


JOINTS = {
    "left_elbow": (11, 13, 15),
    "right_elbow": (12, 14, 16),
    "left_knee": (23, 25, 27),
    "right_knee": (24, 26, 28),
}

IMPORTANT_LANDMARKS = (0, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28)
VISIBILITY_THRESHOLD = 0.5


def calculate_angle(point_a, point_b, point_c):
    """Возвращает угол ABC в градусах; B — вершина угла."""
    ax = float(point_a["x"]) - float(point_b["x"])
    ay = float(point_a["y"]) - float(point_b["y"])
    cx = float(point_c["x"]) - float(point_b["x"])
    cy = float(point_c["y"]) - float(point_b["y"])

    length_a = math.hypot(ax, ay)
    length_c = math.hypot(cx, cy)
    if length_a == 0 or length_c == 0:
        return None

    cosine = (ax * cx + ay * cy) / (length_a * length_c)
    cosine = max(-1.0, min(1.0, cosine))
    return math.degrees(math.acos(cosine))


def _get_joint_angles(pose_result):
    """Извлекает углы доступных локтевых и коленных суставов."""
    landmarks = pose_result.get("landmarks", []) if pose_result else []
    if len(landmarks) != 33:
        return {}

    angles = {}
    for name, indices in JOINTS.items():
        points = [landmarks[index] for index in indices]
        if all(float(point.get("visibility", 0)) >= VISIBILITY_THRESHOLD for point in points):
            angle = calculate_angle(*points)
            if angle is not None:
                angles[name] = round(angle, 2)
    return angles


def analyze_sports_moment(pose_result):
    """Описывает выраженность сгибания суставов на одном снимке."""
    if not pose_result or not pose_result.get("pose_detected", False):
        return {
            "moment_score": None,
            "moment_type": "pose_not_detected",
            "joint_angles": {},
            "bent_joints_count": 0,
            "explanation": "Спортсмен не распознан.",
        }

    angles = _get_joint_angles(pose_result)
    if not angles:
        return {
            "moment_score": None,
            "moment_type": "insufficient_data",
            "joint_angles": {},
            "bent_joints_count": 0,
            "explanation": "Недостаточно видимых точек для расчёта углов суставов.",
        }

    # Это описательная метрика сгибания, а не оценка качества кадра.
    flexion_values = [max(0.0, min(1.0, (180.0 - angle) / 90.0)) * 100.0
                      for angle in angles.values()]
    score = round(mean(flexion_values), 2)
    bent_count = sum(angle < 150.0 for angle in angles.values())

    if bent_count == 0:
        moment_type = "mostly_extended_pose"
        explanation = "Большинство видимых локтевых и коленных суставов почти выпрямлены."
    elif bent_count == len(angles):
        moment_type = "bent_pose"
        explanation = "Все рассчитанные суставы заметно согнуты."
    else:
        moment_type = "partially_bent_pose"
        explanation = "Обнаружено сгибание отдельных суставов."

    return {
        "moment_score": score,
        "moment_type": moment_type,
        "joint_angles": angles,
        "bent_joints_count": bent_count,
        "explanation": explanation,
    }


def _visible_landmark(pose_result, index):
    landmarks = pose_result.get("landmarks", []) if pose_result else []
    if len(landmarks) != 33:
        return None
    point = landmarks[index]
    if float(point.get("visibility", 0)) < VISIBILITY_THRESHOLD:
        return None
    return point


def compare_pose_frames(previous_pose, current_pose):
    """Сравнивает две соседние позы. Смещение измеряется в долях размера кадра."""
    if not previous_pose or not current_pose:
        return {"motion_score": None, "mean_displacement_percent": None,
                "compared_points": 0, "joint_angle_changes": {},
                "explanation": "Нет данных для сравнения кадров."}
    if not previous_pose.get("pose_detected") or not current_pose.get("pose_detected"):
        return {"motion_score": None, "mean_displacement_percent": None,
                "compared_points": 0, "joint_angle_changes": {},
                "explanation": "На одном из кадров спортсмен не распознан."}

    displacements = []
    for index in IMPORTANT_LANDMARKS:
        first = _visible_landmark(previous_pose, index)
        second = _visible_landmark(current_pose, index)
        if first is None or second is None:
            continue
        dx = float(second["x"]) - float(first["x"])
        dy = float(second["y"]) - float(first["y"])
        displacements.append(math.hypot(dx, dy))

    if not displacements:
        return {"motion_score": None, "mean_displacement_percent": None,
                "compared_points": 0, "joint_angle_changes": {},
                "explanation": "Недостаточно общих видимых ключевых точек."}

    mean_displacement = mean(displacements)
    displacement_percent = mean_displacement * 100.0
    # Условная шкала: 0–10% среднего смещения переводятся в 0–100 баллов.
    motion_score = round(min(100.0, displacement_percent * 10.0), 2)

    previous_angles = _get_joint_angles(previous_pose)
    current_angles = _get_joint_angles(current_pose)
    angle_changes = {
        name: round(current_angles[name] - previous_angles[name], 2)
        for name in previous_angles.keys() & current_angles.keys()
    }

    if displacement_percent < 1.0:
        explanation = "Изменение положения тела небольшое; заметная динамика не подтверждена."
    elif displacement_percent < 3.0:
        explanation = "Обнаружено умеренное изменение положения тела между кадрами."
    else:
        explanation = "Обнаружено выраженное изменение положения тела между кадрами."

    return {
        "motion_score": motion_score,
        "mean_displacement_percent": round(displacement_percent, 3),
        "compared_points": len(displacements),
        "joint_angle_changes": angle_changes,
        "explanation": explanation,
    }


def analyze_motion_sequence(pose_results):
    """Анализирует упорядоченный список результатов распознавания позы."""
    if len(pose_results) < 2:
        return {
            "frames_analyzed": len(pose_results),
            "comparisons": [],
            "average_motion_score": None,
            "sequence_status": "not_enough_frames",
            "explanation": "Для анализа динамики нужны минимум два последовательных кадра.",
        }

    comparisons = []
    valid_scores = []
    for index in range(1, len(pose_results)):
        comparison = compare_pose_frames(pose_results[index - 1], pose_results[index])
        comparison["from_frame"] = index
        comparison["to_frame"] = index + 1
        comparisons.append(comparison)
        if comparison["motion_score"] is not None:
            valid_scores.append(comparison["motion_score"])

    if not valid_scores:
        status = "insufficient_data"
        average_score = None
        explanation = "Не удалось сравнить кадры: проверьте, распознаётся ли спортсмен на каждом снимке."
    else:
        average_score = round(mean(valid_scores), 2)
        status = "motion_detected" if average_score >= 10.0 else "low_motion"
        explanation = (
            "В последовательности обнаружено изменение положения тела."
            if status == "motion_detected"
            else "В последовательности изменение положения тела небольшое."
        )

    return {
        "frames_analyzed": len(pose_results),
        "comparisons": comparisons,
        "average_motion_score": average_score,
        "sequence_status": status,
        "explanation": explanation,
    }
