import asyncio
from aiogram import F, Router
from aiogram.types import Message
from app.booking_state import STAGE_AI_ASSIST, STAGE_AWAIT_NAME, STAGE_AWAIT_PAYMENT, STAGE_AWAIT_PHONE, STAGE_CHOOSE_CAR, STAGE_CHOOSE_SEAT, STAGE_CHOOSE_TRAIN, STAGE_COLLECT, STAGE_CONFIRM, STAGE_PASSENGERS_ADD_NAME, STAGE_PASSENGERS_ADD_PHONE, STAGE_PASSENGERS_ADD_STATUS, load_state, reset_state, save_state
from app.keyboards import AI_ASSISTANT_BUTTON, AI_ASSISTANT_EXIT_BUTTON, BACK_BUTTON, PASSENGERS_BUTTON, PASSENGER_STATUS_OPTIONS, get_ai_assistant_keyboard, get_main_keyboard, get_phone_keyboard, passenger_status_keyboard
from app.services.ai_assistant import ask_assistant, end_ai_session, start_ai_session
from app.conversation_state import reset_trip_request, update_trip_request
from app.database import ensure_saved_passenger, get_client, get_client_by_telegram, get_latest_passenger_profile, get_order_with_train, get_search_result, save_client, save_saved_passenger, update_client_status, update_saved_passenger_phone, update_saved_passenger_status
from app.services.passengers_book import BOOKING_NAME_PROMPT, booking_name_keyboard, edit_companion_id, edit_companion_phone_id, is_add_companion_mode, is_add_self_mode, is_edit_self_phone_mode, is_edit_self_status_mode, is_known_saved_name, normalize_status, prompt_add_phone, show_passengers_home, used_passenger_names
from app.services.booking_flow import advance_to_open_passenger, clear_ui, confirm_keyboard, format_summary, parse_full_name, refresh_open_seat_maps, reshow_trains_for_order, show_cars_for_order, show_seats, start_search_from_request, telegram_label
from app.services.express_booking import combine_express_intent, forget_express_intent, intent_delegates, parse_express_intent, prepare_express_booking, recall_express_intent, remember_express_intent
from app.services.step_back import apply_step_back, is_back_request
from app.text_normalize import is_noise_only, strip_decorative_dashes
from app.ui_messages import schedule_chat_cleanup
from app.services.car_service import cars_for_train, parse_car_type
from app.services.dialog_manager import is_cancellation, is_confirmation, process_trip_request
from app.services.request_splitter import will_use_llm_slots
from app.services.error_feedback import car_not_understood_message, has_trip_signals, nothing_understood_message, partial_express_message, seat_not_understood_message, share_phone_wrong_stage_message, stage_hint, unexpected_error_message, unsupported_content_message
from app.services.seat_service import available_seats, parse_phone, parse_seat_number, phone_error_message
from app.services.speech_to_text import transcribe_ukrainian
from app.handlers.commands import my_order_handler, my_orders_handler, show_return_menu

router = Router()


async def show_confirm_summary(
    message: Message,
    state,
    user_id: int | None = None,
) -> None:
    uid = user_id if user_id is not None else message.from_user.id
    details = get_order_with_train(uid, state.order_id)

    if not details or not state.all_seats_ready() or not state.all_contacts_ready():
        await message.answer("Немає даних для підтвердження.")
        return

    state.stage = STAGE_CONFIRM
    summary = await message.answer(
        format_summary(
            details=details,
            passengers=state.passengers,
            total_price=state.total_price(details.price or 0),
        ),
        reply_markup=confirm_keyboard(details.id),
    )
    state.ui_message_ids = [summary.message_id]
    save_state(uid, state)
    await message.answer(
        "Перевірте дані вище.",
        reply_markup=get_main_keyboard(),
    )


def _find_saved_client(user_id: int, telegram: str | None = None):
    client = get_client(user_id)

    if client and client[0] and client[1]:
        return client

    if telegram:
        client = get_client_by_telegram(telegram)

        if client and client[0] and client[1]:
            return client

    profile = get_latest_passenger_profile(user_id)

    if profile and profile[0] and profile[1]:
        return profile

    return None


async def ask_booking_passenger_name(
    message: Message,
    state,
    user_id: int,
) -> None:
    state.stage = STAGE_AWAIT_NAME
    state.pending_name = None
    state.pending_phone = None
    exclude = used_passenger_names(state)
    markup = booking_name_keyboard(user_id, exclude_names=exclude)
    pax_no = state.passenger_index + 1

    if state.passenger_count > 1:
        text = (
            f"Пасажир {pax_no} з {state.passenger_count}.\n"
            f"{BOOKING_NAME_PROMPT}"
        )
    else:
        text = BOOKING_NAME_PROMPT

    prompt = await message.answer(text, reply_markup=markup)
    state.ui_message_ids = [prompt.message_id]
    save_state(user_id, state)


