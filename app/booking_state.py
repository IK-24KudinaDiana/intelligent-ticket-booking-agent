from __future__ import annotations
import json
from dataclasses import asdict, dataclass, field
from app.database import clear_dialog_state, get_dialog_state, save_dialog_state
from app.ui_messages import decode_message_ids, encode_message_ids

STAGE_COLLECT = "collect"
STAGE_CHOOSE_TRAIN = "choose_train"
STAGE_CHOOSE_CAR = "choose_car"
STAGE_CHOOSE_SEAT = "choose_seat"
STAGE_AWAIT_NAME = "await_name"
STAGE_AWAIT_PHONE = "await_phone"
STAGE_CONFIRM = "confirm"
STAGE_AWAIT_PAYMENT = "await_payment"
STAGE_AI_ASSIST = "ai_assist"
STAGE_PASSENGERS_ADD_NAME = "passengers_add_name"
STAGE_PASSENGERS_ADD_PHONE = "passengers_add_phone"
STAGE_PASSENGERS_ADD_STATUS = "passengers_add_status"


@dataclass
class PassengerPick:
    car_type: str | None = None
    car_price: float | None = None
    seat: int | None = None
    full_name: str | None = None
    phone: str | None = None
    ticket_code: str | None = None


@dataclass
class DialogState:
    stage: str = STAGE_COLLECT
    order_id: int | None = None
    result_id: int | None = None
    car_type: str | None = None
    seat: int | None = None
    car_price: float | None = None
    ui_message_ids: list[int] = field(default_factory=list)
    pending_name: str | None = None
    pending_phone: str | None = None
    passenger_count: int = 1
    passenger_index: int = 0
    passengers: list[PassengerPick] = field(default_factory=list)

    def ensure_passengers(self, count: int) -> None:
        count = max(1, count)
        self.passenger_count = count

        while len(self.passengers) < count:
            self.passengers.append(PassengerPick())

        if len(self.passengers) > count:
            self.passengers = self.passengers[:count]

    def current_passenger(self) -> PassengerPick:
        self.ensure_passengers(self.passenger_count)
        index = min(max(self.passenger_index, 0), self.passenger_count - 1)
        self.passenger_index = index
        return self.passengers[index]

    def sync_current_from_fields(self) -> None:
        passenger = self.current_passenger()

        if self.stage == STAGE_AI_ASSIST:
            return

        if self.stage in {
            STAGE_PASSENGERS_ADD_NAME,
            STAGE_PASSENGERS_ADD_PHONE,
            STAGE_PASSENGERS_ADD_STATUS,
        }:
            return

        if self.stage in {
            STAGE_AWAIT_NAME,
            STAGE_AWAIT_PHONE,
            STAGE_CONFIRM,
        }:
            passenger.full_name = self.pending_name

            if self.pending_phone and not str(self.pending_phone).startswith("__"):
                passenger.phone = self.pending_phone

            return

        passenger.car_type = self.car_type
        passenger.car_price = self.car_price
        passenger.seat = self.seat
        passenger.full_name = self.pending_name

        if self.pending_phone and not str(self.pending_phone).startswith("__"):
            passenger.phone = self.pending_phone

    def load_current_into_fields(self) -> None:
        passenger = self.current_passenger()
        self.car_type = passenger.car_type
        self.car_price = passenger.car_price
        self.seat = passenger.seat
        self.pending_name = passenger.full_name
        self.pending_phone = passenger.phone

    def seats_taken_in_car(self, car_type: str | None) -> set[int]:
        if not car_type:
            return set()

        return {
            item.seat
            for index, item in enumerate(self.passengers)
            if index != self.passenger_index
            and item.car_type == car_type
            and item.seat is not None
        }

    def all_seats_ready(self) -> bool:
        self.ensure_passengers(self.passenger_count)
        return all(
            item.car_type and item.seat is not None
            for item in self.passengers
        )

    def all_contacts_ready(self) -> bool:
        self.ensure_passengers(self.passenger_count)
        return all(item.full_name and item.phone for item in self.passengers)

    def total_price(self, fallback: float = 0.0) -> float:
        total = 0.0

        for item in self.passengers:
            total += float(item.car_price if item.car_price is not None else fallback)

        return total


def encode_passengers(passengers: list[PassengerPick]) -> str:
    return json.dumps([asdict(item) for item in passengers], ensure_ascii=False)


def decode_passengers(raw: str | None) -> list[PassengerPick]:
    if not raw:
        return []

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []

    result: list[PassengerPick] = []

    for item in data:
        if not isinstance(item, dict):
            continue

        result.append(
            PassengerPick(
                car_type=item.get("car_type"),
                car_price=item.get("car_price"),
                seat=item.get("seat"),
                full_name=item.get("full_name"),
                phone=item.get("phone"),
                ticket_code=item.get("ticket_code"),
            )
        )

    return result


def load_state(user_id: int) -> DialogState:
    row = get_dialog_state(user_id)

    if not row:
        return DialogState()

    passengers = decode_passengers(row[11] if len(row) > 11 else None)
    state = DialogState(
        stage=row[0] or STAGE_COLLECT,
        order_id=row[1],
        result_id=row[2],
        car_type=row[3],
        seat=row[4],
        car_price=row[5],
        ui_message_ids=decode_message_ids(row[6] if len(row) > 6 else None),
        pending_name=row[7] if len(row) > 7 else None,
        pending_phone=row[8] if len(row) > 8 else None,
        passenger_count=int(row[9]) if len(row) > 9 and row[9] else 1,
        passenger_index=int(row[10]) if len(row) > 10 and row[10] is not None else 0,
        passengers=passengers,
    )
    state.ensure_passengers(state.passenger_count)
    return state


def save_state(user_id: int, state: DialogState) -> None:
    state.ensure_passengers(state.passenger_count)
    state.sync_current_from_fields()
    save_dialog_state(
        user_id,
        stage=state.stage,
        order_id=state.order_id,
        result_id=state.result_id,
        car_type=state.car_type,
        seat=state.seat,
        car_price=state.car_price,
        ui_messages=encode_message_ids(state.ui_message_ids),
        pending_name=state.pending_name,
        pending_phone=state.pending_phone,
        passenger_count=state.passenger_count,
        passenger_index=state.passenger_index,
        passengers_data=encode_passengers(state.passengers),
    )


def reset_state(user_id: int) -> None:
    clear_dialog_state(user_id)
