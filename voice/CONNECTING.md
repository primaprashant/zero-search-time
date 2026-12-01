# Connecting to the voice backend from another machine

These rules describe how a client on another PC (the chat app UI or backend) reaches the voice server PC. The setup has been verified: a client on a second PC on the same network connected to the gateway and ran push-to-talk and interrupt end to end.

## 1. What is reachable from outside

| Service | Port | Listens on | Reachable from other PCs |
|---|---|---|---|
| **Voice gateway (Pipecat, WebSocket)** | **8765** | `0.0.0.0` when started with `-GatewayHost 0.0.0.0` | **Yes. This is the external entry point.** |
| STT (whisper-server) | 8178 | `127.0.0.1` | No. Used by the gateway internally. |
| TTS (speech serve) | 8082 | `127.0.0.1` | No. Used by the gateway internally. |

**Rule: external clients connect only to the gateway (`ws://<voice-host>:8765`).** STT and TTS stay local to the voice server PC.

As a result, `voice.Gateway` works from another PC. `voice.transcribe`, `voice.synthesize` and `voice.VoiceSession` call STT/TTS directly, so they work only on the voice server PC unless you also open 8178/8082 (see §5).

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

## 4. Rules for the chat app UI

The same rule applies to the chat app: **the browser never talks to the voice server PC directly.**

```
Browser (mic / speaker)
   │  WebSocket /ws/voice (same message format as the gateway)
   ▼
Chat app backend
   │  ws://<voice-host-ip>:8765   (VOICE_GATEWAY_URL)
   ▼
Voice server PC: gateway :8765 → STT :8178 / TTS :8082 (local only)
```

- The backend holds `VOICE_GATEWAY_URL` and relays frames between the browser and the gateway.
- The browser only needs the backend's address. No extra firewall rules are needed on the client side.
- Browsers allow microphone access only on `https://` or `http://localhost`. Serve the chat app over HTTPS, or open it on the same machine as the browser, when using the mic.
- See `INTEGRATION_REQUEST.md` for the UI and backend work items.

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
