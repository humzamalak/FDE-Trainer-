"""Speech to text for the tutor's microphone button. It runs on this computer's processor with
whisper.cpp (the pywhispercpp package), so your voice never leaves the computer.

The package is optional: `pip install -r requirements-voice.txt`. Without it the microphone
button is not shown. The speech model (about 150 MB for base.en) is downloaded once, on first use.
Reading replies aloud needs nothing here: the browser does that with the voices of the computer.
"""

from __future__ import annotations

import importlib.util
import io
import os
import re
import threading
import wave
from pathlib import Path
from typing import Any

from server import config

RATE = 16000  # the page records 16 kHz, one channel, 16-bit: what Whisper expects
MAX_SECONDS = 90
MAX_BYTES = RATE * 2 * MAX_SECONDS + 4096
INSTALL_HELP = "Voice input is not installed. Run: pip install -r requirements-voice.txt, then restart the app."
# Whisper writes notes such as [BLANK_AUDIO] or (silence) when nobody speaks.
NOTE_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)")

_lock = threading.Lock()  # one transcription at a time: the model is not safe to share between threads
_model: Any = None
_model_name = ""


def installed() -> bool:
    """True when the optional pywhispercpp package is installed. It is looked up, not imported."""
    return importlib.util.find_spec("pywhispercpp") is not None


def model_file() -> Path:
    """Where pywhispercpp keeps the file of the chosen speech model. Call it only when the package is installed."""
    from pywhispercpp.constants import MODELS_DIR

    return Path(MODELS_DIR) / f"ggml-{config.whisper_model()}.bin"


def status() -> dict:
    """What the page needs to know: can it show the microphone, and is the first use a download."""
    if not config.voice_input():
        return {"ready": False, "problem": "Voice input is switched off (VOICE_INPUT=off).", "model": "", "downloaded": False}
    if not installed():
        return {"ready": False, "problem": INSTALL_HELP, "model": config.whisper_model(), "downloaded": False}
    return {"ready": True, "problem": None, "model": config.whisper_model(), "downloaded": model_file().exists()}


def read_wav(data: bytes) -> Any:
    """16 kHz mono 16-bit WAV bytes -> the samples as numbers from -1 to 1. ValueError says what is wrong."""
    import numpy as np

    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE):
                raise ValueError("The recording must be 16 kHz, one channel, 16-bit.")
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as exc:
        raise ValueError("The recording is not a WAV file.") from exc
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if len(samples) < RATE * 0.3:
        raise ValueError("The recording is too short. Hold on a little longer and speak.")
    if len(samples) > RATE * MAX_SECONDS:
        raise ValueError(f"The recording is longer than {MAX_SECONDS} seconds.")
    return samples


def _load() -> Any:
    """The speech model, loaded on first use and again when WHISPER_MODEL changes. The caller holds _lock."""
    global _model, _model_name
    name = config.whisper_model()
    if _model is None or _model_name != name:
        from pywhispercpp.model import Model

        _model = Model(name, redirect_whispercpp_logs_to=None, print_progress=False, print_realtime=False)
        _model_name = name
    return _model


def transcribe(data: bytes) -> str:
    """The words in a recording. The first call loads the model (and downloads it if it is not there yet)."""
    samples = read_wav(data)
    with _lock:
        model = _load()
        options: dict[str, Any] = {"n_threads": max(1, min(8, (os.cpu_count() or 4) // 2))}
        if config.whisper_model().split("-")[0].endswith(".en"):
            options["language"] = "en"
        segments = model.transcribe(samples, **options)
    text = " ".join(NOTE_RE.sub("", s.text).strip() for s in segments)
    return " ".join(text.split())
