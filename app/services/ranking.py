from dataclasses import dataclass
from app.services.train_search import Train
from app.time_parser import period_of_hour
from app.trip_request import TripRequest


@dataclass
class RankedTrain:
    train: Train
    score: float
    reasons: list[str]
    position: int


def rank_trains(trains: list[Train], request: TripRequest | None = None) -> list[RankedTrain]:
    if not trains:
        return []

    preferences = _preferences(request)
    min_price = min(train.price for train in trains)
    min_duration = min(_duration_minutes(train.duration) for train in trains)
    scored: list[tuple[float, int, Train, list[str]]] = []

    for index, train in enumerate(trains):
        score, reasons = _score_train(
            train,
            request,
            preferences,
            min_price,
            min_duration,
        )
        scored.append((score, index, train, reasons))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [
        RankedTrain(train=train, score=score, reasons=reasons, position=position)
        for position, (score, _, train, reasons) in enumerate(scored, start=1)
    ]


def _preferences(request: TripRequest | None) -> list[str]:
    if not request or not request.preferences:
        return []

    return [item.strip() for item in request.preferences.split(",") if item.strip()]


def _score_train(
    train: Train,
    request: TripRequest | None,
    preferences: list[str],
    min_price: float,
    min_duration: int,
) -> tuple[float, list[str]]:
    reasons: list[str] = []
    score = (1000 - train.price) / 10
    minutes = _duration_minutes(train.duration)
    score += (24 * 60 - minutes) / 30

    if train.price == min_price:
        reasons.append(f"ціна {train.price:.0f} грн є найнижчою серед доступних")
        score += 15

    if minutes == min_duration:
        reasons.append(f"у дорозі {train.duration} — це найкоротший варіант")
        score += 10

    budget = request.budget if request else None

    if budget is not None:
        if train.price <= budget:
            reasons.append(f"ціна вкладається в бюджет до {budget:.0f} грн")
            score += 25
        else:
            reasons.append(f"ціна перевищує бюджет до {budget:.0f} грн")
            score -= 80

    preferred_time = request.preferred_time if request else None

    if preferred_time:
        if _time_matches(train.departure_time, preferred_time):
            reasons.append(f"відправлення о {train.departure_time} відповідає умові «{preferred_time}»")
            score += 30
        else:
            reasons.append(f"відправлення о {train.departure_time} не збігається з умовою «{preferred_time}»")
            score -= 20

    car_type = getattr(train, "car_type", "купе")

    for car in ("купе", "плацкарт", "люкс", "св"):
        if car in preferences:
            if car_type == car:
                reasons.append(f"тип вагона «{car_type}» збігається з побажанням")
                score += 25
            else:
                reasons.append(f"тип вагона «{car_type}», а просили «{car}»")
                score -= 15

    if "дешевше" in preferences and train.price == min_price:
        reasons.append("серед доступних це найдешевший рейс")
        score += 20

    if "швидше" in preferences and minutes == min_duration:
        reasons.append("серед доступних це найшвидший рейс")
        score += 20

    if not reasons:
        reasons.append("рейс доступний за кількістю місць і базово оцінений за ціною та часом у дорозі")

    return score, reasons


def _time_matches(departure_time: str, preference: str) -> bool:
    hour, minute = (int(part) for part in departure_time.split(":"))
    clock = hour * 60 + minute

    if preference in {"ранок", "день", "вечір", "ніч"}:
        return period_of_hour(hour) == preference

    if preference.startswith("після "):
        return clock >= _clock_minutes(preference.split()[-1])

    if preference.startswith("до "):
        return clock <= _clock_minutes(preference.split()[-1])

    if preference.startswith("о "):
        target = _clock_minutes(preference.split()[-1])
        return abs(clock - target) <= 90

    return False


def _clock_minutes(value: str) -> int:
    hour, minute = (int(part) for part in value.split(":"))
    return hour * 60 + minute


def _duration_minutes(duration: str) -> int:
    hours = 0
    minutes = 0
    parts = duration.replace("хв", " ").replace("год", " ").split()
    numbers = [int(part) for part in parts if part.isdigit()]

    if len(numbers) == 1:
        hours = numbers[0]
    elif len(numbers) >= 2:
        hours, minutes = numbers[0], numbers[1]

    return hours * 60 + minutes
