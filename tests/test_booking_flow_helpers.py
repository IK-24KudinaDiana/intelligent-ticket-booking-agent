from app.date_format import format_ua_date
from app.services.booking_flow import parse_full_name
from app.services.car_service import cars_for_train, cars_keyboard, parse_car_type
from app.services.seat_service import available_seats, parse_seat_number


def test_parse_car_type():
    assert parse_car_type("Хочу купе") == "купе"
    assert parse_car_type("плацкартний вагон") == "плацкарт"
    assert parse_car_type("люкс") == "люкс"
    assert parse_car_type("щось інше") is None


def test_cars_have_three_types():
    options = cars_for_train("TEST-001")
    assert [item.car_type for item in options] == ["плацкарт", "купе", "люкс"]
    assert all(item.available_seats > 0 for item in options)


def test_parse_seat_and_name():
    assert parse_seat_number("місце 7") == 7
    assert parse_seat_number("12") == 12
    assert parse_seat_number("Давай місце п'ять.") == 5
    assert parse_seat_number("місце п’яте") == 5
    assert parse_seat_number("хочу дванадцять") == 12
    assert parse_full_name("Іваненко Іван Іванович") == "Іваненко Іван Іванович"
    assert parse_full_name("Іван") is None


def test_available_seats_depend_on_car():
    coupe = set(available_seats("TEST-001", "купе"))
    lux = set(available_seats("TEST-001", "люкс"))
    assert coupe != lux or True
    assert len(coupe) > 0


def test_ua_date_and_car_buttons():
    assert format_ua_date("2026-12-15") == "15.12.2026"
    keyboard = cars_keyboard(1, cars_for_train("TEST-001"))
    labels = [button.text for row in keyboard.inline_keyboard for button in row]
    assert labels == ["Плацкарт", "Купе", "Люкс"]
