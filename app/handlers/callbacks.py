from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, CallbackQuery
from app.booking_state import STAGE_AWAIT_NAME, STAGE_AWAIT_PAYMENT, STAGE_COLLECT, STAGE_PASSENGERS_ADD_STATUS, load_state, reset_state, save_state
from app.database import delete_saved_passenger, get_client, get_order_with_train, get_passengers_for_order, get_saved_passenger, get_search_result, hold_seats, pay_reservation, save_client, select_train_for_order
from app.database_models import HoldSeatResult, OrderStatus, PayOrderResult, SeatClaim
from app.date_format import format_reservation_deadline, format_ua_date
from app.keyboards import get_main_keyboard, my_orders_keyboard, order_details_keyboard, passenger_card_keyboard, passenger_status_keyboard
from app.trip_timing import can_return_ticket
from app.services.passengers_book import begin_add_companion, begin_add_self, begin_edit_companion_phone, begin_edit_companion_status, begin_edit_self_phone, begin_edit_self_status, format_passengers_home, prompt_add_name, prompt_add_phone, show_passengers_home
from app.services.booking_flow import clear_ui, pay_keyboard, refresh_open_seat_maps, reshow_trains_for_order, show_cars_for_order, show_seats, show_train_details, show_train_recommendations, telegram_label
from app.services.car_service import cars_for_train
from app.services.payment_timeout import cancel_payment_timer, reservation_expires_at, schedule_payment_timeout
from app.services.seat_service import available_seats
from app.services.ticket_service import build_ticket_payload, make_ticket_code, render_boarding_pass
from app.handlers.commands import format_order_details, order_allows_qr, perform_return, visible_orders
from app.handlers.messages import _finish_passenger_status, after_seat_selected, apply_booking_passenger_contact

router = Router()


async def _send_order_tickets(
    message,
    user_id: int,
    order_id: int,
) -> bool:
    details = get_order_with_train(user_id, order_id)

    if (
        not details
        or details.status != OrderStatus.PAID.value
        or not details.train_number
    ):
        return False

    if not can_return_ticket(details.departure_date, details.departure_time):
        return False

    passengers = get_passengers_for_order(user_id, order_id)

    if not passengers:
        return False

    total = len(passengers)

    for index, passenger in enumerate(passengers, start=1):
        _pid, full_name, seat, car_type, ticket_code = passenger
        payload = build_ticket_payload(
            ticket_code=ticket_code,
            order_id=order_id,
            train_number=details.train_number,
            departure=details.departure,
            destination=details.destination,
            travel_date=details.departure_date,
            departure_time=details.departure_time or "",
            seats=[seat],
            passengers=total,
        )
        ticket_png = render_boarding_pass(
            full_name=full_name or "Пасажир",
            train_number=details.train_number,
            departure=details.departure,
            destination=details.destination,
            travel_date=format_ua_date(details.departure_date),
            departure_time=details.departure_time or "--:--",
            arrival_time=details.arrival_time or "--:--",
            duration=details.duration or "",
            car_type=car_type or "купе",
            seat=seat,
            ticket_code=ticket_code,
            payload=payload,
        )
        caption = (
            f"QR-код квитка {index} з {total}"
            if total > 1
            else "QR-код квитка"
        )
        await message.answer_photo(
            BufferedInputFile(ticket_png, filename=f"{ticket_code}.png"),
            caption=caption,
        )

    return True


