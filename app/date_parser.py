from __future__ import annotations
import re
from dataclasses import dataclass
from datetime import date, timedelta

_MONTHS = {
    "січня": 1,
    "лютого": 2,
    "березня": 3,
    "квітня": 4,
    "травня": 5,
    "червня": 6,
    "липня": 7,
    "серпня": 8,
    "вересня": 9,
    "жовтня": 10,
    "листопада": 11,
    "грудня": 12,
}
_WEEKDAYS = {
    "понеділок": 0,
    "вівторок": 1,
    "середу": 2,
    "середа": 2,
    "четвер": 3,
    "п'ятницю": 4,
    "п’ятницю": 4,
    "п'ятниця": 4,
    "п’ятниця": 4,
    "суботу": 5,
    "субота": 5,
    "неділю": 6,
    "неділя": 6,
}


@dataclass
class DateParseResult:
    value: date | None = None
    error: str | None = None
    mentioned: bool = False


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _with_year_for_md(month: int, day: int, *, today: date) -> date | None:
    candidate = _safe_date(today.year, month, day)

    if candidate is None:
        return None

    if candidate < today:
        candidate = _safe_date(today.year + 1, month, day)

    return candidate


def _next_weekday(target: int, *, today: date) -> date:
    delta = (target - today.weekday()) % 7

    if delta == 0:
        delta = 7

    return today + timedelta(days=delta)


def _invalid_calendar_message(raw: str) -> str:
    return (
        f"Дата «{raw}» некоректна (такого дня не існує).\n"
        "Вкажіть дійсну дату, наприклад: 15.12.2026 або на завтра."
    )


def _find_invalid_numeric_date(normalized: str, *, today: date) -> str | None:
    patterns = (
        (r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", "dmy"),
        (r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", "dmy"),
        (r"\b(\d{1,2})\.(\d{1,2})\b(?!\.\d)", "dm"),
        (r"\b(\d{1,2})/(\d{1,2})\b(?!/\d)", "dm"),
    )

    for pattern, kind in patterns:
        for match in re.finditer(pattern, normalized):
            day = int(match.group(1))
            month = int(match.group(2))
            raw = match.group(0)

            if kind == "dmy":
                year = int(match.group(3))

                if _safe_date(year, month, day) is None:
                    return raw
            else:
                if not (1 <= month <= 12 and 1 <= day <= 31):
                    return raw

                if _with_year_for_md(month, day, today=today) is None:
                    return raw

    months_alt = "|".join(_MONTHS)

    for match in re.finditer(
        rf"\b(\d{{1,2}})\s+({months_alt})(?:\s+(\d{{4}}))?\b",
        normalized,
    ):
        day = int(match.group(1))
        month = _MONTHS[match.group(2)]
        year = int(match.group(3)) if match.group(3) else today.year

        if _safe_date(year, month, day) is None and not (
            match.group(3) is None and _with_year_for_md(month, day, today=today)
        ):
            return match.group(0)

    return None


def inspect_date(text: str, *, today: date | None = None) -> DateParseResult:
    normalized = (text or "").lower().replace("’", "'")
    today = today or date.today()
    invalid = _find_invalid_numeric_date(normalized, today=today)

    if invalid:
        return DateParseResult(mentioned=True, error=_invalid_calendar_message(invalid))

    value = extract_date(text, today=today)

    if value is None:
        for match in re.finditer(
            r"\b\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?\b",
            normalized,
        ):
            after = normalized[match.end() :]

            if re.match(r"^\s*(?:пасажир|людин|осіб|квит)", after):
                continue

            return DateParseResult(
                mentioned=True,
                error=(
                    "Не вдалося розпізнати дату. "
                    "Використайте формат ДД.ММ.РРРР, наприклад 15.12.2026, "
                    "або слова: сьогодні / завтра / післязавтра."
                ),
            )

        return DateParseResult()

    return DateParseResult(value=value, mentioned=True)


def extract_date(text: str, *, today: date | None = None) -> date | None:
    normalized = text.lower().replace("’", "'")
    today = today or date.today()

    if "післязавтра" in normalized:
        return today + timedelta(days=2)

    if "сьогодні" in normalized:
        return today

    if "завтра" in normalized:
        return today + timedelta(days=1)

    match = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", normalized)

    if match:
        day, month, year = map(int, match.groups())
        return _safe_date(year, month, day)

    match = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", normalized)

    if match:
        day, month, year = map(int, match.groups())
        return _safe_date(year, month, day)

    match = re.search(r"\b(\d{1,2})\.(\d{1,2})\b(?!\.\d)", normalized)

    if match:
        after = normalized[match.end() :]

        if not re.match(
            r"^\s*(?:пасажир|людин|осіб|квит)",
            after,
        ):
            day, month = map(int, match.groups())
            return _with_year_for_md(month, day, today=today)

    match = re.search(r"\b(\d{1,2})/(\d{1,2})\b(?!/\d)", normalized)

    if match:
        after = normalized[match.end() :]

        if not re.match(
            r"^\s*(?:пасажир|людин|осіб|квит)",
            after,
        ):
            day, month = map(int, match.groups())
            return _with_year_for_md(month, day, today=today)

    months_alt = "|".join(_MONTHS)
    match = re.search(
        rf"\b(\d{{1,2}})\s+({months_alt})(?:\s+(\d{{4}}))?\b",
        normalized,
    )

    if match:
        day = int(match.group(1))
        month = _MONTHS[match.group(2)]

        if match.group(3):
            return _safe_date(int(match.group(3)), month, day)

        return _with_year_for_md(month, day, today=today)

    for label, weekday in _WEEKDAYS.items():
        if re.search(rf"\b(?:у|в|на)\s+{re.escape(label)}\b", normalized):
            return _next_weekday(weekday, today=today)

    return None