async def _prompt_passenger_phone(message: Message, state, user_id: int) -> None:
    state.stage = STAGE_AWAIT_PHONE
    pax_no = state.passenger_index + 1

    if pax_no == 1:
        prompt = await message.answer(
            "Введіть номер телефону пасажира 1 "
            "для оформлення квитка.\n"
            "Можна поділитися контактом або написати: +380501234567",
            reply_markup=get_phone_keyboard(),
        )
    else:
        prompt = await message.answer(
            f"Введіть номер телефону пасажира {pax_no} вручну.\n"
            "Приклад: +380501234567",
            reply_markup=get_main_keyboard(),
        )

    state.ui_message_ids = [prompt.message_id]
    save_state(user_id, state)


async def _continue_after_passenger_assigned(
    message: Message,
    state,
    user_id: int,
) -> None:
    step = advance_to_open_passenger(state)

    if step == "confirm":
        await show_confirm_summary(message, state, user_id=user_id)
        return

    if step == "phone":
        await _prompt_passenger_phone(message, state, user_id)
        return

    if step == "name":
        await ask_booking_passenger_name(message, state, user_id)
        return

    details = get_order_with_train(user_id, state.order_id)
    result = get_search_result(user_id, state.result_id) if state.result_id else None

    if not details or not result or not details.train_number:
        await message.answer("Дані рейсу недоступні. Почніть пошук знову.")
        reset_state(user_id)
        return

    await show_cars_for_order(
        message,
        user_id,
        state.order_id,
        state.result_id,
        details.train_number,
        details=details,
        state=state,
    )


async def apply_booking_passenger_contact(
    message: Message,
    state,
    user_id: int,
    *,
    full_name: str,
    phone: str | None,
    save_to_book: bool = False,
) -> None:
    await clear_ui(message, state)
    state.pending_name = full_name
    clean_phone = phone if phone and not str(phone).startswith("__") else None

    if clean_phone:
        state.pending_phone = clean_phone
        state.sync_current_from_fields()

        if save_to_book:
            ensure_saved_passenger(user_id, full_name, phone=clean_phone)

        save_state(user_id, state)
        await _continue_after_passenger_assigned(message, state, user_id)
        return

    state.pending_phone = None
    state.sync_current_from_fields()
    current = state.current_passenger()

    if current.phone and str(current.phone).startswith("__"):
        current.phone = None

    await _prompt_passenger_phone(message, state, user_id)


async def after_seat_selected(
    message: Message,
    state,
    user_id: int | None = None,
    *,
    telegram: str | None = None,
) -> None:
    del telegram
    uid = user_id if user_id is not None else message.from_user.id
    state.sync_current_from_fields()
    taken_car = state.car_type
    taken_order = get_order_with_train(uid, state.order_id) if state.order_id else None
    taken_train = taken_order.train_number if taken_order else None
    save_state(uid, state)
    await ask_booking_passenger_name(message, state, uid)

    if taken_train and taken_car:
        await refresh_open_seat_maps(
            message.bot,
            taken_train,
            taken_car,
            except_user_id=uid,
        )


async def _finish_passenger_status(
    message: Message,
    user_id: int,
    state,
    status_label: str | None,
) -> None:
    status = normalize_status(status_label)

    if is_edit_self_status_mode(state):
        update_client_status(user_id, status)
        state.stage = STAGE_COLLECT
        state.pending_name = None
        state.pending_phone = None
        save_state(user_id, state)
        await message.answer("Пільгу в профілі «Це ви» оновлено.")
        await show_passengers_home(message, user_id)
        return

    companion_id = edit_companion_id(state)

    if companion_id is not None:
        update_saved_passenger_status(user_id, companion_id, status)
        state.stage = STAGE_COLLECT
        state.pending_name = None
        state.pending_phone = None
        save_state(user_id, state)
        await message.answer("Пільгу пасажира оновлено.")
        await show_passengers_home(message, user_id)
        return

    if is_add_self_mode(state):
        update_client_status(user_id, status)
        state.stage = STAGE_COLLECT
        state.pending_name = None
        state.pending_phone = None
        save_state(user_id, state)
        await message.answer("Профіль «Це ви» збережено.")
        await show_passengers_home(message, user_id)
        return

    if is_add_companion_mode(state) and state.pending_name:
        phone = None

        if state.passengers:
            phone = state.passengers[0].phone

        save_saved_passenger(
            user_id,
            state.pending_name,
            status,
            phone=phone,
        )
        state.stage = STAGE_COLLECT
        state.pending_name = None
        state.pending_phone = None
        save_state(user_id, state)
        await message.answer("Пасажира додано в «Це свої».")
        await show_passengers_home(message, user_id)
        return

    state.stage = STAGE_COLLECT
    state.pending_name = None
    state.pending_phone = None
    save_state(user_id, state)
    await show_passengers_home(message, user_id)


