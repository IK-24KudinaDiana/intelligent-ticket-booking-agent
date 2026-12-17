from app.date_format import format_ua_date
from app.request_validator import get_missing_fields, validate_passengers_and_dates
from app.services.contradictions import collect_contradictions
from app.services.request_splitter import describe_new_parts, split_request


def process_trip_request(request, source_text: str | None = None):
    input_errors = validate_passengers_and_dates(request, source_text)

    if input_errors:
        return {
            "status": "invalid",
            "message": "\n".join(input_errors),
        }

    contradictions = collect_contradictions(request, source_text)

    if contradictions:
        details = "; ".join(contradictions)
        return {
            "status": "contradiction",
            "message": (
                "У запиті є суперечності: "
                f"{details}. Уточніть умови, будь ласка."
            ),
        }

    missing_fields = get_missing_fields(request)

    if missing_fields:
        field_names = {
            "departure": "місто відправлення",
            "destination": "місто призначення",
            "departure_date": "дату поїздки",
            "passengers": "кількість пасажирів",
        }
        missing_names = [
            field_names[field]
            for field in missing_fields
        ]
        message = (
            "Щоб продовжити, уточніть: "
            + ", ".join(missing_names)
            + ".\n"
            "Наприклад: з Києва до Львова на завтра на 2 пасажира"
        )

        if source_text:
            slots = split_request(source_text)

            if slots.parts:
                message = describe_new_parts(slots) + "\n\n" + message

        return {
            "status": "incomplete",
            "message": message,
        }

    return {
        "status": "complete",
        "message": (
            f"Параметри зібрано: {request.departure} → {request.destination}, "
            f"{format_ua_date(request.departure_date)}, "
            f"пасажирів: {request.passengers}. "
            "Шукаю рейси..."
        ),
    }
_CONFIRMATIONS = {
    "так",
    "так підтверджую",
    "підтверджую",
    "підтвердити",
    "підтверджено",
    "ок",
    "окей",
    "ok",
    "okay",
    "давай",
    "давайте",
    "берем",
    "беремо",
    "гаразд",
    "добре",
    "згоден",
    "згодна",
}


def _normalize_reply(text: str) -> str:
    value = text.lower().strip().replace("ё", "е").replace("’", "'")
    return value.strip(" !.?,;:")


def is_confirmation(text):
    return _normalize_reply(text) in _CONFIRMATIONS


def is_cancellation(text):
    return _normalize_reply(text) in {
        "ні",
        "скасувати",
        "відміна",
        "відміни",
        "відхилити",
    }
