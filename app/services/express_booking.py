from __future__ import annotations
import json
import re
from dataclasses import dataclass
from app.booking_state import STAGE_AWAIT_NAME, STAGE_AWAIT_PHONE, STAGE_CHOOSE_CAR, STAGE_CHOOSE_SEAT, STAGE_CONFIRM, DialogState, save_state
from app.database import get_client, get_express_intent, save_express_intent, save_order, save_search_results, select_train_for_order
from app.services.car_service import cars_for_train, parse_car_type
from app.services.mock_train_provider import MockTrainProvider
from app.services.passengers_book import companions_excluding_self
from app.services.ranking import rank_trains
from app.services.seat_service import available_seats, parse_seat_number, suggest_seats
from app.services.train_search import NO_TRAINS_MESSAGE, TrainSearchService
from app.trip_request import TripRequest

train_search_service = TrainSearchService(MockTrainProvider())
_ANY_SEAT = re.compile(
    r"будь[\s\-]*як(?:е|ий|а|у)\s+місц"
    r"|яке\s+завгодно\s+місц"
    r"|місце\s+не\s*важлив",
    re.IGNORECASE,
)
_FOR_SELF = re.compile(
    r"(?:на|для)\s+мене|на\s+мо[єе]\s+ім",
    re.IGNORECASE,
)
_RECOMMENDED = re.compile(r"рекомендован|порекоменд", re.IGNORECASE)
_ANY_TRAIN = re.compile(
    r"будь[\s\-]*як(?:ий|ого|ому|им)?\s+(?:рейс|потяг|поїзд|поезд)"
    r"|(?:рейс|потяг|поїзд|поезд)(?:\s+\S+){0,3}\s+будь[\s\-]*як(?:ий|ого|ому|им)?"
    r"|як(?:ий|ого)\s+завгодно\s+(?:рейс|потяг|поїзд|поезд)"
    r"|(?:рейс|потяг|поїзд|поезд)\s+не\s*важлив",
    re.IGNORECASE,
)
_TRAIN = re.compile(
    r"(?:тест|test|потяг|поїзд|рейс)"
    r"(?:\s*(?:номер|№|#))?"
    r"\s*[-–—]?\s*(\d{1,4})",
    re.IGNORECASE,
)


@dataclass
class ExpressIntent:
    train_query: str | None = None
    use_recommended: bool = False
    car_type: str | None = None
    any_seat: bool = False
    seat_number: int | None = None
    for_self: bool = False

    @property
    def can_skip(self) -> bool:
        has_train = bool(self.train_query) or self.use_recommended
        has_seat = self.any_seat or self.seat_number is not None
        return has_train and bool(self.car_type) and has_seat


@dataclass
class ExpressPlan:
    status: str
    message: str
    headline: str = ""
    order_id: int | None = None
    result_id: int | None = None
    train_number: str | None = None


def parse_express_intent(text: str) -> ExpressIntent:
    from app.passenger_parser import inspect_passengers
    normalized = text.lower().replace("’", "'")
    train_match = _TRAIN.search(normalized)
    any_seat = _ANY_SEAT.search(normalized) is not None
    seat_number = None if any_seat else parse_seat_number(normalized)
    pax = inspect_passengers(normalized)

    if seat_number is not None and (
        pax.mentioned or pax.value is not None
    ):
        if "місц" not in normalized:
            seat_number = None
    elif seat_number is not None and re.search(
        r"пасажир|люд(?:ей|ина|ини)?|осіб|квит",
        normalized,
    ):
        if "місц" not in normalized:
            seat_number = None

    return ExpressIntent(
        train_query=train_match.group(1) if train_match else None,
        use_recommended=(
            _RECOMMENDED.search(normalized) is not None
            or _ANY_TRAIN.search(normalized) is not None
        ),
        car_type=parse_car_type(normalized),
        any_seat=any_seat,
        seat_number=seat_number,
        for_self=_FOR_SELF.search(normalized) is not None,
    )