async def _complete_book_phone(
    message: Message,
    user_id: int,
    state,
    phone: str,
) -> None:
    if is_edit_self_phone_mode(state):
        client = get_client(user_id)

        if not client or not client[0]:
            state.stage = STAGE_COLLECT
            state.pending_phone = None
            save_state(user_id, state)
            await message.answer(
                "Спочатку додайте профіль «Це ви».",
                reply_markup=get_main_keyboard(),
            )
            return

        save_client(
            user_id,
            client[0],
            phone,
            client[2] if len(client) > 2 else telegram_label(message.from_user),
            status=client[3] if len(client) > 3 else None,
        )
        state.stage = STAGE_COLLECT
        state.pending_phone = None
        save_state(user_id, state)
        await message.answer("Телефон у профілі «Це ви» оновлено.")
        await show_passengers_home(message, user_id)
        return

    companion_phone_id = edit_companion_phone_id(state)

    if companion_phone_id is not None:
        update_saved_passenger_phone(user_id, companion_phone_id, phone)
        state.stage = STAGE_COLLECT
        state.pending_phone = None
        save_state(user_id, state)
        await message.answer("Телефон пасажира оновлено.")
        await show_passengers_home(message, user_id)
        return

    if is_add_self_mode(state):
        save_client(
            user_id,
            state.pending_name or "",
            phone,
            telegram_label(message.from_user),
        )
        state.stage = STAGE_PASSENGERS_ADD_STATUS
        save_state(user_id, state)
        await message.answer(
            "Оберіть пільгу для профілю «Це ви» або «Без пільги».",
            reply_markup=passenger_status_keyboard(),
        )
        return

    if is_add_companion_mode(state) and state.pending_name:
        state.ensure_passengers(1)
        state.passengers[0].phone = phone
        state.stage = STAGE_PASSENGERS_ADD_STATUS
        save_state(user_id, state)
        await message.answer(
            "Оберіть пільгу пасажира або «Без пільги».",
            reply_markup=passenger_status_keyboard(),
        )
        return

    state.stage = STAGE_COLLECT
    state.pending_name = None
    state.pending_phone = None
    save_state(user_id, state)
    await show_passengers_home(message, user_id)


