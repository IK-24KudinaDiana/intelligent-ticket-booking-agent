import re

from app.cities import display_city, extract_cities_ordered, find_city_in_text, normalize_city

_STOP_TOKENS = {
    "на",
    "завтра",
    "сьогодні",
    "післязавтра",
    "вранці",
    "зранку",
    "ранком",
    "вдень",
    "ввечері",
    "вечором",
    "вночі",
    "після",
    "до",
    "о",
    "бюджет",
    "бюджету",
    "нас",
    "купе",
    "плацкарт",
    "люкс",
    "св",
    "дешевше",
    "швидше",
    "найдешевший",
    "найшвидший",
    "якомога",
    "не",
    "без",
    "поїхати",
    "поїхали",
    "поїду",
    "їхати",
    "їду",
    "хочу",
    "треба",
    "потрібно",
    "квиток",
    "квитки",
    "квитків",
    "маршрут",
    "потяг",
    "поїзд",
    "людей",
    "людини",
    "пасажирів",
    "пасажири",
    "осіб",
}


def _clean_city(value: str) -> str | None:
    known = find_city_in_text(value)

    if known:
        return known

    tokens = []

    for token in value.replace(",", " ").replace(";", " ").split():
        lowered = token.lower().strip(".,!?")

        if not lowered:
            continue

        if lowered in _STOP_TOKENS:
            break

        if re.fullmatch(r"\d{1,2}\.\d{1,2}(?:\.\d{2,4})?", lowered):
            break

        if re.fullmatch(r"\d+(?:[.,]\d+)?", lowered):
            break

        tokens.append(token.strip(".,!?"))

    if not tokens:
        return None

    raw = " ".join(tokens)
    return display_city(raw) or (raw[:1].upper() + raw[1:] if raw else None)


def _role_tagged_route(text: str) -> tuple[str | None, str | None]:
    departure: str | None = None
    destination: str | None = None
    start_match = re.search(
        r"(?:початков\w*\s+точк\w*|відправл\w*|виїзд(?:жаю|ити)?\s+з|"
        r"стартую\s+з|їду\s+з)\s*:?\s*(?:з|із|зі)?\s*"
        r"([а-яіїєґ'’\-]+)",
        text,
    )

    if start_match:
        city = find_city_in_text(start_match.group(1))

        if city:
            departure = city

    for match in re.finditer(r"\b(?:у|в)\s+([а-яіїєґ'’\-]+)", text):
        city = find_city_in_text(match.group(1))

        if city:
            destination = city

    for match in re.finditer(r"\bдо\s+([а-яіїєґ'’\-]+)", text):
        city = find_city_in_text(match.group(1))

        if city:
            destination = city

    return departure, destination


def extract_route(text: str) -> dict:
    text = text.lower().strip().replace("’", "'")
    departure: str | None = None
    destination: str | None = None
    confident = False
    pattern_forward = (
        r"\b(?:з|із|зі)\s+(.+?)\s+до\s+(.+?)(?:\s+на\s+|$|,)"
    )
    pattern_reverse = (
        r"\bдо\s+(.+?)\s+(?:з|із|зі)\s+(.+?)(?:\s+на\s+|$|,)"
    )
    pattern_dash = (
        r"(?<!\w)([а-яіїєґ'’\-]+(?:\s+[а-яіїєґ'’\-]+)?)\s*[-–—]\s*"
        r"([а-яіїєґ'’\-]+(?:\s+[а-яіїєґ'’\-]+)?)(?!\w)"
    )
    pattern_and = (
        r"(?<!\w)([а-яіїєґ'’\-]+(?:\s+[а-яіїєґ'’\-]+)?)\s+"
        r"(?:та|і|й)\s+"
        r"([а-яіїєґ'’\-]+(?:\s+[а-яіїєґ'’\-]+)?)(?!\w)"
    )
    pattern_to_from = (
        r"\b(?:в|у)\s+(.+?)\s+(?:з|із|зі)\s+(.+?)(?:\s+на\s+|$|,)"
    )
    pattern_on = (
        r"\b(?:з|із|зі)\s+(.+?)\s+на\s+(.+?)(?:\s+на\s+|$|[,.])"
    )
    match = re.search(pattern_forward, text)

    if match:
        departure = _clean_city(match.group(1))
        destination = _clean_city(match.group(2))

        if departure and destination:
            confident = True
    else:
        on_match = re.search(pattern_on, text)

        if on_match:
            departure_candidate = _clean_city(on_match.group(1))
            destination_candidate = _clean_city(on_match.group(2))

            if departure_candidate and destination_candidate:
                departure = departure_candidate
                destination = destination_candidate
                confident = True

        if not departure or not destination:
            match = re.search(pattern_reverse, text)

            if match:
                destination = _clean_city(match.group(1))
                departure = _clean_city(match.group(2))

                if departure and destination:
                    confident = True
            else:
                match = re.search(pattern_to_from, text)

                if match:
                    destination = _clean_city(match.group(1))
                    departure = _clean_city(match.group(2))

                    if departure and destination:
                        confident = True
                else:
                    match = re.search(pattern_dash, text)

                    if match:
                        departure = _clean_city(match.group(1))
                        destination = _clean_city(match.group(2))

                        if departure and destination:
                            confident = True
                    else:
                        match = re.search(pattern_and, text)

                        if match:
                            left = _clean_city(match.group(1))
                            right = _clean_city(match.group(2))

                            if left and right:
                                departure = left
                                destination = right
                                confident = True

    if not departure or not destination:
        role_dep, role_dest = _role_tagged_route(text)

        if role_dep and not departure:
            departure = role_dep

        if role_dest and not destination:
            destination = role_dest

        if departure and destination and (role_dep or role_dest):
            confident = True

    if not departure or not destination:
        cities = extract_cities_ordered(text)

        if len(cities) >= 2:
            departure = departure or cities[0]
            destination = destination or cities[1]
            confident = False
        elif len(cities) == 1:
            only = cities[0]

            if departure and not destination:
                if normalize_city(only) != normalize_city(departure):
                    destination = only
            elif destination and not departure:
                if normalize_city(only) != normalize_city(destination):
                    departure = only

    if not destination:
        role_dep, role_dest = _role_tagged_route(text)

        if role_dest:
            destination = role_dest

        if role_dep and not departure:
            departure = role_dep

    return {
        "departure": departure,
        "destination": destination,
        "confident": bool(departure and destination and confident),
    }
