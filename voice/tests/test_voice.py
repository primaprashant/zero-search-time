import dataclasses
import io
import json
import os
import sys
import threading
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))  # repo root

import httpx  # noqa: E402
import pytest  # noqa: E402

import voice  # noqa: E402
from voice import config  # noqa: E402
from voice import client as vc  # noqa: E402
from voice import session as vs  # noqa: E402


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    """Fixed voice settings, independent of the developer's .env."""
    monkeypatch.setattr(config, "settings", dataclasses.replace(
        config.settings, VOICE_STT_URL="http://stt.test", VOICE_TTS_URL="http://tts.test",
        VOICE_TTS_VOICE="ono_anna", VOICE_GATEWAY_URL="ws://127.0.0.1:9", VOICE_LANGUAGE="ja"))


@pytest.fixture
def http(monkeypatch):
    """Route app.voice HTTP calls to a handler; returns the list of seen requests."""
    seen = []

    def install(handler):
        def wrapped(req):
            seen.append(req)
            return handler(req)
        monkeypatch.setattr(vc, "_http", httpx.Client(transport=httpx.MockTransport(wrapped)))
        return seen
    return install


# ------------------------------------------------------------------------------- STT / TTS
def test_transcribe_posts_wav_and_language(http):
    seen = http(lambda req: httpx.Response(200, json={"text": " 納期は？ "}))
    assert voice.transcribe(b"RIFFfake") == "納期は？"
    req = seen[0]
    assert str(req.url) == "http://stt.test/v1/audio/transcriptions"
    assert b'name="language"\r\n\r\nja' in req.content and b"RIFFfake" in req.content


def test_transcribe_raises_voice_error_when_server_down(http):
    def down(req):
        raise httpx.ConnectError("refused", request=req)
    http(down)
    with pytest.raises(voice.VoiceError):
        voice.transcribe(b"x")


def test_transcribe_non_json_is_voice_error(http):
    http(lambda req: httpx.Response(200, text="<html>oops</html>"))
    with pytest.raises(voice.VoiceError):
        voice.transcribe(b"x")


def test_synthesize_streams_whole_samples(http):
    seen = http(lambda req: httpx.Response(200, content=b"\x01\x02\x03\x04\x05"))
    chunks = list(voice.synthesize("こんにちは"))
    assert all(len(c) % 2 == 0 for c in chunks) and b"".join(chunks) == b"\x01\x02\x03\x04"
    assert json.loads(seen[0].content) == {"input": "こんにちは", "voice": "ono_anna", "language": "ja",
                                           "response_format": "pcm"}


def test_synthesize_server_error_is_voice_error(http):
    http(lambda req: httpx.Response(500, text="boom"))
    with pytest.raises(voice.VoiceError):
        list(voice.synthesize("x"))


def test_synthesize_stops_when_cancelled(http):
    http(lambda req: httpx.Response(200, content=b"\x00\x00" * 100))
    cancel = threading.Event()
    cancel.set()
    assert list(voice.synthesize("x", cancel=cancel)) == []


def test_synthesize_wav_is_24k_mono(http):
    http(lambda req: httpx.Response(200, content=b"\x00\x00" * 2400))
    with wave.open(io.BytesIO(voice.synthesize_wav("テスト"))) as w:
        assert (w.getframerate(), w.getnchannels(), w.getnframes()) == (24000, 1, 2400)


def test_health_reports_each_server(http):
    def handler(req):
        if req.url.host == "tts.test":
            raise httpx.ConnectError("refused", request=req)
        return httpx.Response(404)
    http(handler)
    assert voice.health() == {"stt": True, "tts": False}


# ------------------------------------------------------------------------------- VoiceSession
@pytest.fixture
def fake_tts(monkeypatch):
    """Replace synthesize() in the session: `n` chunks of 0.1 s audio, `gap` s apart, honouring cancel."""
    calls = []

    def install(n=5, gap=0.05, fail=False):
        def synth(text, voice=None, language=None, cancel=None):
            calls.append(text)
            if fail:
                raise voice_error("TTS failed")
            for _ in range(n):
                if cancel is not None and cancel.is_set():
                    return
                time.sleep(gap)
                yield b"\x00\x00" * 2400          # 0.1 s at 24 kHz
        monkeypatch.setattr(vs, "synthesize", synth)
        return calls
    return install


def voice_error(msg):
    return voice.VoiceError(msg)


def drain(s, until, timeout=3.0):
    """Collect session events until one of type `until` arrives."""
    out, deadline = [], time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            ev = s.events.get(timeout=0.05)
        except Exception:  # noqa: BLE001  - queue.Empty
            continue
        out.append(ev)
        if ev["type"] == until:
            return out
    raise AssertionError(f"no {until!r} in {[e['type'] for e in out]}")


def test_session_plays_to_the_end(fake_tts):
    fake_tts(n=2, gap=0.01)
    s = vs.VoiceSession(playback_slack_s=0.0)
    turn = s.say("こんにちは")
    evs = drain(s, "speech_finished")
    assert [e["type"] for e in evs] == ["speech_started", "audio", "audio", "speech_generated",
                                        "speech_finished"]
    assert all(e["turn"] == turn for e in evs)
    assert not s.speaking and s.interrupt() is False


