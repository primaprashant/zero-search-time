"""Clients for the voice backend. URLs come from voice.config (VOICE_* env vars).

STT     POST {VOICE_STT_URL}/v1/audio/transcriptions   OpenAI-compatible, WAV in -> {"text": ...}
TTS     POST {VOICE_TTS_URL}/v1/audio/speech           OpenAI-compatible, response_format "pcm"
                                                         -> 24 kHz mono PCM16, streamed as generated
Gateway ws   {VOICE_GATEWAY_URL}                         one WebSocket: PCM16 16 kHz in, PCM16 24 kHz out,
                                                         JSON control/events (ptt, interrupt, speak, ...)

Every failure of a voice server surfaces as VoiceError.
"""
from __future__ import annotations

import io
import json
import threading
import time
import wave
from collections import deque
from collections.abc import Iterator

import httpx

from voice import config

TTS_SAMPLE_RATE = 24000
GATEWAY_IN_RATE = 16000
STT_TIMEOUT_S = 60.0
TTS_TIMEOUT_S = 120.0

_http: httpx.Client | None = None
_http_lock = threading.Lock()


class VoiceError(RuntimeError):
    """A voice server is unreachable, closed the connection, or returned an error."""


def _client() -> httpx.Client:
    global _http
    with _http_lock:
        if _http is None:
            _http = httpx.Client(timeout=httpx.Timeout(TTS_TIMEOUT_S, connect=3.0))
        return _http


def _url(base: str, path: str) -> str:
    return base.rstrip("/") + path


def transcribe(wav: bytes, language: str | None = None) -> str:
    """WAV bytes (mono PCM16, any rate) -> transcript text ("" when nothing was heard)."""
    s = config.settings
    data = {"language": language or s.VOICE_LANGUAGE, "response_format": "json", "temperature": "0"}
    try:
        r = _client().post(_url(s.VOICE_STT_URL, "/v1/audio/transcriptions"), data=data,
                           files={"file": ("audio.wav", wav, "audio/wav")}, timeout=STT_TIMEOUT_S)
        r.raise_for_status()
        return (r.json().get("text") or "").strip()
    except (httpx.HTTPError, ValueError, AttributeError) as e:   # ValueError: body is not JSON
        raise VoiceError(f"STT failed ({s.VOICE_STT_URL}): {e}") from e


def synthesize(text: str, voice: str | None = None, language: str | None = None,
               cancel: threading.Event | None = None) -> Iterator[bytes]:
    """Text -> 24 kHz mono PCM16 chunks, yielded as the server generates them (play while streaming).

    Chunks always hold whole samples. When `cancel` is set, the stream stops at the next chunk and the
    HTTP request is closed, which ends generation on the server."""
    s = config.settings
    payload = {"input": text, "voice": voice or s.VOICE_TTS_VOICE,
               "language": language or s.VOICE_LANGUAGE, "response_format": "pcm"}
    try:
        with _client().stream("POST", _url(s.VOICE_TTS_URL, "/v1/audio/speech"), json=payload) as r:
            r.raise_for_status()
            pending = b""
            for chunk in r.iter_bytes():
                if cancel is not None and cancel.is_set():
                    return
                data = pending + chunk
                usable = len(data) - len(data) % 2
                pending = data[usable:]
                if usable:
                    yield data[:usable]
    except httpx.HTTPError as e:
        raise VoiceError(f"TTS failed ({s.VOICE_TTS_URL}): {e}") from e


def synthesize_wav(text: str, voice: str | None = None, language: str | None = None) -> bytes:
    """Text -> a complete WAV file (24 kHz mono PCM16), e.g. for st.audio or a download."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TTS_SAMPLE_RATE)
        for pcm in synthesize(text, voice, language):
            w.writeframes(pcm)
    return buf.getvalue()


def health(gateway: bool = False) -> dict[str, bool]:
    """Whether each voice server answers HTTP right now: {"stt": bool, "tts": bool[, "gateway": bool]}.

    True means "something answers on that host:port", not that the endpoint works; use transcribe() /
    synthesize() for a real check. The gateway probe opens a session of its own, so it is off by default:
    a single-client gateway may drop the app's live session while it runs."""
    s = config.settings
    out = {}
    for name, url in (("stt", s.VOICE_STT_URL), ("tts", s.VOICE_TTS_URL)):
        try:
            _client().get(url, timeout=2.0)
            out[name] = True
        except httpx.HTTPError:
            out[name] = False
    if gateway:
        try:
            with Gateway(open_timeout=2.0, close_timeout=1.0) as gw:
                gw.ping(timeout=2.0)
            out["gateway"] = True
        except VoiceError:
            out["gateway"] = False
    return out


