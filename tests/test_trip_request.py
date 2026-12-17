from app.trip_request import TripRequest

request = TripRequest(
    departure="Київ",
    destination="Львів",
)
assert request.passengers == 1
request = TripRequest(
    departure="Київ",
    destination="Львів",
    passengers=2,
)
assert request.passengers == 2
print("Тест TripRequest пройдено!")
