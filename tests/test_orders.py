import sqlite3
from datetime import date
from app import database
from app.database import cancel_order, get_booked_seats, get_latest_order, get_latest_paid_order, get_order_with_train, get_user_orders_with_train, return_passenger_ticket, save_booking, save_order, save_passenger
from app.database_models import LISTED_ORDER_STATUSES, CancelOrderResult, OrderStatus, ReturnTicketResult
from app.handlers.commands import paid_tickets, visible_orders
from app.keyboards import return_tickets_keyboard
from app.trip_request import TripRequest


def test_save_order():
    user_id = 987654321
    request = TripRequest(
        departure="Києва", destination="Львова",
        departure_date=date(2026, 12, 15), passengers=2,
    )
    order_id = save_order(user_id, request)
    assert order_id is not None
    orders = get_user_orders_with_train(user_id)
    saved_order = next(order for order in orders if order[0] == order_id)
    assert saved_order[1:6] == ("Києва", "Львова", "2026-12-15", 2, "searching")


def test_latest_order_skips_cancelled():
    user_id = 987654322
    request = TripRequest(
        departure="Києва", destination="Львова",
        departure_date=date(2026, 12, 15), passengers=2,
    )
    active_id = save_order(user_id, request)
    cancelled_id = save_order(user_id, request)
    assert cancel_order(user_id, cancelled_id) == CancelOrderResult.SUCCESS
    latest = get_latest_order(user_id)
    assert latest is not None
    assert latest[0] == active_id
    assert latest[5] == "searching"
    assert all(order[0] != cancelled_id for order in get_user_orders_with_train(user_id))


def test_latest_paid_order_skips_searching():
    user_id = 987654325
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 15),
        passengers=1,
    )
    search_id = save_order(user_id, request)
    paid_id = save_order(user_id, request)

    with sqlite3.connect(database.DB_NAME) as conn:
        conn.execute(
            "UPDATE orders SET status = ? WHERE id = ?",
            (OrderStatus.PAID.value, paid_id),
        )

    assert get_latest_order(user_id)[0] == paid_id
    assert get_latest_paid_order(user_id)[0] == paid_id
    newer_search = save_order(user_id, request)
    assert get_latest_order(user_id)[0] == newer_search
    assert get_latest_paid_order(user_id)[0] == paid_id
    assert get_latest_paid_order(user_id)[0] != search_id


def test_my_orders_hide_search_and_return_lists_paid_only():
    user_id = 987654323
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 15),
        passengers=1,
    )
    search_id = save_order(user_id, request)
    reserved_id = save_order(user_id, request)
    paid_id = save_order(user_id, request)
    past_paid_id = save_order(user_id, request)

    with sqlite3.connect(database.DB_NAME) as conn:
        conn.execute(
            "UPDATE orders SET status = ? WHERE id = ?",
            (OrderStatus.RESERVED.value, reserved_id),
        )
        conn.execute(
            "UPDATE orders SET status = ? WHERE id = ?",
            (OrderStatus.PAID.value, paid_id),
        )
        conn.execute(
            "UPDATE orders SET status = ?, departure_date = ? WHERE id = ?",
            (OrderStatus.PAID.value, "2026-12-01", past_paid_id),
        )

    listed = visible_orders(user_id)
    listed_ids = [order[0] for order in listed]
    assert search_id not in listed_ids
    assert reserved_id not in listed_ids
    assert paid_id in listed_ids
    assert past_paid_id in listed_ids
    assert all(order[5] in LISTED_ORDER_STATUSES for order in listed)
    assert all(order[5] == OrderStatus.PAID.value for order in listed)
    assert paid_tickets(user_id) == []


def test_return_one_passenger_keeps_the_other_ticket():
    user_id = 987654324
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 15),
        passengers=2,
    )
    order_id = save_order(user_id, request)
    save_booking(
        user_id,
        order_id,
        [3, 8],
        "RM-ORDER",
        car_type="купе",
        price=1000,
        passenger_name="Іваненко, Петренко",
        status="paid",
    )
    first_id = save_passenger(
        user_id,
        order_id,
        "Іваненко Іван",
        3,
        "купе",
        "RM-A",
        train_number="TEST-001",
    )
    second_id = save_passenger(
        user_id,
        order_id,
        "Петренко Олена",
        8,
        "купе",
        "RM-B",
        train_number="TEST-001",
    )
    tickets = paid_tickets(user_id)
    assert [ticket[1] for ticket in tickets] == ["RM-A", "RM-B"]
    keyboard = return_tickets_keyboard(tickets)
    labels = [button.text for row in keyboard.inline_keyboard for button in row]
    assert any(
        label.startswith("RM-A")
        and "Києва → Львова" in label
        and "15.12.2026" in label
        for label in labels
    )
    assert any(label.startswith("RM-B") for label in labels)
    assert keyboard.inline_keyboard[0][0].callback_data == f"return_passenger:{first_id}"
    returned = return_passenger_ticket(user_id, first_id)
    assert returned.result == ReturnTicketResult.RETURNED
    assert returned.remaining == 1
    assert 3 not in get_booked_seats("TEST-001", "купе")
    assert 8 in get_booked_seats("TEST-001", "купе")
    details = get_order_with_train(user_id, order_id)
    assert details is not None
    assert details.status == "paid"
    assert details.passengers == 1
    assert [ticket[0] for ticket in paid_tickets(user_id)] == [second_id]
    closed = return_passenger_ticket(user_id, second_id)
    assert closed.result == ReturnTicketResult.ORDER_CLOSED
    assert closed.remaining == 0
    assert 8 not in get_booked_seats("TEST-001", "купе")
    details = get_order_with_train(user_id, order_id)
    assert details is not None
    assert details.status == "cancelled"
    assert paid_tickets(user_id) == []
