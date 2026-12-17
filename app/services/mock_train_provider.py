from datetime import date
from app.services.train_search import Train


class MockTrainProvider:
    def search_trains(
        self,
        departure: str,
        destination: str,
        travel_date: date,
    ) -> list[Train]:
        _ = travel_date
        return [
            Train(
                train_number="TEST-001",
                departure_station=departure,
                arrival_station=destination,
                departure_time="08:30",
                arrival_time="14:45",
                duration="6 год 15 хв",
                price=450.00,
                available_seats=12,
                car_type="купе",
            ),
            Train(
                train_number="TEST-002",
                departure_station=departure,
                arrival_station=destination,
                departure_time="12:00",
                arrival_time="18:30",
                duration="6 год 30 хв",
                price=520.00,
                available_seats=5,
                car_type="люкс",
            ),
            Train(
                train_number="TEST-003",
                departure_station=departure,
                arrival_station=destination,
                departure_time="20:15",
                arrival_time="05:30",
                duration="9 год 15 хв",
                price=390.00,
                available_seats=0,
                car_type="плацкарт",
            ),
            Train(
                train_number="TEST-004",
                departure_station=departure,
                arrival_station=destination,
                departure_time="06:10",
                arrival_time="11:40",
                duration="5 год 30 хв",
                price=410.00,
                available_seats=8,
                car_type="плацкарт",
            ),
        ]
