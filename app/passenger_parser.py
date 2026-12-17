from __future__ import annotations

import re

from dataclasses import dataclass

_WORD_NUMBERS = {
    "одного": 1,
    "один": 1,
    "одна": 1,
    "одну": 1,
    "двох": 2,
    "два": 2,
    "дві": 2,
    "двоє": 2,
    "трьох": 3,
    "три": 3,
    "троє": 3,
    "чотирьох": 4,
    "чотири": 4,
    "п'ятьох": 5,
    "п’ятьох": 5,
    "п'ять": 5,
    "п’ять": 5,
    "шестеро": 6,
    "шістьох": 6,
    "шість": 6,
    "сімох": 7,
    "сім": 7,
    "вісьмох": 8,
    "вісім": 8,
    "дев'ятьох": 9,
    "дев’ятьох": 9,
    "дев'ять": 9,
    "дев’ять": 9,
    "десятьох": 10,
    "десять": 10,
}
_COLLECTIVE = {
    "вдвох": 2,
    "вдвоє": 2,
    "вдвоем": 2,
    "втрох": 3,
    "втрьох": 3,
    "вчотирьох": 4,
    "четверо": 4,
    "п'ятеро": 5,
    "п’ятеро": 5,
}
_WORD_ALT = "|".join(re.escape(word) for word in sorted(_WORD_NUMBERS, key=len, reverse=True))
_COLLECTIVE_ALT = "|".join(re.escape(word) for word in sorted(_COLLECTIVE, key=len, reverse=True))
_MONTH_WORDS = (
    "січня|лютого|березня|квітня|травня|червня|"
    "липня|серпня|вересня|жовтня|листопада|грудня"
)
_PASSENGER_WORD = (
    r"(?:пасажир(?:а|ів)?|люд(?:ей|ина|ини)|людин(?:а|и|ей)?"
    r"|осіб(?:а|и)?|квит(?:ок|ки|ків))"
)
_COMPANION_TOKENS = {
    "я",
    "мене",
    "тато",
    "татко",
    "батько",
    "мама",
    "мати",
    "матір",
    "сестра",
    "брат",
    "дружина",
    "чоловік",
    "син",
    "дочка",
    "донька",
    "бабуся",
    "дідусь",
    "онук",
    "онука",
    "племінник",
    "племінниця",
    "чоловік",
    "жінка",
    "подруга",
    "друг",
    "колега",
}
MIN_PASSENGERS = 1
MAX_PASSENGERS = 5


@dataclass
class PassengerParseResult:
    value: int | None = None
    error: str | None = None
    mentioned: bool = False


def _range_error(raw: str) -> str:
    return (
        f"Кількість пасажирів «{raw}» неприпустима. "
        f"Вкажіть ціле число від {MIN_PASSENGERS} до {MAX_PASSENGERS}.\n"
        "Наприклад: на 2 пасажира або нас троє"
    )


def _fraction_error(raw: str) -> str:
    return (
        f"Кількість пасажирів не може бути дробовою («{raw}»). "
        f"Вкажіть ціле число від {MIN_PASSENGERS} до {MAX_PASSENGERS}."
    )


def _looks_like_date_fragment(raw: str, after: str) -> bool:
    if not re.fullmatch(r"\d{1,2}[.,]\d{1,2}", raw):
        return False

    if re.match(rf"^\s*{_PASSENGER_WORD}", after):
        return False

    if re.match(r"^\.\d{2,4}\b", after):
        return True

    if re.match(rf"^\s*(?:{_MONTH_WORDS})\b", after):
        return True

    left, right = re.split(r"[.,]", raw)
    day, month = int(left), int(right)

    if 1 <= day <= 31 and 1 <= month <= 12:
        return True

    return False


def _invalid_fraction(text: str) -> str | None:
    normalized = text
    patterns = (
        rf"(\d+[.,]\d+)\s*{_PASSENGER_WORD}",
        rf"{_PASSENGER_WORD}\s*(\d+[.,]\d+)",
        rf"(?:на|для|нас)\s+(\d+[.,]\d+)\b",
    )

    for pattern in patterns:
        match = re.search(pattern, normalized)

        if not match:
            continue

        raw = match.group(1)
        after = normalized[match.end() :]

        if _looks_like_date_fragment(raw, after):
            continue

        try:
            number = float(raw.replace(",", "."))
        except ValueError:
            continue

        if abs(number - int(number)) > 1e-9:
            return raw.replace(",", ".")

        if number < MIN_PASSENGERS or number > MAX_PASSENGERS:
            return str(int(number))

    return None


