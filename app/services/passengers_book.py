from __future__ import annotations
from aiogram.types import Message
from app.booking_state import STAGE_COLLECT, STAGE_PASSENGERS_ADD_NAME, STAGE_PASSENGERS_ADD_PHONE, STAGE_PASSENGERS_ADD_STATUS, load_state, save_state
from app.database import get_client, list_saved_passengers
from app.keyboards import ADD_PASSENGER_BUTTON, booking_saved_passengers_keyboard, get_main_keyboard, get_phone_keyboard, passengers_keyboard

ADD_SELF_MODE = "__self__"
ADD_COMPANION_MODE = "__companion__"
EDIT_SELF_STATUS_MODE = "__edit_self_status__"
EDIT_SELF_PHONE_MODE = "__edit_self_phone__"
EDIT_COMPANION_STATUS_PREFIX = "__edit_status__:"
EDIT_COMPANION_PHONE_PREFIX = "__edit_phone__:"
BOOKING_NAME_PROMPT = (
    "Вкажіть ПІБ нового пасажира або виберіть доданого Вами раніше."
)


def normalize_person_name(value: str | None) -> str:
    return " ".join((value or "").casefold().split())


def _display_phone(phone: str | None) -> str | None:
    if not phone or str(phone).startswith("__"):
        return None

    return phone


def companions_excluding_self(user_id: int) -> list[tuple]:
    client = get_client(user_id)
    self_name = normalize_person_name(client[0]) if client and client[0] else ""
    result: list[tuple] = []

    for row in list_saved_passengers(user_id):
        if self_name and normalize_person_name(row[1]) == self_name:
            continue

        result.append(row)

    return result


def format_passengers_home(user_id: int) -> tuple[str, object]:
    client = get_client(user_id)
    companions = companions_excluding_self(user_id)
    lines = ["Пасажири", ""]
    lines.append("Це ви")

    if client and client[0]:
        lines.append(client[0])
        status = client[3] if len(client) > 3 else None

        if status:
            lines.append(status)

        phone = _display_phone(client[1] if len(client) > 1 else None)

        if phone:
            lines.append(f"Телефон: {phone}")
    else:
        lines.append("Профіль ще не додано")

    lines.append("")
    lines.append("Це свої")

    if companions:
        for row in companions:
            _pid, full_name, status = row[0], row[1], row[2]
            phone = _display_phone(row[3] if len(row) > 3 else None)

            if status:
                lines.append(f"• {full_name} — {status}")
            else:
                lines.append(f"• {full_name}")

            if phone:
                lines.append(f"  {phone}")
    else:
        lines.append("Поки порожньо")

    lines.append("")
    lines.append(f"Натисніть «{ADD_PASSENGER_BUTTON}», щоб зберегти супутника.")
    markup = passengers_keyboard(
        has_self=bool(client and client[0]),
        companions=companions,
    )
    return "\n".join(lines), markup


async def show_passengers_home(message: Message, user_id: int | None = None) -> None:
    uid = user_id if user_id is not None else message.from_user.id
    state = load_state(uid)

    if state.stage in {
        STAGE_PASSENGERS_ADD_NAME,
        STAGE_PASSENGERS_ADD_PHONE,
        STAGE_PASSENGERS_ADD_STATUS,
    }:
        state.stage = STAGE_COLLECT
        state.pending_name = None
        state.pending_phone = None
        save_state(uid, state)

    text, markup = format_passengers_home(uid)
    await message.answer(text, reply_markup=markup)
    await message.answer(
        "Керуйте збереженими пасажирами кнопками вище.",
        reply_markup=get_main_keyboard(),
    )


def begin_add_self(user_id: int) -> None:
    state = load_state(user_id)
    state.stage = STAGE_PASSENGERS_ADD_NAME
    state.pending_name = None
    state.pending_phone = ADD_SELF_MODE
    save_state(user_id, state)


def begin_add_companion(user_id: int) -> None:
    state = load_state(user_id)
    state.stage = STAGE_PASSENGERS_ADD_NAME
    state.pending_name = None
    state.pending_phone = ADD_COMPANION_MODE
    save_state(user_id, state)


def begin_edit_self_status(user_id: int) -> None:
    state = load_state(user_id)
    state.stage = STAGE_PASSENGERS_ADD_STATUS
    state.pending_phone = EDIT_SELF_STATUS_MODE
    save_state(user_id, state)


