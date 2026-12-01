# voice — 音声バックエンドの入口（STT / TTS / 割り込み / 音声ゲートウェイ）

このフォルダは、チャットアプリから音声バックエンドを使うための入口です。アプリ本体（`app/`）には依存していません。`answer()` や UI へのつなぎ込みは、このフォルダの外で行います。

| 層 | 既定の URL | 中身 |
|---|---|---|
| STT | `http://127.0.0.1:8178` | whisper.cpp `whisper-server`（large-v3-turbo q5_0、Vulkan）。OpenAI 互換 `POST /v1/audio/transcriptions` |
| TTS | `http://127.0.0.1:8082` | speech.cpp `speech serve`（Qwen3-TTS 0.6B CustomVoice Q4_K、声 `ono_anna`、Vulkan）。OpenAI 互換 `POST /v1/audio/speech`、ストリーミング |
| 音声ゲートウェイ | `ws://127.0.0.1:8765` | Pipecat。WebSocket 1本でマイク音声の入力・ボット音声の出力・PTT・VAD 割り込み・割り込み停止 |

```
voice/
├── __init__.py      公開 API（transcribe / synthesize / synthesize_wav / health / VoiceSession / Gateway / VoiceError）
├── __main__.py      動作確認コマンド（python -m voice ...）
├── client.py        STT / TTS の HTTP クライアント、Gateway（WebSocket）
├── session.py       VoiceSession（TTS の割り込み、次の入力）
├── turn.py          listen / speak（1往復。直接 HTTP かゲートウェイ経由かを自動で選ぶ。チャット UI が使う）
├── config.py        VOICE_* 環境変数
├── requirements.txt
└── tests/test_voice.py
```

---

## 1. セットアップ

### 1-1. 音声サーバー（音声サーバー用の PC）

サーバー本体はこのリポジトリに含まれていません。音声サーバー用の PC（AMD Radeon 860M、Windows）で起動します。

```powershell
# STT :8178 + TTS :8082（GPU / Vulkan）
powershell -ExecutionPolicy Bypass -File C:\Users\aiand\Desktop\aiand_20261201\scripts\start_servers.ps1

# 音声ゲートウェイ :8765（PTT や VAD 割り込みを使う場合のみ）
cd C:\Users\aiand\Desktop\aiand_20261201
python voice_gateway.py --mode ptt --brain app
```

- バイナリとモデルは `C:\Users\aiand\voice-bench\` にあります（whisper/、speech/、models/、qwen/）。
- GPU メモリの使用量は STT と TTS を合わせて約1.8GB です。
- 停止するとき: `Get-Process whisper-server,speech | Stop-Process`

### 1-2. クライアント（このリポジトリ）

```bash
cd zero-search-time
python -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r voice/requirements.txt
```

`.env`（リポジトリ直下。未設定なら下の既定値を使います）:

```ini
VOICE_STT_URL=http://127.0.0.1:8178
VOICE_TTS_URL=http://127.0.0.1:8082
VOICE_TTS_VOICE=ono_anna
VOICE_GATEWAY_URL=ws://127.0.0.1:8765
VOICE_LANGUAGE=ja                 # STT と TTS の言語。auto にすると STT が言語を自動判定
VOICE_TRANSPORT=auto              # listen / speak の経路: auto / direct / gateway
```

別の PC から使う場合は [`CONNECTING.md`](CONNECTING.md) を参照してください（外部から接続できるのはゲートウェイ :8765 だけです）。UI / Backend への依頼は [`INTEGRATION_REQUEST.md`](INTEGRATION_REQUEST.md) にあります。

### 1-3. 動作確認

```bash
python -m voice health                    # {'stt': True, 'tts': True}
python -m voice health --gateway          # ゲートウェイも確認（ゲートウェイに1回接続する）
python -m voice say "納期は3月1日です。"    # TTS。最初の音声までの時間と RTF を表示し、voice_say.wav に保存
python -m voice stt voice_say.wav         # STT
python -m voice roundtrip "架空商事の納期は3月1日です。"   # TTS → STT をまとめて確認
pytest voice/tests                        # サーバーなしで動くテスト（HTTP とゲートウェイは偽物を使う）
```

---

## 2. データの送り方

### 2-1. 音声フォーマット

| 向き | 形式 |
|---|---|
| STT へ送る | **WAV**（PCM16、モノラル。16 kHz 推奨。ほかのサンプルレートもサーバー側で変換される） |
| TTS から届く | **生の PCM16、モノラル、24 kHz**（ヘッダーなし、リトルエンディアン）。生成しながら少しずつ届く |
| ゲートウェイへ送る | WebSocket のバイナリフレームで、**PCM16、モノラル、16 kHz**（20 ms = 640 バイトごとが目安） |
| ゲートウェイから届く | WebSocket のバイナリフレームで、**PCM16、モノラル、24 kHz**（実時間のペースで届く） |

### 2-2. STT（文字起こし）

HTTP で直接送る場合:

```bash
curl -s http://127.0.0.1:8178/v1/audio/transcriptions \
  -F file=@question.wav -F language=ja -F response_format=json -F temperature=0
