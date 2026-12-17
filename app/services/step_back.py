from __future__ import annotations
import re
from dataclasses import dataclass
from app.booking_state import STAGE_AWAIT_NAME, STAGE_AWAIT_PAYMENT, STAGE_AWAIT_PHONE, STAGE_CHOOSE_CAR, STAGE_CHOOSE_SEAT, STAGE_CHOOSE_TRAIN, STAGE_COLLECT, STAGE_CONFIRM, DialogState

BACK_BUTTON = "⬅️ Назад"
_BACK_PHRASES = {
    "назад",
    "повернутись",
    "повернутися",
    "попередній крок",
    "крок назад",
    "верни назад",
    "попереднє",
}


@dataclass
class StepBackPlan:
    ok: bool
    message: str
    action: str


def is_back_request(text: str | None) -> bool:
    value = (text or "").lower().strip().replace("’", "'")
    value = value.strip(" !.?,;:")

    if value == BACK_BUTTON.lower() or value == "назад":
        return True

    compact = re.sub(r"\s+", " ", value)
    return compact in _BACK_PHRASES


def plan_step_back(state: DialogState) -> StepBackPlan:
    stage = state.stage or STAGE_COLLECT

    if stage == STAGE_COLLECT:
        return StepBackPlan(
            ok=False,
            message=(
                "Це вже перший крок — збір маршруту.\n"
                "Напишіть маршрут, дату і кількість пасажирів "
                "або натисніть «Нова поїздка»."
            ),
            action="none",
        )

    if stage == STAGE_AWAIT_PAYMENT:
        return StepBackPlan(
            ok=False,
            message=(
                "Після підтвердження місця вже в резерві.\n"
                "Натисніть «Оплатити» або «Відхилити» під квитком "
                "(повне скасування — «Нова поїздка»)."
            ),
            action="none",
        )

    if stage == STAGE_CHOOSE_TRAIN:
        return StepBackPlan(
            ok=True,
            message="Повернулись до збору параметрів поїздки.",
            action="collect",
        )

    if stage == STAGE_CHOOSE_CAR:
        if state.passenger_index > 0:
            return StepBackPlan(
                ok=True,
                message=(
                    f"Повернулись до пасажира {state.passenger_index}. "
                    "Можна змінити ПІБ або телефон."
                ),
                action="ask_name",
            )

        return StepBackPlan(
            ok=True,
            message="Повернулись до вибору рейсу.",
            action="choose_train",
        )

    if stage == STAGE_CHOOSE_SEAT:
        return StepBackPlan(
            ok=True,
            message="Повернулись до вибору типу вагона.",
            action="choose_car",
        )

    if stage == STAGE_AWAIT_NAME:
        return StepBackPlan(
            ok=True,
            message="Повернулись до вибору місця.",
            action="choose_seat",
        )

    if stage == STAGE_AWAIT_PHONE:
        return StepBackPlan(
            ok=True,
            message="Повернулись до введення ПІБ.",
            action="ask_name",
        )

    if stage == STAGE_CONFIRM:
        return StepBackPlan(
            ok=True,
            message="Повернулись до даних останнього пасажира.",
            action="ask_phone",
        )

    return StepBackPlan(
        ok=False,
        message="З цього кроку повернення недоступне. Натисніть «Нова поїздка».",
        action="none",
    )


def apply_step_back(state: DialogState) -> StepBackPlan:
    plan = plan_step_back(state)

    if not plan.ok:
        return plan

    if plan.action == "collect":
        state.stage = STAGE_COLLECT
        state.order_id = None
        state.result_id = None
        state.car_type = None
        state.car_price = None
        state.seat = None
        state.pending_name = None
        state.pending_phone = None
        state.passenger_index = 0
        state.passengers = []
        state.ui_message_ids = []
        return plan

    if plan.action == "choose_train":
        state.stage = STAGE_CHOOSE_TRAIN
        state.car_type = None
        state.car_price = None
        state.seat = None
        state.pending_name = None
        state.pending_phone = None
        state.passenger_index = 0

        for item in state.passengers:
            item.car_type = None
            item.car_price = None
            item.seat = None
            item.full_name = None
            item.phone = None
            item.ticket_code = None

        return plan

    if plan.action == "choose_car":
        state.seat = None
        state.car_type = None
        state.car_price = None
        current = state.current_passenger()
        current.seat = None
        current.car_type = None
        current.car_price = None
        current.full_name = None
        current.phone = None
        state.pending_name = None
        state.pending_phone = None
        state.stage = STAGE_CHOOSE_CAR
        return plan

    if plan.action == "choose_seat":
        state.pending_name = None
        state.pending_phone = None
        current = state.current_passenger()
        current.full_name = None
        current.phone = None
        state.seat = None
        current.seat = None
        state.stage = STAGE_CHOOSE_SEAT
        state.load_current_into_fields()
        state.seat = None
        return plan

    if plan.action == "ask_name":
        if state.stage == STAGE_CHOOSE_CAR and state.passenger_index > 0:
            current = state.current_passenger()
            current.car_type = None
            current.car_price = None
            current.seat = None
            current.full_name = None
            current.phone = None
            state.passenger_index -= 1
            state.load_current_into_fields()
            state.pending_phone = None
            state.stage = STAGE_AWAIT_NAME
            return plan

        state.pending_phone = None
        current = state.current_passenger()
        current.phone = None
        state.stage = STAGE_AWAIT_NAME
        state.load_current_into_fields()
        return plan

    if plan.action == "ask_phone":
        state.passenger_index = max(0, state.passenger_count - 1)
        state.load_current_into_fields()
        state.pending_phone = None
        current = state.current_passenger()
        current.phone = None
        state.stage = STAGE_AWAIT_PHONE
        return plan

    return plan