async def _handle_booking_stages(message: Message, text: str) -> bool:
    user_id = message.from_user.id
    state = load_state(user_id)

    if state.stage == STAGE_PASSENGERS_ADD_NAME:
        full_name = parse_full_name(text)

        if not full_name:
            await message.answer(
                "Вкажіть ПІБ повністю.\n"
                "Приклад: Іваненко Іван Іванович"
            )
            return True

        state.pending_name = full_name

        if is_add_self_mode(state) or is_add_companion_mode(state):
            if is_add_companion_mode(state) and is_known_saved_name(user_id, full_name):
                await message.answer(
                    "Даний користувач вже доданий раніше, "
                    "виберіть будь ласка зі списку в розділі «Пасажири»."
                )
                return True

            state.stage = STAGE_PASSENGERS_ADD_PHONE
            save_state(user_id, state)
            await prompt_add_phone(message)
            return True

        state.stage = STAGE_COLLECT
        state.pending_name = None
        state.pending_phone = None
        save_state(user_id, state)
        await show_passengers_home(message, user_id)
        return True

    if state.stage == STAGE_PASSENGERS_ADD_PHONE:
        phone = parse_phone(text)

        if not phone:
            await message.answer(
                phone_error_message(text),
                reply_markup=get_phone_keyboard(),
            )
            return True

        if not (
            is_edit_self_phone_mode(state)
            or edit_companion_phone_id(state) is not None
            or (
                (is_add_self_mode(state) or is_add_companion_mode(state))
                and state.pending_name
            )
        ):
            state.stage = STAGE_COLLECT
            state.pending_name = None
            state.pending_phone = None
            save_state(user_id, state)
            await message.answer(
                "Спочатку відкрийте «Пасажири» і додайте профіль знову.",
                reply_markup=get_main_keyboard(),
            )
            return True

        await _complete_book_phone(message, user_id, state, phone)
        return True

    if state.stage == STAGE_PASSENGERS_ADD_STATUS:
        matched = next(
            (item for item in PASSENGER_STATUS_OPTIONS if item.lower() == text.lower()),
            None,
        )

        if matched is None:
            await message.answer(
                "Оберіть пільгу кнопкою під повідомленням "
                "або напишіть: Студент / Дитина / Пенсіонер / Без пільги.",
                reply_markup=passenger_status_keyboard(),
            )
            return True

        await _finish_passenger_status(message, user_id, state, matched)
        return True

    if state.stage == STAGE_AWAIT_NAME:
        full_name = parse_full_name(text)

        if not full_name:
            await message.answer(
                "Вкажіть ПІБ пасажира повністю.\n"
                "Приклад: Іваненко Іван Іванович",
                reply_markup=booking_name_keyboard(
                    user_id,
                    exclude_names=used_passenger_names(state),
                ),
            )
            return True

        if is_known_saved_name(user_id, full_name):
            await message.answer(
                "Даний користувач вже доданий раніше, "
                "виберіть будь ласка зі списку.",
                reply_markup=booking_name_keyboard(
                    user_id,
                    exclude_names=used_passenger_names(state),
                ),
            )
            return True

        await apply_booking_passenger_contact(
            message,
            state,
            user_id,
            full_name=full_name,
            phone=None,
            save_to_book=True,
        )
        return True

    if state.stage == STAGE_AWAIT_PHONE:
        phone = parse_phone(text)

        if not phone:
            pax_no = state.passenger_index + 1
            markup = get_phone_keyboard() if pax_no == 1 else get_main_keyboard()
            prefix = (
                "Введіть номер телефону пасажира 1.\n"
                if pax_no == 1
                else f"Введіть номер телефону пасажира {pax_no} вручну.\n"
            )
            await message.answer(
                prefix + phone_error_message(text),
                reply_markup=markup,
            )
            return True

        if not state.pending_name:
            await message.answer("Спочатку вкажіть ПІБ.")
            await ask_booking_passenger_name(message, state, user_id)
            return True

        ensure_saved_passenger(user_id, state.pending_name, phone=phone)
        await apply_booking_passenger_contact(
            message,
            state,
            user_id,
            full_name=state.pending_name,
            phone=phone,
            save_to_book=False,
        )
        return True

    if state.stage == STAGE_AWAIT_PAYMENT:
        await message.answer("Для продовження натисніть кнопку «Оплатити».")
        return True

    if state.stage == STAGE_CHOOSE_TRAIN:
        if has_trip_signals(text):
            return False

        await message.answer(
            stage_hint(STAGE_CHOOSE_TRAIN),
            reply_markup=get_main_keyboard(),
        )
        return True

    if state.stage == STAGE_CHOOSE_CAR:
        car_type = parse_car_type(text)

        if not car_type:
            await message.answer(car_not_understood_message(text))
            return True

        result = get_search_result(user_id, state.result_id) if state.result_id else None

        if not result:
            await message.answer(
                "Немає даних обраного рейсу. Почніть пошук знову "
                "(«Нова поїздка» або напишіть маршрут)."
            )
            reset_state(user_id)
            return True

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
            await message.answer(
                f"У вагоні «{car_type}» немає вільних місць для цього пасажира. "
                "Оберіть інший тип вагона."
            )
            return True

        await clear_ui(message, state)
        state.car_type = car_type
        state.car_price = option.price
        state.seat = None
        state.sync_current_from_fields()
        await show_seats(message, user_id, state, train_number)
        return True

    if state.stage == STAGE_CHOOSE_SEAT:
        seat = parse_seat_number(text)

        if seat is None:
            await message.answer(seat_not_understood_message(text))
            return True

        result = get_search_result(user_id, state.result_id) if state.result_id else None

        if not result:
            await message.answer(
                "Немає даних обраного рейсу. Почніть пошук знову "
                "(«Нова поїздка» або напишіть маршрут)."
            )
            reset_state(user_id)
            return True

        car_type = state.car_type or "купе"
        free = available_seats(
            result[2],
            car_type,
            exclude=state.seats_taken_in_car(car_type),
        )

        if seat not in free:
            await message.answer(
                f"Місце {seat} у вагоні «{car_type}» зайняте або недоступне. "
                "Оберіть інше вільне місце на схемі."
            )
            return True

        await clear_ui(message, state)
        state.seat = seat
        state.sync_current_from_fields()
        await after_seat_selected(message, state, user_id=user_id)
        return True

    if state.stage == STAGE_CONFIRM:
        if is_cancellation(text):
            await clear_ui(message, state)
            reset_state(user_id)
            await message.answer(
                "Бронювання відхилено.\n"
                "Напишіть новий маршрут, дату та кількість пасажирів.",
                reply_markup=get_main_keyboard(),
            )
            return True

        if is_confirmation(text):
            await message.answer("Натисніть кнопку «Підтвердити» під повідомленням.")
            return True

        await message.answer("Натисніть «Підтвердити» або «Відхилити» під квитком.")
        return True

    return False


