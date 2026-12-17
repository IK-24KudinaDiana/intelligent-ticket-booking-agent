from __future__ import annotations
from datetime import date, datetime


def format_ua_date(value: date | datetime | str | None) -> str:
    if value is None:
        return "—"

    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y")

    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")

    text = str(value).strip()

    if not text:
        return "—"

    try:
        return date.fromisoformat(text[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return text


def format_reservation_deadline(expires_at: str | None) -> str | None:
    if not expires_at:
        return None

    try:
        return datetime.fromisoformat(expires_at).strftime("%H:%M:%S")
    except ValueError:
        return expires_at


def order_status_text(status: str, expires_at: str | None = None) -> str:
    if status == "reserved":
        clock = format_reservation_deadline(expires_at)

        if clock:
            return f"Резерв до {clock}"

        return "Резерв"

    labels = {
        "searching": "Пошук",
        "paid": "Оплачено",
        "cancelled": "Скасовано",
        "expired": "Прострочено",
    }
    return labels.get(status, status)
