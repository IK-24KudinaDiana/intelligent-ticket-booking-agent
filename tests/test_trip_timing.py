from datetime import date, datetime, timedelta
from app.trip_timing import can_return_ticket, is_departure_bookable, is_trip_upcoming, parse_departure_datetime


def test_parse_departure_datetime():
    assert parse_departure_datetime("2026-12-15", "14:30") == datetime(2026, 12, 15, 14, 30)
    assert parse_departure_datetime(date(2026, 12, 15), "09:05:00") == datetime(
        2026, 12, 15, 9, 5
    )
    assert parse_departure_datetime("2026-12-15", None) == datetime(2026, 12, 15, 0, 0)


def test_can_return_blocks_past_dates():
    now = datetime(2026, 12, 9, 12, 0)
    assert not can_return_ticket("2026-12-08", "18:00", now=now)
    assert can_return_ticket("2026-12-10", "08:00", now=now)


def test_can_return_cutoff_five_minutes():
    departure = datetime(2026, 12, 9, 15, 0)
    assert can_return_ticket(
        departure.date().isoformat(),
        "15:00",
        now=departure - timedelta(minutes=6),
    )
    assert not can_return_ticket(
        departure.date().isoformat(),
        "15:00",
        now=departure - timedelta(minutes=5),
    )
    assert not can_return_ticket(
        departure.date().isoformat(),
        "15:00",
        now=departure + timedelta(minutes=1),
    )


def test_is_trip_upcoming():
    now = datetime(2026, 12, 9, 12, 0)
    assert is_trip_upcoming("2026-12-09", "18:00", now=now)
    assert not is_trip_upcoming("2026-12-09", "10:00", now=now)
    assert is_trip_upcoming("2026-12-10", None, now=now)
    assert not is_trip_upcoming("2026-12-08", None, now=now)


def test_is_departure_bookable():
    now = datetime(2026, 12, 9, 12, 0)
    assert not is_departure_bookable(date(2026, 12, 8), "18:00", now=now)
    assert not is_departure_bookable(date(2026, 12, 9), "10:00", now=now)
    assert is_departure_bookable(date(2026, 12, 9), "18:00", now=now)
    assert is_departure_bookable(date(2026, 12, 10), "06:00", now=now)
