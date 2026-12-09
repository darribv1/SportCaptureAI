
def calculate_final_score(technical_result, pose_result):
    """
    Объединяет результаты технического анализа и распознавания позы.

    Возвращает итоговый рейтинг фотографии,
    рекомендацию и объяснение результата.
    """

    # Проверяем наличие результатов технического анализа.
    if not technical_result:
        raise ValueError(
            "Отсутствуют результаты технического анализа."
        )

    required_technical_fields = [
        "technical_score"
    ]

    for field in required_technical_fields:
        if field not in technical_result:
            raise ValueError(
                f"В техническом анализе отсутствует поле: {field}"
            )

    technical_score = float(
        technical_result["technical_score"]
    )

    if not 0 <= technical_score <= 100:
        raise ValueError(
            "Техническая оценка должна находиться от 0 до 100."
        )

    # Если спортсмен не обнаружен, не делаем автоматический вывод
    # о качестве спортивного кадра.
    if not pose_result or not pose_result.get("pose_detected", False):
        return {
            "final_score": None,
            "technical_score": round(technical_score, 2),
            "athlete_score": None,
            "framing_score": None,
            "recommendation": "manual_review",
            "recommendation_text": (
                "Спортсмен не распознан. "
                "Фотография требует ручной проверки."
            ),
            "reasons": [
                "Не удалось определить позу спортсмена."
            ]
        }

    # Проверяем необходимые показатели распознавания.
    required_pose_fields = [
        "landmark_visibility",
        "core_visibility",
        "framing_score",
        "crop_risk"
    ]

    for field in required_pose_fields:
        if field not in pose_result:
            raise ValueError(
                f"В анализе позы отсутствует поле: {field}"
            )

    landmark_visibility = float(
        pose_result["landmark_visibility"]
    )

    core_visibility = float(
        pose_result["core_visibility"]
    )

    framing_score = float(
        pose_result["framing_score"]
    )

    for field_name, value in [
        ("Видимость ключевых точек", landmark_visibility),
        ("Видимость основных суставов", core_visibility),
        ("Оценка кадрирования", framing_score)
    ]:
        if not 0 <= value <= 100:
            raise ValueError(
                f"{field_name} должна находиться от 0 до 100."
            )

    # Оценка видимости спортсмена.
    athlete_score = (
        landmark_visibility * 0.4
        + core_visibility * 0.6
    )

    athlete_score = round(athlete_score, 2)

    # Итоговая оценка фотографии.
    final_score = (
        technical_score * 0.55
        + athlete_score * 0.20
        + framing_score * 0.25
    )

    final_score = round(final_score, 2)

    # Формируем объяснение результата.
    reasons = []

    if technical_score < 65:
        reasons.append(
            "Низкое техническое качество фотографии."
        )

    if athlete_score < 65:
        reasons.append(
            "Недостаточная видимость частей тела спортсмена."
        )

    if framing_score < 65:
        reasons.append(
            "Неудачное кадрирование."
        )



    crop_risk = pose_result["crop_risk"]
    edge_flags = pose_result.get("edge_flags", [])

    # Формируем объяснение результата с учётом риска обрезки.
    if crop_risk == "high":
        reasons.append(
            "Высокий риск обрезки спортсмена границами кадра."
        )
    elif crop_risk == "medium" or edge_flags:
        reasons.append(
            "Часть тела находится слишком близко к границе фотографии."
        )

    # Определяем рекомендацию.
    if crop_risk == "high":
        recommendation = "manual_review"
        recommendation_text = (
            "Обнаружены проблемы с границами кадра. "
            "Требуется ручная проверка."
        )

    elif crop_risk == "medium" or edge_flags:
        recommendation = "manual_review"
        recommendation_text = (
            "Часть тела находится слишком близко "
            "к границе фотографии. Требуется проверка."
        )

    elif final_score >= 80:
        recommendation = "favorite_candidate"
        recommendation_text = (
            "Фотография подходит для избранного."
        )

    elif final_score >= 65:
        recommendation = "manual_review"
        recommendation_text = (
            "Фотография требует дополнительной проверки."
        )

    else:
        recommendation = "not_recommended"
        recommendation_text = (
            "Фотография не рекомендуется для избранного."
        )

    # Если проблем не обнаружено, добавляем общее пояснение.
    if not reasons:
        reasons.append(
            "Существенных проблем по проверенным показателям не обнаружено."
        )

    # Возвращаем результаты анализа.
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
