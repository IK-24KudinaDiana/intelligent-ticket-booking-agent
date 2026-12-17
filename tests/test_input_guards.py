from datetime import date, timedelta
from app.booking_state import STAGE_CHOOSE_CAR, STAGE_CHOOSE_SEAT, STAGE_CHOOSE_TRAIN, STAGE_COLLECT, DialogState, PassengerPick
from app.date_parser import inspect_date
from app.passenger_parser import inspect_passengers
from app.request_builder import build_trip_request
from app.services.dialog_manager import process_trip_request
from app.services.step_back import apply_step_back, is_back_request, plan_step_back
from app.text_normalize import is_noise_only, strip_decorative_dashes
from app.trip_request import TripRequest


def test_noise_dashes_ignored():
    assert is_noise_only("-")
    assert is_noise_only("— —")
    assert is_noise_only("...")
    assert is_noise_only("   ")
    assert not is_noise_only("Київ-Львів")
    assert strip_decorative_dashes(" — хочу квиток — ") == "хочу квиток"


def test_invalid_passengers_block_search():
    request = build_trip_request("З Києва до Львова на завтра на 1.5 пасажира")
    result = process_trip_request(request, source_text="З Києва до Львова на завтра на 1.5 пасажира")
    assert result["status"] == "invalid"
    assert "дробов" in result["message"].lower()


def test_invalid_date_block_search():
    text = "З Києва до Львова на 32.15.2026 на 2"
    request = build_trip_request(text)
    result = process_trip_request(request, source_text=text)
    assert result["status"] == "invalid"
    assert "некоректн" in result["message"].lower()


def test_past_date_is_accepted_for_empty_search():
    past = date.today() - timedelta(days=3)
    info = inspect_date(f"їду {past.strftime('%d.%m.%Y')}")
    assert info.error is None
    assert info.value == past
    request = TripRequest(
        departure="Київ",
        destination="Львів",
        departure_date=past,
        passengers=1,
    )
    result = process_trip_request(request)
    assert result["status"] == "complete"


def test_zero_and_too_many_passengers():
    assert inspect_passengers("нас 0").error
    assert inspect_passengers("11 пасажирів").error
    assert inspect_passengers("6 пасажирів").error
    assert "5" in inspect_passengers("6 пасажирів").error


def test_back_from_seat_to_car():
    state = DialogState(
        stage=STAGE_CHOOSE_SEAT,
        order_id=1,
        result_id=2,
        car_type="купе",
        car_price=500,
        seat=3,
        passenger_count=1,
    )
    state.ensure_passengers(1)
    state.passengers[0] = PassengerPick(car_type="купе", car_price=500, seat=3)
    plan = apply_step_back(state)
    assert plan.ok
    assert plan.action == "choose_car"
    assert state.stage == STAGE_CHOOSE_CAR
    assert state.seat is None


def test_back_from_train_to_collect():
    state = DialogState(stage=STAGE_CHOOSE_TRAIN, order_id=5)
    plan = apply_step_back(state)
    assert plan.ok
    assert plan.action == "collect"
    assert state.stage == STAGE_COLLECT
    assert state.order_id is None


def test_back_phrases():
    assert is_back_request("назад")
    assert is_back_request("⬅️ Назад")
    assert is_back_request("попередній крок")
    assert not is_back_request("повернути квиток")


def test_back_on_first_step_explains():
    plan = plan_step_back(DialogState(stage=STAGE_COLLECT))
    assert not plan.ok
    assert "перший крок" in plan.message.lower()


def test_valid_request_still_completes():
    text = "З Києва до Львова на завтра на 2"
    request = build_trip_request(text)
    result = process_trip_request(request, source_text=text)
    assert result["status"] == "complete"
