from app.services.llm_client import LLMClient, _ground_slots_in_text, _normalize_slot_dict, _parse_slot_json
from app.services.request_splitter import split_request


def test_parse_slot_json_from_fenced_text():
    raw = 'Ось результат:\n{"departure": "Київ", "destination": "Львів", "passengers": 2}\n'
    parsed = _parse_slot_json(raw)
    assert parsed["departure"] == "Київ"
    assert parsed["passengers"] == 2


def test_normalize_slot_dict_cleans_values():
    normalized = _normalize_slot_dict(
        {
            "departure": " Київ ",
            "destination": "null",
            "departure_date": "завтра",
            "passengers": "2",
            "preferred_time": "Вечір",
            "budget": "500 грн",
            "preferences": ["купе", "нижнє місце"],
        }
    )
    assert normalized["departure"] == "Київ"
    assert normalized["destination"] is None
    assert normalized["passengers"] == 2
    assert normalized["preferred_time"] == "вечір"
    assert normalized["budget"] == 500.0
    assert normalized["preferences"] == "купе, нижнє місце"


def test_extract_slots_disabled_returns_none(monkeypatch):
    monkeypatch.setenv("OLLAMA_SLOTS", "0")
    assert LLMClient().extract_slots("З Києва до Львова на завтра") is None


def test_extract_slots_parses_ollama_response(monkeypatch):
    monkeypatch.setenv("OLLAMA_SLOTS", "1")

    def fake_ollama(self, messages, model, temperature=0.0, json_mode=False, timeout=90):
        assert model == "gemma2:2b"
        assert json_mode is True
        assert any("Києва" in item["content"] for item in messages)
        return (
            '{"departure":"Київ","destination":"Львів","departure_date":"завтра",'
            '"passengers":2,"preferred_time":null,"budget":null,"preferences":"купе"}'
        )
    monkeypatch.setattr(LLMClient, "_ollama_chat", fake_ollama)
    slots = LLMClient().extract_slots("З Києва до Львова на завтра на 2, купе")
    assert slots is not None
    assert slots["departure"] == "Київ"
    assert slots["destination"] == "Львів"
    assert slots["passengers"] == 2
    assert slots["preferences"] == "купе"


def test_split_request_falls_back_to_rules_when_slots_off(monkeypatch):
    monkeypatch.setenv("OLLAMA_SLOTS", "0")
    slots = split_request("З Києва до Львова на 15.12.2026 на 2")
    assert slots.departure in {"Київ", "Києва"}
    assert slots.destination in {"Львів", "Львова"}
    assert slots.passengers == 2


def test_split_request_skips_llm_when_rules_see_route(monkeypatch):
    monkeypatch.setenv("OLLAMA_SLOTS", "1")
    monkeypatch.setenv("OLLAMA_SLOTS_ALWAYS", "0")
    monkeypatch.setenv("SLOT_EXTRACTOR_MODE", "hybrid")
    called = {"value": False}

    def fail_if_called(self, text, history=None):
        called["value"] = True
        raise AssertionError("LLM не має викликатися для явного маршруту")
    monkeypatch.setattr(LLMClient, "extract_slots", fail_if_called)
    slots = split_request("З Одеси до Києва на завтра", mode="hybrid")
    assert slots.departure in {"Одеса", "Одеси"}
    assert slots.destination in {"Київ", "Києва"}
    assert called["value"] is False
    assert slots.used_llm is False


def test_split_request_rules_mode_never_calls_llm(monkeypatch):
    called = {"value": False}

    def fail_if_called(self, text, history=None):
        called["value"] = True
        raise AssertionError("LLM не має викликатися в mode=rules")
    monkeypatch.setattr(LLMClient, "extract_slots", fail_if_called)
    slots = split_request("З Києва до Львова на 15.12.2026", mode="rules")
    assert slots.departure == "Київ"
    assert slots.destination == "Львів"
    assert slots.used_llm is False
    assert called["value"] is False


def test_split_request_llm_mode_uses_model(monkeypatch):
    monkeypatch.setenv("OLLAMA_SLOTS", "1")

    def fake_extract(self, text, history=None):
        return {
            "departure": "Київ",
            "destination": "Львів",
            "departure_date": "2026-12-15",
            "passengers": None,
            "preferred_time": None,
            "budget": None,
            "preferences": None,
        }
    monkeypatch.setattr(LLMClient, "extract_slots", fake_extract)
    slots = split_request("З Києва до Львова на 15.12.2026", mode="llm")
    assert slots.departure == "Київ"
    assert slots.destination == "Львів"
    assert slots.used_llm is True


def test_ground_slots_drops_hallucinated_time_and_fixes_tomorrow():
    grounded = _ground_slots_in_text(
        "З Києва до Львова на завтра на 2, купе, бюджет до 800",
        {
            "departure": "Київ",
            "destination": "Львів",
            "departure_date": "2023-10-27",
            "passengers": 2,
            "preferred_time": "після 12:00",
            "budget": 800.0,
            "preferences": "купе, швидше",
        },
    )
    assert grounded["departure_date"] == "завтра"
    assert grounded["preferred_time"] is None
    assert grounded["preferences"] == "купе"
    assert grounded["budget"] == 800.0


def test_ground_slots_drops_invented_today_when_date_absent():
    grounded = _ground_slots_in_text(
        "Хочу поїхати з Одеси до Києва",
        {
            "departure": "Одеса",
            "destination": "Київ",
            "departure_date": "сьогодні",
            "passengers": None,
            "preferred_time": None,
            "budget": None,
            "preferences": None,
        },
    )
    assert grounded["departure_date"] is None
    assert grounded["departure"] == "Одеса"
    assert grounded["destination"] == "Київ"


def test_ground_slots_drops_cities_missing_from_followup():
    grounded = _ground_slots_in_text(
        "Давай на завтра!",
        {
            "departure": "Київ",
            "destination": "Львів",
            "departure_date": "2026-12-15",
            "passengers": 1,
            "preferred_time": None,
            "budget": None,
            "preferences": None,
        },
    )
    assert grounded["departure"] is None
    assert grounded["destination"] is None
    assert grounded["departure_date"] == "завтра"


def test_explain_choice_uses_ollama(monkeypatch):
    monkeypatch.setenv("OLLAMA_SLOTS", "1")

    def fake_ollama(self, messages, model, temperature=0.0, json_mode=False, timeout=90):
        assert json_mode is False
        assert any("TEST-004" in item["content"] for item in messages)
        return "Рекомендую TEST-004, бо ціна вкладається в бюджет."
    monkeypatch.setattr(LLMClient, "_ollama_chat", fake_ollama)
    text = LLMClient().explain_choice(
        {
            "train_number": "TEST-004",
            "price": 450,
            "departure_time": "08:00",
            "reasons": ["ціна вкладається в бюджет"],
            "budget": 500,
        }
    )
    assert text is not None
    assert "TEST-004" in text
