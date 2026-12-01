"""Voice backend entry points: STT / TTS requests, interruption, Pipecat voice gateway. See voice/README.md.

    import voice
    text = voice.transcribe(wav_bytes)     # STT request: WAV -> text
    for pcm in voice.synthesize(text):     # TTS request: text -> 24 kHz PCM16 chunks (streamed)
        ...
    s = voice.VoiceSession()               # TTS/STT with interruption:
    s.say("..."); s.interrupt()            #   stop only, during generation or playback
    s.hear(wav)                            #   next input: interrupts, then transcribes
    with voice.Gateway() as gw:            # Pipecat gateway: mic in, bot audio out, PTT, barge-in
        ...
    voice.listen(wav); voice.speak(text)   # one turn for request/response UIs; direct or via gateway
"""
from voice.client import (
    TTS_SAMPLE_RATE,
    Gateway,
    VoiceError,
    health,
    synthesize,
    synthesize_wav,
    transcribe,
)
from voice.session import VoiceSession
from voice.turn import listen, speak, transport

__all__ = ["TTS_SAMPLE_RATE", "Gateway", "VoiceError", "VoiceSession", "health", "synthesize",
           "synthesize_wav", "transcribe", "listen", "speak", "transport"]
