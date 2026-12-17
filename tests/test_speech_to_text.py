import json

from app.services import speech_to_text


def test_transcribe_uses_stub_text(monkeypatch):
    monkeypatch.setenv("VOICE_STUB_TEXT", "З Києва до Львова завтра")
    result = speech_to_text.transcribe_ukrainian(b"\x00\x01\x02", mime="audio/ogg")
    assert result.text == "З Києва до Львова завтра"


def test_transcribe_without_key(monkeypatch):
    monkeypatch.delenv("VOICE_STUB_TEXT", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    result = speech_to_text.transcribe_ukrainian(b"\x00\x01\x02", mime="audio/ogg")
    assert result.text is None
    assert "GROQ_API_KEY" in result.message


def test_transcribe_calls_groq(monkeypatch):
    monkeypatch.delenv("VOICE_STUB_TEXT", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")

    class FakeResponse:
        def read(self):
            return json.dumps({"text": " квиток до Одеси "}).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_urlopen(request, timeout=60):
        assert "groq.com" in request.full_url
        assert request.get_header("Authorization") == "Bearer gsk_test"
        assert "RailMindAI" in (request.get_header("User-agent") or "")
        return FakeResponse()
    monkeypatch.setattr(speech_to_text.urllib.request, "urlopen", fake_urlopen)
    result = speech_to_text.transcribe_ukrainian(b"\xff\xd8audio", mime="audio/ogg")
    assert result.text == "квиток до Одеси"
