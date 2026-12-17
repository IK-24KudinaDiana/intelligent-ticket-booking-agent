from datetime import date
from app.database import init_db
from app.conversation_state import update_trip_request, reset_trip_request


def test_persistent_memory():
    user_id = 987654
    init_db()
    reset_trip_request(user_id)
    update_trip_request(
        user_id,
        "Хочу квиток з Києва до Львова"
    )
    request = update_trip_request(
        user_id,
        "На 15.12.2026"
    )
    assert request.departure == "Київ"
    assert request.destination == "Львів"
    assert request.departure_date == date(2026, 12, 15)
    restored_request = update_trip_request(
        user_id,
        "Хочу квиток"
    )
    assert restored_request.departure == "Київ"
    assert restored_request.destination == "Львів"
    assert restored_request.departure_date == date(2026, 12, 15)
    reset_trip_request(user_id)
    print("Постійне збереження пам'яті працює!")


if __name__ == "__main__":
    test_persistent_memory()
