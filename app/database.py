import json
import sqlite3
import logging
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional
from app.ui_messages import decode_message_ids
from app.trip_timing import can_return_ticket
from app.database_models import ACTIVE_ORDER_STATUSES, CancelOrderResult, ExpiredReservation, HoldOutcome, HoldSeatResult, OrderDetails, OrderStatus, PayOrderResult, ReturnTicketResult, ReturnedTicket, SeatClaim, SeatConflict

logger = logging.getLogger(__name__)
DB_NAME = str(Path(__file__).resolve().parent / "database.db")
_AWAIT_PAYMENT_STAGE = "await_payment"


def _now_stamp(now: datetime | None = None) -> str:
    moment = now or datetime.now()
    return moment.replace(microsecond=0).isoformat(timespec="seconds")


@contextmanager
def _immediate_transaction():
    conn = sqlite3.connect(DB_NAME, timeout=5, isolation_level=None)

    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("BEGIN IMMEDIATE")

        try:
            yield conn
        except Exception:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")
    finally:
        conn.close()


def _ensure_columns(conn, table: str, columns: dict[str, str]) -> None:
    existing = {
        column[1]
        for column in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }

    for name, column_type in columns.items():
        if name not in existing:
            conn.execute(
                f"ALTER TABLE {table} ADD COLUMN {name} {column_type}"
            )


