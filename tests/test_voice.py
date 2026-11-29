"""Voice input (server/voice.py): reading the recording, the endpoint, and the short spoken answer.
A fake model stands in for whisper.cpp, so no speech model is needed."""

import io
import wave

import pytest
from fastapi.testclient import TestClient

import server.app as app_module
from server import config, llm, tutor, voice

client = TestClient(app_module.app, headers={"X-FDE-Token": config.API_TOKEN})


def wav(seconds: float = 1.0, rate: int = voice.RATE, channels: int = 1) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x40" * int(rate * seconds) * channels)
    return out.getvalue()


class Segment:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, samples, **options):
        self.calls.append((len(samples), float(samples[0]), options))
        return [Segment(" Why does my loop"), Segment("[BLANK_AUDIO]"), Segment(" stop early? (coughs)")]


@pytest.fixture
def fake_model(monkeypatch):
    pytest.importorskip("numpy")
    model = FakeModel()
    monkeypatch.setattr(voice, "installed", lambda: True)
    monkeypatch.setattr(voice, "_load", lambda: model)
    monkeypatch.setattr(voice, "model_file", lambda: config.ROOT / "no-such-model.bin")
    return model


def test_read_wav_checks_the_recording():
    pytest.importorskip("numpy")
    samples = voice.read_wav(wav(1.0))
    assert len(samples) == voice.RATE and round(float(samples[0]), 2) == 0.5
    for bad, words in [
        (b"not a wav", "not a WAV"),
        (wav(1.0, rate=44100), "16 kHz"),
        (wav(1.0, channels=2), "one channel"),
        (wav(0.1), "too short"),
        (wav(voice.MAX_SECONDS + 1), "longer than"),
    ]:
        with pytest.raises(ValueError, match=words):
            voice.read_wav(bad)


def test_transcribe_joins_the_words_and_drops_notes(fake_model):
    assert voice.transcribe(wav(1.0)) == "Why does my loop stop early?"
    length, first, options = fake_model.calls[0]
    assert length == voice.RATE and options["language"] == "en" and options["n_threads"] >= 1


def test_voice_endpoints(fake_model, monkeypatch):
    assert client.get("/api/voice").json() == {"ready": True, "problem": None, "model": "base.en", "downloaded": False}
    ok = client.post("/api/voice/transcribe", content=wav(1.0), headers={"Content-Type": "audio/wav"})
    assert ok.status_code == 200 and ok.json() == {"text": "Why does my loop stop early?"}
    assert client.post("/api/voice/transcribe", content=b"junk").status_code == 400
    assert client.post("/api/voice/transcribe", content=b"0" * (voice.MAX_BYTES + 1)).status_code == 413
    assert client.post("/api/voice/transcribe", content=wav(1.0), headers={"X-FDE-Token": "wrong"}).status_code == 403

    monkeypatch.setattr(voice, "installed", lambda: False)  # the optional package is missing
    status = client.get("/api/voice").json()
    assert status["ready"] is False and "requirements-voice.txt" in status["problem"]
    assert client.post("/api/voice/transcribe", content=wav(1.0)).status_code == 503
    monkeypatch.setattr(voice, "installed", lambda: True)
    monkeypatch.setenv("VOICE_INPUT", "off")
    assert client.get("/api/voice").json()["ready"] is False


def test_a_spoken_question_gets_an_answer_for_the_ear(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "stream_chat", lambda feature, label, system, history: seen.append(system) or iter(["ok"]))
    ask = [{"role": "user", "content": "Why?"}]
    list(tutor.stream_reply("tutor", ask, None, None, None, spoken=True))
    assert seen[-1][-1]["text"] == tutor.SPOKEN_RULES
    list(tutor.stream_reply("tutor", ask, None, None, None))
    assert all(tutor.SPOKEN_RULES not in b["text"] for b in seen[-1])
