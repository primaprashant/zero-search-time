"""VoiceSession: direct STT/TTS with interruption, no gateway needed.

    s = VoiceSession()                     # or VoiceSession(on_event=callback)
    s.say("納期は3月1日です。")              # returns at once; audio arrives as events
    s.interrupt()                          # stop only   -> {"type": "interrupted", "reason": "stop"}
    text = s.hear(wav)                     # next input  -> interrupts with reason "input", then STT

Events (dicts, to `on_event` or to the `events` queue), in order per turn:
    speech_started {turn}
    audio          {turn, pcm}      24 kHz mono PCM16, streamed while generating; play it in real time
    speech_generated {turn}         the server finished generating; playback is still going on
    speech_finished  {turn}         estimated end of playback (audio length from the first chunk)
    interrupted    {turn, reason}   "stop" (interrupt()), "input" (hear()), "speak" (say() over speech)
                                    -> drop buffered audio. No audio of that turn follows this event.
    transcript     {text}           from hear()
    error          {turn, message}  TTS failed

"Speaking" covers both generation and playback: interrupt() during playback of fully generated
audio still stops it (returns True and emits `interrupted`), so the caller must flush its player.
"""
from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable

from voice.client import TTS_SAMPLE_RATE, VoiceError, synthesize, transcribe

PLAYBACK_SLACK_S = 0.3        # player prebuffer + device latency, added to the playback estimate


class VoiceSession:
    def __init__(self, on_event: Callable[[dict], None] | None = None, voice: str | None = None,
                 language: str | None = None, playback_slack_s: float = PLAYBACK_SLACK_S):
        self.events: queue.Queue[dict] = queue.Queue()
        self._on_event = on_event
        self._voice = voice
        self._language = language
        self._slack = playback_slack_s
        self._lock = threading.RLock()            # re-entrant: callbacks may call interrupt()/say()
        self._turn = 0
        self._cancel: threading.Event | None = None
        self._speaking = False
        self._thread: threading.Thread | None = None

    # ---- state
    @property
    def speaking(self) -> bool:
        """True while the current turn is generating or (estimated) still playing."""
        with self._lock:
            return self._speaking

    @property
    def turn(self) -> int:
        return self._turn

    def _emit(self, ev: dict) -> None:
        if self._on_event is not None:
            self._on_event(ev)
        else:
            self.events.put(ev)

    # ---- control
    def say(self, text: str) -> int:
        """Start speaking `text` (interrupting current speech with reason "speak"). Returns the turn id."""
        with self._lock:
            self._interrupt_locked("speak")
            self._turn += 1
            turn, cancel = self._turn, threading.Event()
            self._cancel, self._speaking = cancel, True
            self._thread = threading.Thread(target=self._run, args=(turn, text, cancel), daemon=True)
            self._thread.start()
        return turn

    def interrupt(self, reason: str = "stop") -> bool:
        """Stop speech now, during generation or playback. Returns False when nothing was speaking."""
        with self._lock:
            return self._interrupt_locked(reason)

    def hear(self, wav: bytes, language: str | None = None) -> str:
        """Next user input: interrupt speech (reason "input"), then transcribe `wav`."""
        self.interrupt("input")
        text = transcribe(wav, language or self._language)
        self._emit({"type": "transcript", "text": text})
        return text

    def wait(self, timeout: float | None = None) -> bool:
        """Block until the current turn ends (finished, interrupted or failed). False on timeout."""
        t = self._thread
        if t is not None:
            t.join(timeout)
            return not t.is_alive()
        return True

    def close(self) -> None:
        self.interrupt("stop")

    # ---- internals
    def _interrupt_locked(self, reason: str) -> bool:
        if not self._speaking or self._cancel is None:
            return False
        self._cancel.set()                       # the TTS stream closes at its next chunk
        self._speaking = False
        self._emit({"type": "interrupted", "turn": self._turn, "reason": reason})
        return True

    def _run(self, turn: int, text: str, cancel: threading.Event) -> None:
        started: float | None = None
        samples = 0
        try:
            for pcm in synthesize(text, self._voice, self._language, cancel=cancel):
                with self._lock:
                    if cancel.is_set():
                        return
                    if started is None:
                        started = time.monotonic()
                        self._emit({"type": "speech_started", "turn": turn})
                    samples += len(pcm) // 2
                    self._emit({"type": "audio", "turn": turn, "pcm": pcm})
            with self._lock:
                if cancel.is_set():
                    return
                self._emit({"type": "speech_generated", "turn": turn})
            end = (started or time.monotonic()) + samples / TTS_SAMPLE_RATE + (self._slack if samples else 0)
            if cancel.wait(max(0.0, end - time.monotonic())):
                return                           # interrupted during playback
            with self._lock:
                if cancel.is_set():
                    return
                self._speaking = False
                self._emit({"type": "speech_finished", "turn": turn})
        except VoiceError as e:
            with self._lock:
                if cancel.is_set():
                    return
                self._speaking = False
                self._emit({"type": "error", "turn": turn, "message": str(e)})
