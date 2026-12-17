from datetime import date, timedelta
from app.date_parser import extract_date


def test_tomorrow():
    assert extract_date("Хочу квиток на завтра") == date.today() + timedelta(days=1)


def test_day_after_tomorrow():
    assert extract_date("На післязавтра") == date.today() + timedelta(days=2)


def test_today():
    assert extract_date("Їду сьогодні") == date.today()


def test_explicit_date():
    assert extract_date("Поїздка 15.12.2026") == date(2026, 12, 15)


def test_date_without_year():
    today = date(2026, 12, 9)
    assert extract_date("на 20.12", today=today) == date(2026, 12, 20)
    assert extract_date("на 05.01", today=today) == date(2027, 1, 5)


def test_month_word():
    today = date(2026, 12, 9)
    assert extract_date("на 15 грудня", today=today) == date(2026, 12, 15)
    assert extract_date("на 3 січня 2027", today=today) == date(2027, 1, 3)


def test_weekday():
    today = date(2026, 12, 9)
    assert extract_date("у суботу", today=today) == date(2026, 12, 12)
    assert extract_date("в понеділок", today=today) == date(2026, 12, 14)


def test_invalid_date():
    assert extract_date("Поїздка 32.15.2026") is None


def test_missing_date():
    assert extract_date("Хочу квиток до Львова") is None


if __name__ == "__main__":
    test_tomorrow()
    test_day_after_tomorrow()
    test_today()
    test_explicit_date()
    test_date_without_year()
    test_month_word()
    test_weekday()
    test_invalid_date()
    test_missing_date()
    print("Усі тести дати пройшли!")