def intent_delegates(intent: ExpressIntent) -> bool:
    return bool(
        intent.use_recommended
        or intent.train_query
        or intent.car_type
        or intent.any_seat
        or intent.seat_number is not None
    )


def combine_express_intent(
    saved: ExpressIntent | None,
    current: ExpressIntent,
) -> ExpressIntent:
    if saved is None:
        return current

    mentions_seat = current.any_seat or current.seat_number is not None
    return ExpressIntent(
        train_query=current.train_query or saved.train_query,
        use_recommended=current.use_recommended or saved.use_recommended,
        car_type=current.car_type or saved.car_type,
        any_seat=current.any_seat if mentions_seat else saved.any_seat,
        seat_number=current.seat_number if mentions_seat else saved.seat_number,
        for_self=current.for_self or saved.for_self,
    )


def remember_express_intent(user_id: int, intent: ExpressIntent) -> None:
    payload = json.dumps(
        {
            "train_query": intent.train_query,
            "use_recommended": intent.use_recommended,
            "car_type": intent.car_type,
            "any_seat": intent.any_seat,
            "seat_number": intent.seat_number,
            "for_self": intent.for_self,
        },
        ensure_ascii=False,
    )
    save_express_intent(user_id, payload)


def recall_express_intent(user_id: int) -> ExpressIntent | None:
    raw = get_express_intent(user_id)

    if not raw:
        return None

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict):
        return None

    seat = data.get("seat_number")

    try:
        seat_number = int(seat) if seat is not None else None
    except (TypeError, ValueError):
        seat_number = None

    return ExpressIntent(
        train_query=data.get("train_query") or None,
        use_recommended=bool(data.get("use_recommended")),
        car_type=data.get("car_type") or None,
        any_seat=bool(data.get("any_seat")),
        seat_number=seat_number,
        for_self=bool(data.get("for_self")),
    )


def forget_express_intent(user_id: int) -> None:
    save_express_intent(user_id, None)


def _usable_phone(phone: str | None) -> str | None:
    if not phone or str(phone).startswith("__"):
        return None

    return str(phone)


def _profiles(user_id: int, count: int, for_self: bool) -> list[tuple[str | None, str | None]]:
    slots: list[tuple[str | None, str | None]] = [(None, None)] * count

    if not for_self:
        return slots

    index = 0
    client = get_client(user_id)

    if client and client[0]:
        slots[0] = (client[0], _usable_phone(client[1] if len(client) > 1 else None))
        index = 1

    for row in companions_excluding_self(user_id):
        if index >= count:
            break

        phone = row[3] if len(row) > 3 else None
        slots[index] = (row[1], _usable_phone(phone))
        index += 1

    return slots


def _pick_train(trains, ranked, intent: ExpressIntent):
    if intent.train_query:
        digits = intent.train_query.lstrip("0") or "0"

        for train in trains:
            actual = re.sub(r"\D", "", train.train_number).lstrip("0") or "0"

            if actual == digits:
                return train

        return None

    if intent.use_recommended and ranked:
        return ranked[0].train

    return None


def _assign_seats(
    train_number: str,
    car_type: str,
    count: int,
    intent: ExpressIntent,
    preferences: list[str],
) -> tuple[str, list[int]]:
    free = available_seats(train_number, car_type)

    if len(free) < count:
        return "need_car", []

    if intent.any_seat or intent.seat_number is None:
        seats = suggest_seats(
            train_number,
            count,
            preferences,
            car_type=car_type,
        )

        if len(seats) >= count:
            return "ok", seats

        return "need_car", []

    free_set = set(free)

    if intent.seat_number not in free_set:
        return "need_seat", []

    seats = [intent.seat_number]

    if count == 1:
        return "ok", seats

    rest = [
        seat
        for seat in suggest_seats(
            train_number,
            count,
            preferences,
            car_type=car_type,
        )
        if seat != intent.seat_number
    ]

    if len(rest) < count - 1:
        return "need_car", []

    seats.extend(rest[: count - 1])
    return "ok", seats


