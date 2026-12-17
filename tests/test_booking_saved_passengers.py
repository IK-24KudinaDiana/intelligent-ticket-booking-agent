from app.database import ensure_saved_passenger, find_saved_passenger_by_name, get_client, list_saved_passengers, save_client, save_saved_passenger, update_saved_passenger_phone
from app.services.passengers_book import booking_name_contacts, is_known_saved_name, normalize_person_name


def test_normalize_and_known_names():
    user_id = 9101
    save_client(user_id, "Іваненко Іван Іванович", "+380501111111")
    save_saved_passenger(
        user_id,
        "Петренко Олена",
        phone="+380671112233",
    )
    assert normalize_person_name("  Петренко   Олена ") == "петренко олена"
    assert is_known_saved_name(user_id, "петренко олена")
    assert is_known_saved_name(user_id, "Іваненко Іван Іванович")
    assert not is_known_saved_name(user_id, "Новий Пасажир Тест")


def test_booking_name_contacts_include_self_and_companions():
    user_id = 9102
    save_client(user_id, "Іваненко Іван", "+380501111111")
    pid = save_saved_passenger(user_id, "Коваленко Тарас", "Студент", "+38067")
    contacts = booking_name_contacts(user_id)
    assert ("self", "👤 Іваненко Іван") in contacts
    assert (str(pid), "Коваленко Тарас · Студент") in contacts


def test_ensure_saved_passenger_adds_and_updates_phone():
    user_id = 9103
    first = ensure_saved_passenger(user_id, "Новий Тест Тестович", phone="+380501234567")
    assert find_saved_passenger_by_name(user_id, "новий тест тестович")[0] == first
    again = ensure_saved_passenger(user_id, "Новий Тест Тестович", phone="+380509999999")
    assert again == first
    row = find_saved_passenger_by_name(user_id, "Новий Тест Тестович")
    assert row[3] == "+380501234567"
    update_saved_passenger_phone(user_id, first, "+380509999999")
    assert list_saved_passengers(user_id)[0][3] == "+380509999999"
    assert get_client(user_id) is None


def test_self_not_duplicated_in_companions_and_contacts():
    user_id = 9104
    save_client(user_id, "Кудіна Діана Денисівна", "+380681111111")
    save_saved_passenger(
        user_id,
        "Кудіна Діана Денисівна",
        "Студент",
        phone="+380681111111",
    )
    save_saved_passenger(
        user_id,
        "Баснарьов Кирило Олександрович",
        "Студент",
        phone="+380671112233",
    )
    from app.services.passengers_book import booking_name_contacts, companions_excluding_self
    companions = companions_excluding_self(user_id)
    assert len(companions) == 1
    assert companions[0][1] == "Баснарьов Кирило Олександрович"
    contacts = booking_name_contacts(user_id)
    labels = [item[1] for item in contacts]
    assert labels.count("👤 Кудіна Діана Денисівна") == 1
    assert not any(item.startswith("Кудіна Діана") for item in labels if not item.startswith("👤"))


def test_boarding_pass_wraps_long_name(tmp_path):
    from app.services.ticket_service import _wrap_text, render_boarding_pass
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (100, 100), "white")
    draw = ImageDraw.Draw(image)
    from app.services.ticket_service import _load_font
    font = _load_font(36, bold=True)
    lines = _wrap_text(
        draw,
        "Баснарьов Кирило Олександрович",
        font,
        max_width=380,
    )
    assert len(lines) >= 2
    png = render_boarding_pass(
        full_name="Баснарьов Кирило Олександрович",
        train_number="TEST-004",
        departure="Києва",
        destination="Львова",
        travel_date="10.12.2026",
        departure_time="06:10",
        arrival_time="11:40",
        duration="5 год 30 хв",
        car_type="плацкарт",
        seat=4,
        ticket_code="RM-TEST",
        payload="test",
    )
    assert png.startswith(b"\x89PNG")
