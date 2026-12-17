from app.cities import normalize_city
from app.passenger_parser import extract_passengers
from app.preference_parser import conflicting_preferences
from app.time_parser import extract_time_mentions, time_mentions_conflict
from app.trip_request import TripRequest


def collect_contradictions(
    request: TripRequest | None = None,
    source_text: str | None = None,
) -> list[str]:
    issues: list[str] = []

    if request and request.departure and request.destination:
        if normalize_city(request.departure) == normalize_city(request.destination):
            issues.append("місто відправлення і місто призначення збігаються")

    if request and request.budget is not None and request.budget <= 0:
        issues.append("бюджет має бути більшим за нуль")

    if request and request.preferences:
        tags = [item.strip() for item in request.preferences.split(",") if item.strip()]
        issues.extend(conflicting_preferences(tags))

    if source_text:
        mentions = extract_time_mentions(source_text)

        if time_mentions_conflict(mentions):
            issues.append(
                "час відправлення суперечливий: " + ", ".join(dict.fromkeys(mentions))
            )

        counts = _passenger_counts(source_text)

        if len(counts) > 1:
            listed = ", ".join(str(count) for count in counts)
            issues.append(f"названо різну кількість пасажирів: {listed}")

    return list(dict.fromkeys(issues))


def _passenger_counts(text: str) -> list[int]:
    import re
    normalized = text.lower()
    counts: list[int] = []
    patterns = (
        r"(\d+)\s*(?:пасажир(?:а|ів)?|людин(?:а|и|ей)?|квит(?:ок|ки|ків))",
        r"нас\s+(\d+)",
    )

    for pattern in patterns:
        for match in re.finditer(pattern, normalized):
            value = int(match.group(1))

            if value not in counts:
                counts.append(value)

    single = extract_passengers(text, default=None)

    if single is not None and not counts:
        counts.append(single)

    return counts
