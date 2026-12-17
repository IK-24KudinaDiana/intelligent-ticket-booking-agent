from __future__ import annotations

from datetime import date, datetime, time, timedelta

RETURN_CUTOFF_MINUTES = 5


def parse_departure_datetime(
    departure_date: date | datetime | str | None,
    departure_time: str | None = None,
) -> datetime | None:
    if departure_date is None:
        return None

    if isinstance(departure_date, datetime):
        day = departure_date.date()

        if departure_time is None and (
            departure_date.hour or departure_date.minute or departure_date.second
        ):
            return departure_date.replace(microsecond=0)
    elif isinstance(departure_date, date):
        day = departure_date
    else:
        text = str(departure_date).strip()

        if not text:
            return None

        try:
            day = date.fromisoformat(text[:10])
        except ValueError:
            return None

    clock = time(0, 0)

    if departure_time:
        raw = str(departure_time).strip()

        for fmt in ("%H:%M:%S", "%H:%M"):
            try:
                clock = datetime.strptime(raw, fmt).time()
                break
            except ValueError:
                continue

    return datetime.combine(day, clock)


def can_return_ticket(
    departure_date: date | datetime | str | None,
    departure_time: str | None = None,
    *,
    now: datetime | None = None,
    cutoff_minutes: int = RETURN_CUTOFF_MINUTES,
) -> bool:
    departure_at = parse_departure_datetime(departure_date, departure_time)

    if departure_at is None:
        return False

    moment = now or datetime.now()
    return moment < departure_at - timedelta(minutes=cutoff_minutes)


def is_trip_upcoming(
    departure_date: date | datetime | str | None,
    departure_time: str | None = None,
    *,
    now: datetime | None = None,
) -> bool:
    departure_at = parse_departure_datetime(departure_date, departure_time)

    if departure_at is None:
        return False

    moment = now or datetime.now()

    if not departure_time:
        return moment.date() <= departure_at.date()

    return moment < departure_at


def is_departure_bookable(
    travel_date: date | datetime | str | None,
    departure_time: str | None = None,
    *,
    now: datetime | None = None,
) -> bool:
    moment = now or datetime.now()
    departure_at = parse_departure_datetime(travel_date, departure_time)

    if departure_at is None:
        return False

    if departure_at.date() < moment.date():
        return False

    if departure_at.date() > moment.date():
        return True

    if not departure_time:
        return True

    return moment < departure_at
