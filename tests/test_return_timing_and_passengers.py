import sqlite3
from datetime import date, datetime
from app import database
from app.database import get_returnable_tickets, list_saved_passengers, return_passenger_ticket, save_booking, save_client, save_order, save_passenger, save_saved_passenger, save_search_results, select_train_for_order
from app.database_models import OrderStatus, ReturnTicketResult
from app.services.mock_train_provider import MockTrainProvider
from app.services.train_search import TrainSearchService
from app.trip_request import TripRequest


def _paid_ticket_with_train(
    user_id: int,
    travel_day: date,
    *,
    now: datetime | None = None,
):
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=travel_day,
        passengers=1,
    )
    order_id = save_order(user_id, request)
    search_now = now or datetime.combine(travel_day, datetime.min.time()).replace(hour=5)
    trains = TrainSearchService(MockTrainProvider()).search(
        "Києва",
        "Львова",
        travel_day,
        1,
        now=search_now,
    )
    assert trains, "для тестів потрібен хоча б один рейс"
    result_ids = save_search_results(order_id, user_id, trains)
    select_train_for_order(user_id, result_ids[0])
    train = trains[0]
    save_booking(
        user_id,
        order_id,
        [3],
        "RM-TIME",
        car_type="купе",
        price=500,
        passenger_name="Тест",
        status="paid",
    )
    passenger_id = save_passenger(
        user_id,
        order_id,
        "Тест Тестович",
        3,
        "купе",
        "RM-TIME",
        train_number=train.train_number,
    )

    with sqlite3.connect(database.DB_NAME) as conn:
        conn.execute(
            "UPDATE orders SET status = ? WHERE id = ?",
            (OrderStatus.PAID.value, order_id),
        )
        conn.execute(
            "UPDATE search_results SET departure_time = ? WHERE id = ?",
            ("15:00", result_ids[0]),
        )

    return passenger_id, order_id


def test_past_trip_cannot_be_returned():
    user_id = 7001
    passenger_id, order_id = _paid_ticket_with_train(user_id, date(2026, 12, 15))

    with sqlite3.connect(database.DB_NAME) as conn:
        conn.execute(
            "UPDATE orders SET departure_date = ? WHERE id = ?",
            ("2026-12-01", order_id),
        )

    now = datetime(2026, 12, 9, 12, 0)
    assert get_returnable_tickets(user_id, now=now) == []
    result = return_passenger_ticket(user_id, passenger_id, now=now)
    assert result.result == ReturnTicketResult.TOO_LATE


def test_return_blocked_inside_five_minute_window():
    user_id = 7002
    today = date(2026, 12, 9)
    passenger_id, _order_id = _paid_ticket_with_train(user_id, today)
    now = datetime(2026, 12, 9, 14, 56)
    assert get_returnable_tickets(user_id, now=now) == []
    result = return_passenger_ticket(user_id, passenger_id, now=now)
    assert result.result == ReturnTicketResult.TOO_LATE


def test_return_allowed_before_cutoff():
    user_id = 7003
    today = date(2026, 12, 9)
    passenger_id, _order_id = _paid_ticket_with_train(user_id, today)
    now = datetime(2026, 12, 9, 14, 54)
    tickets = get_returnable_tickets(user_id, now=now)
    assert [item[0] for item in tickets] == [passenger_id]
    result = return_passenger_ticket(user_id, passenger_id, now=now)
    assert result.result == ReturnTicketResult.ORDER_CLOSED


def test_saved_passengers_book():
    user_id = 8001
    save_client(user_id, "Іваненко Іван", "+380501111111", status="Студент")
    first = save_saved_passenger(
        user_id, "Петренко Олена", "Студент", phone="+380501112233"
    )
    second = save_saved_passenger(user_id, "Коваленко Тарас", None)
    rows = list_saved_passengers(user_id)
    assert rows == [
        (first, "Петренко Олена", "Студент", "+380501112233"),
        (second, "Коваленко Тарас", None, None),
    ]
