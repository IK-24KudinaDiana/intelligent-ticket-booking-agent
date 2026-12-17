from datetime import date
from app.conversation_state import update_trip_request, reset_trip_request


def test_conversation_state():
    user_id = 12345
    reset_trip_request(user_id)
    first_message = update_trip_request(
        user_id,
        "Хочу квиток з Києва до Львова"
    )
    assert first_message.departure == "Київ"
    assert first_message.destination == "Львів"
    assert first_message.departure_date is None
    second_message = update_trip_request(
        user_id,
        "На 15.12.2026"
    )
    assert second_message.departure == "Київ"
    assert second_message.destination == "Львів"
    assert second_message.departure_date == date(2026, 12, 15)
    reset_trip_request(user_id)
    print("Пам'ять діалогу працює успішно!")
