from datetime import date, timedelta
from app.booking_state import STAGE_AWAIT_NAME, STAGE_AWAIT_PHONE, STAGE_CHOOSE_SEAT, STAGE_CONFIRM, DialogState, PassengerPick, load_state
from app.database import get_order_with_train, save_client, save_saved_passenger
from app.request_builder import build_trip_request
from app.services.booking_flow import advance_to_open_passenger
from app.services.dialog_manager import process_trip_request
from app.services.express_booking import combine_express_intent, parse_express_intent, prepare_express_booking, recall_express_intent, remember_express_intent
from app.services.llm_client import LLMClient
from app.services.ranking import rank_trains
from app.services.train_search import TrainSearchService
from app.services.mock_train_provider import MockTrainProvider
from app.conversation_state import update_trip_request
from app.services.seat_service import available_seats as real_available_seats, demo_occupied_seats
from app.trip_parser import extract_route

PHRASE = (
    "хочу білетик з КИєва на Львів завтра на 2 пасажирів. "
    "обери будь ласка рекомендований рейс тест 004 плацкарт "
    "будь яке місце на мене"
)


def test_voice_phrase_parses_route_and_express_intent():
    route = extract_route(PHRASE)
    assert route["departure"] == "Київ"
    assert route["destination"] == "Львів"
    request = build_trip_request(PHRASE)
    assert request.departure == "Київ"
    assert request.destination == "Львів"
    assert request.departure_date == date.today() + timedelta(days=1)
    assert request.passengers == 2
    result = process_trip_request(request, source_text=PHRASE)
    assert result["status"] == "complete"
    intent = parse_express_intent(PHRASE)
    assert intent.can_skip
    assert intent.train_query == "004"
    assert intent.use_recommended
    assert intent.car_type == "плацкарт"
    assert intent.any_seat
    assert intent.for_self
    assert intent.seat_number is None


def test_plain_route_does_not_skip_to_confirmation():
    intent = parse_express_intent("Хочу квиток з Києва до Львова на завтра на 2")
    assert not intent.can_skip


def test_passenger_count_is_not_seat_number():
    for phrase in (
        "Пасажирів 4",
        "людей буде чотири",
        "пасажирів 5",
    ):
        intent = parse_express_intent(phrase)
        assert intent.seat_number is None, phrase
        assert not intent.can_skip


def test_express_with_saved_people_opens_data_check():
    user_id = 9101
    save_client(user_id, "Коваленко Олена Іванівна", "+380501112233")
    save_saved_passenger(
        user_id,
        "Петренко Ігор Сергійович",
        phone="+380671112233",
    )
    request = build_trip_request(PHRASE)
    intent = parse_express_intent(PHRASE)
    plan = prepare_express_booking(user_id, request, intent)
    assert plan.status == "confirm"
    assert plan.train_number == "TEST-004"
    state = load_state(user_id)
    assert state.stage == STAGE_CONFIRM
    assert state.passenger_count == 2
    assert [item.car_type for item in state.passengers] == ["плацкарт", "плацкарт"]
    assert all(item.seat is not None for item in state.passengers)
    assert state.passengers[0].seat != state.passengers[1].seat
    assert state.passengers[0].full_name == "Коваленко Олена Іванівна"
    assert state.passengers[0].phone == "+380501112233"
    assert state.passengers[1].full_name == "Петренко Ігор Сергійович"
    details = get_order_with_train(user_id, state.order_id)
    assert details is not None
    assert details.train_number == "TEST-004"
    assert state.all_seats_ready()
    assert state.all_contacts_ready()


def test_express_without_profiles_still_assigns_seats_and_asks_name():
    user_id = 9102
    request = build_trip_request(PHRASE)
    plan = prepare_express_booking(user_id, request, parse_express_intent(PHRASE))
    assert plan.status == "contacts"
    state = load_state(user_id)
    assert state.stage == STAGE_AWAIT_NAME
    assert state.all_seats_ready()
    assert not state.all_contacts_ready()
    assert state.passengers[0].car_type == "плацкарт"
    assert state.passengers[1].seat is not None


def test_unknown_train_does_not_create_confirmation():
    user_id = 9103
    request = build_trip_request("З Києва до Львова завтра на 1")
    intent = parse_express_intent(
        "обери рейс тест 999 плацкарт будь-яке місце"
    )
    plan = prepare_express_booking(user_id, request, intent)
    assert plan.status == "missing_train"
    assert load_state(user_id).order_id is None


def test_taken_seat_keeps_car_and_opens_seat_map():
    user_id = 9104
    occupied = sorted(demo_occupied_seats("TEST-004", "плацкарт"))
    assert occupied, "у демо має бути хоча б одне зайняте місце"
    taken = occupied[0]
    phrase = (
        f"з Києва до Львова завтра на 1, рейс тест 004 "
        f"плацкарт місце {taken}"
    )
    request = build_trip_request(phrase)
    intent = parse_express_intent(phrase)
    assert intent.can_skip
    assert intent.seat_number == taken
    plan = prepare_express_booking(user_id, request, intent)
    assert plan.status == "choose_seat"
    assert plan.train_number == "TEST-004"
    assert str(taken) in plan.message
    state = load_state(user_id)
    assert state.stage == STAGE_CHOOSE_SEAT
    assert state.car_type == "плацкарт"
    assert state.car_price is not None
    assert state.seat is None
    assert state.passengers[0].car_type == "плацкарт"
    assert state.passengers[0].seat is None