def _resolve_count(raw: str) -> tuple[int | None, str]:
    if raw.isdigit():
        return int(raw), raw

    if raw in _COLLECTIVE:
        return _COLLECTIVE[raw], raw

    if raw in _WORD_NUMBERS:
        return _WORD_NUMBERS[raw], raw

    return None, raw


def _count_people_list(text: str) -> PassengerParseResult | None:
    if not re.search(r",|\s+та\s+|\s+і\s+", text):
        return None

    from app.cities import extract_cities_ordered

    if extract_cities_ordered(text):
        return None

    parts = re.split(r"\s*,\s*|\s+та\s+|\s+і\s+", text)
    count = 0

    for part in parts:
        cleaned = re.sub(
            r"^(?:мій|моя|наш|наша|свій|своя)\s+",
            "",
            part.strip(" .!?;:"),
        )

        if not cleaned:
            continue

        head = cleaned.split()[0]

        if head not in _COMPANION_TOKENS:
            return None

        count += 1

    if count < 2:
        return None

    if count > MAX_PASSENGERS:
        return PassengerParseResult(
            mentioned=True,
            error=_range_error(str(count)),
        )

    return PassengerParseResult(value=count, mentioned=True)


def inspect_passengers(text: str) -> PassengerParseResult:
    normalized = (text or "").lower().replace("’", "'")
    bad_fraction = _invalid_fraction(normalized)

    if bad_fraction is not None:
        if "." in bad_fraction or "," in bad_fraction:
            return PassengerParseResult(
                mentioned=True,
                error=_fraction_error(bad_fraction),
            )

        return PassengerParseResult(
            mentioned=True,
            error=_range_error(bad_fraction),
        )

    patterns = [
        rf"(\d+)\s*{_PASSENGER_WORD}",
        rf"{_PASSENGER_WORD}\s+(\d+)",
        rf"{_PASSENGER_WORD}\s+({_WORD_ALT}|{_COLLECTIVE_ALT})\b",
        r"нас\s+(\d+)",
        rf"(?:на|для)\s+(\d{{1,2}})(?!\d)(?!\.\d)(?!\s+(?:{_MONTH_WORDS})\b)",
        rf"(?:на|для|нас)\s+({_WORD_ALT}|{_COLLECTIVE_ALT})\b",
        rf"({_WORD_ALT})\s*{_PASSENGER_WORD}",
        rf"(?:буде|будемо|їде|їдемо)\s+(\d+)\s*(?:{_PASSENGER_WORD})?",
        rf"(?:буде|будемо|їде|їдемо)\s+({_WORD_ALT}|{_COLLECTIVE_ALT})\b",
        rf"люд(?:ей|ина|ини)?\s+буде\s+(\d+|{_WORD_ALT}|{_COLLECTIVE_ALT})\b",
        rf"\b({_COLLECTIVE_ALT})\b",
        r"(?:сьогодні|завтра|післязавтра)\s+(\d{1,2})\b",
        rf"\b\d{{1,2}}(?:\.\d{{1,2}}(?:\.\d{{2,4}})?|\s+(?:{_MONTH_WORDS}))\s+(\d{{1,2}})\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, normalized)

        if not match:
            continue

        passengers, spoken = _resolve_count(match.group(1))

        if passengers is None:
            continue

        if not (MIN_PASSENGERS <= passengers <= MAX_PASSENGERS):
            return PassengerParseResult(
                mentioned=True,
                error=_range_error(spoken),
            )

        return PassengerParseResult(value=passengers, mentioned=True)

    if re.search(r"\bз\s+дитиною\b", normalized):
        return PassengerParseResult(value=2, mentioned=True)

    listed = _count_people_list(normalized)

    if listed is not None:
        return listed

    return PassengerParseResult()


def extract_passengers(text: str, default: int | None = 1) -> int | None:
    result = inspect_passengers(text)

    if result.error:
        return None

    if result.value is not None:
        return result.value

    return default
