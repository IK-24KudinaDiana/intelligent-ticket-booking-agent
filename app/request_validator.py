from __future__ import annotations
from datetime import date
from app.date_parser import inspect_date
from app.passenger_parser import inspect_passengers
from app.trip_request import TripRequest


def get_missing_fields(request: TripRequest) -> list[str]:
    missing = []

    if not request.departure:
        missing.append("departure")

    if not request.destination:
        missing.append("destination")

    if not request.departure_date:
        missing.append("departure_date")

    if not request.passengers:
        missing.append("passengers")

    return missing


def validate_passengers_and_dates(
    request: TripRequest | None = None,
    source_text: str | None = None,
    *,
    today: date | None = None,
) -> list[str]:
    today = today or date.today()
    errors: list[str] = []

    if source_text:
        passengers = inspect_passengers(source_text)

        if passengers.error:
            errors.append(passengers.error)

        date_info = inspect_date(source_text, today=today)

        if date_info.error:
            errors.append(date_info.error)

    if request and request.passengers is not None:
        if not isinstance(request.passengers, int) or isinstance(
            request.passengers, bool
        ):
            errors.append(
                "Кількість пасажирів має бути цілим числом від 1 до 5."
            )
        elif request.passengers < 1 or request.passengers > 5:
            errors.append(
                f"Кількість пасажирів «{request.passengers}» неприпустима. "
                "За один раз можна замовити не більше 5 квитків."
            )

    return list(dict.fromkeys(errors))
