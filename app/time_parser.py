import re

_PERIODS = (
    ("ранок", ("вранці", "зранку", "ранком", "вранцішній", "ранковий")),
    ("день", ("вдень", "в обід", "після обіду", "денний")),
    ("вечір", ("ввечері", "вечором", "вечірній")),
    ("ніч", ("вночі", "нічний")),
)


def period_of_hour(hour: int) -> str:
    if 5 <= hour < 11:
        return "ранок"

    if 11 <= hour < 17:
        return "день"

    if 17 <= hour < 22:
        return "вечір"

    return "ніч"


def _clock(value: str) -> str:
    hour, minute = value.split(":")
    return f"{int(hour):02d}:{int(minute):02d}"


def extract_time_mentions(text: str) -> list[str]:
    normalized = text.lower().replace("’", "'")
    found: list[str] = []

    for label, words in _PERIODS:
        if any(word in normalized for word in words):
            found.append(label)

    for kind, pattern in (
        ("після", r"після\s+(\d{1,2}):(\d{2})"),
        ("до", r"до\s+(\d{1,2}):(\d{2})"),
        ("о", r"\bо\s+(\d{1,2}):(\d{2})"),
    ):
        for match in re.finditer(pattern, normalized):
            found.append(f"{kind} {_clock(match.group(1) + ':' + match.group(2))}")

    return found


def choose_time_preference(mentions: list[str]) -> str | None:
    unique = list(dict.fromkeys(mentions))

    if len(unique) != 1:
        return None

    return unique[0]


def time_mentions_conflict(mentions: list[str]) -> bool:
    unique = list(dict.fromkeys(mentions))

    if len(unique) <= 1:
        return False

    periods = [item for item in unique if item in {"ранок", "день", "вечір", "ніч"}]
    clocks = [item for item in unique if item not in {"ранок", "день", "вечір", "ніч"}]

    if len(periods) > 1 or len(clocks) > 1:
        return True

    if periods and clocks:
        clock = clocks[0]
        hour = int(clock.split()[-1].split(":")[0])
        return period_of_hour(hour) != periods[0]

    return False
