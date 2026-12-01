import dataclasses
import io
import json
import os
import sys
import threading
import wave

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import pytest  # noqa: E402

import voice  # noqa: E402
from voice import config  # noqa: E402
from voice import turn  # noqa: E402


@pytest.fixture
def use(monkeypatch):
    """Point voice at a gateway URL with a given transport, independent of .env."""
    def install(transport, url="ws://127.0.0.1:9"):
        monkeypatch.setattr(config, "settings", dataclasses.replace(
            config.settings, VOICE_STT_URL="http://stt.test", VOICE_TTS_URL="http://tts.test",
            VOICE_GATEWAY_URL=url, VOICE_TRANSPORT=transport))
        monkeypatch.setattr(turn, "_auto_cache", None)
    return install


@pytest.fixture
def gateway():
    """Fake gateway: ptt_stop -> transcript; speak -> audio with a premature bot_stopped_speaking mid-way."""
    from websockets.sync.server import serve

    got = []

    def handler(ws):
        ws.send(json.dumps({"type": "ready", "mode": "ptt", "brain": "app"}))
        for msg in ws:
            if isinstance(msg, bytes):
                got.append(len(msg))
                continue
            m = json.loads(msg)
            if m["type"] == "ptt" and m["state"] == "stop":
                ws.send(json.dumps({"type": "transcript", "text": " 納期は？ ", "final": True}))
            elif m["type"] == "speak":
                ws.send(json.dumps({"type": "bot_started_speaking"}))
                ws.send(b"\x01\x00" * 100)
                ws.send(json.dumps({"type": "bot_stopped_speaking"}))     # short TTS gap
                ws.send(json.dumps({"type": "bot_started_speaking"}))
                ws.send(b"\x02\x00" * 200)
                ws.send(json.dumps({"type": "bot_stopped_speaking"}))     # real end

    server = serve(handler, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"ws://127.0.0.1:{server.socket.getsockname()[1]}", got
    server.shutdown()


def wav(rate, channels=1, n=1600):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x10\x00" * n * channels)
    return buf.getvalue()


def test_pcm16_mono_resamples_and_downmixes():
    out = turn.pcm16_mono(wav(48000, channels=2, n=4800), 16000)   # 0.1 s stereo 48 kHz
    assert len(out) == 2 * 1600
    assert out[:2] == b"\x10\x00"


def test_pcm16_mono_rejects_non_wav():
    with pytest.raises(voice.VoiceError):
        turn.pcm16_mono(b"not a wav", 16000)


def test_listen_via_gateway_sends_20ms_frames(use, gateway):
    url, got = gateway
    use("gateway", url)
    assert voice.listen(wav(16000, n=1000)) == "納期は？"
    assert got and max(got) == 640 and sum(got) == 2000


def test_speak_via_gateway_survives_early_stop(use, gateway, monkeypatch):
    url, _ = gateway
    use("gateway", url)
    monkeypatch.setattr(turn, "_END_GRACE_S", 0.3)
    with wave.open(io.BytesIO(voice.speak("こんにちは")), "rb") as w:
        assert (w.getframerate(), w.getnframes()) == (voice.TTS_SAMPLE_RATE, 300)


def test_auto_falls_back_to_gateway_when_http_is_down(use, monkeypatch):
    use("auto")
    monkeypatch.setattr(turn, "health", lambda: {"stt": False, "tts": False})
    assert voice.transport() == "gateway"


def test_auto_prefers_direct_and_forwards_stt_language(use, monkeypatch):
    use("auto")
    calls = []
    monkeypatch.setattr(turn, "health", lambda: {"stt": True, "tts": True})

    def transcribe(wav, language=None):
        calls.append(language)
        return "direct"

    monkeypatch.setattr(turn, "transcribe", transcribe)
    assert voice.transport() == "direct"
    assert voice.listen(b"x", language="ja") == "direct"
    assert calls == ["ja"]


def test_direct_speak_forwards_answer_language(use, monkeypatch):
    use("direct")
    calls = []

    def synthesize(text, language=None):
        calls.append((text, language))
        return b"wav"

    monkeypatch.setattr(turn, "synthesize_wav", synthesize)
    assert voice.speak("Delivery is March 1.", language="en") == b"wav"
    assert calls == [("Delivery is March 1.", "en")]


def test_bad_transport_is_voice_error(use):
    use("carrier-pigeon")
    with pytest.raises(voice.VoiceError):
        voice.transport()
