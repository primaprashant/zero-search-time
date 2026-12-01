# Request: Voice integration for the chat app (UI / Backend)

The `voice/` package (branch `e/voice`) exposes the voice backend: STT, TTS, interruption, and a client for the Pipecat voice gateway. See `voice/README.md` for setup and the full API.

This document asks the UI and Backend owners to connect the chat app to it. We propose **two phases**. The app UI is Streamlit (`app/ui/streamlit_app.py`), which handles "record, then reply" well but not streaming audio with mid-speech interruption.

- **Phase 1:** turn-based voice, buildable inside Streamlit today. **Status: a first version is implemented on `e/voice`** (mic under the search bar, `voice.listen` / `voice.speak`; see `CONNECTING.md` §4). Please review it rather than starting from scratch.
- **Phase 2:** real-time voice with streaming playback and barge-in.

Only the answer text (`card.answer`) is spoken. Citations and other card fields are shown on screen, not read aloud.

---

## Phase 1: Turn-based (record, send, play reply)

### UI request

- Record with `st.audio_input()` and pass the WAV bytes to the backend function below.
- Play the returned WAV with `st.audio(wav, autoplay=True)`.
- Show the transcribed question and the answer card in the chat history as usual.
- Add a "Stop" control that stops playback.
- If the backend raises `voice.VoiceError`, show "Voice server unavailable" and keep text chat working.

### Backend request

Provide one function:

```python
import voice
from app.decision import answer

def voice_turn(wav: bytes, company, role) -> dict:
    question = voice.transcribe(wav)                  # STT
    res = answer(question, company, role)             # existing pipeline
    audio = voice.synthesize_wav(res.card.answer)     # speak the answer text only
    return {"question": question, "card": res.card, "audio_wav": audio}
```

| | Format |
|---|---|
| Input | WAV, PCM16, mono, 16 kHz recommended (other rates are resampled by the server) |
| Output | `question` (str), `card` (existing type), `audio_wav` (WAV, PCM16, mono, 24 kHz) |
| Errors | `voice.VoiceError` for any server or connection failure |
| Empty speech | `transcribe()` returns `""`. Skip `answer()` and ask the user to repeat. |

**Limitations:** playback starts only after the whole answer has been synthesized, and "interrupt" means stopping playback in the browser.

**Measured latency** (Radeon 860M): STT about 0.5–1.3 s for one sentence; TTS faster than real time (RTF about 0.5–0.8).

---

## Phase 2: Real-time (streaming playback, interruption)

We propose using **the same WebSocket protocol as the existing voice gateway** (`voice/README.md` §2-5). Then there is one contract, and it is already implemented and tested.

### UI request (browser)

| Item | Spec |
|---|---|
| Connection | WebSocket to `ws://<backend>/ws/voice` |
| Mic audio, uplink | Convert with an AudioWorklet to **PCM16, mono, 16 kHz, little-endian**. Send binary frames of 20 ms (640 bytes). |
| Push-to-talk | On press, send `{"type":"ptt","state":"start"}`. On release, send `{"type":"ptt","state":"stop"}`. |
| Stop button | Send `{"type":"interrupt"}`. |
| Bot audio, downlink | Binary frames of **PCM16, mono, 24 kHz**. Queue them and play in order. |
| **Must** | When an `interrupted` event arrives, **drop all queued audio immediately.** |
| UI state | `transcript` → question bubble. `bot_text` → answer bubble. `bot_started_speaking` / `bot_stopped_speaking` → speaking indicator. `error` → toast. |

Optional: switch hands-free mode with `{"type":"mode","mode":"vad"}`, where the user can interrupt simply by talking. `{"type":"ping"}` returns `pong`.

### Backend request

Provide a `/ws/voice` endpoint. Streamlit cannot serve WebSockets, so this needs a small separate server (for example, FastAPI). Choose one implementation:

- **(a) Relay:** forward frames as-is between the browser and the voice gateway (`ws://<voice-host>:8765`, started with `--brain app`). This is the least code, but the gateway then calls the answer pipeline itself.
- **(b) Own session (recommended if the app owns `answer()`):** build the endpoint on `voice.VoiceSession`:
  - Buffer uplink audio between `ptt start` and `ptt stop`.
  - On `ptt stop`: `text = s.hear(wav)` → send `transcript` → `answer()` → send `bot_text` → `s.say(card.answer)`.
  - On `ptt start` or `interrupt`: `s.interrupt()`.
  - Map session events to the wire: `audio` → binary frame, `speech_started` → `bot_started_speaking`, `speech_finished` → `bot_stopped_speaking`, `interrupted` → `interrupted` (pass `reason` through), `error` → `error`.

Event names and payloads must match the gateway table in `voice/README.md` §2-5.

**Guarantees from `voice/`:**
- After `interrupted`, no further audio for that turn is emitted.
- Interruption works both while audio is being generated and while it is still playing.
- Measured: 0 audio chunks after `interrupt()`, internal stop within 0.08 s. Gateway: PTT release → first audio 1.58 s.

---

## Configuration

Set in `.env` (defaults shown):

```ini
VOICE_STT_URL=http://127.0.0.1:8178
VOICE_TTS_URL=http://127.0.0.1:8082
VOICE_TTS_VOICE=ono_anna
VOICE_GATEWAY_URL=ws://127.0.0.1:8765
VOICE_LANGUAGE=ja
```

If the voice servers run on another machine, follow `voice/CONNECTING.md`: connect through the gateway only (`VOICE_GATEWAY_URL=ws://<voice-host-ip>:8765`).

Check connectivity with `python -m voice health`.

## Questions for the UI / Backend owners

1. Is Phase 1 acceptable as the first milestone, or is mid-speech interruption (Phase 2) needed now?
2. For Phase 2, relay (a) or own session (b)?
3. Will the voice servers run on the same machine as the backend, or on a separate machine on the LAN?

## Known issue

STT sometimes misrecognizes company names (for example, 架空商事 → 架空障子). Normalize company names before search.
