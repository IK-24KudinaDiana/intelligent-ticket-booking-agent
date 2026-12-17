from __future__ import annotations

from dataclasses import dataclass
from app.services.seat_service import available_seats


@dataclass
class CarOption:
    car_type: str
    available_seats: int
    price: float
_BASE = {
    "плацкарт": 390.0,
    "купе": 520.0,
    "люкс": 890.0,
}


def cars_for_train(
    train_number: str,
    *,
    exclude_by_car: dict[str, set[int]] | None = None,
) -> list[CarOption]:
    exclude_by_car = exclude_by_car or {}
    options: list[CarOption] = []

    for car_type, base_price in _BASE.items():
        free = available_seats(
            train_number,
            car_type,
            exclude=exclude_by_car.get(car_type),
        )
        shift = (sum(ord(ch) for ch in train_number) % 7) * 10
        price = base_price + shift

        if car_type == "плацкарт":
            price = base_price + (shift // 2)

        options.append(
            CarOption(
                car_type=car_type,
                available_seats=len(free),
                price=float(price),
            )
        )

    return options


def parse_car_type(text: str) -> str | None:
    normalized = text.lower().strip().replace("’", "'")
    aliases = {
        "плацкарт": ("плацкарт", "плацкартний", "плацкарту"),
        "купе": ("купе", "купейний", "купешний"),
        "люкс": ("люкс", "люксовий", "св"),
    }

    for car_type, words in aliases.items():
        if any(word in normalized for word in words):
            return car_type

    return None


def format_cars(options: list[CarOption]) -> str:
    lines = ["Знайдено такі вагони:"]

    for option in options:
        lines.append(
            f"• {option.car_type.capitalize()} — "
            f"вільних місць: {option.available_seats}, "
            f"ціна: {option.price:.0f} грн"
        )

    lines.append("\nОберіть тип вагона кнопкою нижче:")
    return "\n".join(lines)


def cars_keyboard(
    order_id: int,
    options: list[CarOption],
    *,
    min_seats: int = 1,
):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    row = []

    for option in options:
        if option.available_seats < max(1, min_seats):
            continue

        row.append(
            InlineKeyboardButton(
                text=option.car_type.capitalize(),
                callback_data=f"select_car:{order_id}:{option.car_type}",
            )
        )

    return InlineKeyboardMarkup(inline_keyboard=[row] if row else [])
