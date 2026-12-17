from app.passenger_parser import extract_passengers


def test_two_passengers():
    assert extract_passengers("Хочу 2 пасажири") == 2


def test_three_tickets():
    assert extract_passengers("Мені потрібно 3 квитки") == 3


def test_people():
    assert extract_passengers("Нас 4") == 4


def test_default():
    assert extract_passengers("Хочу квиток до Львова") == 1


def test_limit():
    assert extract_passengers("Хочу 15 пасажирів", default=None) is None
    from app.passenger_parser import inspect_passengers
    bad = inspect_passengers("Хочу 15 пасажирів")
    assert bad.error
    assert "15" in bad.error
    fraction = inspect_passengers("на 1.5 пасажира")
    assert fraction.error
    assert "дробов" in fraction.error.lower()


def test_missing_value_can_be_distinguished_from_default():
    assert extract_passengers("На завтра", default=None) is None


def test_na_two_at_end():
    assert extract_passengers(
        "Хочу квиток з Києва до Харків на завтра на 2"
    ) == 2


def test_na_two_not_confused_with_date():
    assert extract_passengers(
        "Хочу квиток на 15.12.2026",
        default=None,
    ) is None


def test_word_form_dvokh():
    assert extract_passengers("Квитки на двох на завтра") == 2


def test_dlya_three():
    assert extract_passengers("З Києва до Львова для 3") == 3


def test_collective_forms():
    assert extract_passengers("їдемо вдвох") == 2
    assert extract_passengers("квитки втрьох") == 3


def test_with_child():
    assert extract_passengers("квиток з дитиною", default=None) == 2


def test_number_after_relative_date():
    assert extract_passengers(
        "Хочу поїхати з Києва до Львова завтра 2",
        default=None,
    ) == 2


def test_passengers_word_before_number():
    assert extract_passengers("Пасажирів 4", default=None) == 4
    assert extract_passengers("пасажирів 5", default=None) == 5


def test_people_will_be_four():
    assert extract_passengers("людей буде чотири", default=None) == 4
    assert extract_passengers("нас четверо", default=None) == 4


def test_family_list_counts_as_passengers():
    assert extract_passengers("Я, тато, мама, сестра", default=None) == 4
    assert extract_passengers("я та мама і тато", default=None) == 3