class Gateway:
    """Client for the Pipecat voice gateway (protocol: voice/README.md).

        with Gateway() as gw:
            gw.ptt_start(); gw.send_audio(pcm16_16k); gw.ptt_stop()
            for ev in gw.events():           # dicts; bot audio arrives as {"type": "audio", "pcm": bytes}
                ...

    Calling send_audio() from a mic thread while another thread sends control messages is fine
    (the websockets sync client serialises sends). Read events() from one thread only.
    """

    def __init__(self, url: str | None = None, open_timeout: float = 5.0, close_timeout: float = 2.0):
        self.url = url or config.settings.VOICE_GATEWAY_URL
        self._open_timeout = open_timeout
        self._close_timeout = close_timeout
        self._cm = None
        self._ws = None
        self._pending: deque[dict] = deque()     # events read by ping() before its pong
        self.ready: dict | None = None

    def __enter__(self) -> Gateway:
        return self.connect()

    def __exit__(self, *exc) -> None:
        self.close()

    def connect(self) -> Gateway:
        try:
            from websockets.sync.client import connect
            # entered as a context manager: newer websockets warns on bare connect()
            self._cm = connect(self.url, max_size=None, open_timeout=self._open_timeout,
                               close_timeout=self._close_timeout)
            self._ws = self._cm.__enter__()
        except Exception as e:  # noqa: BLE001  - ImportError, OSError, InvalidHandshake, TimeoutError
            raise VoiceError(f"voice gateway unreachable ({self.url}): {e}") from e
        return self

    def close(self) -> None:
        if self._ws is not None:
            cm, self._cm, self._ws = self._cm, None, None
            cm.__exit__(None, None, None)

    # ---- app -> gateway
    def _raw_send(self, data: str | bytes) -> None:
        if self._ws is None:
            raise VoiceError("voice gateway is not connected")
        try:
            self._ws.send(data)
        except Exception as e:  # noqa: BLE001  - ConnectionClosed and friends
            raise VoiceError(f"voice gateway send failed: {e}") from e

    def _send(self, **msg) -> None:
        self._raw_send(json.dumps(msg, ensure_ascii=False))

    def send_audio(self, pcm16_16k: bytes) -> None:
        """Microphone audio: PCM16 mono 16 kHz. Stream it continuously; in PTT mode only the
        audio between ptt_start() and ptt_stop() is transcribed."""
        self._raw_send(pcm16_16k)

    def ptt_start(self) -> None:
        self._send(type="ptt", state="start")

    def ptt_stop(self) -> None:
        self._send(type="ptt", state="stop")

    def interrupt(self) -> None:
        """Stop the bot now (generation and playback). The gateway answers with `interrupted`."""
        self._send(type="interrupt")

    def speak(self, text: str, interrupt: bool = False) -> None:
        self._send(type="speak", text=text, interrupt=interrupt)

    def set_mode(self, mode: str) -> None:
        """"ptt" (push-to-talk) or "vad" (hands-free with barge-in)."""
        self._send(type="mode", mode=mode)

    def ping(self, timeout: float = 2.0) -> None:
        """Round-trip check. Use it when no other thread is reading events(): events that arrive
        before the pong are kept and yielded by the next events() call."""
        self._send(type="ping")
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            ev = self._recv(left)
            if ev is None:
                break
            if ev["type"] == "pong":
                return
            if ev["type"] == "ready":
                self.ready = ev
            self._pending.append(ev)
        raise VoiceError("voice gateway did not answer ping")

    # ---- gateway -> app
    def _recv(self, timeout: float | None) -> dict | None:
        """Next event, or None on timeout / clean close. Errors raise VoiceError."""
        from websockets.exceptions import ConnectionClosedOK
        if self._ws is None:
            raise VoiceError("voice gateway is not connected")
        try:
            msg = self._ws.recv(timeout=timeout)
        except (TimeoutError, ConnectionClosedOK):
            return None
        except Exception as e:  # noqa: BLE001  - ConnectionClosedError, ConcurrencyError, ...
            raise VoiceError(f"voice gateway connection lost: {e}") from e
        if isinstance(msg, bytes):
            return {"type": "audio", "pcm": msg}
        ev = json.loads(msg)
        if ev.get("type") == "ready":
            self.ready = ev
        return ev

    def events(self, timeout: float | None = None) -> Iterator[dict]:
        """Yield events until the gateway closes cleanly or `timeout` s pass without a message.

        Bot audio is yielded as {"type": "audio", "pcm": bytes} (PCM16 mono 24 kHz). On
        {"type": "interrupted"} drop whatever bot audio you have buffered. A dropped connection
        raises VoiceError."""
        while self._pending:
            yield self._pending.popleft()
        while (ev := self._recv(timeout)) is not None:
            yield ev
