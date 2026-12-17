from dataclasses import dataclass

from datetime import date


@dataclass
class TripRequest:
    departure: str | None = None
    destination: str | None = None
    departure_date: date | None = None
    passengers: int | None = 1
    preferred_time: str | None = None
    budget: float | None = None
    preferences: str | None = None
