from enum import Enum
from dataclasses import dataclass, field
from typing import Optional


class OrderStatus(str, Enum):
    SEARCHING = "searching"
    RESERVED = "reserved"
    PAID = "paid"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
ACTIVE_ORDER_STATUSES = (
    OrderStatus.SEARCHING.value,
    OrderStatus.RESERVED.value,
    OrderStatus.PAID.value,
)
LISTED_ORDER_STATUSES = (
    OrderStatus.PAID.value,
)


class CancelOrderResult(str, Enum):
    SUCCESS = "success"
    NOT_FOUND = "not_found"
    NOT_ACTIVE = "not_active"


class HoldSeatResult(str, Enum):
    SUCCESS = "success"
    ALREADY_HELD = "already_held"
    CONFLICT = "conflict"
    NOT_FOUND = "not_found"
    NOT_OPEN = "not_open"


class ReturnTicketResult(str, Enum):
    RETURNED = "returned"
    ORDER_CLOSED = "order_closed"
    NOT_FOUND = "not_found"
    NOT_PAID = "not_paid"
    TOO_LATE = "too_late"


@dataclass
class ReturnedTicket:
    result: ReturnTicketResult
    ticket_code: str = ""
    full_name: str = ""
    seat: int | None = None
    car_type: str = ""
    train_number: str | None = None
    order_id: int | None = None
    departure: str = ""
    destination: str = ""
    departure_date: str = ""
    departure_time: str = ""
    remaining: int = 0


class PayOrderResult(str, Enum):
    PAID = "paid"
    ALREADY_PAID = "already_paid"
    EXPIRED = "expired"
    NOT_FOUND = "not_found"


@dataclass(frozen=True)
class SeatClaim:
    full_name: str
    seat: int
    car_type: str
    ticket_code: str
    phone: str | None = None


@dataclass(frozen=True)
class SeatConflict:
    seat: int
    car_type: str


@dataclass
class HoldOutcome:
    result: HoldSeatResult
    conflicts: list[SeatConflict] = field(default_factory=list)
    expires_at: str | None = None


@dataclass(frozen=True)
class ExpiredReservation:
    order_id: int
    user_id: int
    chat_id: int | None


@dataclass
class OrderDetails:
    id: int
    departure: str
    destination: str
    departure_date: str
    passengers: int
    status: str
    train_number: Optional[str]
    departure_time: Optional[str]
    arrival_time: Optional[str]
    duration: Optional[str]
    price: Optional[float]
    available_seats: Optional[int]