def begin_edit_companion_status(user_id: int, passenger_id: int) -> None:
    state = load_state(user_id)
    state.stage = STAGE_PASSENGERS_ADD_STATUS
    state.pending_phone = f"{EDIT_COMPANION_STATUS_PREFIX}{passenger_id}"
    save_state(user_id, state)


def begin_edit_self_phone(user_id: int) -> None:
    state = load_state(user_id)
    state.stage = STAGE_PASSENGERS_ADD_PHONE
    state.pending_phone = EDIT_SELF_PHONE_MODE
    save_state(user_id, state)


def begin_edit_companion_phone(user_id: int, passenger_id: int) -> None:
    state = load_state(user_id)
    state.stage = STAGE_PASSENGERS_ADD_PHONE
    state.pending_phone = f"{EDIT_COMPANION_PHONE_PREFIX}{passenger_id}"
    save_state(user_id, state)


def is_add_self_mode(state) -> bool:
    return state.pending_phone == ADD_SELF_MODE


def is_add_companion_mode(state) -> bool:
    return state.pending_phone == ADD_COMPANION_MODE


def is_edit_self_status_mode(state) -> bool:
    return state.pending_phone == EDIT_SELF_STATUS_MODE


def is_edit_self_phone_mode(state) -> bool:
    return state.pending_phone == EDIT_SELF_PHONE_MODE


def edit_companion_id(state) -> int | None:
    raw = state.pending_phone or ""

    if not raw.startswith(EDIT_COMPANION_STATUS_PREFIX):
        return None

    try:
        return int(raw.split(":", 1)[1])
    except (ValueError, IndexError):
        return None


def edit_companion_phone_id(state) -> int | None:
    raw = state.pending_phone or ""

    if not raw.startswith(EDIT_COMPANION_PHONE_PREFIX):
        return None

    try:
        return int(raw.split(":", 1)[1])
    except (ValueError, IndexError):
        return None


async def prompt_add_name(message: Message, *, for_self: bool) -> None:
    if for_self:
        text = (
            "Додаємо профіль «Це ви».\n"
            "Вкажіть ваше ПІБ повністю.\n"
            "Приклад: Петренко Олена Іванівна"
        )
    else:
        text = (
            "Додаємо пасажира в «Це свої».\n"
            "Вкажіть ПІБ повністю.\n"
            "Приклад: Коваленко Тарас Ігорович"
        )

    await message.answer(text, reply_markup=get_main_keyboard())


async def prompt_add_phone(message: Message) -> None:
    await message.answer(
        "Введіть номер телефону або натисніть «Поділитися номером».\n"
        "Приклад: +380501234567",
        reply_markup=get_phone_keyboard(),
    )


def normalize_status(label: str | None) -> str | None:
    if not label:
        return None

    cleaned = label.strip()

    if not cleaned or cleaned == "Без пільги":
        return None

    return cleaned


def booking_name_contacts(
    user_id: int,
    *,
    exclude_names: set[str] | None = None,
) -> list[tuple[str, str]]:
    excluded = exclude_names or set()
    contacts: list[tuple[str, str]] = []
    client = get_client(user_id)
    self_name = ""

    if client and client[0] and normalize_person_name(client[0]) not in excluded:
        self_name = normalize_person_name(client[0])
        contacts.append(("self", f"👤 {client[0]}"))

    for row in companions_excluding_self(user_id):
        passenger_id, full_name, status = row[0], row[1], row[2]
        name_key = normalize_person_name(full_name)

        if name_key in excluded or (self_name and name_key == self_name):
            continue

        label = full_name

        if status:
            label = f"{full_name} · {status}"

        contacts.append((str(passenger_id), label))

    return contacts


def booking_name_keyboard(
    user_id: int,
    *,
    exclude_names: set[str] | None = None,
):
    return booking_saved_passengers_keyboard(
        booking_name_contacts(user_id, exclude_names=exclude_names)
    )


def used_passenger_names(state) -> set[str]:
    return {
        normalize_person_name(item.full_name)
        for item in state.passengers
        if item.full_name
    }


def is_known_saved_name(user_id: int, full_name: str) -> bool:
    needle = normalize_person_name(full_name)

    if not needle:
        return False

    client = get_client(user_id)

    if client and client[0] and normalize_person_name(client[0]) == needle:
        return True

    for row in list_saved_passengers(user_id):
        if normalize_person_name(row[1]) == needle:
            return True

    return False
