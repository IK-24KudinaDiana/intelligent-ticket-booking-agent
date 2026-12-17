from __future__ import annotations
from app.booking_state import STAGE_AWAIT_NAME, STAGE_AWAIT_PAYMENT, STAGE_AWAIT_PHONE, STAGE_CHOOSE_CAR, STAGE_CHOOSE_SEAT, STAGE_CHOOSE_TRAIN, STAGE_COLLECT, STAGE_CONFIRM, STAGE_PASSENGERS_ADD_NAME, STAGE_PASSENGERS_ADD_PHONE, STAGE_PASSENGERS_ADD_STATUS
from app.services.express_booking import ExpressIntent, parse_express_intent
from app.services.request_splitter import split_request

_STAGE_HINTS = {
    STAGE_COLLECT: (
        "Зараз потрібно описати поїздку.\n"
        "Напишіть маршрут, дату і кількість пасажирів.\n"
        "Наприклад: з Києва до Львова на завтра на 2 пасажира"
    ),
    STAGE_CHOOSE_TRAIN: (
        "Зараз оберіть рейс кнопкою зі списку або натисніть "
        "«Отримати рекомендації».\n"
        "Можна також написати новий маршрут, дату й кількість пасажирів "
        "або натиснути «Нова поїздка»."
    ),
    STAGE_CHOOSE_CAR: (
        "Зараз оберіть тип вагона: Плацкарт, Купе або Люкс "
        "(кнопкою або текстом/голосом)."
    ),
    STAGE_CHOOSE_SEAT: (
        "Зараз оберіть місце кнопкою під схемою "
        "або напишіть номер: «місце 5» / «п'ять»."
    ),
    STAGE_AWAIT_NAME: (
        "Зараз потрібне ПІБ пасажира.\n"
        "Напишіть повністю або оберіть зі збережених кнопок.\n"
        "Приклад: Іваненко Іван Іванович"
    ),
    STAGE_AWAIT_PHONE: (
        "Зараз потрібен номер телефону пасажира.\n"
        "Поділіться контактом або напишіть: +380501234567"
    ),
    STAGE_CONFIRM: (
        "Зараз перевірте дані квитка.\n"
        "Натисніть «Підтвердити» або «Відхилити» під повідомленням."
    ),
    STAGE_AWAIT_PAYMENT: (
        "Замовлення вже зібрано. Для продовження натисніть «Оплатити»."
    ),
    STAGE_PASSENGERS_ADD_NAME: (
        "Зараз у розділі «Пасажири» потрібно вказати ПІБ.\n"
        "Приклад: Іваненко Іван Іванович"
    ),
    STAGE_PASSENGERS_ADD_PHONE: (
        "Зараз у розділі «Пасажири» потрібен телефон.\n"
        "Поділіться контактом або напишіть: +380501234567"
    ),
    STAGE_PASSENGERS_ADD_STATUS: (
        "Зараз оберіть пільгу кнопкою: Студент / Дитина / Пенсіонер / Без пільги."
    ),
}


def stage_hint(stage: str | None) -> str:
    return _STAGE_HINTS.get(
        stage or STAGE_COLLECT,
        "Не зрозумів цей запит на поточному кроці. "
        "Скористайтесь кнопками меню або напишіть маршрут поїздки.",
    )


def nothing_understood_message(text: str | None = None) -> str:
    quoted = ""
    cleaned = " ".join((text or "").split())

    if cleaned:
        short = cleaned if len(cleaned) <= 80 else cleaned[:77] + "…"
        quoted = f"Не зрозумів запит: «{short}».\n"

    return (
        f"{quoted}"
        "Не знайшов у повідомленні маршрут, дату чи кількість пасажирів.\n"
        "Напишіть, наприклад: з Києва до Львова на завтра на 2 пасажира\n"
        "Або скористайтесь кнопкою «Допомога»."
    )


def has_trip_signals(text: str) -> bool:
    slots = split_request(text or "")
    return bool(slots.parts)


def partial_express_message(intent: ExpressIntent | None = None, text: str | None = None) -> str | None:
    intent = intent or parse_express_intent(text or "")
    has_train = bool(intent.train_query) or intent.use_recommended
    has_car = bool(intent.car_type)
    has_seat = intent.any_seat or intent.seat_number is not None
    mentioned = sum((has_train, has_car, has_seat))

    if mentioned == 0 or intent.can_skip:
        return None

    missing: list[str] = []

    if not has_train:
        missing.append("номер рейсу або слово «рекомендований»")

    if not has_car:
        missing.append("тип вагона (плацкарт / купе / люкс)")

    if not has_seat:
        missing.append("місце (номер або «будь-яке місце»)")

    found: list[str] = []

    if has_train:
        if intent.train_query:
            found.append(f"рейс {intent.train_query}")
        else:
            found.append("рекомендований рейс")

    if has_car:
        found.append(f"вагон «{intent.car_type}»")

    if intent.any_seat:
        found.append("будь-яке місце")
    elif intent.seat_number is not None:
        found.append(f"місце {intent.seat_number}")

    return (
        "Для швидкого оформлення зрозумів: "
        + ", ".join(found)
        + ".\n"
        "Ще бракує: "
        + ", ".join(missing)
        + ".\n"
        "Додайте це в повідомлення — або оберіть рейс/вагон/місце кнопками "
        "у звичайному сценарії."
    )


def unsupported_content_message(kind: str = "цей тип повідомлення") -> str:
    return (
        f"Поки що не обробляю {kind}.\n"
        "Надішліть текст або голосове повідомлення з маршрутом, "
        "датою та кількістю пасажирів."
    )


def share_phone_wrong_stage_message() -> str:
    return (
        "Кнопка «Поділитися номером» зараз не потрібна.\n"
        "Вона працює лише коли система просить телефон пасажира.\n"
        "Якщо оформлюєте квиток — дочекайтесь кроку з телефоном "
        "або почніть з маршруту."
    )


def unexpected_error_message() -> str:
    return (
        "Сталася технічна помилка під час обробки запиту.\n"
        "Спробуйте ще раз або натисніть «Нова поїздка» / «Допомога»."
    )


def seat_not_understood_message(text: str | None = None) -> str:
    cleaned = " ".join((text or "").split())
    prefix = ""

    if cleaned:
        short = cleaned if len(cleaned) <= 60 else cleaned[:57] + "…"
        prefix = f"Не розпізнав номер місця в «{short}».\n"

    return (
        f"{prefix}"
        "Оберіть місце кнопкою під схемою або напишіть номер "
        "(«5», «місце 5», «п'ять»)."
    )


def car_not_understood_message(text: str | None = None) -> str:
    cleaned = " ".join((text or "").split())
    prefix = ""

    if cleaned:
        short = cleaned if len(cleaned) <= 60 else cleaned[:57] + "…"
        prefix = f"Не розпізнав тип вагона в «{short}».\n"

    return (
        f"{prefix}"
        "Натисніть Плацкарт / Купе / Люкс або напишіть тип текстом."
    )
