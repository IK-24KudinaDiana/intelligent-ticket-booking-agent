from app.booking_state import STAGE_AI_ASSIST, STAGE_CHOOSE_SEAT, load_state, save_state
from app.booking_state import DialogState
from app.keyboards import AI_ASSISTANT_BUTTON, get_ai_assistant_keyboard, get_main_keyboard
from app.services.ai_assistant import ask_assistant, clear_ai_sessions, end_ai_session, start_ai_session
from app.services.llm_client import OFF_TOPIC_REPLY, LLMClient, is_railway_topic


def test_main_keyboard_has_ai_assistant_button():
    labels = [
        button.text
        for row in get_main_keyboard().keyboard
        for button in row
    ]
    assert AI_ASSISTANT_BUTTON in labels


def test_ai_keyboard_has_exit():
    labels = [
        button.text
        for row in get_ai_assistant_keyboard().keyboard
        for button in row
    ]
    assert "↩️ До меню" in labels


def test_ai_session_preserves_return_stage():
    clear_ai_sessions()
    user_id = 555001
    start_ai_session(user_id, return_stage=STAGE_CHOOSE_SEAT)
    assert end_ai_session(user_id) == STAGE_CHOOSE_SEAT
    assert end_ai_session(user_id) == "collect"


def test_consult_without_api_key_gives_fallback(monkeypatch):
    clear_ai_sessions()
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    user_id = 555002
    start_ai_session(user_id)
    answer = ask_assistant(user_id, "Чи можна з собакою в купе?")
    assert "OPENAI_API_KEY" in answer


def test_consult_uses_llm_when_configured(monkeypatch):
    clear_ai_sessions()
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    def fake_consult(self, question, history=None, context=None):
        assert "багаж" in question
        assert context is None or isinstance(context, str)
        return "Норма ручної поклажі зазвичай до 36 кг на одного."
    monkeypatch.setattr(LLMClient, "consult", fake_consult)
    user_id = 555003
    start_ai_session(user_id)
    answer = ask_assistant(user_id, "Яка норма багажу?")
    assert "36 кг" in answer


def test_topic_filter_allows_trains_and_blocks_noise():
    assert is_railway_topic("Чи можна провезти собаку в купе?")
    assert is_railway_topic("Як повернути квиток у боті?")
    assert not is_railway_topic("Напиши рецепт борщу")
    assert not is_railway_topic("Який курс bitcoin сьогодні?")


def test_consult_refuses_off_topic_without_calling_model(monkeypatch):
    clear_ai_sessions()
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    called = {"value": False}

    def fail_if_called(self, messages, api_key, temperature=0.3):
        called["value"] = True
        raise AssertionError("LLM не має викликатися для сторонньої теми")
    monkeypatch.setattr(LLMClient, "_chat_completion", fail_if_called)
    user_id = 555005
    start_ai_session(user_id)
    answer = ask_assistant(user_id, "Розкажи анекдот про політиків")
    assert answer == OFF_TOPIC_REPLY
    assert called["value"] is False


def test_dialog_state_can_enter_ai_assist():
    user_id = 555004
    state = DialogState(stage=STAGE_CHOOSE_SEAT, order_id=10, car_type="купе", seat=5)
    save_state(user_id, state)
    state.stage = STAGE_AI_ASSIST
    save_state(user_id, state)
    restored = load_state(user_id)
    assert restored.stage == STAGE_AI_ASSIST
    assert restored.order_id == 10
    assert restored.car_type == "купе"
    assert restored.seat == 5
