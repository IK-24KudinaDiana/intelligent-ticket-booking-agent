from __future__ import annotations

import re

CITY_ALIASES: dict[str, str] = {
    "київ": "київ",
    "києва": "київ",
    "києві": "київ",
    "києвом": "київ",
    "киев": "київ",
    "киева": "київ",
    "львів": "львів",
    "львова": "львів",
    "львові": "львів",
    "львовом": "львів",
    "львов": "львів",
    "одеса": "одеса",
    "одеси": "одеса",
    "одесу": "одеса",
    "одесі": "одеса",
    "одессой": "одеса",
    "одесса": "одеса",
    "харків": "харків",
    "харкова": "харків",
    "харкові": "харків",
    "харковом": "харків",
    "харьков": "харків",
    "дніпро": "дніпро",
    "дніпра": "дніпро",
    "дніпрі": "дніпро",
    "дніпром": "дніпро",
    "днепр": "дніпро",
    "полтава": "полтава",
    "полтави": "полтава",
    "полтаву": "полтава",
    "полтаві": "полтава",
    "вінниця": "вінниця",
    "вінниці": "вінниця",
    "вінницю": "вінниця",
    "вінницею": "вінниця",
    "ужгород": "ужгород",
    "ужгорода": "ужгород",
    "ужгороді": "ужгород",
    "чернівці": "чернівці",
    "чернівців": "чернівці",
    "чернівцях": "чернівці",
    "запоріжжя": "запоріжжя",
    "запорожье": "запоріжжя",
    "івано-франківськ": "івано-франківськ",
    "івано-франківська": "івано-франківськ",
    "іванофранківськ": "івано-франківськ",
    "тернопіль": "тернопіль",
    "тернополя": "тернопіль",
    "тернополі": "тернопіль",
    "луцьк": "луцьк",
    "луцька": "луцьк",
    "луцьку": "луцьк",
    "рівне": "рівне",
    "рівного": "рівне",
    "рівному": "рівне",
    "хмельницький": "хмельницький",
    "хмельницького": "хмельницький",
    "хмельницькому": "хмельницький",
    "черкаси": "черкаси",
    "черкас": "черкаси",
    "черкасах": "черкаси",
    "суми": "суми",
    "сум": "суми",
    "сумах": "суми",
    "миколаїв": "миколаїв",
    "миколаєва": "миколаїв",
    "миколаєві": "миколаїв",
    "херсон": "херсон",
    "херсона": "херсон",
    "херсоні": "херсон",
    "кривий ріг": "кривий ріг",
    "кривого рогу": "кривий ріг",
    "кривому розі": "кривий ріг",
    "житомир": "житомир",
    "житомира": "житомир",
    "житомирі": "житомир",
    "житомиром": "житомир",
    "чернігів": "чернігів",
    "чернігова": "чернігів",
    "чернігові": "чернігів",
    "черніговом": "чернігів",
}
CITY_DISPLAY: dict[str, str] = {
    "київ": "Київ",
    "львів": "Львів",
    "одеса": "Одеса",
    "харків": "Харків",
    "дніпро": "Дніпро",
    "полтава": "Полтава",
    "вінниця": "Вінниця",
    "ужгород": "Ужгород",
    "чернівці": "Чернівці",
    "запоріжжя": "Запоріжжя",
    "івано-франківськ": "Івано-Франківськ",
    "тернопіль": "Тернопіль",
    "луцьк": "Луцьк",
    "рівне": "Рівне",
    "хмельницький": "Хмельницький",
    "черкаси": "Черкаси",
    "суми": "Суми",
    "миколаїв": "Миколаїв",
    "херсон": "Херсон",
    "кривий ріг": "Кривий Ріг",
    "житомир": "Житомир",
    "чернігів": "Чернігів",
}
_ALIAS_KEYS = sorted(CITY_ALIASES.keys(), key=len, reverse=True)


def normalize_city(name: str | None) -> str | None:
    if not name:
        return None

    value = name.lower().strip().replace("’", "'")
    value = re.sub(r"\s+", " ", value)
    return CITY_ALIASES.get(value, value)


def display_city(name: str | None) -> str | None:
    if not name:
        return None

    key = normalize_city(name)

    if key in CITY_DISPLAY:
        return CITY_DISPLAY[key]

    cleaned = " ".join(str(name).split())
    return cleaned[:1].upper() + cleaned[1:] if cleaned else None


def find_city_in_text(fragment: str) -> str | None:
    if not fragment:
        return None

    lowered = fragment.lower().replace("’", "'")
    lowered = re.sub(r"[,;!?]+", " ", lowered)
    lowered = re.sub(r"\s+", " ", lowered).strip()

    for alias in _ALIAS_KEYS:
        pattern = rf"(?<!\w){re.escape(alias)}(?!\w)"

        if re.search(pattern, lowered):
            return display_city(alias)

    return None


def extract_cities_ordered(text: str) -> list[str]:
    if not text:
        return []

    lowered = text.lower().replace("’", "'")
    lowered = re.sub(r"[,;!?]+", " ", lowered)
    matches: list[tuple[int, str]] = []

    for alias in _ALIAS_KEYS:
        pattern = rf"(?<!\w){re.escape(alias)}(?!\w)"

        for match in re.finditer(pattern, lowered):
            matches.append((match.start(), display_city(alias) or alias))

    matches.sort(key=lambda item: item[0])
    seen_spans: list[tuple[int, int]] = []
    result: list[str] = []

    for start, label in matches:
        end = start + len(label)

        if any(not (end <= s or start >= e) for s, e in seen_spans):
            continue

        if result and normalize_city(result[-1]) == normalize_city(label):
            continue

        seen_spans.append((start, end))
        result.append(label)

    return result
