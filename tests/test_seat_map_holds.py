import asyncio
import io
from datetime import date
from PIL import Image
from app.booking_state import STAGE_CHOOSE_SEAT, DialogState, PassengerPick, save_state
from app.database import save_order, save_search_results, select_train_for_order
from app.services.booking_flow import refresh_open_seat_maps
from app.services.mock_train_provider import MockTrainProvider
from app.services.seat_map_image import render_seat_map_image
from app.services.seat_service import available_seats, demo_occupied_seats
from app.services.train_search import TrainSearchService
from app.trip_request import TripRequest

_SELECTED = (20, 20, 20)
_BOOKED = (196, 58, 72)
_AVAILABLE = (124, 255, 77)


def _open(user_id: int) -> tuple[int, int, str]:
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 20),
        passengers=1,
    )
    order_id = save_order(user_id, request)
    trains = TrainSearchService(MockTrainProvider()).search(
        "Києва",
        "Львова",
        date(2026, 12, 20),
        1,
    )
    result_ids = save_search_results(order_id, user_id, trains)
    select_train_for_order(user_id, result_ids[0])
    return order_id, result_ids[0], trains[0].train_number


def _seat_sample(image: Image.Image, number: int) -> tuple[int, int, int]:
    seat_size = 58
    gap_x = 14
    bay_gap = 28
    content_left = 178
    content_top = 64
    index = number - 1
    bay = index // 4
    local = index % 4
    col = local % 2
    row = local // 2
    bay_left = content_left + bay * (2 * seat_size + gap_x + bay_gap)
    x0 = bay_left + col * (seat_size + gap_x)
    y0 = content_top + row * (seat_size + 16)
    return image.getpixel((x0 + seat_size - 12, y0 + 18))


class _FakeBot:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def edit_message_media(self, **kwargs) -> None:
        self.calls.append(kwargs)


def test_other_person_seat_is_red_and_not_clickable():
    picker_id = 801
    viewer_id = 802
    picker_order, picker_result, train_number = _open(picker_id)
    viewer_order, viewer_result, _same = _open(viewer_id)
    demo = demo_occupied_seats(train_number, "купе")
    taken = next(number for number in range(1, 17) if number not in demo)
    free = next(number for number in range(1, 17) if number not in demo and number != taken)
    own = next(
        number
        for number in range(1, 17)
        if number not in demo and number not in {taken, free}
    )
    save_state(
        picker_id,
        DialogState(
            stage="await_name",
            order_id=picker_order,
            result_id=picker_result,
            car_type="купе",
            seat=taken,
            passenger_count=1,
            passengers=[PassengerPick(car_type="купе", seat=taken)],
        ),
    )
    save_state(
        viewer_id,
        DialogState(
            stage=STAGE_CHOOSE_SEAT,
            order_id=viewer_order,
            result_id=viewer_result,
            car_type="купе",
            ui_message_ids=[77],
            passenger_count=1,
        ),
    )
    assert taken not in available_seats(train_number, "купе")
    image = Image.open(
        io.BytesIO(render_seat_map_image(train_number, "купе", selected=[own]))
    )
    assert _seat_sample(image, taken) == _BOOKED
    assert _seat_sample(image, free) == _AVAILABLE
    assert _seat_sample(image, own) == _SELECTED
    bot = _FakeBot()
    asyncio.run(
        refresh_open_seat_maps(
            bot,
            train_number,
            "купе",
            except_user_id=picker_id,
        )
    )
    assert len(bot.calls) == 1
    call = bot.calls[0]
    assert call["chat_id"] == viewer_id
    assert call["message_id"] == 77
    callbacks = [
        button.callback_data
        for row in call["reply_markup"].inline_keyboard
        for button in row
    ]
    assert all(not item.endswith(f":{taken}") for item in callbacks)
    assert any(item.endswith(f":{free}") for item in callbacks)
