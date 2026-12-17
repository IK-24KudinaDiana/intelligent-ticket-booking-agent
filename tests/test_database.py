from app.database import delete_trip_request, get_trip_request, init_db, save_trip_request


def test_database():
    user_id = 12345
    init_db()
    save_trip_request(user_id, "Києва", "Львова", "2026-12-15", 2)
    assert get_trip_request(user_id)[:4] == ("Києва", "Львова", "2026-12-15", 2)
    delete_trip_request(user_id)
    assert get_trip_request(user_id) is None


def test_reset_is_safe_before_database_was_initialized():
    user_id = 54321
    delete_trip_request(user_id)
    assert get_trip_request(user_id) is None
