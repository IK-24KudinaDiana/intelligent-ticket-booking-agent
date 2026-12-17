import sqlite3
import threading
from datetime import date, datetime, timedelta
from app import database
from app.database import cancel_order, expire_due_reservations, get_booked_seats, get_order_with_train, get_passengers_for_order, get_user_orders_with_train, hold_seats, pay_reservation, save_order, save_search_results, select_train_for_order
from app.database_models import CancelOrderResult, HoldSeatResult, PayOrderResult, SeatClaim
from app.services.mock_train_provider import MockTrainProvider
from app.services.payment_timeout import PAYMENT_TIMEOUT_SECONDS, reservation_expires_at
from app.services.train_search import TrainSearchService
from app.trip_request import TripRequest


def _stamp(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat(timespec="seconds")


def _set_expires(order_id: int, expires_at: str) -> None:
    with sqlite3.connect(database.DB_NAME) as conn:
        conn.execute(
            "UPDATE bookings SET expires_at = ? WHERE order_id = ?",
            (expires_at, order_id),
        )


def _open_order(user_id: int) -> tuple[int, str]:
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
    return order_id, trains[0].train_number


def _claim(seat: int, car_type: str = "купе", name: str = "Іваненко Іван") -> SeatClaim:
    return SeatClaim(
        full_name=name,
        seat=seat,
        car_type=car_type,
        ticket_code=f"RM-{car_type}-{seat}-{name}",
        phone="+380501112233",
    )


def _hold(
    user_id: int,
    order_id: int,
    train_number: str,
    claim: SeatClaim,
    expires_at: str | None = None,
):
    return hold_seats(
        user_id,
        order_id,
        train_number,
        [claim],
        450.0,
        expires_at or reservation_expires_at(),
        chat_id=user_id,
    )


def test_payment_window_is_one_minute():
    assert PAYMENT_TIMEOUT_SECONDS == 5 * 60
    deadline = datetime.fromisoformat(reservation_expires_at())
    remaining = (deadline - datetime.now()).total_seconds()
    assert 5 * 60 - 10 <= remaining <= 5 * 60


def test_two_users_cannot_hold_the_same_seat():
    order_a, train_number = _open_order(501)
    order_b, _same_train = _open_order(502)
    seat = 4
    results: list[tuple[int, HoldSeatResult]] = []

    def take(user_id: int, order_id: int) -> None:
        outcome = _hold(
            user_id,
            order_id,
            train_number,
            _claim(seat, name=f"Пасажир {user_id}"),
        )
        results.append((user_id, outcome.result))
    first = threading.Thread(target=take, args=(501, order_a))
    second = threading.Thread(target=take, args=(502, order_b))
    first.start()
    second.start()
    first.join()
    second.join()
    outcomes = {result for _user, result in results}
    assert outcomes == {HoldSeatResult.SUCCESS, HoldSeatResult.CONFLICT}
    assert seat in get_booked_seats(train_number, "купе")
    assert len(get_passengers_for_order(501, order_a)) + len(
        get_passengers_for_order(502, order_b)
    ) == 1


def test_same_seat_number_in_another_car_stays_free():
    order_a, train_number = _open_order(511)
    order_b, _same_train = _open_order(512)
    assert _hold(
        511, order_a, train_number, _claim(6, "купе", "Купе Пасажир")
    ).result == HoldSeatResult.SUCCESS
    assert _hold(
        512, order_b, train_number, _claim(6, "плацкарт", "Плацкарт Пасажир")
    ).result == HoldSeatResult.SUCCESS
    assert 6 in get_booked_seats(train_number, "купе")
    assert 6 in get_booked_seats(train_number, "плацкарт")


def test_payment_after_deadline_frees_the_seat():
    user_id = 521
    order_id, train_number = _open_order(user_id)
    seat = 7
    assert _hold(
        user_id, order_id, train_number, _claim(seat)
    ).result == HoldSeatResult.SUCCESS
    _set_expires(order_id, _stamp(datetime.now() - timedelta(seconds=5)))
    assert pay_reservation(user_id, order_id) == PayOrderResult.EXPIRED
    assert seat not in get_booked_seats(train_number, "купе")
    assert get_passengers_for_order(user_id, order_id) == []
    details = get_order_with_train(user_id, order_id)
    assert details is not None
    assert details.status == "expired"
    assert pay_reservation(user_id, order_id) == PayOrderResult.EXPIRED


def test_payment_a_minute_before_deadline_keeps_the_seat():
    user_id = 531
    order_id, train_number = _open_order(user_id)
    seat = 8
    expires_at = _stamp(datetime.now() + timedelta(minutes=1))
    outcome = _hold(
        user_id,
        order_id,
        train_number,
        _claim(seat),
        expires_at=expires_at,
    )
    assert outcome.result == HoldSeatResult.SUCCESS
    listed = get_user_orders_with_train(user_id)
    saved = next(order for order in listed if order[0] == order_id)
    assert saved[5] == "reserved"
    assert saved[7] == expires_at
    assert pay_reservation(user_id, order_id) == PayOrderResult.PAID
    assert seat in get_booked_seats(train_number, "купе")
    assert get_passengers_for_order(user_id, order_id)
    assert pay_reservation(user_id, order_id) == PayOrderResult.ALREADY_PAID
    assert len(get_passengers_for_order(user_id, order_id)) == 1
    details = get_order_with_train(user_id, order_id)
    assert details is not None
    assert details.status == "paid"


def test_database_sweep_expires_reservation_without_memory_timer():
    user_id = 541
    order_id, train_number = _open_order(user_id)
    seat = 9
    assert _hold(
        user_id, order_id, train_number, _claim(seat)
    ).result == HoldSeatResult.SUCCESS
    _set_expires(order_id, _stamp(datetime.now() - timedelta(seconds=5)))
    expired = expire_due_reservations()
    assert any(item.order_id == order_id and item.chat_id == user_id for item in expired)
    assert seat not in get_booked_seats(train_number, "купе")
    assert get_passengers_for_order(user_id, order_id) == []
    assert pay_reservation(user_id, order_id) == PayOrderResult.EXPIRED
    assert expire_due_reservations() == []


def test_cancel_paid_ticket_frees_the_seat():
    user_id = 551
    order_id, train_number = _open_order(user_id)
    seat = 10
    assert _hold(
        user_id, order_id, train_number, _claim(seat)
    ).result == HoldSeatResult.SUCCESS
    assert pay_reservation(user_id, order_id) == PayOrderResult.PAID
    assert seat in get_booked_seats(train_number, "купе")
    assert cancel_order(user_id, order_id) == CancelOrderResult.SUCCESS
    assert seat not in get_booked_seats(train_number, "купе")
    assert get_passengers_for_order(user_id, order_id) == []
    assert all(order[0] != order_id for order in get_user_orders_with_train(user_id))
    details = get_order_with_train(user_id, order_id)
    assert details is not None
    assert details.status == "cancelled"