def init_db():
    try:
        with sqlite3.connect(DB_NAME) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS trip_requests (
                    user_id INTEGER PRIMARY KEY,
                    departure TEXT,
                    destination TEXT,
                    departure_date TEXT,
                    passengers INTEGER NOT NULL DEFAULT 1,
                    preferred_time TEXT,
                    budget REAL,
                    preferences TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    departure TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    departure_date TEXT NOT NULL,
                    passengers INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'searching',
                    selected_train_id INTEGER,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            _ensure_columns(
                conn,
                "trip_requests",
                {
                    "preferred_time": "TEXT",
                    "budget": "REAL",
                    "preferences": "TEXT",
                },
            )
            _ensure_columns(
                conn,
                "orders",
                {"selected_train_id": "INTEGER"},
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS search_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    train_number TEXT NOT NULL,
                    departure_station TEXT NOT NULL,
                    arrival_station TEXT NOT NULL,
                    departure_time TEXT NOT NULL,
                    arrival_time TEXT NOT NULL,
                    duration TEXT NOT NULL,
                    price REAL NOT NULL,
                    available_seats INTEGER NOT NULL,
                    car_type TEXT
                )
            """)
            _ensure_columns(
                conn,
                "search_results",
                {"car_type": "TEXT"},
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS bookings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id INTEGER NOT NULL UNIQUE,
                    user_id INTEGER NOT NULL,
                    seats TEXT NOT NULL,
                    ticket_code TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'booked',
                    car_type TEXT,
                    price REAL,
                    passenger_name TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            _ensure_columns(
                conn,
                "bookings",
                {
                    "car_type": "TEXT",
                    "price": "REAL",
                    "passenger_name": "TEXT",
                    "expires_at": "TEXT",
                    "chat_id": "INTEGER",
                },
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS dialog_state (
                    user_id INTEGER PRIMARY KEY,
                    stage TEXT NOT NULL DEFAULT 'collect',
                    order_id INTEGER,
                    result_id INTEGER,
                    car_type TEXT,
                    seat INTEGER,
                    car_price REAL,
                    ui_messages TEXT,
                    pending_name TEXT,
                    pending_phone TEXT,
                    express_intent TEXT
                )
            """)
            _ensure_columns(
                conn,
                "dialog_state",
                {
                    "ui_messages": "TEXT",
                    "pending_name": "TEXT",
                    "pending_phone": "TEXT",
                    "passenger_count": "INTEGER",
                    "passenger_index": "INTEGER",
                    "passengers_data": "TEXT",
                    "express_intent": "TEXT",
                },
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS passengers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    order_id INTEGER NOT NULL,
                    full_name TEXT NOT NULL,
                    seat INTEGER NOT NULL,
                    car_type TEXT NOT NULL,
                    ticket_code TEXT NOT NULL,
                    train_number TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            _ensure_columns(
                conn,
                "passengers",
                {
                    "train_number": "TEXT",
                    "phone": "TEXT",
                },
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS clients (
                    user_id INTEGER PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    telegram TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            _ensure_columns(
                conn,
                "clients",
                {"status": "TEXT"},
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS saved_passengers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    full_name TEXT NOT NULL,
                    status TEXT,
                    phone TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            _ensure_columns(
                conn,
                "saved_passengers",
                {"phone": "TEXT"},
            )
            conn.execute("""
                UPDATE orders
                SET status = ?
                WHERE status = 'confirmed'
                  AND id IN (
                      SELECT order_id FROM bookings WHERE status = ?
                  )
            """, (OrderStatus.PAID.value, OrderStatus.PAID.value))
            conn.execute("""
                UPDATE orders
                SET status = ?
                WHERE status = 'confirmed'
                  AND id IN (
                      SELECT order_id FROM bookings WHERE status = ?
                  )
            """, (OrderStatus.RESERVED.value, OrderStatus.RESERVED.value))
            conn.execute("""
                UPDATE orders
                SET status = ?
                WHERE status = 'confirmed'
            """, (OrderStatus.SEARCHING.value,))
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_bookings_status_expires
                ON bookings(status, expires_at)
            """)
            logger.info("База даних успішно ініціалізована")
    except sqlite3.Error as e:
        logger.error(f"Помилка ініціалізації бази даних: {e}")
        raise


def save_trip_request(
    user_id: int,
    departure: str,
    destination: str,
    departure_date: str,
    passengers: int = 1,
    preferred_time: str | None = None,
    budget: float | None = None,
    preferences: str | None = None,
):
    try:
        with sqlite3.connect(DB_NAME) as conn:
            conn.execute("""
                INSERT INTO trip_requests (
                    user_id, departure, destination,
                    departure_date, passengers,
                    preferred_time, budget, preferences
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    departure = excluded.departure,
                    destination = excluded.destination,
                    departure_date = excluded.departure_date,
                    passengers = excluded.passengers,
                    preferred_time = excluded.preferred_time,
                    budget = excluded.budget,
                    preferences = excluded.preferences
            """, (
                user_id,
                departure,
                destination,
                departure_date,
                passengers,
                preferred_time,
                budget,
                preferences,
            ))
            logger.debug(f"Збережено запит для користувача {user_id}")
    except sqlite3.Error as e:
        logger.error(f"Помилка збереження запиту: {e}")
        raise


def get_trip_request(user_id: int):
    try:
        with sqlite3.connect(DB_NAME) as conn:
            result = conn.execute("""
                SELECT departure, destination, departure_date, passengers,
                       preferred_time, budget, preferences
                FROM trip_requests
                WHERE user_id = ?
            """, (user_id,)).fetchone()
            logger.debug(f"Отримано запит для користувача {user_id}")
            return result
    except sqlite3.Error as e:
        logger.error(f"Помилка отримання запиту: {e}")
        return None


def delete_trip_request(user_id: int) -> None:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            conn.execute(
                "DELETE FROM trip_requests WHERE user_id = ?",
                (user_id,),
            )
            logger.info(f"Видалено запит для користувача {user_id}")
    except sqlite3.Error as e:
        logger.error(f"Помилка видалення запиту: {e}")
        raise


def save_order(user_id: int, request) -> int:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            cursor = conn.execute("""
                INSERT INTO orders (
                    user_id, departure, destination,
                    departure_date, passengers, status
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                user_id,
                request.departure,
                request.destination,
                request.departure_date.isoformat(),
                request.passengers,
                OrderStatus.SEARCHING.value,
            ))
            order_id = cursor.lastrowid
            logger.info(f"Створено замовлення №{order_id} для користувача {user_id}")
            return order_id
    except sqlite3.Error as e:
        logger.error(f"Помилка створення замовлення: {e}")
        raise


def get_latest_order(
    user_id: int,
    statuses: tuple[str, ...] | None = None,
) -> Optional[tuple]:
    chosen = statuses or ACTIVE_ORDER_STATUSES

    try:
        with sqlite3.connect(DB_NAME) as conn:
            placeholders = ",".join("?" * len(chosen))
            result = conn.execute(f"""
                SELECT id, departure, destination,
                       departure_date, passengers, status
                FROM orders
                WHERE user_id = ?
                  AND status IN ({placeholders})
                ORDER BY id DESC
                LIMIT 1
            """, (user_id, *chosen)).fetchone()
            logger.debug(f"Отримано останнє замовлення для користувача {user_id}")
            return result
    except sqlite3.Error as e:
        logger.error(f"Помилка отримання замовлення: {e}")
        return None


def get_latest_paid_order(user_id: int) -> Optional[tuple]:
    return get_latest_order(user_id, statuses=(OrderStatus.PAID.value,))


def save_search_results(order_id: int, user_id: int, trains) -> list[int]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            conn.execute("""
                DELETE FROM search_results
                WHERE order_id = ?
            """, (order_id,))
            conn.execute("""
                UPDATE orders
                SET selected_train_id = NULL
                WHERE id = ? AND user_id = ?
            """, (order_id, user_id))
            saved_ids = []

            for train in trains:
                cursor = conn.execute("""
                    INSERT INTO search_results (
                        order_id, user_id, train_number,
                        departure_station, arrival_station,
                        departure_time, arrival_time,
                        duration, price, available_seats, car_type
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    order_id,
                    user_id,
                    train.train_number,
                    train.departure_station,
                    train.arrival_station,
                    train.departure_time,
                    train.arrival_time,
                    train.duration,
                    train.price,
                    train.available_seats,
                    getattr(train, "car_type", None),
                ))
                saved_ids.append(cursor.lastrowid)

            logger.info(f"Збережено {len(saved_ids)} результатів пошуку для замовлення №{order_id}")
            return saved_ids
    except sqlite3.Error as e:
        logger.error(f"Помилка збереження результатів пошуку: {e}")
        raise


def select_train_for_order(user_id: int, result_id: int) -> Optional[int]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            result = conn.execute("""
                SELECT order_id
                FROM search_results
                WHERE id = ? AND user_id = ?
            """, (result_id, user_id)).fetchone()

            if not result:
                logger.warning(f"Результат пошуку {result_id} не знайдено для користувача {user_id}")
                return None

            order_id = result[0]
            cursor = conn.execute("""
                UPDATE orders
                SET selected_train_id = ?
                WHERE id = ?
                  AND user_id = ?
                  AND status = ?
            """, (result_id, order_id, user_id, OrderStatus.SEARCHING.value))

            if cursor.rowcount != 1:
                logger.warning(f"Не вдалося оновити замовлення №{order_id}")
                return None

            logger.info(f"Користувач {user_id} обрав рейс {result_id} для замовлення №{order_id}")
            return order_id
    except sqlite3.Error as e:
        logger.error(f"Помилка вибору рейсу: {e}")
        return None


def get_order_with_train(user_id: int, order_id: int) -> Optional[OrderDetails]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            result = conn.execute("""
                SELECT
                    o.id,
                    o.departure,
                    o.destination,
                    o.departure_date,
                    o.passengers,
                    o.status,
                    s.train_number,
                    s.departure_time,
                    s.arrival_time,
                    s.duration,
                    s.price,
                    s.available_seats
                FROM orders o
                LEFT JOIN search_results s
                    ON o.selected_train_id = s.id
                    AND s.user_id = o.user_id
                WHERE o.id = ? AND o.user_id = ?
            """, (order_id, user_id)).fetchone()

            if not result:
                return None

            logger.debug(f"Отримано деталі замовлення №{order_id}")
            return OrderDetails(*result)
    except sqlite3.Error as e:
        logger.error(f"Помилка отримання деталей замовлення: {e}")
        return None


def get_user_orders_with_train(
    user_id: int,
    active_only: bool = True,
    statuses: tuple[str, ...] | None = None,
) -> list[tuple]:
    chosen = statuses

    if chosen is None and active_only:
        chosen = ACTIVE_ORDER_STATUSES

    try:
        with sqlite3.connect(DB_NAME) as conn:
            if chosen:
                placeholders = ",".join("?" * len(chosen))
                status_filter = f"AND o.status IN ({placeholders})"
                params: tuple = (user_id, *chosen)
            else:
                status_filter = ""
                params = (user_id,)

            results = conn.execute(f"""
                SELECT
                    o.id,
                    o.departure,
                    o.destination,
                    o.departure_date,
                    o.passengers,
                    o.status,
                    sr.train_number,
                    b.expires_at,
                    sr.departure_time
                FROM orders o
                LEFT JOIN search_results sr
                    ON o.selected_train_id = sr.id
                LEFT JOIN bookings b
                    ON b.order_id = o.id AND b.user_id = o.user_id
                WHERE o.user_id = ?
                  {status_filter}
                ORDER BY o.id DESC
            """, params).fetchall()
            logger.debug(f"Отримано {len(results)} замовлень для користувача {user_id}")
            return results
    except sqlite3.Error as e:
        logger.error(f"Помилка отримання замовлень: {e}")
        return []


def _release_reservation(conn, user_id: int, order_id: int) -> None:
    conn.execute("""
        UPDATE orders
        SET status = ?
        WHERE id = ? AND user_id = ? AND status = ?
    """, (
        OrderStatus.EXPIRED.value,
        order_id,
        user_id,
        OrderStatus.RESERVED.value,
    ))
    conn.execute("""
        UPDATE bookings
        SET status = ?
        WHERE order_id = ? AND user_id = ? AND status = ?
    """, (
        OrderStatus.EXPIRED.value,
        order_id,
        user_id,
        OrderStatus.RESERVED.value,
    ))
    conn.execute(
        "DELETE FROM passengers WHERE order_id = ? AND user_id = ?",
        (order_id, user_id),
    )
    conn.execute("""
        DELETE FROM dialog_state
        WHERE user_id = ? AND order_id = ? AND stage = ?
    """, (user_id, order_id, _AWAIT_PAYMENT_STAGE))


def _seat_taken(
    conn,
    train_number: str,
    car_type: str,
    seat: int,
    except_order_id: int,
    now_stamp: str,
) -> bool:
    row = conn.execute("""
        SELECT p.order_id
        FROM passengers p
        JOIN orders o ON o.id = p.order_id
        JOIN bookings b ON b.order_id = p.order_id AND b.user_id = p.user_id
        WHERE p.train_number = ?
          AND p.car_type = ?
          AND p.seat = ?
          AND p.order_id != ?
          AND (
                (o.status = ? AND b.status = ?)
             OR (
                    o.status = ?
                AND b.status = ?
                AND (b.expires_at IS NULL OR b.expires_at > ?)
             )
          )
        LIMIT 1
    """, (
        train_number,
        car_type,
        seat,
        except_order_id,
        OrderStatus.PAID.value,
        OrderStatus.PAID.value,
        OrderStatus.RESERVED.value,
        OrderStatus.RESERVED.value,
        now_stamp,
    )).fetchone()
    return row is not None


def hold_seats(
    user_id: int,
    order_id: int,
    train_number: str,
    claims: list[SeatClaim],
    price: float,
    expires_at: str,
    chat_id: int | None,
) -> HoldOutcome:
    if not claims:
        return HoldOutcome(HoldSeatResult.NOT_OPEN)

    seen: set[tuple[str, int]] = set()
    own_conflicts: list[SeatConflict] = []

    for claim in claims:
        key = (claim.car_type, claim.seat)

        if key in seen:
            own_conflicts.append(SeatConflict(seat=claim.seat, car_type=claim.car_type))

        seen.add(key)

    if own_conflicts:
        return HoldOutcome(HoldSeatResult.CONFLICT, conflicts=own_conflicts)

    now_stamp = _now_stamp()

    with _immediate_transaction() as conn:
        order = conn.execute("""
            SELECT status
            FROM orders
            WHERE id = ? AND user_id = ?
        """, (order_id, user_id)).fetchone()

        if order is None:
            return HoldOutcome(HoldSeatResult.NOT_FOUND)

        booking = conn.execute("""
            SELECT status, expires_at
            FROM bookings
            WHERE order_id = ? AND user_id = ?
        """, (order_id, user_id)).fetchone()

        if (
            order[0] == OrderStatus.RESERVED.value
            and booking
            and booking[0] == OrderStatus.RESERVED.value
            and booking[1]
            and booking[1] > now_stamp
        ):
            return HoldOutcome(
                HoldSeatResult.ALREADY_HELD,
                expires_at=booking[1],
            )

        if order[0] != OrderStatus.SEARCHING.value:
            return HoldOutcome(HoldSeatResult.NOT_OPEN)

        conflicts = [
            SeatConflict(seat=claim.seat, car_type=claim.car_type)
            for claim in claims
            if _seat_taken(
                conn,
                train_number,
                claim.car_type,
                claim.seat,
                order_id,
                now_stamp,
            )
        ]

        if conflicts:
            return HoldOutcome(HoldSeatResult.CONFLICT, conflicts=conflicts)

        updated = conn.execute("""
            UPDATE orders
            SET status = ?
            WHERE id = ? AND user_id = ? AND status = ?
        """, (
            OrderStatus.RESERVED.value,
            order_id,
            user_id,
            OrderStatus.SEARCHING.value,
        ))

        if updated.rowcount != 1:
            return HoldOutcome(HoldSeatResult.NOT_OPEN)

        conn.execute(
            "DELETE FROM passengers WHERE order_id = ? AND user_id = ?",
            (order_id, user_id),
        )

        for claim in claims:
            conn.execute("""
                INSERT INTO passengers (
                    user_id, order_id, full_name, seat, car_type,
                    ticket_code, train_number, phone
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                user_id,
                order_id,
                claim.full_name,
                claim.seat,
                claim.car_type,
                claim.ticket_code,
                train_number,
                claim.phone,
            ))

        car_types: list[str] = []

        for claim in claims:
            if claim.car_type not in car_types:
                car_types.append(claim.car_type)

        conn.execute("""
            INSERT INTO bookings (
                order_id, user_id, seats, ticket_code, status,
                car_type, price, passenger_name, expires_at, chat_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(order_id) DO UPDATE SET
                user_id = excluded.user_id,
                seats = excluded.seats,
                ticket_code = excluded.ticket_code,
                status = excluded.status,
                car_type = excluded.car_type,
                price = excluded.price,
                passenger_name = excluded.passenger_name,
                expires_at = excluded.expires_at,
                chat_id = excluded.chat_id
        """, (
            order_id,
            user_id,
            ",".join(str(claim.seat) for claim in claims),
            claims[0].ticket_code,
            OrderStatus.RESERVED.value,
            ", ".join(car_types),
            price,
            ", ".join(claim.full_name for claim in claims),
            expires_at,
            chat_id,
        ))

    logger.info(
        "Замовлення №%s: закріплено %s місць до %s",
        order_id,
        len(claims),
        expires_at,
    )
    return HoldOutcome(HoldSeatResult.SUCCESS, expires_at=expires_at)


def pay_reservation(
    user_id: int,
    order_id: int,
    now: datetime | None = None,
) -> PayOrderResult:
    now_stamp = _now_stamp(now)

    with _immediate_transaction() as conn:
        row = conn.execute("""
            SELECT o.status, b.status, b.expires_at
            FROM orders o
            LEFT JOIN bookings b
                ON b.order_id = o.id AND b.user_id = o.user_id
            WHERE o.id = ? AND o.user_id = ?
        """, (order_id, user_id)).fetchone()

        if row is None:
            return PayOrderResult.NOT_FOUND

        order_status, booking_status, expires_at = row

        if (
            order_status == OrderStatus.PAID.value
            or booking_status == OrderStatus.PAID.value
        ):
            return PayOrderResult.ALREADY_PAID

        if (
            order_status == OrderStatus.EXPIRED.value
            or booking_status == OrderStatus.EXPIRED.value
        ):
            return PayOrderResult.EXPIRED

        if (
            order_status != OrderStatus.RESERVED.value
            or booking_status != OrderStatus.RESERVED.value
        ):
            return PayOrderResult.NOT_FOUND

        if not expires_at or expires_at <= now_stamp:
            _release_reservation(conn, user_id, order_id)
            logger.info("Замовлення №%s прострочене під час оплати", order_id)
            return PayOrderResult.EXPIRED

        paid_booking = conn.execute("""
            UPDATE bookings
            SET status = ?, expires_at = NULL
            WHERE order_id = ? AND user_id = ? AND status = ?
        """, (
            OrderStatus.PAID.value,
            order_id,
            user_id,
            OrderStatus.RESERVED.value,
        ))
        paid_order = conn.execute("""
            UPDATE orders
            SET status = ?
            WHERE id = ? AND user_id = ? AND status = ?
        """, (
            OrderStatus.PAID.value,
            order_id,
            user_id,
            OrderStatus.RESERVED.value,
        ))

        if paid_booking.rowcount != 1 or paid_order.rowcount != 1:
            raise RuntimeError(
                f"Не вдалося зафіксувати оплату замовлення №{order_id}"
            )

    logger.info("Замовлення №%s оплачено", order_id)
    return PayOrderResult.PAID


def expire_due_reservations(
    now: datetime | None = None,
) -> list[ExpiredReservation]:
    now_stamp = _now_stamp(now)

    with _immediate_transaction() as conn:
        rows = conn.execute("""
            SELECT b.order_id, b.user_id, b.chat_id
            FROM bookings b
            JOIN orders o ON o.id = b.order_id AND o.user_id = b.user_id
            WHERE b.status = ?
              AND o.status = ?
              AND b.expires_at IS NOT NULL
              AND b.expires_at <= ?
        """, (
            OrderStatus.RESERVED.value,
            OrderStatus.RESERVED.value,
            now_stamp,
        )).fetchall()
        expired: list[ExpiredReservation] = []

        for order_id, user_id, chat_id in rows:
            _release_reservation(conn, user_id, order_id)
            expired.append(
                ExpiredReservation(
                    order_id=order_id,
                    user_id=user_id,
                    chat_id=chat_id,
                )
            )

    if expired:
        logger.info("Прострочено резервів: %s", len(expired))

    return expired


def cancel_order(user_id: int, order_id: int) -> CancelOrderResult:
    try:
        with _immediate_transaction() as conn:
            order = conn.execute("""
                SELECT status
                FROM orders
                WHERE id = ? AND user_id = ?
            """, (order_id, user_id)).fetchone()

            if order is None:
                logger.warning(
                    "Замовлення №%s не знайдено для користувача %s",
                    order_id,
                    user_id,
                )
                return CancelOrderResult.NOT_FOUND

            if order[0] not in ACTIVE_ORDER_STATUSES:
                logger.warning(
                    "Замовлення №%s вже скасовано або неактивне",
                    order_id,
                )
                return CancelOrderResult.NOT_ACTIVE

            conn.execute("""
                UPDATE orders
                SET status = ?
                WHERE id = ? AND user_id = ?
            """, (OrderStatus.CANCELLED.value, order_id, user_id))
            conn.execute("""
                UPDATE bookings
                SET status = ?, expires_at = NULL
                WHERE order_id = ? AND user_id = ?
            """, (OrderStatus.CANCELLED.value, order_id, user_id))
            conn.execute(
                "DELETE FROM passengers WHERE order_id = ? AND user_id = ?",
                (order_id, user_id),
            )
            conn.execute("""
                DELETE FROM dialog_state
                WHERE user_id = ? AND order_id = ? AND stage = ?
            """, (user_id, order_id, _AWAIT_PAYMENT_STAGE))
            logger.info(
                "Замовлення №%s скасовано користувачем %s",
                order_id,
                user_id,
            )
            return CancelOrderResult.SUCCESS
    except sqlite3.Error as e:
        logger.error(f"Помилка скасування замовлення: {e}")
        raise


def get_search_result(user_id: int, result_id: int) -> Optional[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            return conn.execute("""
                SELECT id, order_id, train_number, departure_station,
                       arrival_station, departure_time, arrival_time,
                       duration, price, available_seats, car_type
                FROM search_results
                WHERE id = ? AND user_id = ?
            """, (result_id, user_id)).fetchone()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання результату пошуку: {e}")
        return None


def list_search_results_for_order(user_id: int, order_id: int) -> list[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            return conn.execute("""
                SELECT id, order_id, train_number, departure_station,
                       arrival_station, departure_time, arrival_time,
                       duration, price, available_seats, car_type
                FROM search_results
                WHERE user_id = ? AND order_id = ?
                ORDER BY id
            """, (user_id, order_id)).fetchall()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання списку рейсів: {e}")
        return []


def clear_selected_train(user_id: int, order_id: int) -> None:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            conn.execute("""
                UPDATE orders
                SET selected_train_id = NULL
                WHERE id = ? AND user_id = ?
            """, (order_id, user_id))
    except sqlite3.Error as e:
        logger.error(f"Помилка скидання вибраного рейсу: {e}")
        raise


def save_booking(
    user_id: int,
    order_id: int,
    seats: list[int],
    ticket_code: str,
    car_type: str | None = None,
    price: float | None = None,
    passenger_name: str | None = None,
    status: str = "reserved",
    expires_at: str | None = None,
) -> Optional[int]:
    seats_text = ",".join(str(seat) for seat in seats)

    try:
        with sqlite3.connect(DB_NAME) as conn:
            order = conn.execute("""
                SELECT id FROM orders
                WHERE id = ? AND user_id = ? AND status IN (?, ?)
            """, (
                order_id,
                user_id,
                OrderStatus.SEARCHING.value,
                OrderStatus.RESERVED.value,
            )).fetchone()

            if not order:
                return None

            cursor = conn.execute("""
                INSERT INTO bookings (
                    order_id, user_id, seats, ticket_code, status,
                    car_type, price, passenger_name, expires_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    seats = excluded.seats,
                    ticket_code = excluded.ticket_code,
                    status = excluded.status,
                    car_type = excluded.car_type,
                    price = excluded.price,
                    passenger_name = excluded.passenger_name,
                    expires_at = excluded.expires_at
            """, (
                order_id,
                user_id,
                seats_text,
                ticket_code,
                status,
                car_type,
                price,
                passenger_name,
                expires_at,
            ))

            if status == OrderStatus.RESERVED.value:
                conn.execute("""
                    UPDATE orders
                    SET status = ?
                    WHERE id = ? AND user_id = ? AND status IN (?, ?)
                """, (
                    OrderStatus.RESERVED.value,
                    order_id,
                    user_id,
                    OrderStatus.SEARCHING.value,
                    OrderStatus.RESERVED.value,
                ))
            elif status == OrderStatus.PAID.value:
                conn.execute("""
                    UPDATE orders
                    SET status = ?
                    WHERE id = ? AND user_id = ?
                      AND status IN (?, ?, ?)
                """, (
                    OrderStatus.PAID.value,
                    order_id,
                    user_id,
                    OrderStatus.SEARCHING.value,
                    OrderStatus.RESERVED.value,
                    OrderStatus.PAID.value,
                ))

            return cursor.lastrowid
    except sqlite3.Error as e:
        logger.error(f"Помилка збереження бронювання: {e}")
        return None


def mark_booking_paid(user_id: int, order_id: int) -> bool:
    try:
        return pay_reservation(user_id, order_id) == PayOrderResult.PAID
    except sqlite3.Error as e:
        logger.error(f"Помилка оплати бронювання: {e}")
        return False


def get_booking(user_id: int, order_id: int) -> Optional[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            return conn.execute("""
                SELECT id, order_id, seats, ticket_code, status,
                       car_type, price, passenger_name, expires_at, chat_id
                FROM bookings
                WHERE order_id = ? AND user_id = ?
            """, (order_id, user_id)).fetchone()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання бронювання: {e}")
        return None


def save_dialog_state(
    user_id: int,
    stage: str,
    order_id: int | None = None,
    result_id: int | None = None,
    car_type: str | None = None,
    seat: int | None = None,
    car_price: float | None = None,
    ui_messages: str | None = None,
    pending_name: str | None = None,
    pending_phone: str | None = None,
    passenger_count: int = 1,
    passenger_index: int = 0,
    passengers_data: str | None = None,
) -> None:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            conn.execute("""
                INSERT INTO dialog_state (
                    user_id, stage, order_id, result_id,
                    car_type, seat, car_price, ui_messages,
                    pending_name, pending_phone,
                    passenger_count, passenger_index, passengers_data
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    stage = excluded.stage,
                    order_id = excluded.order_id,
                    result_id = excluded.result_id,
                    car_type = excluded.car_type,
                    seat = excluded.seat,
                    car_price = excluded.car_price,
                    ui_messages = excluded.ui_messages,
                    pending_name = excluded.pending_name,
                    pending_phone = excluded.pending_phone,
                    passenger_count = excluded.passenger_count,
                    passenger_index = excluded.passenger_index,
                    passengers_data = excluded.passengers_data
            """, (
                user_id,
                stage,
                order_id,
                result_id,
                car_type,
                seat,
                car_price,
                ui_messages,
                pending_name,
                pending_phone,
                passenger_count,
                passenger_index,
                passengers_data,
            ))
    except sqlite3.Error as e:
        logger.error(f"Помилка збереження стану діалогу: {e}")
        raise


def get_dialog_state(user_id: int) -> Optional[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            return conn.execute("""
                SELECT stage, order_id, result_id, car_type, seat, car_price,
                       ui_messages, pending_name, pending_phone,
                       passenger_count, passenger_index, passengers_data
                FROM dialog_state
                WHERE user_id = ?
            """, (user_id,)).fetchone()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання стану діалогу: {e}")
        return None


def save_express_intent(user_id: int, payload: str | None) -> None:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            if payload is None:
                conn.execute(
                    "UPDATE dialog_state SET express_intent = NULL WHERE user_id = ?",
                    (user_id,),
                )
                return

            conn.execute(
                """
                INSERT INTO dialog_state (user_id, stage, express_intent)
                VALUES (?, 'collect', ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    express_intent = excluded.express_intent
                """,
                (user_id, payload),
            )
    except sqlite3.Error as e:
        logger.error(f"Помилка збереження швидкого бронювання: {e}")
        raise


def get_express_intent(user_id: int) -> str | None:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            row = conn.execute(
                "SELECT express_intent FROM dialog_state WHERE user_id = ?",
                (user_id,),
            ).fetchone()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання швидкого бронювання: {e}")
        return None

    if not row or not row[0]:
        return None

    return str(row[0])


def clear_dialog_state(user_id: int) -> None:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            conn.execute(
                "DELETE FROM dialog_state WHERE user_id = ?",
                (user_id,),
            )
    except sqlite3.Error as e:
        logger.error(f"Помилка очищення стану діалогу: {e}")
        raise


def save_passenger(
    user_id: int,
    order_id: int,
    full_name: str,
    seat: int,
    car_type: str,
    ticket_code: str,
    train_number: str | None = None,
    phone: str | None = None,
) -> int:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            cursor = conn.execute("""
                INSERT INTO passengers (
                    user_id, order_id, full_name, seat, car_type,
                    ticket_code, train_number, phone
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                user_id,
                order_id,
                full_name,
                seat,
                car_type,
                ticket_code,
                train_number,
                phone,
            ))
            return cursor.lastrowid
    except sqlite3.Error as e:
        logger.error(f"Помилка збереження пасажира: {e}")
        raise


def get_returnable_tickets(
    user_id: int,
    *,
    now: datetime | None = None,
) -> list[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            rows = conn.execute("""
                SELECT
                    p.id,
                    p.ticket_code,
                    p.full_name,
                    p.seat,
                    p.car_type,
                    p.train_number,
                    o.id,
                    o.departure,
                    o.destination,
                    o.departure_date,
                    s.departure_time
                FROM passengers p
                JOIN orders o
                    ON o.id = p.order_id AND o.user_id = p.user_id
                LEFT JOIN search_results s
                    ON s.id = o.selected_train_id AND s.user_id = o.user_id
                WHERE p.user_id = ?
                  AND o.status = ?
                ORDER BY o.id DESC, p.id
            """, (user_id, OrderStatus.PAID.value)).fetchall()
            return [
                row
                for row in rows
                if can_return_ticket(row[9], row[10], now=now)
            ]
    except sqlite3.Error as e:
        logger.error(f"Помилка читання квитків для повернення: {e}")
        return []


def return_passenger_ticket(
    user_id: int,
    passenger_id: int,
    *,
    now: datetime | None = None,
) -> ReturnedTicket:
    with _immediate_transaction() as conn:
        row = conn.execute("""
            SELECT
                p.ticket_code,
                p.full_name,
                p.seat,
                p.car_type,
                p.train_number,
                p.order_id,
                o.status,
                o.departure,
                o.destination,
                o.departure_date,
                b.price,
                s.departure_time
            FROM passengers p
            JOIN orders o
                ON o.id = p.order_id AND o.user_id = p.user_id
            LEFT JOIN bookings b
                ON b.order_id = p.order_id AND b.user_id = p.user_id
            LEFT JOIN search_results s
                ON s.id = o.selected_train_id AND s.user_id = o.user_id
            WHERE p.id = ? AND p.user_id = ?
        """, (passenger_id, user_id)).fetchone()

        if row is None:
            return ReturnedTicket(result=ReturnTicketResult.NOT_FOUND)

        (
            ticket_code,
            full_name,
            seat,
            car_type,
            train_number,
            order_id,
            order_status,
            departure,
            destination,
            departure_date,
            price,
            departure_time,
        ) = row

        if order_status != OrderStatus.PAID.value:
            return ReturnedTicket(result=ReturnTicketResult.NOT_PAID)

        if not can_return_ticket(departure_date, departure_time, now=now):
            return ReturnedTicket(
                result=ReturnTicketResult.TOO_LATE,
                ticket_code=ticket_code or "",
                full_name=full_name or "",
                seat=seat,
                car_type=car_type or "",
                train_number=train_number,
                order_id=order_id,
                departure=departure or "",
                destination=destination or "",
                departure_date=departure_date or "",
                departure_time=departure_time or "",
            )

        deleted = conn.execute(
            "DELETE FROM passengers WHERE id = ? AND user_id = ?",
            (passenger_id, user_id),
        )

        if deleted.rowcount != 1:
            return ReturnedTicket(result=ReturnTicketResult.NOT_FOUND)

        remaining_rows = conn.execute("""
            SELECT full_name, seat, car_type, ticket_code
            FROM passengers
            WHERE user_id = ? AND order_id = ?
            ORDER BY id
        """, (user_id, order_id)).fetchall()
        remaining = len(remaining_rows)

        if remaining == 0:
            conn.execute("""
                UPDATE orders
                SET status = ?
                WHERE id = ? AND user_id = ?
            """, (OrderStatus.CANCELLED.value, order_id, user_id))
            conn.execute("""
                UPDATE bookings
                SET status = ?, expires_at = NULL, seats = '', price = 0
                WHERE order_id = ? AND user_id = ?
            """, (OrderStatus.CANCELLED.value, order_id, user_id))
            outcome = ReturnTicketResult.ORDER_CLOSED
        else:
            seats = ",".join(str(item[1]) for item in remaining_rows)
            car_types: list[str] = []

            for item in remaining_rows:
                if item[2] and item[2] not in car_types:
                    car_types.append(item[2])

            names = ", ".join(item[0] for item in remaining_rows if item[0])
            new_price = None

            if price is not None:
                new_price = round(float(price) * remaining / (remaining + 1), 2)

            conn.execute("""
                UPDATE orders
                SET passengers = ?
                WHERE id = ? AND user_id = ? AND status = ?
            """, (remaining, order_id, user_id, OrderStatus.PAID.value))
            conn.execute("""
                UPDATE bookings
                SET seats = ?,
                    car_type = ?,
                    passenger_name = ?,
                    ticket_code = ?,
                    price = ?
                WHERE order_id = ? AND user_id = ? AND status = ?
            """, (
                seats,
                ", ".join(car_types),
                names,
                remaining_rows[0][3],
                new_price,
                order_id,
                user_id,
                OrderStatus.PAID.value,
            ))
            outcome = ReturnTicketResult.RETURNED

    logger.info(
        "Повернено квиток %s пасажира %s, лишилось %s",
        ticket_code,
        passenger_id,
        remaining,
    )
    return ReturnedTicket(
        result=outcome,
        ticket_code=ticket_code or "",
        full_name=full_name or "",
        seat=seat,
        car_type=car_type or "",
        train_number=train_number,
        order_id=order_id,
        departure=departure or "",
        destination=destination or "",
        departure_date=departure_date or "",
        departure_time=departure_time or "",
        remaining=remaining,
    )


def get_passengers_for_order(user_id: int, order_id: int) -> list[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            return conn.execute("""
                SELECT id, full_name, seat, car_type, ticket_code
                FROM passengers
                WHERE user_id = ? AND order_id = ?
                ORDER BY id
            """, (user_id, order_id)).fetchall()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання пасажирів: {e}")
        return []


def get_latest_passenger_profile(user_id: int) -> Optional[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            return conn.execute("""
                SELECT full_name, phone, NULL
                FROM passengers
                WHERE user_id = ?
                  AND full_name IS NOT NULL
                  AND phone IS NOT NULL
                  AND trim(phone) != ''
                ORDER BY id DESC
                LIMIT 1
            """, (user_id,)).fetchone()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання останнього профілю пасажира: {e}")
        return None


def get_booked_seats(
    train_number: str,
    car_type: str,
    now: datetime | None = None,
) -> set[int]:
    now_stamp = _now_stamp(now)

    try:
        with sqlite3.connect(DB_NAME) as conn:
            rows = conn.execute("""
                SELECT p.seat
                FROM passengers p
                JOIN orders o ON o.id = p.order_id
                JOIN bookings b
                    ON b.order_id = p.order_id AND b.user_id = p.user_id
                WHERE p.train_number = ?
                  AND p.car_type = ?
                  AND (
                        (o.status = ? AND b.status = ?)
                     OR (
                            o.status = ?
                        AND b.status = ?
                        AND (b.expires_at IS NULL OR b.expires_at > ?)
                     )
                  )
            """, (
                train_number,
                car_type,
                OrderStatus.PAID.value,
                OrderStatus.PAID.value,
                OrderStatus.RESERVED.value,
                OrderStatus.RESERVED.value,
                now_stamp,
            )).fetchall()
            return {int(row[0]) for row in rows}
    except sqlite3.Error as e:
        logger.error(f"Помилка читання зайнятих місць: {e}")
        return set()


def _seats_in_passenger_json(raw: str | None, car_type: str) -> set[int]:
    if not raw:
        return set()

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return set()

    if not isinstance(data, list):
        return set()

    seats: set[int] = set()

    for item in data:
        if not isinstance(item, dict) or item.get("car_type") != car_type:
            continue

        seat = item.get("seat")

        if isinstance(seat, int):
            seats.add(seat)

    return seats


def get_dialog_held_seats(train_number: str, car_type: str) -> set[int]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            rows = conn.execute("""
                SELECT d.passengers_data, d.seat, d.car_type
                FROM dialog_state d
                JOIN search_results s
                    ON s.id = d.result_id AND s.user_id = d.user_id
                JOIN orders o
                    ON o.id = d.order_id AND o.user_id = d.user_id
                WHERE s.train_number = ?
                  AND o.status = ?
            """, (train_number, OrderStatus.SEARCHING.value)).fetchall()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання обраних у діалозі місць: {e}")
        return set()

    seats: set[int] = set()

    for raw, seat, row_car in rows:
        seats |= _seats_in_passenger_json(raw, car_type)

        if not raw and row_car == car_type and isinstance(seat, int):
            seats.add(seat)

    return seats


def list_seat_map_viewers(train_number: str, car_type: str) -> list[tuple[int, int]]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            rows = conn.execute("""
                SELECT d.user_id, d.ui_messages
                FROM dialog_state d
                JOIN search_results s
                    ON s.id = d.result_id AND s.user_id = d.user_id
                WHERE d.stage = 'choose_seat'
                  AND d.car_type = ?
                  AND s.train_number = ?
            """, (car_type, train_number)).fetchall()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання відкритих схем місць: {e}")
        return []

    viewers: list[tuple[int, int]] = []

    for user_id, raw in rows:
        message_ids = decode_message_ids(raw)

        if message_ids:
            viewers.append((int(user_id), message_ids[-1]))

    return viewers


def save_client(
    user_id: int,
    full_name: str,
    phone: str,
    telegram: str | None = None,
    status: str | None = None,
) -> None:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            conn.execute("""
                INSERT INTO clients (user_id, full_name, phone, telegram, status)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    full_name = excluded.full_name,
                    phone = excluded.phone,
                    telegram = COALESCE(excluded.telegram, clients.telegram),
                    status = COALESCE(excluded.status, clients.status)
            """, (user_id, full_name, phone, telegram, status))
    except sqlite3.Error as e:
        logger.error(f"Помилка збереження клієнта: {e}")
        raise


def update_client_status(user_id: int, status: str | None) -> None:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            conn.execute(
                "UPDATE clients SET status = ? WHERE user_id = ?",
                (status, user_id),
            )
    except sqlite3.Error as e:
        logger.error(f"Помилка оновлення статусу клієнта: {e}")
        raise


def get_client(user_id: int) -> Optional[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            return conn.execute("""
                SELECT full_name, phone, telegram, status
                FROM clients
                WHERE user_id = ?
            """, (user_id,)).fetchone()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання клієнта: {e}")
        return None


def get_client_by_telegram(telegram: str) -> Optional[tuple]:
    nick = (telegram or "").strip()

    if not nick:
        return None

    variants = {nick, nick.lstrip("@")}
    variants.add("@" + nick.lstrip("@"))

    try:
        with sqlite3.connect(DB_NAME) as conn:
            for value in variants:
                row = conn.execute("""
                    SELECT full_name, phone, telegram, status
                    FROM clients
                    WHERE lower(telegram) = lower(?)
                    LIMIT 1
                """, (value,)).fetchone()

                if row:
                    return row

            return None
    except sqlite3.Error as e:
        logger.error(f"Помилка пошуку клієнта за telegram: {e}")
        return None


def save_saved_passenger(
    user_id: int,
    full_name: str,
    status: str | None = None,
    phone: str | None = None,
) -> int:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            cursor = conn.execute("""
                INSERT INTO saved_passengers (user_id, full_name, status, phone)
                VALUES (?, ?, ?, ?)
            """, (user_id, full_name, status, phone))
            return cursor.lastrowid
    except sqlite3.Error as e:
        logger.error(f"Помилка збереження пасажира в адресній книзі: {e}")
        raise


def list_saved_passengers(user_id: int) -> list[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            return conn.execute("""
                SELECT id, full_name, status, phone
                FROM saved_passengers
                WHERE user_id = ?
                ORDER BY id
            """, (user_id,)).fetchall()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання збережених пасажирів: {e}")
        return []


def get_saved_passenger(user_id: int, passenger_id: int) -> Optional[tuple]:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            return conn.execute("""
                SELECT id, full_name, status, phone
                FROM saved_passengers
                WHERE id = ? AND user_id = ?
            """, (passenger_id, user_id)).fetchone()
    except sqlite3.Error as e:
        logger.error(f"Помилка читання збереженого пасажира: {e}")
        return None


def find_saved_passenger_by_name(
    user_id: int,
    full_name: str,
) -> Optional[tuple]:
    needle = " ".join((full_name or "").casefold().split())

    if not needle:
        return None

    for row in list_saved_passengers(user_id):
        candidate = " ".join((row[1] or "").casefold().split())

        if candidate == needle:
            return row

    return None


def delete_saved_passenger(user_id: int, passenger_id: int) -> bool:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            cursor = conn.execute(
                "DELETE FROM saved_passengers WHERE id = ? AND user_id = ?",
                (passenger_id, user_id),
            )
            return cursor.rowcount == 1
    except sqlite3.Error as e:
        logger.error(f"Помилка видалення збереженого пасажира: {e}")
        return False


def update_saved_passenger_status(
    user_id: int,
    passenger_id: int,
    status: str | None,
) -> bool:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            cursor = conn.execute(
                """
                UPDATE saved_passengers
                SET status = ?
                WHERE id = ? AND user_id = ?
                """,
                (status, passenger_id, user_id),
            )
            return cursor.rowcount == 1
    except sqlite3.Error as e:
        logger.error(f"Помилка оновлення статусу пасажира: {e}")
        return False


def update_saved_passenger_phone(
    user_id: int,
    passenger_id: int,
    phone: str,
) -> bool:
    try:
        with sqlite3.connect(DB_NAME) as conn:
            cursor = conn.execute(
                """
                UPDATE saved_passengers
                SET phone = ?
                WHERE id = ? AND user_id = ?
                """,
                (phone, passenger_id, user_id),
            )
            return cursor.rowcount == 1
    except sqlite3.Error as e:
        logger.error(f"Помилка оновлення телефону пасажира: {e}")
        return False


def ensure_saved_passenger(
    user_id: int,
    full_name: str,
    phone: str | None = None,
) -> int | None:
    clean_phone = phone if phone and not str(phone).startswith("__") else None
    client = get_client(user_id)

    if client and client[0]:
        self_name = " ".join(client[0].casefold().split())
        needle = " ".join((full_name or "").casefold().split())

        if self_name and self_name == needle:
            if clean_phone and (
                not client[1] or str(client[1]).startswith("__")
            ):
                save_client(
                    user_id,
                    client[0],
                    clean_phone,
                    client[2] if len(client) > 2 else None,
                    status=client[3] if len(client) > 3 else None,
                )

            return None

    existing = find_saved_passenger_by_name(user_id, full_name)

    if existing:
        if clean_phone and (
            not existing[3] or str(existing[3]).startswith("__")
        ):
            update_saved_passenger_phone(user_id, existing[0], clean_phone)

        return existing[0]

    return save_saved_passenger(user_id, full_name, phone=clean_phone)