async def safe_answer(
    callback: CallbackQuery,
    text: str | None = None,
    **kwargs,
) -> None:
    try:
        await callback.answer(text, **kwargs)
    except TelegramBadRequest as error:
        message = str(error).lower()

        if "query is too old" in message or "query id is invalid" in message:
            return

        raise


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("view_train:")
))
async def view_train_handler(callback: CallbackQuery):
    user_id = callback.from_user.id

    try:
        result_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректний вибір рейсу.", show_alert=True)
        return

    state = load_state(user_id)

    if not state.order_id:
        await safe_answer(callback, "Спочатку виконайте пошук рейсів.", show_alert=True)
        return

    result = get_search_result(user_id, result_id)

    if not result or result[1] != state.order_id:
        await safe_answer(callback, "Цей рейс більше недоступний.", show_alert=True)
        return

    await safe_answer(callback)

    if callback.message is None:
        return

    if callback.message.message_id not in state.ui_message_ids:
        state.ui_message_ids.append(callback.message.message_id)

    await show_train_details(callback.message, user_id, state, result_id)


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("train_recs:")
))
async def train_recommendations_handler(callback: CallbackQuery):
    user_id = callback.from_user.id

    try:
        order_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректний запит.", show_alert=True)
        return

    state = load_state(user_id)

    if state.order_id != order_id:
        await safe_answer(callback, "Цей список рейсів уже неактуальний.", show_alert=True)
        return

    await safe_answer(callback)

    if callback.message is None:
        return

    if callback.message.message_id not in state.ui_message_ids:
        state.ui_message_ids.append(callback.message.message_id)

    await show_train_recommendations(callback.message, user_id, state)


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("trains_back:")
))
async def trains_back_handler(callback: CallbackQuery):
    user_id = callback.from_user.id

    try:
        order_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректний запит.", show_alert=True)
        return

    state = load_state(user_id)

    if state.order_id != order_id:
        await safe_answer(callback, "Цей список рейсів уже неактуальний.", show_alert=True)
        return

    await safe_answer(callback)

    if callback.message is None:
        return

    if callback.message.message_id not in state.ui_message_ids:
        state.ui_message_ids.append(callback.message.message_id)

    await reshow_trains_for_order(callback.message, user_id, state)


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("select_train:")
))
async def select_train_handler(callback: CallbackQuery):
    user_id = callback.from_user.id

    try:
        result_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await safe_answer(callback, "Некоректний вибір рейсу.", show_alert=True)
        return

    selected_order_id = select_train_for_order(user_id, result_id)

    if not selected_order_id:
        await safe_answer(callback,
            "Не вдалося знайти цей рейс або він вам недоступний.",
            show_alert=True,
        )
        return

    details = get_order_with_train(user_id, selected_order_id)
    result = get_search_result(user_id, result_id)

    if not details or not result or details.train_number is None:
        await safe_answer(callback, "Не вдалося отримати інформацію про рейс.", show_alert=True)
        return

    await safe_answer(callback, "Рейс обрано!")

    if callback.message is None:
        return

    state = load_state(user_id)

    if callback.message.message_id not in state.ui_message_ids:
        state.ui_message_ids.append(callback.message.message_id)

    await clear_ui(callback.message, state)
    state.order_id = selected_order_id
    state.result_id = result_id
    state.passenger_count = details.passengers or state.passenger_count or 1
    state.passenger_index = 0
    state.passengers = []
    state.ensure_passengers(state.passenger_count)
    state.car_type = None
    state.seat = None
    state.car_price = None
    state.pending_name = None
    state.pending_phone = None
    await show_cars_for_order(
        callback.message,
        user_id,
        selected_order_id,
        result_id,
        details.train_number,
        details=details,
        state=state,
    )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("select_car:")
))
async def select_car_handler(callback: CallbackQuery):
    user_id = callback.from_user.id

    try:
        _, order_id_text, car_type = callback.data.split(":", 2)
        order_id = int(order_id_text)
    except (ValueError, IndexError):
        await safe_answer(callback, "Некоректний вибір вагона.", show_alert=True)
        return

    state = load_state(user_id)

    if state.order_id != order_id or not state.result_id:
        await safe_answer(callback, "Спочатку оберіть рейс.", show_alert=True)
        return

    result = get_search_result(user_id, state.result_id)

    if not result:
        await safe_answer(callback, "Дані рейсу недоступні.", show_alert=True)
        return

    train_number = result[2]
    options = {
        item.car_type: item
        for item in cars_for_train(
            train_number,
            exclude_by_car={
                key: state.seats_taken_in_car(key)
                for key in ("плацкарт", "купе", "люкс")
            },
        )
    }
    option = options.get(car_type)

    if not option or option.available_seats <= 0:
        await safe_answer(callback, "У цьому вагоні немає місць.", show_alert=True)
        return

    await safe_answer(callback,
        f"Пасажир {state.passenger_index + 1}: вагон {car_type}"
    )

    if callback.message is None:
        return

    if callback.message.message_id not in state.ui_message_ids:
        state.ui_message_ids.append(callback.message.message_id)

    await clear_ui(callback.message, state)
    state.car_type = car_type
    state.car_price = option.price
    state.seat = None
    state.sync_current_from_fields()
    await show_seats(callback.message, user_id, state, train_number)


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("pick_seat:")
))
async def pick_seat_handler(callback: CallbackQuery):
    user_id = callback.from_user.id

    try:
        _, order_id_text, seat_text = callback.data.split(":")
        order_id = int(order_id_text)
        seat = int(seat_text)
    except (ValueError, IndexError):
        await safe_answer(callback, "Некоректне місце.", show_alert=True)
        return

    state = load_state(user_id)

    if state.order_id != order_id or not state.car_type or not state.result_id:
        await safe_answer(callback, "Спочатку оберіть рейс і вагон.", show_alert=True)
        return

    result = get_search_result(user_id, state.result_id)
    details = get_order_with_train(user_id, order_id)

    if not result or not details or not details.train_number:
        await safe_answer(callback, "Дані рейсу недоступні.", show_alert=True)
        return

    free = available_seats(
        details.train_number,
        state.car_type,
        exclude=state.seats_taken_in_car(state.car_type),
    )

    if seat not in free:
        await safe_answer(callback, "Це місце зайняте.", show_alert=True)
        return

    if state.car_price is None:
        options = {
            item.car_type: item
            for item in cars_for_train(details.train_number)
        }
        state.car_price = options[state.car_type].price

    await safe_answer(callback,
        f"Пасажир {state.passenger_index + 1}: місце {seat}"
    )

    if callback.message is None:
        return

    if callback.message.message_id not in state.ui_message_ids:
        state.ui_message_ids.append(callback.message.message_id)

    await clear_ui(callback.message, state)
    state.seat = seat
    state.sync_current_from_fields()
    save_state(user_id, state)
    await after_seat_selected(
        callback.message,
        state,
        user_id=user_id,
        telegram=telegram_label(callback.from_user),
    )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("confirm_booking:")
))
async def confirm_booking_handler(callback: CallbackQuery):
    user_id = callback.from_user.id

    try:
        order_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await safe_answer(callback, "Некоректне підтвердження.", show_alert=True)
        return

    state = load_state(user_id)

    if (
        state.order_id != order_id
        or not state.all_seats_ready()
        or not state.all_contacts_ready()
    ):
        await safe_answer(callback, "Немає даних для підтвердження.", show_alert=True)
        return

    details = get_order_with_train(user_id, order_id)

    if not details or not details.train_number:
        await safe_answer(callback, "Рейс недоступний.", show_alert=True)
        return

    if callback.message is None:
        await safe_answer(callback, "Повідомлення недоступне.", show_alert=True)
        return

    total_price = state.total_price(details.price or 0)

    for index, item in enumerate(state.passengers, start=1):
        item.ticket_code = make_ticket_code(order_id, passenger_no=index)

    claims = [
        SeatClaim(
            full_name=item.full_name or "",
            seat=item.seat or 0,
            car_type=item.car_type or "купе",
            ticket_code=item.ticket_code or make_ticket_code(order_id, index),
            phone=item.phone,
        )
        for index, item in enumerate(state.passengers, start=1)
    ]
    outcome = hold_seats(
        user_id,
        order_id,
        details.train_number,
        claims,
        total_price,
        reservation_expires_at(),
        callback.message.chat.id,
    )

    if outcome.result == HoldSeatResult.CONFLICT:
        await safe_answer(callback, "Місце вже зайняте", show_alert=True)
        conflict_keys = {
            (item.car_type, item.seat) for item in outcome.conflicts
        }
        first_index = None

        for index, passenger in enumerate(state.passengers):
            if (passenger.car_type, passenger.seat) in conflict_keys:
                if first_index is None:
                    first_index = index

                passenger.seat = None

        state.passenger_index = 0 if first_index is None else first_index
        state.load_current_into_fields()
        state.seat = None
        save_state(user_id, state)

        if len(outcome.conflicts) == 1:
            taken = outcome.conflicts[0]
            text = (
                f"Місце {taken.seat} у вагоні «{taken.car_type}» вже зайняте. "
                "Оберіть інше."
            )
        else:
            listed = "; ".join(
                f"місце {item.seat} у вагоні «{item.car_type}»"
                for item in outcome.conflicts
            )
            text = f"Ці місця вже зайняті: {listed}. Оберіть інші."

        await callback.message.answer(text)
        await show_seats(
            callback.message,
            user_id,
            state,
            details.train_number,
        )
        return

    if outcome.result == HoldSeatResult.NOT_FOUND:
        await safe_answer(callback, "Замовлення не знайдено.", show_alert=True)
        return

    if outcome.result not in {HoldSeatResult.SUCCESS, HoldSeatResult.ALREADY_HELD}:
        await safe_answer(
            callback,
            "Підтвердити можна лише замовлення на етапі пошуку.",
            show_alert=True,
        )
        return

    await safe_answer(callback, "Підтверджено")

    if callback.message.message_id not in state.ui_message_ids:
        state.ui_message_ids.append(callback.message.message_id)

    await clear_ui(callback.message, state)
    first = state.passengers[0]
    first_phone = first.phone or ""

    if first_phone.startswith("__"):
        first_phone = ""

    existing_self = get_client(user_id)

    if (
        first.full_name
        and first_phone
        and (not existing_self or not existing_self[0])
    ):
        save_client(
            user_id,
            first.full_name,
            first_phone,
            telegram_label(callback.from_user),
        )

    state.stage = STAGE_AWAIT_PAYMENT
    seats_label = ", ".join(
        str(item.seat) for item in state.passengers if item.seat is not None
    )
    deadline = format_reservation_deadline(outcome.expires_at) or "5 хвилин"
    pay_msg = await callback.message.answer(
        f"Місця {seats_label} закріплено до {deadline}.\n"
        f"До сплати: {total_price:.2f} грн.\n"
        "Оплатіть протягом 5 хвилин. "
        "Після цього резерв знімається і місце знову вільне.",
        reply_markup=pay_keyboard(order_id),
    )
    state.ui_message_ids = [pay_msg.message_id]
    save_state(user_id, state)
    schedule_payment_timeout(
        callback.bot,
        callback.message.chat.id,
        user_id,
        order_id,
        expires_at=outcome.expires_at,
    )

    if details.train_number:
        booked_cars = {
            item.car_type for item in state.passengers if item.car_type
        }

        for car_type in booked_cars:
            await refresh_open_seat_maps(
                callback.bot,
                details.train_number,
                car_type,
            )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("view_order:")
))
async def view_order_callback(callback: CallbackQuery):
    user_id = callback.from_user.id

    try:
        order_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректна заявка.", show_alert=True)
        return

    text = format_order_details(user_id, order_id)

    if not text:
        await safe_answer(callback, "Заявку не знайдено.", show_alert=True)
        return

    markup = order_details_keyboard(
        order_id,
        show_qr=order_allows_qr(user_id, order_id),
    )
    await safe_answer(callback)

    if callback.message is None:
        return

    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await callback.message.answer(text, reply_markup=markup)


