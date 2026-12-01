"""Command-line checks for the voice backend.

    python -m voice health [--gateway]          which servers answer
    python -m voice say "テキスト" [-o out.wav]   TTS request; prints timing, saves a WAV
    python -m voice stt recording.wav           STT request; prints the transcript
    python -m voice roundtrip "テキスト"          TTS -> STT, to check both at once
"""
from __future__ import annotations

import argparse
import io
import sys
import time
import wave
from pathlib import Path

import voice
from voice import config


def _say(text: str, out: Path) -> bytes:
    t0 = time.perf_counter()
    first = None
    pcm = bytearray()
    for chunk in voice.synthesize(text):
        first = first if first is not None else time.perf_counter() - t0
        pcm += chunk
    total = time.perf_counter() - t0
    dur = len(pcm) / 2 / voice.TTS_SAMPLE_RATE
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(voice.TTS_SAMPLE_RATE)
        w.writeframes(bytes(pcm))
    out.write_bytes(buf.getvalue())
    rtf = total / dur if dur else float("nan")
    print(f"TTS  first audio {first or 0:.2f}s / total {total:.2f}s / audio {dur:.1f}s (RTF {rtf:.2f}) -> {out}")
    return buf.getvalue()


def _stt(wav: bytes) -> str:
    t0 = time.perf_counter()
    text = voice.transcribe(wav)
    print(f"STT  {time.perf_counter() - t0:.2f}s => {text!r}")
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m voice", description="voice backend checks")
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("health")
    h.add_argument("--gateway", action="store_true", help="also open a gateway session")
    s = sub.add_parser("say")
    s.add_argument("text")
    s.add_argument("-o", "--out", type=Path, default=Path("voice_say.wav"))
    t = sub.add_parser("stt")
    t.add_argument("wav", type=Path)
    r = sub.add_parser("roundtrip")
    r.add_argument("text")
    args = ap.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")   # Japanese on the Windows console
    s_ = config.settings
    try:
        if args.cmd == "health":
            print(f"STT {s_.VOICE_STT_URL}  TTS {s_.VOICE_TTS_URL}  gateway {s_.VOICE_GATEWAY_URL}")
            res = voice.health(gateway=args.gateway)
            print(res)
            return 0 if all(res.values()) else 1
        if args.cmd == "say":
            _say(args.text, args.out)
        elif args.cmd == "stt":
            _stt(args.wav.read_bytes())
        elif args.cmd == "roundtrip":
            _stt(_say(args.text, Path("voice_roundtrip.wav")))
    except voice.VoiceError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
