from datetime import date
from app.database import init_db, save_order, save_search_results, select_train_for_order, get_order_with_train
from app.trip_request import TripRequest
from app.services.mock_train_provider import MockTrainProvider
from app.services.train_search import TrainSearchService


def test_train_selection():
    init_db()
    user_id = 987654321
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 15),
        passengers=2,
    )
    order_id = save_order(user_id, request)
    service = TrainSearchService(MockTrainProvider())
    trains = service.search(
        departure=request.departure,
        destination=request.destination,
        travel_date=request.departure_date,
        passengers=request.passengers,
    )
    result_ids = save_search_results(
        order_id,
        user_id,
        trains,
    )
    assert len(result_ids) == 3
    selected = select_train_for_order(
        user_id,
        result_ids[0],
    )
    assert selected == order_id
    details = get_order_with_train(
        user_id,
        order_id,
    )
    assert details is not None
    assert details.train_number == "TEST-001"
    assert details.departure_time == "08:30"
    assert details.arrival_time == "14:45"
    assert details.price == 450.00


def test_cannot_select_another_users_train():
    init_db()
    user_id = 111111
    another_user_id = 222222
    request = TripRequest(
        departure="Києва",
        destination="Львова",
        departure_date=date(2026, 12, 15),
        passengers=2,
    )
    order_id = save_order(user_id, request)
    trains = TrainSearchService(
        MockTrainProvider()
    ).search(
        departure=request.departure,
        destination=request.destination,
        travel_date=request.departure_date,
        passengers=request.passengers,
    )
    result_ids = save_search_results(
        order_id,
        user_id,
        trains,
    )
    selected = select_train_for_order(
        another_user_id,
        result_ids[0],
    )
    assert selected is None


if __name__ == "__main__":
    test_train_selection()
    test_cannot_select_another_users_train()
    print("Усі тести вибору рейсів пройшли!")