@router.callback_query(lambda callback: callback.data == "orders_back")
async def orders_back_callback(callback: CallbackQuery):
    user_id = callback.from_user.id
    orders = visible_orders(user_id)
    await safe_answer(callback)

    if callback.message is None:
        return

    if not orders:
        try:
            await callback.message.edit_text("У вас поки немає оплачених замовлень.")
        except TelegramBadRequest:
            await callback.message.answer("У вас поки немає оплачених замовлень.")

        return

    text = "Ваші оплачені замовлення:"
    markup = my_orders_keyboard(orders)

    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await callback.message.answer(text, reply_markup=markup)


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("return_passenger:")
))
async def return_ticket_callback(callback: CallbackQuery):
    try:
        passenger_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректний квиток.", show_alert=True)
        return

    await safe_answer(callback, "Повертаємо квиток…")

    if callback.message is None:
        return

    await perform_return(
        callback.message,
        passenger_id,
        user_id=callback.from_user.id,
    )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("reject_booking:")
))
async def reject_booking_handler(callback: CallbackQuery):
    user_id = callback.from_user.id
    state = load_state(user_id)

    if callback.message is not None:
        if callback.message.message_id not in state.ui_message_ids:
            state.ui_message_ids.append(callback.message.message_id)

        await clear_ui(callback.message, state)

    reset_state(user_id)
    await safe_answer(callback, "Відхилено")

    if callback.message is None:
        return

    await callback.message.answer(
        "Бронювання відхилено.\n"
        "Напишіть новий маршрут, дату та кількість пасажирів.",
        reply_markup=get_main_keyboard(),
    )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("pay_booking:")
))
async def pay_booking_handler(callback: CallbackQuery):
    user_id = callback.from_user.id

    try:
        order_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await safe_answer(callback, "Некоректна оплата.", show_alert=True)
        return

    state = load_state(user_id)
    details = get_order_with_train(user_id, order_id)

    if not details or not details.train_number:
        await safe_answer(callback, "Бронювання не знайдено.", show_alert=True)
        return

    payment = pay_reservation(user_id, order_id)

    if payment == PayOrderResult.ALREADY_PAID:
        await safe_answer(callback, "Вже оплачено.")
        return

    if payment == PayOrderResult.EXPIRED:
        cancel_payment_timer(order_id)
        reset_state(user_id)
        await safe_answer(callback, "Резерв закінчився")

        if callback.message is not None:
            await callback.message.answer(
                "Резерв закінчився, місце вільне. Оберіть рейс знову.",
                reply_markup=get_main_keyboard(),
            )

        return

    if payment != PayOrderResult.PAID:
        await safe_answer(callback, "Оплата недоступна.", show_alert=True)
        return

    cancel_payment_timer(order_id)
    await safe_answer(callback, "Оплату підтверджено")

    if callback.message is None:
        reset_state(user_id)
        return

    if callback.message.message_id not in state.ui_message_ids:
        state.ui_message_ids.append(callback.message.message_id)

    await clear_ui(callback.message, state)
    passengers = get_passengers_for_order(user_id, order_id)
    reset_state(user_id)

    if not passengers:
        await callback.message.answer(
            f"Оплату за замовлення №{order_id} прийнято. "
            "Відкрийте «Мої замовлення», щоб переглянути квиток.",
            reply_markup=get_main_keyboard(),
        )
        return

    total = len(passengers)

    for index, passenger in enumerate(passengers, start=1):
        _pid, full_name, seat, car_type, ticket_code = passenger
        payload = build_ticket_payload(
            ticket_code=ticket_code,
            order_id=order_id,
            train_number=details.train_number,
            departure=details.departure,
            destination=details.destination,
            travel_date=details.departure_date,
            departure_time=details.departure_time or "",
            seats=[seat],
            passengers=total,
        )
        ticket_png = render_boarding_pass(
            full_name=full_name or "Пасажир",
            train_number=details.train_number,
            departure=details.departure,
            destination=details.destination,
            travel_date=format_ua_date(details.departure_date),
            departure_time=details.departure_time or "--:--",
            arrival_time=details.arrival_time or "--:--",
            duration=details.duration or "",
            car_type=car_type or "купе",
            seat=seat,
            ticket_code=ticket_code,
            payload=payload,
        )
        caption = (
            f"Квиток {index} з {total} успішно оплачено!"
            if total > 1
            else "Квиток успішно оплачено!"
        )
        await callback.message.answer_photo(
            BufferedInputFile(ticket_png, filename=f"{ticket_code}.png"),
            caption=caption,
        )

    await callback.message.answer(
        "Дякуємо за оплату!",
        reply_markup=get_main_keyboard(),
    )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("get_qr:")
))
async def get_qr_callback(callback: CallbackQuery):
    try:
        order_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректне замовлення.", show_alert=True)
        return

    if callback.message is None:
        await safe_answer(callback, "Повідомлення недоступне.", show_alert=True)
        return

    sent = await _send_order_tickets(
        callback.message,
        callback.from_user.id,
        order_id,
    )

    if not sent:
        await safe_answer(
            callback,
            "QR недоступний: поїздка вже пройшла або квиток не оплачено.",
            show_alert=True,
        )
        return

    await safe_answer(callback, "QR-код надіслано")
    await callback.message.answer(
        "Покажіть QR-код при посадці.",
        reply_markup=get_main_keyboard(),
    )