async def _exit_ai_assistant(message: Message, user_id: int) -> None:
    return_stage = end_ai_session(user_id)
    state = load_state(user_id)

    if state.stage == STAGE_AI_ASSIST:
        state.stage = return_stage
        save_state(user_id, state)

    await message.answer(
        "Повернулись до меню. Можна продовжити оформлення квитка.",
        reply_markup=get_main_keyboard(),
    )


async def _enter_ai_assistant(message: Message, user_id: int) -> None:
    state = load_state(user_id)
    return_stage = (
        state.stage if state.stage != STAGE_AI_ASSIST else STAGE_COLLECT
    )
    start_ai_session(user_id, return_stage=return_stage)
    state.stage = STAGE_AI_ASSIST
    save_state(user_id, state)
    await message.answer(
        "AI-помічник увімкнено.\n"
        "Відповідаю лише про квитки, потяги та оформлення в цьому боті "
        "(маршрут, вагон, місце, багаж, оплата, повернення).\n"
        "На інші теми не відповідаю.\n"
        "Щоб оформити квиток — натисніть «До меню» і напишіть маршрут у чаті.",
        reply_markup=get_ai_assistant_keyboard(),
    )


async def _handle_ai_assistant_chat(message: Message, user_id: int, text: str) -> None:
    await message.answer("Думаю…")
    answer = await asyncio.to_thread(ask_assistant, user_id, text)
    await message.answer(answer, reply_markup=get_ai_assistant_keyboard())
_EXPRESS_BLOCKED = {
    STAGE_AWAIT_PAYMENT,
    STAGE_PASSENGERS_ADD_NAME,
    STAGE_PASSENGERS_ADD_PHONE,
    STAGE_PASSENGERS_ADD_STATUS,
    STAGE_AI_ASSIST,
}


async def _open_express_plan(message: Message, user_id: int, plan) -> None:
    state = load_state(user_id)

    if plan.headline:
        await message.answer(plan.headline)

    if plan.status == "confirm":
        await show_confirm_summary(message, state, user_id=user_id)
        return

    if plan.status == "contacts":
        details = get_order_with_train(user_id, state.order_id)

        if details is None:
            await message.answer("Не вдалося зібрати дані рейсу. Спробуйте ще раз.")
            return

        await message.answer(
            format_summary(
                details=details,
                passengers=state.passengers,
                total_price=state.total_price(details.price or 0),
                ask_confirm=False,
            )
        )

        if state.stage == STAGE_AWAIT_PHONE:
            await _prompt_passenger_phone(message, state, user_id)
        else:
            await ask_booking_passenger_name(message, state, user_id)

        return

    if plan.status == "choose_seat" and plan.order_id and plan.train_number:
        await message.answer(plan.message)
        await show_seats(message, user_id, state, plan.train_number)
        return

    if plan.status == "choose_car" and plan.order_id and plan.result_id and plan.train_number:
        await message.answer(plan.message)
        details = get_order_with_train(user_id, plan.order_id)
        await show_cars_for_order(
            message,
            user_id,
            plan.order_id,
            plan.result_id,
            plan.train_number,
            details=details,
            state=state,
        )
        return

    await message.answer(plan.message or "Не вдалося зібрати бронювання.")


