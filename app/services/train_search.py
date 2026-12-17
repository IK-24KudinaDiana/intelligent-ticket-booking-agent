from dataclasses import dataclass
from datetime import date, datetime
from app.trip_timing import is_departure_bookable

NO_TRAINS_MESSAGE = "Наразі рейсів не знайдено."


@dataclass
class Train:
    train_number: str
    departure_station: str
    arrival_station: str
    departure_time: str
    arrival_time: str
    duration: str
    price: float
    available_seats: int
    car_type: str = "купе"


def seats_breakdown(train_number: str) -> tuple[int, int, int, int]:
    from app.services.car_service import cars_for_train
    by_type = {
        option.car_type: option.available_seats
        for option in cars_for_train(train_number)
    }
    coupe = int(by_type.get("купе", 0))
    plazkart = int(by_type.get("плацкарт", 0))
    lux = int(by_type.get("люкс", 0))
    return coupe + plazkart + lux, coupe, plazkart, lux


def format_seats_line(train_number: str, fallback_total: int | None = None) -> str:
    total, coupe, plazkart, lux = seats_breakdown(train_number)

    if total <= 0 and fallback_total is not None:
        total = fallback_total

    return (
        f"Вільних місць загалом: {total} "
        f"(купе: {coupe} + плацкарт: {plazkart} + люкс: {lux})"
    )


class TrainSearchService:
    def __init__(self, provider):
        self.provider = provider

    def search(
        self,
        departure: str,
        destination: str,
        travel_date: date,
        passengers: int,
        *,
        now: datetime | None = None,
    ) -> list[Train]:
        if not departure or not destination:
            raise ValueError("Необхідно вказати маршрут")

        if departure.lower() == destination.lower():
            raise ValueError("Міста відправлення та прибуття мають відрізнятися")

        if passengers < 1 or passengers > 5:
            raise ValueError("Некоректна кількість пасажирів (максимум 5 за раз)")

        moment = now or datetime.now()

        if travel_date < moment.date():
            return []

        trains = self.provider.search_trains(
            departure,
            destination,
            travel_date,
        )
        return [
            train
            for train in trains
            if train.available_seats >= passengers
            and is_departure_bookable(
                travel_date,
                train.departure_time,
                now=moment,
            )
        ]


def format_train_results(trains: list[Train]) -> str:
    if not trains:
        return "Не знайдено рейсів із достатньою кількістю вільних місць."

    message = "Знайдено тестові рейси:\n\n"

    for index, train in enumerate(trains, start=1):
        message += (
            f"🚆 ТЕСТОВИЙ РЕЙС №{index}\n"
            f"Номер: {train.train_number}\n"
            f"Маршрут: {train.departure_station} → "
            f"{train.arrival_station}\n"
            f"Відправлення: {train.departure_time}\n"
            f"Прибуття: {train.arrival_time}\n"
            f"Час у дорозі: {train.duration}\n"
            f"Вагон: {train.car_type}\n"
            f"Ціна: {train.price:.2f} грн\n"
            f"Вільних місць: {train.available_seats}\n\n"
        )

    message += "Увага: це демонстраційні дані, не реальні пропозиції."
    return message


def format_single_train(train: Train, recommendation: str | None = None) -> str:
    header = "⭐ РЕКОМЕНДОВАНИЙ РЕЙС" if recommendation else "🚆 ТЕСТОВИЙ РЕЙС"
    text = (
        f"{header}\n\n"
        f"Номер: {train.train_number}\n"
        f"Маршрут: {train.departure_station} → "
        f"{train.arrival_station}\n"
        f"Відправлення: {train.departure_time}\n"
        f"Прибуття: {train.arrival_time}\n"
        f"Тривалість: {train.duration}\n"
        f"Орієнтовна ціна від: {train.price:.2f} грн\n"
        f"{format_seats_line(train.train_number, train.available_seats)}\n"
    )

    if recommendation:
        text += f"\nЧому цей варіант: {recommendation}\n"

    text += "\nПісля вибору рейсу буде список вагонів."
    return text


def train_button_label(train: Train) -> str:
    total, *_parts = seats_breakdown(train.train_number)
    seats = total if total > 0 else train.available_seats
    label = (
        f"{train.train_number} · {train.departure_time} · "
        f"від {train.price:.0f} грн · {seats} місць"
    )

    if len(label) > 64:
        label = (
            f"{train.train_number} · {train.departure_time} · "
            f"{train.price:.0f} грн · {seats}"
        )

    return label[:64]