@router.callback_query(lambda callback: callback.data == "passengers_home")
async def passengers_home_callback(callback: CallbackQuery):
    await safe_answer(callback)

    if callback.message is None:
        return

    text, markup = format_passengers_home(callback.from_user.id)
    state = load_state(callback.from_user.id)

    if state.stage == STAGE_PASSENGERS_ADD_STATUS:
        state.stage = STAGE_COLLECT
        state.pending_name = None
        state.pending_phone = None
        save_state(callback.from_user.id, state)

    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await show_passengers_home(callback.message, callback.from_user.id)


@router.callback_query(lambda callback: callback.data == "pax_add_self")
async def passengers_add_self_callback(callback: CallbackQuery):
    await safe_answer(callback)

    if callback.message is None:
        return

    begin_add_self(callback.from_user.id)
    await prompt_add_name(callback.message, for_self=True)


@router.callback_query(lambda callback: callback.data == "pax_add")
async def passengers_add_callback(callback: CallbackQuery):
    await safe_answer(callback)

    if callback.message is None:
        return

    begin_add_companion(callback.from_user.id)
    await prompt_add_name(callback.message, for_self=False)


@router.callback_query(lambda callback: callback.data == "pax_view_self")
async def passengers_view_self_callback(callback: CallbackQuery):
    client = get_client(callback.from_user.id)

    if not client or not client[0]:
        await safe_answer(callback, "Профіль ще не додано.", show_alert=True)
        return

    await safe_answer(callback)

    if callback.message is None:
        return

    lines = ["Це ви", "", client[0]]
    status = client[3] if len(client) > 3 else None

    if status:
        lines.append(status)

    if client[1]:
        lines.append(f"Телефон: {client[1]}")

    try:
        await callback.message.edit_text(
            "\n".join(lines),
            reply_markup=passenger_card_keyboard(is_self=True),
        )
    except TelegramBadRequest:
        await callback.message.answer(
            "\n".join(lines),
            reply_markup=passenger_card_keyboard(is_self=True),
        )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("pax_view:")
))
async def passengers_view_callback(callback: CallbackQuery):
    try:
        passenger_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректний пасажир.", show_alert=True)
        return

    row = get_saved_passenger(callback.from_user.id, passenger_id)

    if not row:
        await safe_answer(callback, "Пасажира не знайдено.", show_alert=True)
        return

    await safe_answer(callback)

    if callback.message is None:
        return

    _pid, full_name, status = row[0], row[1], row[2]
    phone = row[3] if len(row) > 3 else None
    lines = ["Це свої", "", full_name]

    if status:
        lines.append(status)

    if phone:
        lines.append(f"Телефон: {phone}")

    try:
        await callback.message.edit_text(
            "\n".join(lines),
            reply_markup=passenger_card_keyboard(passenger_id=passenger_id),
        )
    except TelegramBadRequest:
        await callback.message.answer(
            "\n".join(lines),
            reply_markup=passenger_card_keyboard(passenger_id=passenger_id),
        )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("pax_delete:")
))
async def passengers_delete_callback(callback: CallbackQuery):
    try:
        passenger_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректний пасажир.", show_alert=True)
        return

    deleted = delete_saved_passenger(callback.from_user.id, passenger_id)

    if not deleted:
        await safe_answer(callback, "Пасажира не знайдено.", show_alert=True)
        return

    await safe_answer(callback, "Видалено")

    if callback.message is None:
        return

    text, markup = format_passengers_home(callback.from_user.id)

    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await show_passengers_home(callback.message, callback.from_user.id)