@dataclass
class _Choice:
    train: object
    option: object | None
    status: str
    seats: list[int]
    recommended_number: str


def _candidate_trains(ordered, ranked, intent: ExpressIntent):
    if intent.train_query:
        picked = _pick_train(ordered, ranked, intent)
        return [picked] if picked else []

    if intent.use_recommended and ranked:
        return [item.train for item in ranked]

    return []


def _resolve_choice(candidates, intent: ExpressIntent, count: int, preferences: list[str]) -> _Choice:
    hop = intent.use_recommended and not intent.train_query and intent.any_seat
    recommended = candidates[0]
    first_failure: _Choice | None = None

    for train in candidates:
        options = {
            item.car_type: item
            for item in cars_for_train(train.train_number)
        }
        option = options.get(intent.car_type or "")

        if option is None or option.available_seats < count:
            failure = _Choice(
                train=train,
                option=option,
                status="need_car",
                seats=[],
                recommended_number=recommended.train_number,
            )

            if first_failure is None:
                first_failure = failure

            if hop:
                continue

            return failure

        status, seats = _assign_seats(
            train.train_number,
            option.car_type,
            count,
            intent,
            preferences,
        )

        if status == "ok":
            return _Choice(
                train=train,
                option=option,
                status="ok",
                seats=seats,
                recommended_number=recommended.train_number,
            )

        failure = _Choice(
            train=train,
            option=option,
            status=status,
            seats=[],
            recommended_number=recommended.train_number,
        )

        if first_failure is None:
            first_failure = failure

        if hop and status != "need_seat":
            continue

        return failure

    return first_failure or _Choice(
        train=recommended,
        option=None,
        status="need_car",
        seats=[],
        recommended_number=recommended.train_number,
    )


def _contact_ready(name: str | None, phone: str | None) -> bool:
    return bool(name) and bool(phone) and not str(phone).startswith("__")


