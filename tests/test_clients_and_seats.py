from datetime import date
from app.database import cancel_order, get_booked_seats, get_client, get_user_orders_with_train, save_booking, save_client, save_order, save_passenger, save_search_results, select_train_for_order
from app.services.mock_train_provider import MockTrainProvider
from app.services.seat_service import available_seats, occupied_seats, parse_phone
from app.services.train_search import TrainSearchService
from app.trip_request import TripRequest


def test_client_profile_saved():
    save_client(101, "Петренко Олена Іванівна", "+380501112233", "@olena")
    client = get_client(101)
    assert client == ("Петренко Олена Іванівна", "+380501112233", "@olena", None)


def test_parse_phone():
    from app.services.seat_service import phone_error_message
    assert parse_phone("+380501234567") == "+380501234567"
    assert parse_phone("0501234567") == "+380501234567"
    assert parse_phone("abc") is None
    assert "цифр" in phone_error_message("abc").lower()
    assert "закороткий" in phone_error_message("123").lower()
    assert "+380501234567" in phone_error_message("12345")


def test_cancelled_orders_hidden_from_list():
    user_id = 202
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 15),
        passengers=1,
    )
    order_id = save_order(user_id, request)
    cancel_order(user_id, order_id)
    assert get_user_orders_with_train(user_id) == []
    assert get_user_orders_with_train(user_id, active_only=False)


def test_booked_seat_becomes_occupied():
    user_id = 303
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 20),
        passengers=1,
    )
    order_id = save_order(user_id, request)
    trains = TrainSearchService(MockTrainProvider()).search(
        "Києва",
        "Львова",
        date(2026, 12, 20),
        1,
    )
    result_ids = save_search_results(order_id, user_id, trains)
    select_train_for_order(user_id, result_ids[0])
    train_number = trains[0].train_number
    free_before = available_seats(train_number, "купе")
    seat = free_before[0]
    save_booking(
        user_id,
        order_id,
        [seat],
        "RM-TEST",
        car_type="купе",
        price=400,
        passenger_name="Тест Тестович",
        status="reserved",
    )
    save_passenger(
        user_id,
        order_id,
        "Тест Тестович",
        seat,
        "купе",
        "RM-TEST",
        train_number=train_number,
    )
    assert seat in get_booked_seats(train_number, "купе")
    assert seat in occupied_seats(train_number, "купе")
    assert seat not in available_seats(train_number, "купе")
