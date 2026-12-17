from aiogram import Router
from aiogram.filters import CommandStart, Command
from aiogram.types import Message
from app.booking_state import load_state, reset_state
from app.keyboards import get_main_keyboard, last_order_keyboard, my_orders_keyboard, return_tickets_keyboard
from app.conversation_state import reset_trip_request
from app.database import get_latest_order, get_latest_paid_order, get_order_with_train, get_returnable_tickets, get_user_orders_with_train, get_booking, get_passengers_for_order, return_passenger_ticket
from app.database_models import LISTED_ORDER_STATUSES, OrderStatus, ReturnTicketResult
from app.date_format import format_ua_date, order_status_text
from app.trip_timing import can_return_ticket
from app.services.booking_flow import refresh_open_seat_maps, request_from_saved, start_search_from_request

router = Router()


def visible_orders(user_id: int) -> list[tuple]:
    return get_user_orders_with_train(user_id, statuses=LISTED_ORDER_STATUSES)


def paid_tickets(user_id: int) -> list[tuple]:
    return get_returnable_tickets(user_id)


async def show_return_menu(message: Message) -> None:
    tickets = paid_tickets(message.from_user.id)

    if not tickets:
        await message.answer(
            "Немає квитків, які можна повернути.\n"
            "Повернення доступне для оплачених поїздок сьогодні/у майбутньому "
            "не пізніше ніж за 5 хвилин до відправлення.",
            reply_markup=get_main_keyboard(),
        )
        return

    await message.answer(
        "Який квиток Ви бажаєте повернути?\n"
        "(Лише сьогодні/майбутні рейси, до відправлення мінус 5 хвилин)",
        reply_markup=return_tickets_keyboard(tickets),
    )


async def perform_return(
    message: Message,
    passenger_id: int,
    *,
    user_id: int | None = None,
) -> None:
    uid = user_id if user_id is not None else message.from_user.id
    state = load_state(uid)
    returned = return_passenger_ticket(uid, passenger_id)

    if returned.result == ReturnTicketResult.NOT_FOUND:
        await message.answer(
            "Квиток не знайдено. Перевірте його номер.",
            reply_markup=get_main_keyboard(),
        )
        return

    if returned.result == ReturnTicketResult.NOT_PAID:
        await message.answer(
            "Повернути можна лише оплачений квиток.",
            reply_markup=get_main_keyboard(),
        )
        return

    if returned.result == ReturnTicketResult.TOO_LATE:
        when = format_ua_date(returned.departure_date)
        time_text = returned.departure_time or "—"
        await message.answer(
            "Повернути квиток уже неможливо.\n"
            "Повернення доступне лише для сьогоднішніх і майбутніх поїздок "
            "не пізніше ніж за 5 хвилин до відправлення.\n"
            f"Ваш рейс: {when}, відправлення {time_text}.",
            reply_markup=get_main_keyboard(),
        )
        return

    if state.order_id == returned.order_id:
        reset_state(uid)

    if returned.train_number and returned.car_type:
        await refresh_open_seat_maps(
            message.bot,
            returned.train_number,
            returned.car_type,
        )

    route = (
        f"{returned.departure} → {returned.destination}, "
        f"{format_ua_date(returned.departure_date)}"
    )
    who = returned.full_name or "пасажир"
    seat = returned.seat if returned.seat is not None else "—"

    if returned.result == ReturnTicketResult.ORDER_CLOSED:
        text = (
            f"Квиток {returned.ticket_code} повернено: {who}, місце {seat}, {route}. "
            f"Це був останній квиток замовлення №{returned.order_id}, місце звільнено."
        )
    else:
        text = (
            f"Квиток {returned.ticket_code} повернено: {who}, місце {seat}, {route}. "
            f"У замовленні №{returned.order_id} лишилось квитків: {returned.remaining}."
        )

    await message.answer(text, reply_markup=get_main_keyboard())


@router.message(CommandStart())
async def start_handler(message: Message):
    reset_trip_request(message.from_user.id)
    await message.answer(
        "Привіт! Я RailMind AI — інтелектуальний "
        "агент для замовлення квитків на потяг.\n\n"
        "Напишіть новий маршрут, дату та кількість пасажирів.",
        reply_markup=get_main_keyboard(),
    )


