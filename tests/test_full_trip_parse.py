from datetime import date, timedelta
from app.request_builder import build_trip_request
from app.services.dialog_manager import process_trip_request


def test_full_natural_phrase():
    request = build_trip_request(
        "Хочу з Києва поїхати до Львова на післязавтра вдвох"
    )
    assert request.departure == "Київ"
    assert request.destination == "Львів"
    assert request.departure_date == date.today() + timedelta(days=2)
    assert request.passengers == 2
    result = process_trip_request(request, source_text="Хочу з Києва поїхати до Львова на післязавтра вдвох")
    assert result["status"] == "complete"


def test_dash_and_month_word():
    today = date.today()
    request = build_trip_request("Київ-Одеса на 20 грудня на 3")
    assert request.departure == "Київ"
    assert request.destination == "Одеса"
    assert request.passengers == 3
    assert request.departure_date is not None
    assert request.departure_date.month == 12
    assert request.departure_date.day == 20
    assert request.departure_date >= today


def test_incomplete_hint_contains_example():
    request = build_trip_request("Хочу квиток")
    result = process_trip_request(request, source_text="Хочу квиток")
    assert result["status"] == "incomplete"
    assert "Наприклад:" in result["message"]
