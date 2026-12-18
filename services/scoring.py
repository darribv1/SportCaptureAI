def _clamp(value, low=0.0, high=100.0):
    return max(low, min(high, float(value)))


def _composition_score(pose_result):
    """
    Эвристическая оценка композиции по рамке спортсмена.
    Проверяет масштаб фигуры и расположение относительно центра/третей.
    Не пытается угадывать направление движения или художественный замысел.
    """
    bbox = pose_result.get("body_bbox") or pose_result.get("expanded_bbox")
    if not bbox:
        return None, []

    width = max(0.0, float(bbox.get("x_max", 0)) - float(bbox.get("x_min", 0)))
    height = max(0.0, float(bbox.get("y_max", 0)) - float(bbox.get("y_min", 0)))
    area = width * height
    center_x = (float(bbox.get("x_min", 0)) + float(bbox.get("x_max", 0))) / 2
    center_y = (float(bbox.get("y_min", 0)) + float(bbox.get("y_max", 0))) / 2

    # Слишком маленький объект теряется в кадре, слишком крупный может выглядеть тесно.
    if area < 0.035:
        scale_score = 48 + area / 0.035 * 35
    elif area <= 0.48:
        scale_score = 88 + 12 * (1 - abs(area - 0.22) / 0.26)
    else:
        scale_score = max(35, 88 - (area - 0.48) * 110)

    # Центр и вертикальные линии третей — устойчивые композиционные ориентиры.
    horizontal_distance = min(abs(center_x - 0.5), abs(center_x - 1 / 3), abs(center_x - 2 / 3))
    vertical_distance = abs(center_y - 0.5)
    position_score = 100 - min(45, horizontal_distance * 120) - min(20, vertical_distance * 35)
    score = round(_clamp(scale_score * 0.55 + position_score * 0.45), 2)

    notes = []
    if area < 0.035:
        notes.append("Спортсмен занимает мало места в кадре и может теряться на фоне.")
    elif area > 0.62:
        notes.append("Кадр очень плотный: вокруг спортсмена почти нет свободного пространства.")
    if horizontal_distance > 0.22:
        notes.append("Расположение спортсмена выглядит композиционно несбалансированным.")
    return score, notes


def calculate_final_score(technical_result, pose_result):
    """
    Объединяет техническое качество, видимость спортсмена,
    кадрирование и базовую композицию. Это объяснимая эвристическая
    модель, а не обученная нейросеть художественного вкуса.
    """
    if not technical_result or "technical_score" not in technical_result:
        raise ValueError("Отсутствует техническая оценка фотографии.")

    technical_score = _clamp(technical_result["technical_score"])
    if not pose_result or not pose_result.get("pose_detected", False):
        return {
            "final_score": None,
            "technical_score": round(technical_score, 2),
            "athlete_score": None,
            "framing_score": None,
            "crop_risk": "unknown",
            "recommendation": "manual_review",
            "recommendation_text": "Спортсмен не распознан. Кадр требует ручной проверки.",
            "reasons": ["Не удалось определить позу спортсмена — композицию спортивного кадра оценить надёжно нельзя."]
        }

    landmark_visibility = _clamp(pose_result.get("landmark_visibility", 0))
    core_visibility = _clamp(pose_result.get("core_visibility", 0))
    raw_framing = _clamp(pose_result.get("framing_score", 0))
    crop_risk = pose_result.get("crop_risk", "unknown")
    edge_flags = pose_result.get("edge_flags", [])

    athlete_score = round(landmark_visibility * 0.4 + core_visibility * 0.6, 2)
    composition_score, composition_notes = _composition_score(pose_result)
    framing_score = raw_framing if composition_score is None else round(raw_framing * 0.7 + composition_score * 0.3, 2)

    # Баланс смещён в сторону визуального качества и кадрирования,
    # а не только факта обнаружения человека.
    final_score = round(technical_score * 0.45 + athlete_score * 0.20 + framing_score * 0.35, 2)
    reasons = []

    if technical_score < 65:
        reasons.append("Техническое качество снижено: проверь резкость, свет и контраст.")
    if athlete_score < 65:
        reasons.append("Спортсмен виден недостаточно чётко: часть ключевых точек тела потеряна.")
    if raw_framing < 65:
        reasons.append("Кадрирование требует внимания: важные части тела близко к границам кадра.")
    if crop_risk == "high":
        reasons.append("Высокий риск обрезки спортсмена границами фотографии.")
    elif crop_risk == "medium" or edge_flags:
        reasons.append("Некоторые части тела находятся близко к краю фотографии.")
    reasons.extend(composition_notes)

    if crop_risk in {"high", "medium"}:
        recommendation = "manual_review"
        recommendation_text = "Есть риск обрезки или тесного кадрирования. Проверь кадр вручную."
    elif final_score >= 84:
        recommendation = "favorite_candidate"
        recommendation_text = "Сильный кандидат: хорошее техническое качество, видимость спортсмена и композиция."
    elif final_score >= 66:
        recommendation = "manual_review"
        recommendation_text = "Неплохой кадр, но стоит проверить его вручную."
    else:
        recommendation = "not_recommended"
        recommendation_text = "Кадр уступает другим по текущим критериям отбора."

    if not reasons:
        reasons.append("По проверенным критериям существенных недостатков не обнаружено.")

    return {
        "final_score": final_score,
        "technical_score": round(technical_score, 2),
        "athlete_score": athlete_score,
        "framing_score": round(framing_score, 2),
        "crop_risk": crop_risk,
        "recommendation": recommendation,
        "recommendation_text": recommendation_text,
        "reasons": reasons
    }