def test_advance_skips_passengers_whose_seats_are_already_chosen():
    state = DialogState(passenger_count=2, passenger_index=0)
    state.passengers = [
        PassengerPick(
            car_type="плацкарт",
            seat=1,
            full_name="А А",
            phone="+380501111111",
        ),
        PassengerPick(car_type="плацкарт", seat=2),
    ]
    assert advance_to_open_passenger(state) == "name"
    assert state.passenger_index == 1
    assert state.stage == STAGE_AWAIT_NAME
    state.passengers[1].full_name = "Б Б"
    state.passengers[1].phone = "+380502222222"
    state.passenger_index = 0
    assert advance_to_open_passenger(state) == "confirm"
ANY_TRAIN_PHRASE = (
    "Привітик, можеш, будь ласка, мені забронювати квиток на потяг будь-який, "
    "в принципі, на будь-який рейс, на будь-яке місце. Хай це буде люкс. "
    "І я хочу поїхати з Києва до Одеси на 1 пасажира."
)


def test_any_train_and_any_seat_means_recommended():
    intent = parse_express_intent(ANY_TRAIN_PHRASE)
    assert intent.can_skip
    assert intent.use_recommended
    assert intent.any_seat
    assert intent.car_type == "люкс"
    assert intent.train_query is None
    assert intent.seat_number is None


def test_any_train_picks_recommended_lux_then_next_if_full(monkeypatch):
    request = build_trip_request(ANY_TRAIN_PHRASE + " на завтра")
    intent = parse_express_intent(ANY_TRAIN_PHRASE)
    trains = TrainSearchService(MockTrainProvider()).search(
        departure=request.departure,
        destination=request.destination,
        travel_date=request.departure_date,
        passengers=request.passengers or 1,
    )
    ranked = rank_trains(trains, request)
    best = ranked[0].train.train_number
    nxt = ranked[1].train.train_number
    plan = prepare_express_booking(9211, request, intent)
    assert plan.status in {"confirm", "contacts"}
    assert plan.train_number == best
    assert "рекомендований рейс" in plan.headline

    def without_lux(train_number, car_type="купе", exclude=None):
        if train_number == best and car_type == "люкс":
            return []

        return real_available_seats(train_number, car_type, exclude)
    monkeypatch.setattr("app.services.car_service.available_seats", without_lux)
    monkeypatch.setattr("app.services.express_booking.available_seats", without_lux)
    plan = prepare_express_booking(9212, request, intent)
    assert plan.status in {"confirm", "contacts"}
    assert plan.train_number == nxt
    assert best in plan.headline
    assert "наступний рейс" in plan.headline


def test_named_train_stays_when_its_car_is_full(monkeypatch):
    phrase = "з Києва до Львова завтра на 1, рейс тест 004 плацкарт будь-яке місце"
    request = build_trip_request(phrase)
    intent = parse_express_intent(phrase)

    def no_seats(train_number, car_type="купе", exclude=None):
        if train_number == "TEST-004" and car_type == "плацкарт":
            return []

        return real_available_seats(train_number, car_type, exclude)
    monkeypatch.setattr("app.services.car_service.available_seats", no_seats)
    monkeypatch.setattr("app.services.express_booking.available_seats", no_seats)
    plan = prepare_express_booking(9213, request, intent)
    assert plan.status == "choose_car"
    assert plan.train_number == "TEST-004"


def test_tomorrow_followup_keeps_odesa_and_books_recommended(monkeypatch):
    monkeypatch.setenv("OLLAMA_SLOTS", "1")

    def fake_ollama(self, messages, model, temperature=0.0, json_mode=False, timeout=90):
        _ = (self, messages, model, temperature, json_mode, timeout)
        return (
            '{"departure":"Київ","destination":"Львів","departure_date":"завтра",'
            '"passengers":2,"preferred_time":null,"budget":null,"preferences":null}'
        )
    monkeypatch.setattr(LLMClient, "_ollama_chat", fake_ollama)
    user_id = 9214
    first = update_trip_request(user_id, ANY_TRAIN_PHRASE)
    assert first.departure == "Київ"
    assert first.destination == "Одеса"
    remember_express_intent(user_id, parse_express_intent(ANY_TRAIN_PHRASE))
    current = update_trip_request(user_id, "Давай на завтра!")
    assert current.departure == "Київ"
    assert current.destination == "Одеса"
    assert current.passengers == 1
    assert current.departure_date == date.today() + timedelta(days=1)
    intent = combine_express_intent(
        recall_express_intent(user_id),
        parse_express_intent("Давай на завтра!"),
    )
    assert intent.can_skip
    assert intent.use_recommended
    assert intent.car_type == "люкс"
    plan = prepare_express_booking(user_id, current, intent)
    assert plan.status in {"confirm", "contacts"}
    assert plan.train_number
