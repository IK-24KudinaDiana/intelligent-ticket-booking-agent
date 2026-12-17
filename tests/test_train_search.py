from datetime import date, datetime, timedelta
from app.services.train_search import NO_TRAINS_MESSAGE, TrainSearchService
from app.services.mock_train_provider import MockTrainProvider


def test_search_returns_trains():
    service = TrainSearchService(MockTrainProvider())
    result = service.search(
        departure="Київ",
        destination="Львів",
        travel_date=date(2026, 12, 15),
        passengers=2,
    )
    assert len(result) == 3


def test_past_date_returns_no_trains():
    service = TrainSearchService(MockTrainProvider())
    result = service.search(
        departure="Київ",
        destination="Львів",
        travel_date=date.today() - timedelta(days=3),
        passengers=1,
    )
    assert result == []
    assert "не знайдено" in NO_TRAINS_MESSAGE.lower()


def test_today_hides_already_departed_trains():
    service = TrainSearchService(MockTrainProvider())
    today = date(2026, 12, 15)
    afternoon = datetime(2026, 12, 15, 15, 0)
    result = service.search(
        departure="Київ",
        destination="Львів",
        travel_date=today,
        passengers=1,
        now=afternoon,
    )
    assert result == []
    morning = datetime(2026, 12, 15, 7, 0)
    result = service.search(
        departure="Київ",
        destination="Львів",
        travel_date=today,
        passengers=1,
        now=morning,
    )
    times = {train.departure_time for train in result}
    assert "06:10" not in times
    assert "08:30" in times
    assert "12:00" in times


def test_filter_by_passengers():
    service = TrainSearchService(MockTrainProvider())
    result = service.search(
        departure="Київ",
        destination="Львів",
        travel_date=date(2026, 12, 15),
        passengers=5,
    )
    assert len(result) == 3
    assert {train.train_number for train in result} == {
        "TEST-001",
        "TEST-002",
        "TEST-004",
    }
    assert all(train.available_seats >= 5 for train in result)


def test_rejects_more_than_five_passengers():
    service = TrainSearchService(MockTrainProvider())

    try:
        service.search(
            departure="Київ",
            destination="Львів",
            travel_date=date(2026, 12, 15),
            passengers=6,
        )
    except ValueError as error:
        assert "5" in str(error)
        return

    raise AssertionError("Очікувалася помилка ліміту пасажирів")


def test_invalid_route():
    service = TrainSearchService(MockTrainProvider())

    try:
        service.search(
            departure="Київ",
            destination="Київ",
            travel_date=date(2026, 12, 15),
            passengers=2,
        )
    except ValueError:
        return

    raise AssertionError("Очікувалася помилка маршруту")


if __name__ == "__main__":
    test_search_returns_trains()
    test_filter_by_passengers()
    test_rejects_more_than_five_passengers()
    test_invalid_route()
    print("Усі тести пошуку рейсів пройшли!")