async def _try_express_booking(message: Message, user_id: int, text: str) -> bool:
    state = load_state(user_id)

    if state.stage in _EXPRESS_BLOCKED:
        return False

    current_intent = parse_express_intent(text)
    saved_intent = (
        recall_express_intent(user_id) if state.stage == STAGE_COLLECT else None
    )
    intent = combine_express_intent(saved_intent, current_intent)

    if state.stage == STAGE_COLLECT and intent_delegates(intent):
        remember_express_intent(user_id, intent)

    if not intent.can_skip:
        if state.stage == STAGE_COLLECT and (
            current_intent.train_query
            or current_intent.use_recommended
            or current_intent.seat_number is not None
        ):
            hint = partial_express_message(current_intent)

            if hint and not has_trip_signals(text):
                await message.answer(hint, reply_markup=get_main_keyboard())
                return True

        return False

    request = update_trip_request(user_id, text)
    result = process_trip_request(request, source_text=text)

    if result["status"] != "complete":
        await message.answer(
            "Для швидкого оформлення зрозумів рейс/вагон/місце, "
            "але заявка ще неповна.\n"
            + result["message"],
            reply_markup=get_main_keyboard(),
        )
        return True

    await clear_ui(message, state)
    plan = prepare_express_booking(user_id, request, intent)

    if plan.status == "missing_train":
        await message.answer(plan.message)
        return False

    if plan.status == "error":
        await message.answer(plan.message, reply_markup=get_main_keyboard())
        return True

    forget_express_intent(user_id)
    await _open_express_plan(message, user_id, plan)
    return True


async def _handle_user_text(message: Message, text: str) -> None:
    user_id = message.from_user.id
    text = strip_decorative_dashes(text)

    if not text or is_noise_only(text):
        await message.answer(
            "Повідомлення порожнє або містить лише тире/символи без змісту.\n"
            "Напишіть або надиктуйте маршрут, дату і кількість пасажирів.\n"
            "Наприклад: з Києва до Львова на завтра на 2 пасажира",
            reply_markup=get_main_keyboard(),
        )
        return

    try:
        await _dispatch_user_text(message, user_id, text)
    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "Помилка обробки повідомлення user_id=%s", user_id
        )
        await message.answer(
            unexpected_error_message(),
            reply_markup=get_main_keyboard(),
        )


async def _handle_step_back(message: Message, user_id: int) -> None:
    state = load_state(user_id)
    await clear_ui(message, state)
    plan = apply_step_back(state)
    save_state(user_id, state)
    await message.answer(plan.message, reply_markup=get_main_keyboard())

    if not plan.ok:
        return

    if plan.action == "collect":
        return

    if plan.action == "choose_train":
        await reshow_trains_for_order(message, user_id, state)
        return

    if plan.action == "choose_car":
        details = get_order_with_train(user_id, state.order_id) if state.order_id else None
        result = get_search_result(user_id, state.result_id) if state.result_id else None
        train_number = (
            details.train_number
            if details and details.train_number
            else (result[2] if result else None)
        )

        if not state.order_id or not state.result_id or not train_number:
            await message.answer("Дані рейсу недоступні. Почніть пошук знову.")
            reset_state(user_id)
            return

        await show_cars_for_order(
            message,
            user_id,
            state.order_id,
            state.result_id,
            train_number,
            details=details,
            state=state,
        )
        return

    if plan.action == "choose_seat":
        result = get_search_result(user_id, state.result_id) if state.result_id else None

        if not result or not state.car_type:
            await message.answer("Спочатку оберіть вагон.")
            return

        await show_seats(message, user_id, state, result[2])
        return

    if plan.action == "ask_name":
        await ask_booking_passenger_name(message, state, user_id)
        return

    if plan.action == "ask_phone":
        await _prompt_passenger_phone(message, state, user_id)
        return


