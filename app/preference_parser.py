import re

_ORDERED_PATTERNS = (
    ("біля вікна", r"біля вікна|у вікна"),
    ("біля проходу", r"біля проходу|у проходу"),
    ("нижнє місце", r"нижн(?:є|е|і)\s+місц"),
    ("верхнє місце", r"верхн(?:є|е|і)\s+місц"),
    ("дешевше", r"найдешевш|дешевш"),
    ("швидше", r"найшвидш|швидш|якомога швидше"),
    ("люкс", r"\bлюкс\b"),
    ("плацкарт", r"плацкарт"),
    ("купе", r"\bкупе\b"),
    ("св", r"\bсв\b"),
)
CAR_TYPES = {"купе", "плацкарт", "люкс", "св"}
PLACE_TYPES = {"нижнє місце", "верхнє місце", "біля вікна", "біля проходу"}


def extract_preferences(text: str) -> tuple[list[str], bool]:
    normalized = text.lower().replace("’", "'")

    if "без побажань" in normalized:
        return [], True

    found: list[str] = []

    for label, pattern in _ORDERED_PATTERNS:
        if re.search(pattern, normalized):
            found.append(label)

    return found, bool(found)


def conflicting_preferences(preferences: list[str]) -> list[str]:
    issues: list[str] = []
    cars = [item for item in preferences if item in CAR_TYPES]

    if len(cars) > 1:
        issues.append("одночасно вказано різні типи вагона: " + " і ".join(cars))

    if "нижнє місце" in preferences and "верхнє місце" in preferences:
        issues.append("одночасно потрібні нижнє і верхнє місце")

    if "біля вікна" in preferences and "біля проходу" in preferences:
        issues.append("одночасно потрібні місце біля вікна і біля проходу")

    if "дешевше" in preferences and ("люкс" in preferences or "св" in preferences):
        issues.append("найдешевший квиток суперечить вагону люкс або СВ")

    return issues


def merge_preferences(current: str | None, new_items: list[str]) -> str | None:
    stored = [item.strip() for item in (current or "").split(",") if item.strip()]

    if any(item in CAR_TYPES for item in new_items):
        stored = [item for item in stored if item not in CAR_TYPES]

    if any(item in {"нижнє місце", "верхнє місце"} for item in new_items):
        stored = [item for item in stored if item not in {"нижнє місце", "верхнє місце"}]

    if any(item in {"біля вікна", "біля проходу"} for item in new_items):
        stored = [item for item in stored if item not in {"біля вікна", "біля проходу"}]

    if any(item in {"дешевше", "швидше"} for item in new_items):
        stored = [item for item in stored if item not in {"дешевше", "швидше"}]

    for item in new_items:
        if item not in stored:
            stored.append(item)

    return ", ".join(stored) if stored else None
