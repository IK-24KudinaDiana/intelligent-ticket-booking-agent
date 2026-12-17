from app.request_builder import build_trip_request


def test_passengers():
    request = build_trip_request(
        "Хочу квиток з Києва до Львова, нас 3"
    )
    assert request.passengers == 3
    print("Кількість пасажирів визначена правильно!")


if __name__ == "__main__":
    test_passengers()
