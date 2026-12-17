from datetime import date
from app.trip_request import TripRequest
from app.services.dialog_manager import is_confirmation, process_trip_request


def test_incomplete_request():
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        passengers=2,
    )
    result = process_trip_request(request)
    assert result["status"] == "incomplete"
    assert "дату" in result["message"]


def test_complete_request():
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 15),
        passengers=2,
    )
    result = process_trip_request(request)
    assert result["status"] == "complete"
    assert "Шукаю рейси" in result["message"]


def test_confirmation_accepts_short_replies():
    assert is_confirmation("так")
    assert is_confirmation("Ок")
    assert is_confirmation("ок!")
    assert is_confirmation("давай")
    assert is_confirmation("берём")
    assert is_confirmation("Беремо")
    assert not is_confirmation("хочу квиток з Києва")


if __name__ == "__main__":
    test_incomplete_request()
    test_complete_request()
    print("Усі тести менеджера діалогу пройшли!")
