from app.preference_parser import PLACE_TYPES


def demo_occupied_seats(train_number: str, car_type: str = "купе") -> set[int]:
    seed = sum(ord(char) for char in f"{train_number}:{car_type}")
    return {number for number in range(1, 17) if (seed + number) % 5 == 0}


def held_seats(train_number: str, car_type: str = "купе") -> set[int]:
    from app.database import get_booked_seats, get_dialog_held_seats
    return get_booked_seats(train_number, car_type) | get_dialog_held_seats(
        train_number,
        car_type,
    )


def occupied_seats(train_number: str, car_type: str = "купе") -> set[int]:
    return demo_occupied_seats(train_number, car_type) | held_seats(
        train_number,
        car_type,
    )


def available_seats(
    train_number: str,
    car_type: str = "купе",
    exclude: set[int] | None = None,
) -> list[int]:
    occupied = occupied_seats(train_number, car_type) | (exclude or set())
    return [number for number in range(1, 17) if number not in occupied]


def seat_label(number: int) -> str:
    position = (number - 1) % 4
    level = "нижнє" if position in (0, 1) else "верхнє"
    side = "вікно" if position in (0, 3) else "прохід"
    return f"{number} ({level}, {side})"


def suggest_seats(
    train_number: str,
    passengers: int,
    preferences: list[str],
    car_type: str = "купе",
) -> list[int]:
    def sort_key(number: int) -> tuple[int, int]:
        score = 0
        position = (number - 1) % 4

        if "біля вікна" in preferences and position in (0, 3):
            score += 2

        if "біля проходу" in preferences and position in (1, 2):
            score += 2

        if "нижнє місце" in preferences and position in (0, 1):
            score += 2

        if "верхнє місце" in preferences and position in (2, 3):
            score += 2

        return (-score, number)
    seats = sorted(available_seats(train_number, car_type), key=sort_key)
    return seats[: max(passengers, 0)]


def preference_tags(preferences: str | None) -> list[str]:
    tags = [item.strip() for item in (preferences or "").split(",") if item.strip()]
    return [item for item in tags if item in PLACE_TYPES]


def format_seat_map(
    train_number: str,
    suggested: list[int] | None = None,
    car_type: str = "купе",
) -> str:
    suggested = suggested or []
    occupied = occupied_seats(train_number, car_type)
    lines = [f"Вагон «{car_type}». Оберіть одне вільне місце:"]

    for start in (1, 5, 9, 13):
        row = []

        for number in range(start, start + 4):
            if number in occupied:
                mark = "✖"
            elif number in suggested:
                mark = "★"
            else:
                mark = "○"

            row.append(f"{mark}{number}")

        lines.append("  ".join(row))

    return "\n".join(lines)
_SEAT_WORDS = {
    "один": 1,
    "одна": 1,
    "одне": 1,
    "перше": 1,
    "перший": 1,
    "два": 2,
    "дві": 2,
    "друге": 2,
    "другий": 2,
    "три": 3,
    "третє": 3,
    "третій": 3,
    "чотири": 4,
    "четверте": 4,
    "четвертий": 4,
    "п'ять": 5,
    "п'яте": 5,
    "п'ятий": 5,
    "шість": 6,
    "шосте": 6,
    "шостий": 6,
    "сім": 7,
    "сьоме": 7,
    "сьомий": 7,
    "вісім": 8,
    "восьме": 8,
    "восьмий": 8,
    "дев'ять": 9,
    "дев'яте": 9,
    "дев'ятий": 9,
    "десять": 10,
    "десяте": 10,
    "десятий": 10,
    "одинадцять": 11,
    "одинадцяте": 11,
    "одинадцятий": 11,
    "дванадцять": 12,
    "дванадцяте": 12,
    "дванадцятий": 12,
    "тринадцять": 13,
    "тринадцяте": 13,
    "тринадцятий": 13,
    "чотирнадцять": 14,
    "чотирнадцяте": 14,
    "чотирнадцятий": 14,
    "п'ятнадцять": 15,
    "п'ятнадцяте": 15,
    "п'ятнадцятий": 15,
    "шістнадцять": 16,
    "шістнадцяте": 16,
    "шістнадцятий": 16,
}


def parse_seat_number(text: str) -> int | None:
    import re
    normalized = (text or "").lower().replace("’", "'").replace("`", "'")
    match = re.search(r"(?:місце\s*)?(\d{1,2})\b", normalized)

    if match:
        value = int(match.group(1))
        return value if 1 <= value <= 16 else None

    words = "|".join(re.escape(word) for word in sorted(_SEAT_WORDS, key=len, reverse=True))
    match = re.search(rf"(?:місце\s+)?({words})\b", normalized)

    if not match:
        return None

    return _SEAT_WORDS.get(match.group(1))


def parse_phone(text: str) -> str | None:
    import re
    digits = re.sub(r"\D", "", text or "")

    if digits.startswith("380") and len(digits) == 12:
        return f"+{digits}"

    if digits.startswith("0") and len(digits) == 10:
        return f"+38{digits}"

    if len(digits) == 9:
        return f"+380{digits}"

    return None


def phone_error_message(text: str | None = None) -> str:
    import re
    digits = re.sub(r"\D", "", text or "")

    if not digits:
        reason = "У повідомленні немає цифр номера."
    elif len(digits) < 9:
        reason = (
            f"Номер закороткий ({len(digits)} цифр). "
            "Потрібно 9–12 цифр українського номера."
        )
    elif len(digits) > 12:
        reason = (
            f"Номер задовгий ({len(digits)} цифр). "
            "Очікую формат +380XXXXXXXXX."
        )
    elif digits.startswith("380") and len(digits) != 12:
        reason = (
            "Номер з кодом 380 має містити рівно 12 цифр "
            "(380 + 9 цифр)."
        )
    elif digits.startswith("0") and len(digits) != 10:
        reason = (
            "Номер, що починається з 0, має містити рівно 10 цифр "
            "(0XXXXXXXXX)."
        )
    else:
        reason = (
            "Не розпізнав український номер. "
            "Підтримуються формати +380…, 0… або 9 цифр без коду."
        )

    return (
        f"{reason}\n"
        "Спробуйте ще раз або поділіться контактом.\n"
        "Приклад: +380501234567"
    )