@router.message(Command("reset"))
async def reset_handler(message: Message):
    reset_trip_request(message.from_user.id)
    await message.answer(
        "Попередній запит очищено!\n"
        "Напишіть новий маршрут, дату та кількість пасажирів.",
        reply_markup=get_main_keyboard(),
    )


def order_allows_qr(user_id: int, order_id: int) -> bool:
    details = get_order_with_train(user_id, order_id)

    if (
        not details
        or details.status != OrderStatus.PAID.value
        or not details.train_number
    ):
        return False

    if not get_passengers_for_order(user_id, order_id):
        return False

    return can_return_ticket(details.departure_date, details.departure_time)


def format_order_details(user_id: int, order_id: int) -> str | None:
    details = get_order_with_train(user_id, order_id)

    if not details:
        return None

    booking = get_booking(user_id, details.id)
    expires_at = booking[8] if booking and len(booking) > 8 else None
    status_line = order_status_text(details.status, expires_at)

    if details.train_number is None:
        return (
            f"Замовлення №{details.id}\n"
            f"Статус: {status_line}\n\n"
            f"Маршрут: {details.departure} → {details.destination}\n"
            f"Дата: {format_ua_date(details.departure_date)}\n"
            f"Пасажирів: {details.passengers}\n\n"
            "Рейс ще не обрано."
        )

    passengers = get_passengers_for_order(user_id, details.id)
    lines = [
        f"Замовлення №{details.id}",
        f"Статус: {status_line}",
        "",
        f"Потяг: {details.train_number}",
        f"Маршрут: {details.departure} → {details.destination}",
        f"Дата: {format_ua_date(details.departure_date)}",
        f"Відправлення: {details.departure_time}",
        f"Прибуття: {details.arrival_time}",
        f"Тривалість: {details.duration}",
        f"Пасажирів: {details.passengers}",
    ]

    if details.price is not None:
        lines.append(f"Ціна рейсу: {details.price:.2f} грн")

    if booking:
        lines.extend(
            [
                f"Вагон: {booking[5] or '—'}",
                f"Місця: {booking[2] or '—'}",
                f"Код квитка: {booking[3] or '—'}",
            ]
        )

        if booking[6] is not None:
            lines.append(f"Сума: {float(booking[6]):.2f} грн")

    if passengers:
        lines.append("")
        lines.append("Пасажири:")

        for index, item in enumerate(passengers, start=1):
            lines.append(
                f"{index}) {item[1]} — місце {item[2]}, "
                f"вагон «{item[3]}», код {item[4]}"
            )

    return "\n".join(lines)


@router.message(Command("myorders"))
async def my_orders_handler(message: Message):
    user_id = message.from_user.id
    orders = visible_orders(user_id)

    if not orders:
        await message.answer("У вас поки немає оплачених замовлень.")
        return

    await message.answer(
        "Ваші оплачені замовлення:",
        reply_markup=my_orders_keyboard(orders),
    )


@router.message(Command("search"))
async def search_handler(message: Message):
    user_id = message.from_user.id
    order = get_latest_order(user_id)

    if order and order[5] == OrderStatus.SEARCHING.value:
        request = request_from_saved(user_id, order[4])
        request.departure = order[1]
        request.destination = order[2]
        from datetime import date
        request.departure_date = date.fromisoformat(order[3])
        request.passengers = order[4]
        await start_search_from_request(message, request)
        return

    saved = request_from_saved(user_id)

    if not saved.departure or not saved.destination or not saved.departure_date:
        await message.answer(
            "Спочатку вкажіть маршрут, дату та кількість пасажирів."
        )
        return

    await start_search_from_request(message, saved)


@router.message(Command("myorder"))
async def my_order_handler(message: Message):
    user_id = message.from_user.id
    order = get_latest_paid_order(user_id)

    if not order:
        await message.answer(
            "У вас ще немає куплених квитків.\n"
            "Оформіть поїздку в чаті — після оплати квиток з’явиться тут.\n"
            "Усі резерви й квитки також у «Мої замовлення».",
            reply_markup=get_main_keyboard(),
        )
        return

    text = format_order_details(user_id, order[0])

    if not text:
        await message.answer(
            "Не вдалося отримати квиток.",
            reply_markup=get_main_keyboard(),
        )
        return

    await message.answer(
        text,
        reply_markup=last_order_keyboard(
            order[0],
            show_qr=order_allows_qr(user_id, order[0]),
        ),
    )
