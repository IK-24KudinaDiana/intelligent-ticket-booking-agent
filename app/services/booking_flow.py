from __future__ import annotations
import logging
import re
from datetime import date
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, Message
from app.booking_state import STAGE_AWAIT_NAME, STAGE_AWAIT_PHONE, STAGE_CHOOSE_CAR, STAGE_CHOOSE_SEAT, STAGE_CHOOSE_TRAIN, DialogState, PassengerPick, load_state, save_state
from app.database import clear_selected_train, get_search_result, get_trip_request, list_search_results_for_order, list_seat_map_viewers, save_order, save_search_results
from app.date_format import format_ua_date
from app.keyboards import train_details_keyboard, trains_list_keyboard
from app.services.car_service import cars_for_train, cars_keyboard, format_cars
from app.services.mock_train_provider import MockTrainProvider
from app.services.ranking import rank_trains
from app.services.recommender import explain_recommendation
from app.services.seat_map_image import render_seat_map_image
from app.services.seat_service import available_seats
from app.services.train_search import NO_TRAINS_MESSAGE, Train, TrainSearchService, format_single_train
from app.trip_request import TripRequest
from app.ui_messages import delete_messages

logger = logging.getLogger(__name__)
train_search_service = TrainSearchService(MockTrainProvider())


def request_from_saved(user_id: int, passengers: int = 1) -> TripRequest:
    saved = get_trip_request(user_id)

    if not saved:
        return TripRequest(passengers=passengers)

    return TripRequest(
        departure=saved[0],
        destination=saved[1],
        departure_date=date.fromisoformat(saved[2]) if saved[2] else None,
        passengers=saved[3] or passengers,
        preferred_time=saved[4] if len(saved) > 4 else None,
        budget=saved[5] if len(saved) > 5 else None,
        preferences=saved[6] if len(saved) > 6 else None,
    )


def _trains_from_search_rows(rows: list[tuple]) -> tuple[list[Train], list[int]]:
    trains: list[Train] = []
    result_ids: list[int] = []

    for row in rows:
        result_ids.append(row[0])
        trains.append(
            Train(
                train_number=row[2],
                departure_station=row[3],
                arrival_station=row[4],
                departure_time=row[5],
                arrival_time=row[6],
                duration=row[7],
                price=float(row[8] or 0),
                available_seats=int(row[9] or 0),
                car_type=row[10] or "купе",
            )
        )

    return trains, result_ids


async def show_trains_list(
    message: Message,
    user_id: int,
    state: DialogState,
    *,
    trains: list[Train],
    result_ids: list[int],
    order_id: int,
    passengers: int,
    intro: str | None = None,
) -> None:
    await clear_ui(message, state)
    header_text = intro or (
        f"Заявку зібрано. Пасажирів: {passengers}.\n"
        f"Знайдено рейсів: {len(trains)} "
        f"(лише з ≥{passengers} вільними місцями).\n\n"
        "Варіанти:"
    )
    header = await message.answer(
        header_text,
        reply_markup=trains_list_keyboard(trains, result_ids, order_id),
    )
    state.stage = STAGE_CHOOSE_TRAIN
    state.order_id = order_id
    state.result_id = None
    state.ui_message_ids = [header.message_id]
    state.passenger_count = passengers
    state.ensure_passengers(passengers)
    save_state(user_id, state)


async def start_search_from_request(message: Message, request: TripRequest) -> None:
    user_id = message.from_user.id
    order_id = save_order(user_id, request)

    try:
        trains = train_search_service.search(
            departure=request.departure,
            destination=request.destination,
            travel_date=request.departure_date,
            passengers=request.passengers or 1,
        )
    except ValueError as error:
        await message.answer(str(error))
        return

    if not trains:
        await message.answer(NO_TRAINS_MESSAGE)
        return

    ranked = rank_trains(trains, request)
    ordered = [item.train for item in ranked]
    result_ids = save_search_results(order_id, user_id, ordered)
    passengers = request.passengers or 1
    state = load_state(user_id)
    await show_trains_list(
        message,
        user_id,
        state,
        trains=ordered,
        result_ids=result_ids,
        order_id=order_id,
        passengers=passengers,
    )


