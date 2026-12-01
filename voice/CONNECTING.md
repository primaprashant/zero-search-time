# Connecting to the voice backend from another machine

These rules describe how a client on another PC (the chat app UI or backend) reaches the voice server PC. The setup has been verified: a client on a second PC on the same network connected to the gateway and ran push-to-talk and interrupt end to end.

## 1. What is reachable from outside

| Service | Port | Listens on | Reachable from other PCs |
|---|---|---|---|
| **Voice gateway (Pipecat, WebSocket)** | **8765** | `0.0.0.0` when started with `-GatewayHost 0.0.0.0` | **Yes. This is the external entry point.** |
| STT (whisper-server) | 8178 | `127.0.0.1` | No. Used by the gateway internally. |
| TTS (speech serve) | 8082 | `127.0.0.1` | No. Used by the gateway internally. |

**Rule: external clients connect only to the gateway (`ws://<voice-host>:8765`).** STT and TTS stay local to the voice server PC.

As a result, `voice.Gateway`, `voice.listen` and `voice.speak` work from another PC (the last two pick the gateway automatically; see §4). `voice.transcribe`, `voice.synthesize` and `voice.VoiceSession` call STT/TTS directly, so they work only on the voice server PC unless you also open 8178/8082 (see §5).

## 2. Voice server PC (one-time setup)

1. Start the resident voice stack with the gateway listening on all interfaces:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\start_voice_stack.ps1 -Brain app -GatewayHost 0.0.0.0
   ```

   The watchdog keeps STT, TTS and the gateway running and restarts them if a port goes down. To stop: `scripts\stop_voice_stack.ps1`.

2. Open port 8765 for the local subnet only. Run this in an **administrator** PowerShell:

   ```powershell
   New-NetFirewallRule -DisplayName "Voice Gateway 8765" -Direction Inbound -Protocol TCP `
     -LocalPort 8765 -Action Allow -Profile Private,Public -RemoteAddress LocalSubnet
   ```

   `-Profile Public` is included because Wi-Fi networks are often classified as Public. `-RemoteAddress LocalSubnet` keeps the port closed to anything outside the local network.

3. Find the server's IP address and share it with the clients:

   ```powershell
   Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" } | Select-Object InterfaceAlias, IPAddress
   ```

## 3. Client PC (chat app UI / backend)

1. Check that the port is reachable:

   ```powershell
   Test-NetConnection <voice-host-ip> -Port 8765    # TcpTestSucceeded : True
   ```

2. Point the app at the gateway in `.env`:

   ```ini
   VOICE_GATEWAY_URL=ws://<voice-host-ip>:8765
   ```

3. Verify from the repo:

   ```bash
   python -m voice health --gateway    # gateway: True (stt/tts are False from another PC; that is expected)
   ```

4. Connect with the protocol in `README.md` §2-5:

   ```python
   import voice
   with voice.Gateway() as gw:            # uses VOICE_GATEWAY_URL
       gw.ptt_start(); gw.send_audio(pcm16_16k); gw.ptt_stop()
       for ev in gw.events():
           ...                            # transcript / audio (24 kHz) / interrupted ...
   ```

Wire format summary:

| Direction | Payload |
|---|---|
| Client → gateway, binary | Mic audio, PCM16, mono, 16 kHz, 20 ms (640-byte) frames |
| Client → gateway, JSON | `ptt` start/stop, `interrupt`, `speak`, `mode`, `ping` |
| Gateway → client, binary | Bot audio, PCM16, mono, 24 kHz |
| Gateway → client, JSON | `ready`, `transcript`, `bot_text`, `bot_started_speaking`, `bot_stopped_speaking`, `interrupted`, `error`, `pong` |

On `interrupted`, the client must drop any queued playback audio.

## 4. Rules for the chat app UI (implemented)

The same rule applies to the chat app: **the browser never talks to the voice server PC directly.** The Streamlit server is the only voice client.

```
Browser (mic recording, audio player)
   │  Streamlit (st.audio_input / st.audio)
   ▼
Chat app server: app/ui/streamlit_app.py → voice.listen() / voice.speak()
   │  VOICE_TRANSPORT=gateway → ws://<voice-host-ip>:8765   (VOICE_GATEWAY_URL)
   │  VOICE_TRANSPORT=direct  → http://…:8178 / :8082     (same PC, or §5)
   ▼
Voice server PC: gateway :8765 → STT :8178 / TTS :8082 (local only)
```

How it works in the UI:

1. The user records a question with the "Ask by voice" mic beside the question field (16 kHz WAV).
2. `voice.listen(wav)` transcribes it. The text becomes the question, and the normal answer flow runs.
3. `voice.speak(card.answer)` synthesizes only the answer text and plays it once with autoplay. The player includes pause, seek, and Stop controls.
4. Typed questions and demo buttons are not spoken automatically; their "Listen to answer" button uses the same player.

Settings on the chat app server (`.env`):

```ini
VOICE_TRANSPORT=auto                        # auto | direct | gateway
VOICE_GATEWAY_URL=ws://<voice-host-ip>:8765
```

- `auto` (default) uses direct HTTP when STT and TTS answer, which is the case only on the voice server PC itself. Otherwise it uses the gateway. The choice is re-checked every 30 s.
- From another PC, `auto` resolves to `gateway` with no extra firewall rules.
- **The gateway must run with `-Brain app`.** With `echo` or `llm`, the gateway answers by itself.
- Browsers allow microphone access only on `https://` or `http://localhost`. When the chat app is opened from another machine, serve it over HTTPS.

Latency of one spoken turn (Radeon 860M):

| Step | Gateway | Direct |
|---|---|---|
| STT of one sentence | about 1.7 s | about 0.5–1.3 s |
| Answer audio ready | about the audio length (the gateway sends audio in real time) | about half the audio length (RTF 0.5–0.8) |

Playback starts only when the whole answer audio has arrived, which is a limit of Streamlit. For streaming playback and mid-speech interruption, see Phase 2 in `INTEGRATION_REQUEST.md`.

## 5. Optional: exposing STT/TTS directly

Use this only if a remote app must call `voice.transcribe` / `voice.synthesize` / `voice.VoiceSession`, for example for Phase 1 in `INTEGRATION_REQUEST.md` running on another PC.

- Restart whisper-server and speech serve with `--host 0.0.0.0`.
- Add firewall rules for 8178 and 8082 the same way as for 8765, with `-RemoteAddress LocalSubnet`.
- On the client, set `VOICE_STT_URL=http://<voice-host-ip>:8178` and `VOICE_TTS_URL=http://<voice-host-ip>:8082`.

## 6. Limitations and security

- **No authentication and no TLS.** Anyone on the same subnet can connect, and audio travels unencrypted. Use only on a trusted network, and do not forward these ports to the internet.
- **One client at a time** on the gateway. Have a single backend own the connection and fan out to users if needed.
- Do not commit real IP addresses or `.env` files. Keep `<voice-host-ip>` in docs and set the real value in `.env`.

## 7. Troubleshooting

| Symptom | Check |
|---|---|
| `Test-NetConnection` fails | Is the gateway on `0.0.0.0`? (`Get-NetTCPConnection -LocalPort 8765` shows `0.0.0.0`). Does the firewall rule exist? Are both PCs on the same subnet? |
| Connection works, then drops | The watchdog may be restarting the gateway. Check `voice-bench\logs\voice_stack.json` on the server PC. |
| `health` shows `stt: False, tts: False` from a client | Expected. STT/TTS are local-only (§1). |
| No audio after `interrupt` | Expected. The client must also flush its own playback queue on `interrupted`. |