def test_interrupt_during_generation_stops_audio(fake_tts):
    fake_tts(n=50, gap=0.02)
    s = vs.VoiceSession()
    s.say("長い文")
    drain(s, "audio")
    assert s.interrupt() is True
    evs = drain(s, "interrupted")
    assert evs[-1]["reason"] == "stop"
    s.wait(2.0)
    time.sleep(0.1)
    assert s.events.empty(), "no audio may follow `interrupted`"
    assert not s.speaking


def test_interrupt_during_playback_after_generation(fake_tts):
    fake_tts(n=3, gap=0.0)                       # 0.3 s of audio, generated instantly
    s = vs.VoiceSession(playback_slack_s=1.0)
    s.say("短い文")
    drain(s, "speech_generated")
    assert s.speaking                            # still playing
    assert s.interrupt() is True
    assert drain(s, "interrupted")[-1]["reason"] == "stop"
    s.wait(2.0)
    assert s.events.empty()


def test_hear_interrupts_with_reason_input(fake_tts, http):
    fake_tts(n=50, gap=0.02)
    http(lambda req: httpx.Response(200, json={"text": "次の質問"}))
    s = vs.VoiceSession()
    s.say("長い文")
    drain(s, "audio")
    assert s.hear(b"RIFF") == "次の質問"
    evs = drain(s, "transcript")
    assert [e["type"] for e in evs][-2:] == ["interrupted", "transcript"]
    assert evs[-2]["reason"] == "input"


def test_hear_while_silent_only_transcribes(http):
    http(lambda req: httpx.Response(200, json={"text": "こんにちは"}))
    s = vs.VoiceSession()
    assert s.hear(b"RIFF") == "こんにちは"
    assert [e["type"] for e in drain(s, "transcript")] == ["transcript"]


def test_say_over_speech_interrupts_with_reason_speak(fake_tts):
    fake_tts(n=50, gap=0.02)
    s = vs.VoiceSession()
    first = s.say("一つ目")
    drain(s, "audio")
    second = s.say("二つ目")
    evs = drain(s, "speech_started")
    stopped = [e for e in evs if e["type"] == "interrupted"]
    assert stopped == [{"type": "interrupted", "turn": first, "reason": "speak"}]
    assert evs[-1]["turn"] == second
    s.close()


def test_tts_failure_is_an_error_event(fake_tts):
    fake_tts(fail=True)
    s = vs.VoiceSession()
    s.say("x")
    assert drain(s, "error")[-1]["type"] == "error"
    assert not s.speaking


def test_callback_receives_events_and_may_interrupt(fake_tts):
    fake_tts(n=50, gap=0.02)
    seen = []
    s = vs.VoiceSession(on_event=lambda ev: (seen.append(ev["type"]),
                                             ev["type"] == "audio" and s.interrupt()))
    s.say("x")
    assert s.wait(2.0)
    assert seen == ["speech_started", "audio", "interrupted"]


# ------------------------------------------------------------------------------- Gateway
@pytest.fixture
def gateway_server():
    """Minimal fake voice gateway. Scripted behaviour per control message."""
    from websockets.sync.server import serve

    got = []

    def handler(ws):
        ws.send(json.dumps({"type": "ready", "mode": "ptt", "brain": "app"}))
        for msg in ws:
            if isinstance(msg, bytes):
                got.append(("audio", len(msg)))
                continue
            m = json.loads(msg)
            got.append(m)
            if m["type"] == "ping":
                ws.send(json.dumps({"type": "transcript", "text": "先に届いた", "final": True}))
                ws.send(json.dumps({"type": "pong"}))
            elif m["type"] == "speak":
                ws.send(b"\x00\x00" * 10)
                ws.send(json.dumps({"type": "bot_stopped_speaking"}))
            elif m["type"] == "interrupt":
                ws.send(json.dumps({"type": "interrupted", "reason": "client"}))
            elif m["type"] == "crash":
                raise RuntimeError("gateway crashed")   # closes with 1011 -> ConnectionClosedError

    server = serve(handler, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"ws://127.0.0.1:{server.socket.getsockname()[1]}", got
    server.shutdown()


def test_gateway_round_trip(gateway_server):
    url, got = gateway_server
    with voice.Gateway(url) as gw:
        gw.ping()
        assert gw.ready["brain"] == "app"
        gw.ptt_start()
        gw.send_audio(b"\x00\x00" * 160)
        gw.ptt_stop()
        gw.speak("はい", interrupt=True)
        gw.interrupt()
        events = list(gw.events(timeout=1.0))
    types = [e["type"] for e in events]
    assert types == ["ready", "transcript", "audio", "bot_stopped_speaking", "interrupted"]
    assert events[1]["text"] == "先に届いた"     # read by ping(), not lost
    assert {"type": "ptt", "state": "start"} in got and ("audio", 320) in got
    assert {"type": "speak", "text": "はい", "interrupt": True} in got


def test_gateway_crash_raises_voice_error(gateway_server):
    url, _ = gateway_server
    with voice.Gateway(url) as gw:
        gw._send(type="crash")
        with pytest.raises(voice.VoiceError):
            for _ in gw.events(timeout=2.0):
                pass


def test_gateway_send_after_close_is_voice_error(gateway_server):
    url, _ = gateway_server
    gw = voice.Gateway(url).connect()
    gw.close()
    with pytest.raises(voice.VoiceError):
        gw.interrupt()


def test_gateway_unreachable_raises_voice_error():
    with pytest.raises(voice.VoiceError):
        voice.Gateway("ws://127.0.0.1:9", open_timeout=1.0).connect()
