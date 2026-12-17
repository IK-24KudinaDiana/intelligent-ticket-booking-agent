from datetime import date
from app.database import get_order_with_train, save_order, save_search_results, select_train_for_order
from app.services.mock_train_provider import MockTrainProvider
from app.services.train_search import TrainSearchService
from app.trip_request import TripRequest


def test_empty_new_search_invalidates_old_train_buttons():
    user_id = 7654321
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 15),
        passengers=2,
    )
    order_id = save_order(user_id, request)
    trains = TrainSearchService(MockTrainProvider()).search(
        departure=request.departure,
        destination=request.destination,
        travel_date=request.departure_date,
        passengers=request.passengers,
    )
    old_result_ids = save_search_results(order_id, user_id, trains)
    assert old_result_ids
    assert save_search_results(order_id, user_id, []) == []
    assert select_train_for_order(user_id, old_result_ids[0]) is None
    details = get_order_with_train(user_id, order_id)
    assert details is not None
    assert details.train_number is None
