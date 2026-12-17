from datetime import date
import logging
from app.cities import normalize_city
from app.database import save_trip_request, get_trip_request, delete_trip_request
from app.date_parser import inspect_date
from app.passenger_parser import inspect_passengers
from app.preference_parser import merge_preferences
from app.request_builder import build_trip_request
from app.services.request_splitter import split_request
from app.trip_request import TripRequest

logger = logging.getLogger(__name__)


def _row_to_request(saved_data) -> TripRequest:
    departure_date = (
        date.fromisoformat(saved_data[2]) if saved_data[2] else None
    )
    preferred_time = saved_data[4] if len(saved_data) > 4 else None
    budget = saved_data[5] if len(saved_data) > 5 else None
    preferences = saved_data[6] if len(saved_data) > 6 else None
    return TripRequest(
        departure=saved_data[0],
        destination=saved_data[1],
        departure_date=departure_date,
        passengers=saved_data[3],
        preferred_time=preferred_time,
        budget=budget,
        preferences=preferences,
    )


def update_trip_request(user_id: int, text: str) -> TripRequest:
    saved_data = get_trip_request(user_id)
    current = _row_to_request(saved_data) if saved_data else TripRequest()
    new_data = build_trip_request(text)
    slots = split_request(text)
    passengers_info = inspect_passengers(text)
    date_info = inspect_date(text)

    if new_data.departure:
        current.departure = new_data.departure

    if new_data.destination:
        if (
            not new_data.departure
            and current.departure
            and current.destination
            and normalize_city(new_data.destination) == normalize_city(current.departure)
            and normalize_city(new_data.destination)
            != normalize_city(current.destination)
        ):
            current.departure = current.destination
            current.destination = new_data.destination
        else:
            current.destination = new_data.destination

    if new_data.departure_date and not date_info.error:
        current.departure_date = new_data.departure_date

    if new_data.passengers is not None and not passengers_info.error:
        current.passengers = new_data.passengers

    if slots.time_mentioned:
        current.preferred_time = new_data.preferred_time

    if slots.budget_mentioned:
        current.budget = new_data.budget

    if slots.preferences_mentioned:
        if not slots.preferences:
            current.preferences = None
        else:
            current.preferences = merge_preferences(
                current.preferences,
                slots.preferences,
            )

    save_trip_request(
        user_id,
        current.departure,
        current.destination,
        current.departure_date.isoformat() if current.departure_date else None,
        current.passengers,
        preferred_time=current.preferred_time,
        budget=current.budget,
        preferences=current.preferences,
    )
    logger.info(f"Оновлено запит для користувача {user_id}: {current}")
    return current


def reset_trip_request(user_id: int) -> None:
    from app.booking_state import reset_state
    delete_trip_request(user_id)
    reset_state(user_id)
    logger.info(f"Скинуто запит для користувача {user_id}")