async def _dispatch_user_text(message: Message, user_id: int, text: str) -> None:
    state = load_state(user_id)
    in_ai = state.stage == STAGE_AI_ASSIST

    if text == AI_ASSISTANT_EXIT_BUTTON:
        if in_ai:
            await _exit_ai_assistant(message, user_id)
        else:
            await message.answer(
                "Ви вже в меню.",
                reply_markup=get_main_keyboard(),
            )

        return

    if text == AI_ASSISTANT_BUTTON:
        await _enter_ai_assistant(message, user_id)
        return

    menu_actions = {
        "📋 Мої замовлення",
        "🔍 Останнє замовлення",
        PASSENGERS_BUTTON,
        "↩️ Повернути квиток",
        "🔄 Нова поїздка",
        "ℹ️ Допомога",
    }

    if in_ai and text in menu_actions:
        return_stage = end_ai_session(user_id)
        state.stage = return_stage
        save_state(user_id, state)
        in_ai = False

    if in_ai:
        await _handle_ai_assistant_chat(message, user_id, text)
        return

    if text == "📋 Мої замовлення":
        await my_orders_handler(message)
        return

    if text == "🔍 Останнє замовлення":
        await my_order_handler(message)
        return

    if text == PASSENGERS_BUTTON:
        await show_passengers_home(message, user_id)
        return

    if text == "↩️ Повернути квиток":
        await show_return_menu(message)
        return

    if text == BACK_BUTTON or is_back_request(text):
        if in_ai:
            await _exit_ai_assistant(message, user_id)
            return

        await _handle_step_back(message, user_id)
        return

    if text == "🔄 Нова поїздка":
        state = load_state(user_id)
        ui_ids = list(state.ui_message_ids)

        if ui_ids:
            await clear_ui(message, state)

        reset_trip_request(user_id)
        confirm = await message.answer(
            "Попередню історію чату очищено!\n"
            "Напишіть новий маршрут, дату та кількість пасажирів.",
            reply_markup=get_main_keyboard(),
        )
        schedule_chat_cleanup(
            message.bot,
            message.chat.id,
            confirm.message_id - 1,
            limit=500,
        )
        return

    if text == "ℹ️ Допомога":
        await message.answer(
            "RailMind AI — оформлення квитків на потяг.\n\n"
            "Як замовити квиток:\n"
            "1) Напишіть маршрут, дату та кількість пасажирів "
            "(можна голосом)\n"
            "2) Оберіть рейс\n"
            "   Або одразу назвіть рейс, вагон і «будь-яке місце» — "
            "бот відкриє перевірку даних без кроків вибору\n"
            "3) Для кожного пасажира: вагон → місце → ПІБ "
            "(або кнопка зі збережених) → телефон\n"
            "4) Підтвердіть і оплатіть протягом 5 хвилин — "
            "отримаєте квитки з QR\n\n"
            "Кнопки меню:\n"
            "📋 Мої замовлення — усі куплені квитки та резерви; "
            "у картці квитка: QR (якщо поїздка ще не почалась, "
            "до відправлення − 5 хв) і «Назад»\n"
            "🔍 Останнє замовлення — останній куплений квиток "
            "та QR (якщо поїздка ще актуальна)\n"
            f"{PASSENGERS_BUTTON} — адресна книга «Це ви» / «Це свої»: "
            "ПІБ, телефон, пільга; можна додати, змінити телефон/пільгу "
            "або видалити\n"
            "↩️ Повернути квиток — оплачені квитки на сьогодні/майбутнє, "
            "не пізніше ніж за 5 хвилин до відправлення\n"
            "🔄 Нова поїздка — очистити історію чату і почати новий пошук\n"
            f"{BACK_BUTTON} — повернутись на попередній крок оформлення\n"
            f"{AI_ASSISTANT_BUTTON} — питання про правила поїздки, "
            "багаж, пільги тощо\n\n"
            "Команди:\n"
            "/start — почати спочатку\n"
            "/reset — очистити поточний запит\n"
            "/myorders — список замовлень\n"
            "/myorder — останнє замовлення",
            reply_markup=get_main_keyboard(),
        )
        return

    if text == "Поділитися номером":
        state = load_state(user_id)

        if state.stage == STAGE_PASSENGERS_ADD_PHONE:
            await message.answer(
                "Поділіться контактом або введіть номер телефону.",
                reply_markup=get_phone_keyboard(),
            )
        elif state.stage == STAGE_AWAIT_PHONE and state.passenger_index == 0:
            await message.answer(
                "Поділіться контактом пасажира 1 для оформлення квитка.",
                reply_markup=get_phone_keyboard(),
            )
        elif state.stage == STAGE_AWAIT_PHONE:
            await message.answer(
                "Для цього пасажира введіть номер телефону вручну.\n"
                "Приклад: +380501234567",
                reply_markup=get_main_keyboard(),
            )
        else:
            await message.answer(
                share_phone_wrong_stage_message(),
                reply_markup=get_main_keyboard(),
            )

        return

    state = load_state(user_id)

    if state.stage in {STAGE_COLLECT, STAGE_CHOOSE_TRAIN} and will_use_llm_slots(text):
        await message.answer("Аналізую...")

    if await _try_express_booking(message, user_id, text):
        return

    if await _handle_booking_stages(message, text):
        return

    if is_cancellation(text):
        reset_trip_request(user_id)
        await message.answer(
            "Запит скасовано.\n"
            "Напишіть новий маршрут, дату та кількість пасажирів.",
            reply_markup=get_main_keyboard(),
        )
        return

    if not has_trip_signals(text):
        state = load_state(user_id)

        if state.stage not in {STAGE_COLLECT, STAGE_AI_ASSIST}:
            await message.answer(
                stage_hint(state.stage),
                reply_markup=get_main_keyboard(),
            )
            return

        await message.answer(
            nothing_understood_message(text),
            reply_markup=get_main_keyboard(),
        )
        return

    state = load_state(user_id)

    if state.stage == STAGE_CHOOSE_TRAIN:
        await clear_ui(message, state)
        state.stage = STAGE_COLLECT
        state.order_id = None
        state.result_id = None
        state.car_type = None
        state.car_price = None
        state.seat = None
        state.pending_name = None
        state.pending_phone = None
        state.passenger_index = 0
        state.passengers = []
        state.ui_message_ids = []
        save_state(user_id, state)

    request = update_trip_request(user_id, text)
    result = process_trip_request(request, source_text=text)

    if result["status"] != "complete":
        state = load_state(user_id)

        if state.stage != STAGE_COLLECT:
            state.stage = STAGE_COLLECT
            save_state(user_id, state)

        await message.answer(result["message"], reply_markup=get_main_keyboard())
        return

    await message.answer(result["message"])
    await start_search_from_request(message, request)