# {"text":"架空商事案件の納期は？"}
```

Python:

```python
import voice
text = voice.transcribe(wav_bytes)              # 何も聞き取れなかった場合は ""
text = voice.transcribe(wav_bytes, language="en")
```

### 2-3. TTS（読み上げ）

HTTP で直接送る場合:

```bash
curl -s http://127.0.0.1:8082/v1/audio/speech -H "Content-Type: application/json" \
  -d '{"input":"納期は3月1日です。","voice":"ono_anna","language":"ja","response_format":"pcm"}' \
  --output answer.pcm             # 24 kHz / mono / PCM16 の生データ
```

Python:

```python
for pcm in voice.synthesize("納期は3月1日です。"):   # 最初の音声は約0.15秒で届く
    player.write(pcm)                              # 届いた順に再生すればよい（生成は実時間より速い）
wav = voice.synthesize_wav("…")                    # WAV 1ファイルにまとめる（例: st.audio(wav)）

stop = threading.Event()
for pcm in voice.synthesize("…", cancel=stop):     # stop.set() すると次の音声で止まり、通信も閉じる
    ...
```

### 2-3b. 1往復：`listen` / `speak`（チャット UI 用）

```python
text = voice.listen(wav)          # 録音 WAV -> 文字。聞き取れなければ ""
wav  = voice.speak(answer_text)   # 文字 -> WAV 1ファイル（24 kHz）
voice.transport()                 # "direct" か "gateway"
```

`VOICE_TRANSPORT=auto` の場合、STT と TTS に直接届けば HTTP を使い、届かなければゲートウェイ（:8765）を使います。別の PC から使う場合は、自動でゲートウェイ経由になります（[`CONNECTING.md`](CONNECTING.md) §4）。チャット画面（`app/ui/streamlit_app.py`）の「音声で質問」は、この2つを使っています。

### 2-4. 割り込み：`VoiceSession`（ゲートウェイを使わない場合）

読み上げ中の音声を「割り込み停止だけ」または「次の入力」で止めます。生成中だけでなく、生成が終わって再生している最中でも止まります。

```python
s = voice.VoiceSession()               # イベントは s.events（キュー）に入る。VoiceSession(on_event=関数) でも受け取れる
turn = s.say("納期は3月1日です。")      # すぐに戻る。音声はイベントで届く
s.interrupt()                          # 割り込み停止だけ  -> interrupted {reason: "stop"}
text = s.hear(wav)                     # 次の入力          -> 話していれば interrupted {reason: "input"}、そのあと STT
s.say("次の文")                         # 話している途中に次の発話 -> interrupted {reason: "speak"}
s.speaking                             # 生成中または再生中なら True
```

発話ごとに、イベントは次の順で届きます（`turn` は `say()` が返す番号）:

| イベント | 中身 | 意味 |
|---|---|---|
| `speech_started` | `turn` | 最初の音声が届いた |
| `audio` | `turn`, `pcm` | 24 kHz PCM16。実時間で再生する |
| `speech_generated` | `turn` | サーバーの生成が終わった（再生はまだ続いている） |
| `speech_finished` | `turn` | 再生が終わったと見積もった時点（最初の音声から音声の長さ＋0.3秒） |
| `interrupted` | `turn`, `reason` = `stop` / `input` / `speak` | **手元の再生バッファを捨てる。** この発話の音声は、これ以降1つも届かない |
| `transcript` | `text` | `hear()` の結果 |
| `error` | `turn`, `message` | TTS に失敗した |

再生側と組み合わせる例:

```python
def on_event(ev):
    if ev["type"] == "audio":
        player.write(ev["pcm"])
    elif ev["type"] == "interrupted":
        player.flush()                 # 再生待ちの音声を捨てる