def prepare_express_booking(
    user_id: int,
    request: TripRequest,
    intent: ExpressIntent,
) -> ExpressPlan:
    count = request.passengers or 1

    try:
        trains = train_search_service.search(
            departure=request.departure,
            destination=request.destination,
            travel_date=request.departure_date,
            passengers=count,
        )
    except ValueError as error:
        return ExpressPlan(status="error", message=str(error))

    if not trains:
        return ExpressPlan(
            status="error",
            message=NO_TRAINS_MESSAGE,
        )

    ranked = rank_trains(trains, request)
    ordered = [item.train for item in ranked]
    candidates = _candidate_trains(ordered, ranked, intent)

    if not candidates:
        spoken = f"TEST-{intent.train_query.zfill(3)}" if intent.train_query else "рейс"
        return ExpressPlan(
            status="missing_train",
            message=(
                f"Рейс {spoken} не знайдено серед доступних. "
                "Показую список, щоб обрати інший."
            ),
        )

    preferences = [
        item.strip()
        for item in (request.preferences or "").split(",")
        if item.strip()
    ]
    choice = _resolve_choice(candidates, intent, count, preferences)
    picked = choice.train
    option = choice.option
    seats = choice.seats
    order_id = save_order(user_id, request)
    result_ids = save_search_results(order_id, user_id, ordered)
    index = next(
        position
        for position, train in enumerate(ordered)
        if train.train_number == picked.train_number
    )
    result_id = result_ids[index]

    if select_train_for_order(user_id, result_id) is None:
        return ExpressPlan(
            status="error",
            message="Не вдалося закріпити обраний рейс.",
            order_id=order_id,
            result_id=result_id,
            train_number=picked.train_number,
        )

    hopped = (
        intent.use_recommended
        and not intent.train_query
        and intent.any_seat
        and picked.train_number != choice.recommended_number
    )
    car_name = intent.car_type or "вагон"

    if choice.status == "need_seat" and option is not None:
        _save_car_for_seat_pick(
            user_id,
            order_id,
            result_id,
            count,
            car_type=option.car_type,
            car_price=option.price,
        )
        wanted = intent.seat_number
        return ExpressPlan(
            status="choose_seat",
            message=(
                f"Місце {wanted} у вагоні «{option.car_type}» уже зайняте. "
                "Оберіть інше вільне місце."
            ),
            order_id=order_id,
            result_id=result_id,
            train_number=picked.train_number,
        )

    if choice.status != "ok" or option is None:
        _save_train_only(user_id, order_id, result_id, count)

        if hopped or (
            intent.use_recommended and not intent.train_query and intent.any_seat
        ):
            message = (
                f"У рекомендованому рейсі {choice.recommended_number} "
                f"і наступних рейсах немає {count} вільних місць "
                f"у вагоні «{car_name}». Оберіть інший тип вагона."
            )
        else:
            message = (
                f"У вагоні «{car_name}» немає {count} вільних місць. "
                "Оберіть інший тип вагона."
            )

        return ExpressPlan(
            status="choose_car",
            message=message,
            order_id=order_id,
            result_id=result_id,
            train_number=picked.train_number,
        )

    profiles = _profiles(user_id, count, intent.for_self)
    state = DialogState(
        stage=STAGE_CONFIRM,
        order_id=order_id,
        result_id=result_id,
        passenger_count=count,
        passenger_index=0,
    )
    state.ensure_passengers(count)

    for index, seat in enumerate(seats):
        passenger = state.passengers[index]
        passenger.car_type = option.car_type
        passenger.car_price = option.price
        passenger.seat = seat
        passenger.full_name = profiles[index][0]
        passenger.phone = profiles[index][1]

    missing = next(
        (
            index
            for index, passenger in enumerate(state.passengers)
            if not _contact_ready(passenger.full_name, passenger.phone)
        ),
        None,
    )

    if missing is None:
        state.stage = STAGE_CONFIRM
        state.passenger_index = 0
        state.load_current_into_fields()
        status = "confirm"
    else:
        state.passenger_index = missing
        state.load_current_into_fields()

        if state.pending_name and not _usable_phone(state.pending_phone):
            state.pending_phone = None
            state.stage = STAGE_AWAIT_PHONE
        else:
            state.pending_name = None
            state.pending_phone = None
            state.stage = STAGE_AWAIT_NAME

        status = "contacts"

    save_state(user_id, state)
    seat_label = ", ".join(str(seat) for seat in seats)

    if picked.train_number != choice.recommended_number and intent.use_recommended and not intent.train_query:
        headline = (
            f"У рекомендованому рейсі {choice.recommended_number} немає "
            f"{count} вільних місць у вагоні «{option.car_type}». "
            f"Обрано наступний рейс {picked.train_number}, "
            f"вагон «{option.car_type}», місця {seat_label}."
        )
    else:
        why = "рекомендований рейс" if intent.use_recommended and not intent.train_query else "рейс"
        headline = (
            f"Обрано {why} {picked.train_number}, "
            f"вагон «{option.car_type}», місця {seat_label}."
        )

    return ExpressPlan(
        status=status,
        message=headline,
        headline=headline,
        order_id=order_id,
        result_id=result_id,
        train_number=picked.train_number,
    )


def _save_train_only(
    user_id: int,
    order_id: int,
    result_id: int,
    count: int,
) -> None:
    state = DialogState(
        stage=STAGE_CHOOSE_CAR,
        order_id=order_id,
        result_id=result_id,
        passenger_count=count,
    )
    state.ensure_passengers(count)
    save_state(user_id, state)


def _save_car_for_seat_pick(
    user_id: int,
    order_id: int,
    result_id: int,
    count: int,
    *,
    car_type: str,
    car_price: float,
) -> None:
    state = DialogState(
        stage=STAGE_CHOOSE_SEAT,
        order_id=order_id,
        result_id=result_id,
        car_type=car_type,
        car_price=car_price,
        seat=None,
        passenger_count=count,
        passenger_index=0,
    )
    state.ensure_passengers(count)
    current = state.current_passenger()
    current.car_type = car_type
    current.car_price = car_price
    current.seat = None
    save_state(user_id, state)