@router.message(F.contact)
async def contact_handler(message: Message):
    user_id = message.from_user.id
    state = load_state(user_id)
    phone = None

    if message.contact and message.contact.phone_number:
        phone = parse_phone(message.contact.phone_number)

    if state.stage == STAGE_PASSENGERS_ADD_PHONE:
        if not phone:
            raw = message.contact.phone_number if message.contact else ""
            await message.answer(
                "Не вдалося прочитати номер із контакту.\n"
                + phone_error_message(raw),
                reply_markup=get_phone_keyboard(),
            )
            return

        if not (
            is_edit_self_phone_mode(state)
            or edit_companion_phone_id(state) is not None
            or (
                (is_add_self_mode(state) or is_add_companion_mode(state))
                and state.pending_name
            )
        ):
            state.stage = STAGE_COLLECT
            state.pending_name = None
            state.pending_phone = None
            save_state(user_id, state)
            await message.answer(
                "Спочатку відкрийте «Пасажири» і додайте профіль знову.",
                reply_markup=get_main_keyboard(),
            )
            return

        await _complete_book_phone(message, user_id, state, phone)
        return

    if state.stage != STAGE_AWAIT_PHONE:
        await message.answer(
            "Контакт зараз не потрібен.",
            reply_markup=get_main_keyboard(),
        )
        return

    if state.passenger_index != 0:
        await message.answer(
            "Для цього пасажира введіть номер телефону вручну.\n"
            "Приклад: +380501234567",
            reply_markup=get_main_keyboard(),
        )
        return

    if not phone:
        raw = message.contact.phone_number if message.contact else ""
        await message.answer(
            "Не вдалося прочитати номер із контакту.\n"
            + phone_error_message(raw),
            reply_markup=get_phone_keyboard(),
        )
        return

    if not state.pending_name:
        await message.answer("Спочатку вкажіть ПІБ.", reply_markup=get_main_keyboard())
        await ask_booking_passenger_name(message, state, user_id)
        return

    ensure_saved_passenger(user_id, state.pending_name, phone=phone)
    await apply_booking_passenger_contact(
        message,
        state,
        user_id,
        full_name=state.pending_name,
        phone=phone,
        save_to_book=False,
    )


@router.message(F.voice | F.audio)
async def voice_handler(message: Message):
    file = message.voice or message.audio

    if file is None:
        await message.answer("Не вдалося отримати голосове повідомлення.")
        return

    await message.answer("Слухаю…")
    buffer = await message.bot.download(file)
    audio_bytes = buffer.read() if buffer else b""
    mime = getattr(file, "mime_type", "") or "audio/ogg"
    result = await asyncio.to_thread(
        transcribe_ukrainian,
        audio_bytes,
        mime,
    )

    if not result.text:
        await message.answer(result.message)
        return

    await message.answer(f"Розпізнано: «{result.text}»")
    await _handle_user_text(message, result.text)


@router.message(F.text)
async def message_handler(message: Message):
    await _handle_user_text(message, message.text or "")


@router.message(F.photo | F.video | F.sticker | F.document | F.animation | F.video_note)
async def unsupported_content_handler(message: Message):
    kind = "фото, відео, стікер чи файл"

    if message.photo:
        kind = "фото"
    elif message.video or message.video_note:
        kind = "відео"
    elif message.sticker:
        kind = "стікери"
    elif message.document:
        kind = "файли"

    await message.answer(
        unsupported_content_message(kind),
        reply_markup=get_main_keyboard(),
    )
