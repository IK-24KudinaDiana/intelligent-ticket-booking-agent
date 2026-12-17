from datetime import date
from app.conversation_state import reset_trip_request, update_trip_request
from app.database import get_user_orders_with_train, save_order
from app.services.dialog_manager import process_trip_request


def test_complete_request_can_be_saved_as_order():
    user_id = 445566
    reset_trip_request(user_id)
    request = update_trip_request(
        user_id,
        "Хочу квиток з Києва до Львова на 15.12.2026, нас 3",
    )
    result = process_trip_request(request)
    assert result["status"] == "complete"
    order_id = save_order(user_id, request)
    orders = [
        order for order in get_user_orders_with_train(user_id)
        if order[0] == order_id
    ]
    assert len(orders) == 1
    assert orders[0][1:6] == ("Київ", "Львів", "2026-12-15", 3, "searching")
    reset_trip_request(user_id)


def test_saved_order_belongs_only_to_its_user():
    owner_id = 111
    other_id = 222
    request = update_trip_request(
        owner_id,
        "Хочу квиток з Києва до Львова на 15.12.2026",
    )
    order_id = save_order(owner_id, request)
    other_orders = get_user_orders_with_train(other_id)
    assert all(order[0] != order_id for order in other_orders)
    reset_trip_request(owner_id)