async def reshow_trains_for_order(message: Message, user_id: int, state: DialogState) -> None:
    if not state.order_id:
        await message.answer("Немає збереженого пошуку. Напишіть маршрут знову.")
        return

    rows = list_search_results_for_order(user_id, state.order_id)

    if not rows:
        await message.answer("Список рейсів недоступний. Почніть пошук знову.")
        return

    clear_selected_train(user_id, state.order_id)
    trains, result_ids = _trains_from_search_rows(rows)
    passengers = state.passenger_count or 1
    await show_trains_list(
        message,
        user_id,
        state,
        trains=trains,
        result_ids=result_ids,
        order_id=state.order_id,
        passengers=passengers,
        intro=(
            f"Знову оберіть рейс. Пасажирів: {passengers}.\n\n"
            "Варіанти:"
        ),
    )


async def show_train_details(
    message: Message,
    user_id: int,
    state: DialogState,
    result_id: int,
) -> None:
    row = get_search_result(user_id, result_id)

    if not row or not state.order_id or row[1] != state.order_id:
        await message.answer("Рейс недоступний. Оберіть інший зі списку.")
        return

    trains, _result_ids = _trains_from_search_rows(
        list_search_results_for_order(user_id, state.order_id)
    )
    request = request_from_saved(user_id, state.passenger_count or 1)
    ranked = rank_trains(trains, request) if trains else []
    reasons_by_number = {
        item.train.train_number: "; ".join(item.reasons) for item in ranked
    }
    best_number = ranked[0].train.train_number if ranked else None
    train = Train(
        train_number=row[2],
        departure_station=row[3],
        arrival_station=row[4],
        departure_time=row[5],
        arrival_time=row[6],
        duration=row[7],
        price=float(row[8] or 0),
        available_seats=int(row[9] or 0),
        car_type=row[10] or "купе",
    )
    recommendation = None

    if best_number and train.train_number == best_number:
        recommendation = reasons_by_number.get(train.train_number)

    await clear_ui(message, state)
    card = await message.answer(
        format_single_train(train, recommendation=recommendation),
        reply_markup=train_details_keyboard(result_id, state.order_id),
    )
    state.stage = STAGE_CHOOSE_TRAIN
    state.result_id = result_id
    state.ui_message_ids = [card.message_id]
    save_state(user_id, state)


async def show_train_recommendations(
    message: Message,
    user_id: int,
    state: DialogState,
) -> None:
    if not state.order_id:
        await message.answer("Немає збереженого пошуку.")
        return

    rows = list_search_results_for_order(user_id, state.order_id)

    if not rows:
        await message.answer("Список рейсів недоступний.")
        return

    trains, result_ids = _trains_from_search_rows(rows)
    passengers = state.passenger_count or 1
    request = request_from_saved(user_id, passengers)
    ranked = rank_trains(trains, request)
    recommendation = explain_recommendation(ranked, request)
    text = (
        f"Знайдено рейсів: {len(trains)} "
        f"(лише з ≥{passengers} вільними місцями).\n"
        f"{recommendation}"
    )
    await clear_ui(message, state)
    notice = await message.answer(
        text,
        reply_markup=trains_list_keyboard(trains, result_ids, state.order_id),
    )
    state.stage = STAGE_CHOOSE_TRAIN
    state.ui_message_ids = [notice.message_id]
    save_state(user_id, state)


def _exclude_by_car(state: DialogState) -> dict[str, set[int]]:
    mapping: dict[str, set[int]] = {}

    for index, item in enumerate(state.passengers):
        if index == state.passenger_index:
            continue

        if item.car_type and item.seat is not None:
            mapping.setdefault(item.car_type, set()).add(item.seat)

    return mapping


async def show_cars_for_order(
    message: Message,
    user_id: int,
    order_id: int,
    result_id: int,
    train_number: str,
    *,
    details=None,
    state: DialogState | None = None,
) -> None:
    state = state or load_state(user_id)
    passengers = (
        details.passengers
        if details is not None and details.passengers
        else state.passenger_count or 1
    )
    state.order_id = order_id
    state.result_id = result_id
    state.ensure_passengers(passengers)

    if state.passenger_index >= state.passenger_count:
        state.passenger_index = 0

    state.car_type = None
    state.car_price = None
    state.seat = None
    state.load_current_into_fields()
    options = cars_for_train(
        train_number,
        exclude_by_car=_exclude_by_car(state),
    )
    text = ""

    if details is not None and state.passenger_index == 0:
        text = (
            "Обраний рейс:\n"
            f"Потяг {details.train_number}\n"
            f"{details.departure} → {details.destination}\n"
            f"Дата: {format_ua_date(details.departure_date)}\n"
            f"Відправлення: {details.departure_time}\n"
            f"Пасажирів: {passengers}\n\n"
        )

    pax_no = state.passenger_index + 1
    text += (
        f"Пасажир {pax_no} з {state.passenger_count}. "
        "Оберіть тип вагона:\n\n"
    )
    text += format_cars(options)
    sent = await message.answer(
        text,
        reply_markup=cars_keyboard(order_id, options, min_seats=1),
    )
    state.stage = STAGE_CHOOSE_CAR
    state.ui_message_ids = [sent.message_id]
    save_state(user_id, state)