s = voice.VoiceSession(on_event=on_event)   # コールバックは別スレッドで呼ばれる。中で interrupt() / say() を呼んでもよい
```

実測（実際のサーバー）: 読み上げ開始から1.5秒後に `interrupt()` → それ以降に届いた音声は0個、内部の処理は0.08秒後に終了。

### 2-5. 音声ゲートウェイ（WebSocket、PTT・VAD 割り込み）

マイク音声をそのまま流し、PTT やハンズフリーの割り込みをゲートウェイ側に任せる場合に使います。

**アプリ → ゲートウェイ**

| 送るもの | 内容 |
|---|---|
| バイナリ | マイク音声（PCM16 / mono / 16 kHz）。常に流してよい。PTT モードでは start〜stop の間だけ使われる |
| `{"type":"ptt","state":"start"}` | 話し始め。ボットが話していれば止める |
| `{"type":"ptt","state":"stop"}` | 話し終わり。この間の音声を文字起こしする |
| `{"type":"interrupt"}` | ボットの発話をすぐ止める（割り込み停止だけ） |
| `{"type":"speak","text":"...","interrupt":false}` | 読み上げる（`interrupt:true` にすると、今の発話を止めてから読み上げる） |
| `{"type":"mode","mode":"vad"}` / `"ptt"` | ターンの取り方を切り替える（`vad` はハンズフリーで、話しかけると割り込める） |
| `{"type":"ping"}` | `pong` が返る |

**ゲートウェイ → アプリ**

| 届くもの | 内容 |
|---|---|
| バイナリ | ボットの音声（PCM16 / mono / 24 kHz） |
| `ready` | 接続直後。`mode`、`brain`、`in_rate`、`out_rate` |
| `user_started_speaking` / `user_stopped_speaking` | `mode` 付き |
| `transcript` | `{"text": "...", "final": true}` |
| `bot_text` | `brain=llm` のときの返答テキスト |
| `bot_started_speaking` / `bot_stopped_speaking` | 発話の開始・終了 |
| `interrupted` | `reason`: `ptt` / `barge_in` / `client` / `speak`。**届いたら手元の再生バッファを捨てる** |
| `mode` / `error` / `pong` | |

Python:

```python
with voice.Gateway() as gw:
    gw.ptt_start()
    gw.send_audio(pcm16_16k)          # マイク用スレッドから流し続けてよい
    gw.ptt_stop()
    for ev in gw.events():            # 接続が正常に閉じるか、timeout の時間が過ぎると終わる。異常な切断は VoiceError
        if ev["type"] == "transcript":
            gw.speak(make_reply(ev["text"]), interrupt=True)
        elif ev["type"] == "audio":
            player.write(ev["pcm"])
        elif ev["type"] == "interrupted":
            player.flush()
```

`ping()` は、ほかのスレッドが `events()` を読んでいないときだけ使ってください。`ping()` の待ち中に届いたイベントは保存され、次の `events()` で返されます。

---

## 3. エラー

サーバーが落ちている、HTTP エラーが返った、応答が壊れている、接続が途中で切れた、のどれでも `voice.VoiceError` になります。

## 4. 実測（2026-12-01、Radeon 860M）

| 項目 | 値 |
|---|---|
| TTS: 最初の音声 / RTF | 約0.15秒 / 約0.5〜0.8 |
| STT: 短い1文 | 約0.5〜1.3秒 |
| `VoiceSession.interrupt()`: その後の音声 / 終了まで | 0個 / 0.08秒 |
| ゲートウェイ: PTT を離す → 最初の音声 | 1.58秒 |
| ゲートウェイ: `interrupt` 後に届いた音声 | 0.04秒分 |

既知の誤認識: 「架空商事」が「架空障子」になることがあります（固有名詞）。検索に使う場合は、会社名を補正してください。
