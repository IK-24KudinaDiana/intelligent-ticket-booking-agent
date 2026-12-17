from app.booking_state import STAGE_CHOOSE_SEAT, STAGE_CHOOSE_TRAIN
from app.services.error_feedback import has_trip_signals, nothing_understood_message, partial_express_message, seat_not_understood_message, share_phone_wrong_stage_message, stage_hint
from app.services.express_booking import parse_express_intent


def test_nothing_understood_mentions_example():
    text = nothing_understood_message("asdf qwerty")
    assert "Не зрозумів" in text
    assert "з Києва до Львова" in text


def test_has_trip_signals():
    assert has_trip_signals("з Києва до Львова на завтра")
    assert not has_trip_signals("привіт як справи")


def test_partial_express_explains_missing_parts():
    intent = parse_express_intent("обери рекомендований рейс і купе")
    message = partial_express_message(intent)
    assert message is not None
    assert "купе" in message or "вагон" in message
    assert "місце" in message.lower()


def test_full_express_has_no_partial_message():
    intent = parse_express_intent(
        "тест 004 плацкарт будь-яке місце"
    )
    assert intent.can_skip
    assert partial_express_message(intent) is None


def test_stage_hint_for_train_and_seat():
    hint = stage_hint(STAGE_CHOOSE_TRAIN)
    assert "рекомендац" in hint.lower() or "рейс" in hint.lower()
    assert "місце" in stage_hint(STAGE_CHOOSE_SEAT).lower()


def test_seat_and_phone_helpers():
    assert "п'ять" in seat_not_understood_message("бла бла")
    assert "Поділитися номером" in share_phone_wrong_stage_message()
