from app.trip_parser import extract_route


def test_forward_route():
    result = extract_route("Хочу квиток з Києва до Львова")
    assert result["departure"] == "Київ"
    assert result["destination"] == "Львів"


def test_reverse_route():
    result = extract_route("Мені потрібен квиток до Львова з Києва")
    assert result["departure"] == "Київ"
    assert result["destination"] == "Львів"


def test_zi_route():
    result = extract_route("Їду зі Львова до Києва")
    assert result["departure"] == "Львів"
    assert result["destination"] == "Київ"


def test_missing_route():
    result = extract_route("Хочу купити квиток")
    assert result["departure"] is None
    assert result["destination"] is None


def test_route_with_extra_preferences():
    result = extract_route(
        "З Одеси до Києва завтра ввечері, бюджет до 500 грн, купе"
    )
    assert result["departure"] == "Одеса"
    assert result["destination"] == "Київ"


def test_route_ignores_travel_verbs():
    result = extract_route("Хочу з Києва поїхати до Львова на завтра")
    assert result["departure"] == "Київ"
    assert result["destination"] == "Львів"


def test_dash_route():
    result = extract_route("Київ-Львів на завтра")
    assert result["departure"] == "Київ"
    assert result["destination"] == "Львів"


def test_two_cities_without_prepositions():
    result = extract_route("Хочу квиток Київ Львів завтра")
    assert result["departure"] == "Київ"
    assert result["destination"] == "Львів"


def test_to_from_pattern():
    result = extract_route("Їду в Харків з Києва")
    assert result["departure"] == "Київ"
    assert result["destination"] == "Харків"


def test_and_route_pattern():
    result = extract_route("Житомир та одеса")
    assert result["departure"] == "Житомир"
    assert result["destination"] == "Одеса"
    result = extract_route("Київ та львів")
    assert result["departure"] == "Київ"
    assert result["destination"] == "Львів"


def test_freeform_grandma_route_roles():
    result = extract_route(
        "прикольно було б катнути до бабусі у Львів, початкова точка Житомир"
    )
    assert result["departure"] == "Житомир"
    assert result["destination"] == "Львів"
    assert result["confident"] is True


def test_destination_only_clarification():
    result = extract_route("ні, я їду до Львова")
    assert result["departure"] is None
    assert result["destination"] == "Львів"


if __name__ == "__main__":
    test_forward_route()
    test_reverse_route()
    test_zi_route()
    test_missing_route()
    test_route_with_extra_preferences()
    test_route_ignores_travel_verbs()
    test_dash_route()
    test_two_cities_without_prepositions()
    test_to_from_pattern()
    test_and_route_pattern()
    print("Усі тести маршрутів пройшли!")