@router.callback_query(lambda callback: callback.data == "pax_edit_self_status")
async def passengers_edit_self_status_callback(callback: CallbackQuery):
    begin_edit_self_status(callback.from_user.id)
    await safe_answer(callback)

    if callback.message is None:
        return

    await callback.message.answer(
        "Оберіть пільгу для профілю «Це ви».",
        reply_markup=passenger_status_keyboard(),
    )


@router.callback_query(lambda callback: callback.data == "pax_edit_self_phone")
async def passengers_edit_self_phone_callback(callback: CallbackQuery):
    if not get_client(callback.from_user.id):
        await safe_answer(callback, "Профіль ще не додано.", show_alert=True)
        return

    begin_edit_self_phone(callback.from_user.id)
    await safe_answer(callback)

    if callback.message is None:
        return

    await prompt_add_phone(callback.message)


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("pax_edit_status:")
))
async def passengers_edit_status_callback(callback: CallbackQuery):
    try:
        passenger_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректний пасажир.", show_alert=True)
        return

    if not get_saved_passenger(callback.from_user.id, passenger_id):
        await safe_answer(callback, "Пасажира не знайдено.", show_alert=True)
        return

    begin_edit_companion_status(callback.from_user.id, passenger_id)
    await safe_answer(callback)

    if callback.message is None:
        return

    await callback.message.answer(
        "Оберіть нову пільгу пасажира.",
        reply_markup=passenger_status_keyboard(),
    )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("pax_edit_phone:")
))
async def passengers_edit_phone_callback(callback: CallbackQuery):
    try:
        passenger_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError, AttributeError):
        await safe_answer(callback, "Некоректний пасажир.", show_alert=True)
        return

    if not get_saved_passenger(callback.from_user.id, passenger_id):
        await safe_answer(callback, "Пасажира не знайдено.", show_alert=True)
        return

    begin_edit_companion_phone(callback.from_user.id, passenger_id)
    await safe_answer(callback)

    if callback.message is None:
        return

    await prompt_add_phone(callback.message)


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("pax_status:")
))
async def passengers_status_callback(callback: CallbackQuery):
    label = callback.data.split(":", 1)[1] if callback.data else ""
    state = load_state(callback.from_user.id)

    if state.stage != STAGE_PASSENGERS_ADD_STATUS:
        await safe_answer(callback, "Спочатку додайте пасажира.", show_alert=True)
        return

    await safe_answer(callback)

    if callback.message is None:
        return

    await _finish_passenger_status(
        callback.message,
        callback.from_user.id,
        state,
        label,
    )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("pick_saved:")
))
async def pick_saved_passenger_callback(callback: CallbackQuery):
    user_id = callback.from_user.id
    state = load_state(user_id)

    if state.stage != STAGE_AWAIT_NAME:
        await safe_answer(
            callback,
            "Зараз вибір збереженого пасажира недоступний.",
            show_alert=True,
        )
        return

    suffix = callback.data.split(":", 1)[1] if callback.data else ""

    if suffix == "self":
        client = get_client(user_id)

        if not client or not client[0]:
            await safe_answer(callback, "Профіль «Це ви» не знайдено.", show_alert=True)
            return

        full_name = client[0]
        phone = client[1] if client[1] else None
    else:
        try:
            passenger_id = int(suffix)
        except ValueError:
            await safe_answer(callback, "Некоректний пасажир.", show_alert=True)
            return

        row = get_saved_passenger(user_id, passenger_id)

        if not row:
            await safe_answer(callback, "Пасажира не знайдено.", show_alert=True)
            return

        full_name = row[1]
        phone = row[3] if len(row) > 3 and row[3] else None

    await safe_answer(callback, "Обрано")

    if callback.message is None:
        return

    await apply_booking_passenger_contact(
        callback.message,
        state,
        user_id,
        full_name=full_name,
        phone=phone,
        save_to_book=False,
    )


@router.callback_query(lambda callback: (
    callback.data is not None
    and callback.data.startswith("book_seats:")
))
async def legacy_book_seats_handler(callback: CallbackQuery):
    await safe_answer(callback,
        "Оберіть тип вагона кнопкою нижче списку.",
        show_alert=True,
    )