def seat_keyboard(order_id: int, seats: list[int]) -> InlineKeyboardMarkup:
    rows = []
    row = []

    for seat in seats:
        row.append(
            InlineKeyboardButton(
                text=f"{seat}",
                callback_data=f"pick_seat:{order_id}:{seat}",
            )
        )

        if len(row) == 4:
            rows.append(row)
            row = []

    if row:
        rows.append(row)

    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_seats(
    message: Message,
    user_id: int,
    state: DialogState,
    train_number: str,
) -> None:
    car_type = state.car_type or "купе"
    taken = state.seats_taken_in_car(car_type)
    free = available_seats(train_number, car_type, exclude=taken)

    if not free:
        options = cars_for_train(
            train_number,
            exclude_by_car=_exclude_by_car(state),
        )
        state.stage = STAGE_CHOOSE_CAR
        state.car_type = None
        state.car_price = None
        state.seat = None
        sent = await message.answer(
            "У цьому вагоні немає вільних місць. Оберіть інший тип.\n\n"
            + format_cars(options),
            reply_markup=cars_keyboard(state.order_id or 0, options, min_seats=1),
        )
        state.ui_message_ids = [sent.message_id]
        save_state(user_id, state)
        return

    state.stage = STAGE_CHOOSE_SEAT
    pax_no = state.passenger_index + 1
    selected = [
        item.seat
        for item in state.passengers
        if item.car_type == car_type and item.seat is not None
    ]
    map_png = render_seat_map_image(
        train_number,
        car_type,
        selected=selected,
        extra_occupied=taken,
    )
    sent = await message.answer_photo(
        BufferedInputFile(map_png, filename=f"seats_{train_number}.png"),
        caption=(
            f"Пасажир {pax_no} з {state.passenger_count}. "
            f"Вагон «{car_type}». Оберіть одне вільне місце:"
        ),
        reply_markup=seat_keyboard(state.order_id or 0, free),
    )
    state.ui_message_ids = [sent.message_id]
    save_state(user_id, state)


async def refresh_open_seat_maps(
    bot,
    train_number: str,
    car_type: str,
    *,
    except_user_id: int | None = None,
) -> None:
    for viewer_id, message_id in list_seat_map_viewers(train_number, car_type):
        if viewer_id == except_user_id:
            continue

        state = load_state(viewer_id)

        if state.stage != STAGE_CHOOSE_SEAT or state.car_type != car_type:
            continue

        taken = state.seats_taken_in_car(car_type)
        free = available_seats(train_number, car_type, exclude=taken)
        pax_no = state.passenger_index + 1
        caption = (
            f"Пасажир {pax_no} з {state.passenger_count}. "
            f"Вагон «{car_type}». Оберіть одне вільне місце:"
        )

        if not free:
            caption = (
                f"Пасажир {pax_no} з {state.passenger_count}. "
                f"У вагоні «{car_type}» щойно зайняли вільні місця. "
                "Оберіть інший тип вагона."
            )

        selected = [
            item.seat
            for item in state.passengers
            if item.car_type == car_type and item.seat is not None
        ]
        map_png = render_seat_map_image(
            train_number,
            car_type,
            selected=selected,
            extra_occupied=taken,
        )

        try:
            await bot.edit_message_media(
                chat_id=viewer_id,
                message_id=message_id,
                media=InputMediaPhoto(
                    media=BufferedInputFile(
                        map_png,
                        filename=f"seats_{train_number}.png",
                    ),
                    caption=caption,
                ),
                reply_markup=seat_keyboard(state.order_id or 0, free) if free else None,
            )
        except TelegramBadRequest as error:
            logger.debug(
                "Не вдалося оновити схему місць для %s: %s",
                viewer_id,
                error,
            )


