from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from app.date_format import format_reservation_deadline, format_ua_date

AI_ASSISTANT_BUTTON = "🤖 AI-помічник"
AI_ASSISTANT_EXIT_BUTTON = "↩️ До меню"
PASSENGERS_BUTTON = "👥 Пасажири"
ADD_PASSENGER_BUTTON = "➕ Додати пасажира"
ADD_SELF_BUTTON = "➕ Додати себе"
GET_QR_BUTTON = "📱 Отримати QR-код"
BACK_BUTTON = "⬅️ Назад"
PASSENGER_STATUS_OPTIONS = (
    "Студент",
    "Дитина",
    "Пенсіонер",
    "Без пільги",
)


def get_main_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="📋 Мої замовлення"),
                KeyboardButton(text="🔍 Останнє замовлення"),
            ],
            [
                KeyboardButton(text=PASSENGERS_BUTTON),
                KeyboardButton(text="↩️ Повернути квиток"),
            ],
            [
                KeyboardButton(text="🔄 Нова поїздка"),
                KeyboardButton(text=AI_ASSISTANT_BUTTON),
            ],
            [
                KeyboardButton(text=BACK_BUTTON),
                KeyboardButton(text="ℹ️ Допомога"),
            ],
        ],
        resize_keyboard=True,
        input_field_placeholder="Оберіть потрібну дію..."
    )


def get_ai_assistant_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=AI_ASSISTANT_EXIT_BUTTON)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Запитайте про поїздку або правила..."
    )


def get_phone_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(
                    text="Поділитися номером",
                    request_contact=True,
                )
            ]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
        input_field_placeholder="Надішліть номер телефону..."
    )


def passenger_status_keyboard() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []

    for label in PASSENGER_STATUS_OPTIONS:
        row.append(
            InlineKeyboardButton(
                text=label,
                callback_data=f"pax_status:{label}",
            )
        )

        if len(row) == 2:
            rows.append(row)
            row = []

    if row:
        rows.append(row)

    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Скасувати",
                callback_data="passengers_home",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _status_hint(order: tuple) -> str:
    status = order[5] if len(order) > 5 else ""
    expires_at = order[7] if len(order) > 7 else None

    if status == "paid":
        return "оплачено"

    if status == "reserved":
        clock = format_reservation_deadline(expires_at)

        if clock:
            return f"резерв до {clock}"

        return "резерв"

    if status == "searching":
        return "пошук"

    if status == "expired":
        return "прострочено"

    if status == "cancelled":
        return "скасовано"

    return ""


def _order_button_label(order: tuple) -> str:
    order_id, departure, destination, travel_date, *_rest = order
    date_text = format_ua_date(travel_date)
    hint = _status_hint(order)
    route = f"{departure} → {destination}"
    label = f"№{order_id} · {hint} · {route} · {date_text}" if hint else (
        f"№{order_id} · {route} · {date_text}"
    )

    if len(label) > 64:
        short_route = f"{departure}→{destination}"
        label = (
            f"№{order_id} · {hint} · {short_route}"
            if hint
            else f"№{order_id} · {short_route} · {date_text}"
        )

    if len(label) > 64:
        label = f"№{order_id} · {hint}" if hint else f"№{order_id} · {date_text}"

    return label


def _ticket_button_label(ticket: tuple) -> str:
    ticket_code = ticket[1] or f"№{ticket[6]}"
    departure = ticket[7]
    destination = ticket[8]
    date_text = format_ua_date(ticket[9])
    label = f"{ticket_code} · {departure} → {destination} · {date_text}"

    if len(label) > 64:
        label = f"{ticket_code} · {departure}→{destination} · {date_text}"

    if len(label) > 64:
        label = f"{ticket_code} · {date_text}"

    return label


def return_tickets_keyboard(tickets: list[tuple]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    for ticket in tickets:
        passenger_id = ticket[0]
        rows.append(
            [
                InlineKeyboardButton(
                    text=_ticket_button_label(ticket),
                    callback_data=f"return_passenger:{passenger_id}",
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def my_orders_keyboard(orders: list[tuple]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    for order in orders:
        order_id = order[0]
        rows.append(
            [
                InlineKeyboardButton(
                    text=_order_button_label(order),
                    callback_data=f"view_order:{order_id}",
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def trains_list_keyboard(
    trains: list,
    result_ids: list[int],
    order_id: int,
) -> InlineKeyboardMarkup:
    from app.services.train_search import train_button_label
    rows: list[list[InlineKeyboardButton]] = []

    for train, result_id in zip(trains, result_ids):
        rows.append(
            [
                InlineKeyboardButton(
                    text=train_button_label(train),
                    callback_data=f"view_train:{result_id}",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="✨ Отримати рекомендації",
                callback_data=f"train_recs:{order_id}",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def train_details_keyboard(result_id: int, order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Обрати цей рейс",
                    callback_data=f"select_train:{result_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data=f"trains_back:{order_id}",
                )
            ],
        ]
    )


def order_details_keyboard(
    order_id: int | None = None,
    *,
    show_qr: bool = False,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if show_qr and order_id is not None:
        rows.append(
            [
                InlineKeyboardButton(
                    text=GET_QR_BUTTON,
                    callback_data=f"get_qr:{order_id}",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Назад",
                callback_data="orders_back",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def last_order_keyboard(order_id: int, *, show_qr: bool) -> InlineKeyboardMarkup | None:
    if not show_qr:
        return None

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=GET_QR_BUTTON,
                    callback_data=f"get_qr:{order_id}",
                )
            ]
        ]
    )


def passengers_keyboard(
    *,
    has_self: bool,
    companions: list[tuple],
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if not has_self:
        rows.append(
            [
                InlineKeyboardButton(
                    text=ADD_SELF_BUTTON,
                    callback_data="pax_add_self",
                )
            ]
        )
    else:
        rows.append(
            [
                InlineKeyboardButton(
                    text="👤 Це ви",
                    callback_data="pax_view_self",
                )
            ]
        )

    for item in companions:
        passenger_id, full_name, status = item[0], item[1], item[2]
        label = full_name

        if status:
            label = f"{full_name} · {status}"

        if len(label) > 64:
            label = full_name[:64]

        rows.append(
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"pax_view:{passenger_id}",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text=ADD_PASSENGER_BUTTON,
                callback_data="pax_add",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def passenger_card_keyboard(
    *,
    passenger_id: int | None = None,
    is_self: bool = False,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if is_self:
        rows.append(
            [
                InlineKeyboardButton(
                    text="✏️ Змінити пільгу",
                    callback_data="pax_edit_self_status",
                )
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text="📞 Змінити телефон",
                    callback_data="pax_edit_self_phone",
                )
            ]
        )
    elif passenger_id is not None:
        rows.append(
            [
                InlineKeyboardButton(
                    text="✏️ Змінити пільгу",
                    callback_data=f"pax_edit_status:{passenger_id}",
                )
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text="📞 Змінити телефон",
                    callback_data=f"pax_edit_phone:{passenger_id}",
                )
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text="🗑 Видалити",
                    callback_data=f"pax_delete:{passenger_id}",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Назад",
                callback_data="passengers_home",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def booking_saved_passengers_keyboard(
    contacts: list[tuple[str, str]],
) -> InlineKeyboardMarkup | None:
    if not contacts:
        return None

    rows: list[list[InlineKeyboardButton]] = []

    for suffix, label in contacts:
        text = label if len(label) <= 64 else label[:61] + "…"
        rows.append(
            [
                InlineKeyboardButton(
                    text=text,
                    callback_data=f"pick_saved:{suffix}",
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)
