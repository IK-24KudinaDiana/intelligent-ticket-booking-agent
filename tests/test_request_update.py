from datetime import date
from app.conversation_state import update_trip_request, reset_trip_request


def test_request_update():
    user_id = 12345
    reset_trip_request(user_id)
    request = update_trip_request(
        user_id,
        "Хочу квиток з Києва до Львова на 15.12.2026, нас 3",
    )
    assert request.departure_date == date(2026, 12, 15)
    assert request.passengers == 3
    request = update_trip_request(user_id, "На 20.12.2026")
    assert request.departure == "Київ"
    assert request.destination == "Львів"
    assert request.departure_date == date(2026, 12, 20)
    assert request.passengers == 3
    reset_trip_request(user_id)


def test_passenger_count_is_preserved_when_user_only_changes_date():
    user_id = 12346
    reset_trip_request(user_id)
    update_trip_request(user_id, "З Києва до Львова на 15.12.2026, нас 4")
    updated = update_trip_request(user_id, "На 20.12.2026")
    assert updated.passengers == 4
    reset_trip_request(user_id)
