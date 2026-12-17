from app.preference_parser import merge_preferences
from app.services.request_splitter import split_request
from app.trip_request import TripRequest

def build_trip_request(text: str) -> TripRequest:
    slots = split_request(text)
    preferences = (
        merge_preferences(None, slots.preferences)
        if slots.preferences_mentioned
        else None
    )
    return TripRequest(
        departure=slots.departure,
        destination=slots.destination,
        departure_date=slots.departure_date,
        passengers=slots.passengers,
        preferred_time=slots.preferred_time if slots.time_mentioned else None,
        budget=slots.budget if slots.budget_mentioned else None,
        preferences=preferences,
    )