async def clear_ui(message: Message, state: DialogState) -> None:
    if not state.ui_message_ids:
        return

    await delete_messages(message.bot, message.chat.id, state.ui_message_ids)
    state.ui_message_ids = []


def confirm_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Підтвердити",
                    callback_data=f"confirm_booking:{order_id}",
                ),
                InlineKeyboardButton(
                    text="❌ Відхилити",
                    callback_data=f"reject_booking:{order_id}",
                ),
            ]
        ]
    )


def pay_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💳 Оплатити",
                    callback_data=f"pay_booking:{order_id}",
                )
            ]
        ]
    )


def advance_to_open_passenger(state: DialogState) -> str:
    while state.passenger_index + 1 < state.passenger_count:
        state.passenger_index += 1
        state.load_current_into_fields()
        current = state.current_passenger()
        seat_ready = bool(current.car_type) and current.seat is not None
        phone_ok = bool(current.phone) and not str(current.phone).startswith("__")

        if not seat_ready:
            state.car_type = None
            state.car_price = None
            state.seat = None
            state.pending_name = None
            state.pending_phone = None
            return "car"

        if current.full_name and phone_ok:
            continue

        if current.full_name:
            state.pending_name = current.full_name
            state.pending_phone = None
            state.stage = STAGE_AWAIT_PHONE
            return "phone"

        state.pending_name = None
        state.pending_phone = None
        state.stage = STAGE_AWAIT_NAME
        return "name"

    return "confirm"


def format_summary(
    *,
    details,
    passengers: list[PassengerPick],
    total_price: float,
    ask_confirm: bool = True,
) -> str:
    lines = [
        "Перевірте дані квитків:\n",
        f"Потяг: {details.train_number}",
        f"Маршрут: {details.departure} → {details.destination}",
        f"Дата: {format_ua_date(details.departure_date)}",
        f"Відправлення: {details.departure_time}",
        f"Прибуття: {details.arrival_time}",
        "",
    ]

    for index, item in enumerate(passengers, start=1):
        phone = item.phone or ""

        if phone.startswith("__"):
            phone = ""

        lines.extend(
            [
                f"Квиток {index}:",
                f"ПІБ: {item.full_name or '—'}",
                f"Телефон: {phone or '—'}",
                f"Вагон: {item.car_type or '—'}",
                f"Місце: {item.seat if item.seat is not None else '—'}",
                f"Ціна: {float(item.car_price or details.price or 0):.2f} грн",
                "",
            ]
        )

    lines.append(f"Разом: {total_price:.2f} грн")

    if ask_confirm:
        lines.append("Підтвердити або відхилити?")
    else:
        lines.append("Перевірте рейс і місця. Далі потрібні дані пасажирів.")

    return "\n".join(lines)


def format_paid_ticket(
    *,
    full_name: str,
    train_number: str,
    departure: str,
    destination: str,
    travel_date: str,
    car_type: str,
    seat: int,
    price: float,
    ticket_code: str,
) -> str:
    return (
        "Квиток успішно оплачено!\n\n"
        "Квиток\n"
        f"ПІБ: {full_name}\n"
        f"Потяг: {train_number}\n"
        f"Маршрут: {departure} → {destination}\n"
        f"Дата: {format_ua_date(travel_date)}\n"
        f"Вагон: {car_type}\n"
        f"Місце: {seat}\n"
        f"Ціна: {price:.2f} грн\n"
        f"Код квитка: {ticket_code}"
    )


def parse_full_name(text: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", text.strip())

    if len(cleaned) < 5 or len(cleaned) > 80:
        return None

    parts = cleaned.split(" ")

    if len(parts) < 2 or len(parts) > 4:
        return None

    if not all(re.fullmatch(r"[A-Za-zА-Яа-яІіЇїЄєҐґ'’-]+", part) for part in parts):
        return None

    return " ".join(part.capitalize() for part in parts)


def telegram_label(user) -> str:
    if user is None:
        return ""

    if getattr(user, "username", None):
        return f"@{user.username}"

    first = getattr(user, "first_name", "") or ""
    last = getattr(user, "last_name", "") or ""
    name = (first + " " + last).strip()
    return name or str(getattr(user, "id", ""))
