"""One request/response voice turn, for UIs like Streamlit: speech -> text, text -> speech (WAV).

    text = voice.listen(wav)       # STT
    wav  = voice.speak(text)       # TTS, a complete WAV (24 kHz)

The transport follows CONNECTING.md: from another PC only the gateway (:8765) is reachable.
VOICE_TRANSPORT picks the path:
    direct   STT/TTS over HTTP (fast; needs 8178/8082 reachable, i.e. the voice server PC)
    gateway  through the Pipecat gateway (works from any PC on the LAN; TTS audio arrives in real time)
    auto     direct if STT and TTS answer, otherwise gateway (default)
"""
from __future__ import annotations

import array
import io
import sys
import threading
import time
import wave

from voice import config
from voice.client import TTS_SAMPLE_RATE, Gateway, VoiceError, health, synthesize_wav, transcribe

GATEWAY_IN_RATE = 16000
_FRAME_BYTES = 640                  # 20 ms of PCM16 mono at 16 kHz
_AUTO_TTL_S = 30.0
_END_GRACE_S = 1.0               # silence after bot_stopped_speaking that ends a gateway speak()
_auto_lock = threading.Lock()
_auto_cache: tuple[float, str] | None = None


def transport() -> str:
    """The transport listen()/speak() will use: 'direct', 'gateway' or 'aiand' (STT only)."""
    global _auto_cache
    mode = config.settings.VOICE_TRANSPORT.lower()
    if mode in ("direct", "gateway", "aiand"):
        return mode
    if mode != "auto":
        raise VoiceError(f"VOICE_TRANSPORT must be auto, direct, gateway or aiand, not {mode!r}")
    with _auto_lock:
        now = time.monotonic()
        if _auto_cache is None or now - _auto_cache[0] > _AUTO_TTL_S:
            h = health()
            _auto_cache = (now, "direct" if h["stt"] and h["tts"] else "gateway")
        return _auto_cache[1]


def listen(wav: bytes, timeout: float = 20.0, language: str | None = None) -> str:
    """Transcribe a WAV recording. Returns "" if nothing was heard.

    Direct STT uses `language` when given; the gateway uses its server-side language setting.
    """
    mode = transport()
    if mode == "aiand":
        return transcribe_aiand(wav, timeout=timeout)
    if mode == "direct":
        return transcribe(wav, language=language)
    pcm = pcm16_mono(wav, GATEWAY_IN_RATE)
    with Gateway() as gw:
        gw.ptt_start()
        for i in range(0, len(pcm), _FRAME_BYTES):
            gw.send_audio(pcm[i:i + _FRAME_BYTES])
        gw.ptt_stop()
        for ev in gw.events(timeout=timeout):
            if ev["type"] == "transcript" and ev.get("final", True):
                return (ev.get("text") or "").strip()
            if ev["type"] == "error":
                raise VoiceError(f"gateway: {ev.get('message', ev)}")
    raise VoiceError(f"gateway: no transcript within {timeout:.0f} s")


AIAND_STT_PROMPT = ("言語: 日本語。音声を日本語（漢字・かな）でそのまま文字起こししてください。"
                    "社内の業務用語の例: 納期、保守契約、議事録、仕様書、提案書、定例会議、決定事項、"
                    "次のアクション、電源要件、値引き率、架空商事。")


def transcribe_aiand(wav: bytes, timeout: float = 20.0) -> str:
    """STT on the ai& endpoint (VOICE_AIAND_STT_MODEL), sent as input_audio over chat completions."""
    import base64

    import openai

    from app.decision import llm
    try:
        r = llm.client().chat.completions.create(
            model=config.settings.VOICE_AIAND_STT_MODEL, timeout=timeout,
            messages=[{"role": "system", "content": AIAND_STT_PROMPT},
                      {"role": "user", "content": [{"type": "input_audio", "input_audio": {
                "data": base64.b64encode(wav).decode(), "format": "wav"}}]}])
    except (openai.APIError, llm.LLMError) as e:
        raise VoiceError(f"ai& STT: {e}") from e
    return (r.choices[0].message.content or "").strip().rstrip("、。,. ")


def speak(text: str, timeout: float = 20.0, language: str | None = None) -> bytes:
    """Synthesize `text` and return one WAV (PCM16 mono 24 kHz).

    Direct TTS uses `language` when given; the gateway uses its server-side language setting.
    """
    mode = transport()
    if mode == "aiand":
        raise VoiceError("text-to-speech is off (VOICE_TRANSPORT=aiand is speech-to-text only)")
    if mode == "direct":
        return synthesize_wav(text, language=language)
    pcm = bytearray()
    with Gateway() as gw:
        gw.speak(text, interrupt=True)
        stopped = False      # bot_stopped_speaking seen; the gateway also sends it on short TTS gaps,
        while True:          # so the turn ends only after it plus _END_GRACE_S of silence
            ev = gw._recv(_END_GRACE_S if stopped else timeout)
            if ev is None:
                break
            kind = ev["type"]
            if kind == "audio":
                pcm += ev["pcm"]
                stopped = False
            elif kind == "bot_started_speaking":
                stopped = False
            elif kind == "bot_stopped_speaking" and pcm:
                stopped = True
            elif kind == "error":
                raise VoiceError(f"gateway: {ev.get('message', ev)}")
            elif kind == "interrupted" and pcm:
                raise VoiceError(f"gateway: speech interrupted ({ev.get('reason')})")
    if not pcm:
        raise VoiceError(f"gateway: no audio within {timeout:.0f} s")
    return wav_bytes(bytes(pcm), TTS_SAMPLE_RATE)


# ---------------------------------------------------------------------------- audio helpers
def wav_bytes(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def pcm16_mono(wav: bytes, rate: int) -> bytes:
    """WAV (PCM16, any channel count / rate) -> raw PCM16 mono at `rate`."""
    try:
        with wave.open(io.BytesIO(wav), "rb") as w:
            ch, width, src_rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
            frames = w.readframes(w.getnframes())
    except (wave.Error, EOFError) as e:
        raise VoiceError(f"not a WAV file: {e}") from e
    if width != 2:
        raise VoiceError(f"WAV must be 16-bit PCM, got {8 * width}-bit")
    s = array.array("h", frames)
    if sys.byteorder == "big":
        s.byteswap()
    if ch > 1:
        s = array.array("h", (sum(s[i:i + ch]) // ch for i in range(0, len(s) - ch + 1, ch)))
    if src_rate != rate and len(s) > 1:
        n = max(1, round(len(s) * rate / src_rate))
        step = (len(s) - 1) / max(1, n - 1)
        out = array.array("h", bytes(2 * n))
        for j in range(n):
            x = j * step
            i = int(x)
            f = x - i
            nxt = s[i + 1] if i + 1 < len(s) else s[i]
            out[j] = int(s[i] + (nxt - s[i]) * f)
        s = out
    if sys.byteorder == "big":
        s.byteswap()
    return s.tobytes()
