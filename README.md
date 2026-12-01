# 「探す時間ゼロ」AI

Ask a question about a (fictional) company's documents and get a cited answer card in seconds:
conflicts between old and new information, decisions, next actions, who to ask, and role-based restrictions.
Design: [docs/implementation-plan.md](docs/implementation-plan.md).

## Setup

Needs Python 3.10+ and `make`. Docker is only needed for the optional Onyx backend (step 5).

### 1. Install

```bash
git clone git@github.com:primaprashant/zero-search-time.git
cd zero-search-time
python3 -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Build the document index

`corpus/index.json` is generated, not committed. Build it once, and again after any change under `corpus/`:

```bash
make ingest                   # = python scripts/build_index.py (+ Onyx sync when SEARCH_BACKEND=onyx)
```

### 3. Create `.env`

Settings are read from `.env` in the repo root (see [app/config.py](app/config.py)); real environment
variables override it. `.env` is gitignored: never commit it.

**Offline (no keys, no network)** — local BM25 search and a canned answer card. Enough to try the UI:

```bash
cat > .env <<'EOF'
SEARCH_BACKEND=bm25
LLM_MODE=fake
AGENT_MODE=single
CACHE_MODE=off
EOF
```

**Real answers with the ai& LLM** — same as above plus your ai& credentials:

```bash
cat > .env <<'EOF'
SEARCH_BACKEND=bm25
LLM_MODE=real
AIAND_BASE_URL=https://api.aiand.com/v1
AIAND_API_KEY=<your ai& API key>
AIAND_MODEL=openai/gpt-oss-120b
AGENT_MODE=single
AGENT_MAX_STEPS=4
CACHE_MODE=off
EOF
```

All variables:

| Env var | Default | Values | Meaning |
|---|---|---|---|
| `SEARCH_BACKEND` | `stub` | `stub` \| `bm25` \| `onyx` | canned hits / local BM25 over `corpus/` / Onyx server |
| `LLM_MODE` | `fake` | `fake` \| `real` | canned card / ai& LLM |
| `AIAND_BASE_URL` | – | URL ending in `/v1` | ai& OpenAI-compatible endpoint (`LLM_MODE=real`) |
| `AIAND_API_KEY` | – | secret | ai& API key (`LLM_MODE=real`) |
| `AIAND_MODEL` | – | model id | ai& chat model (`LLM_MODE=real`) |
| `AGENT_MODE` | `single` | `single` \| `agent` | one search + card / tool loop with a search trail |
| `AGENT_MAX_STEPS` | `4` | integer | max tool calls in `agent` mode |
| `CACHE_MODE` | `off` | `off` \| `write` \| `read` | see "Demo cache" |
| `ONYX_API_URL` | `http://localhost:3000/api` | URL | Onyx API (`SEARCH_BACKEND=onyx`) |
| `ONYX_API_TOKEN` | – | `onyx_pat_…` | Onyx personal access token, scope `read:search`; used by the app |
| `ONYX_ADMIN_TOKEN` | – | `onyx_pat_…` | unscoped admin token; used only by `scripts/sync_onyx.py` |
| `ONYX_SEARCH_PATH` | `auto` | `auto` \| `/admin/search` \| `/search` \| `/search/raw` | Onyx search endpoint. `auto` uses `/admin/search` (retrieval only, ~0.1 s); `/search` adds Onyx's own LLM steps (10-25 s) |

### 4. Run

```bash
streamlit run app/ui/streamlit_app.py
```

Opens at <http://localhost:8501>. To override `.env` for one run:
`LLM_MODE=fake SEARCH_BACKEND=stub streamlit run app/ui/streamlit_app.py`.

### 5. Optional: Onyx search backend

Needs Docker Desktop or OrbStack with at least 12 GB (better 16 GB) of memory and ~30 GB of free disk.

```bash
scripts/onyx_setup.sh         # clones Onyx v5.1.4 into .onyx/, pulls and starts it (first pull takes 15+ min)
```

Then, in the browser at <http://localhost:3000> (details in [docs/implementation-plan.md §2](docs/implementation-plan.md)):

1. Create the first user (it becomes the admin).
2. **Admin → Language Models**: add an OpenAI-compatible provider with the `AIAND_*` values above and make it the default.
3. **Admin → Chat Preferences**: turn off "Auto-detect filters".
4. **User settings → Access tokens**: create one token with scope `read:search` (`ONYX_API_TOKEN`) and one
   without a scope (`ONYX_ADMIN_TOKEN`).

Add them to `.env`, upload the corpus and check that search works:

```bash
cat >> .env <<'EOF'
SEARCH_BACKEND=onyx
ONYX_API_URL=http://localhost:3000/api
ONYX_API_TOKEN=<read:search token>
ONYX_ADMIN_TOKEN=<unscoped admin token>
ONYX_SEARCH_PATH=auto
EOF
make ingest                   # now also uploads every doc to Onyx
make onyx-smoke               # prints top hits and checks company isolation
```

(The appended `SEARCH_BACKEND=onyx` overrides the earlier `bm25` line: the last value in `.env` wins.
Delete the old line to keep the file tidy.) Teammates can point
`ONYX_API_URL` at `http://<onyx-host-LAN-IP>:3000/api` instead of running their own Onyx.

After adding or editing docs in `corpus/<company>/`: `make ingest`, or the **再インデックス** button in the sidebar
(collapsed by default; open it with the `>` at the top left — it also shows the search/LLM/cache modes).

## Optional voice input and spoken answers

Start the voice services described in [voice/README.md](voice/README.md). With `VOICE_TRANSPORT=auto` (the default),
Streamlit uses direct HTTP when STT/TTS are reachable and otherwise connects to `VOICE_GATEWAY_URL`. When Streamlit runs
on a different PC, set that URL to `ws://<voice-host-ip>:8765` and run the gateway with `--brain app`; no direct access to
ports 8178/8082 is needed. All settings are in `.env.example`. No voice server is needed for text search.
Voice input and output are **Japanese-only**. English text search and chat are unchanged, but non-Japanese answers do not
have a Listen button. Configure the gateway for Japanese as well, since its protocol uses the server-side language.

- Use the **microphone beside the question field** to dictate a question. Its transcript goes through the same answer
  pipeline and the main answer is played back. Recording again starts a new turn.
- For a typed question, choose **Listen to answer**. Playback has native pause/seek controls and a **Stop** button.
  Audio starts only after a recording or a click, never merely because a page loaded.
- Only `card.answer` is spoken. Citations, restricted source text, and document contents stay on screen.
- If transcription or synthesis is unavailable, a warning is shown and text search continues to work.

Remote browsers connect to Streamlit, never directly to STT/TTS. Keep those unauthenticated services on `127.0.0.1`;
do not open ports 8178 or 8082 to the LAN. Microphone access requires HTTPS, except when the browser and Streamlit are
both on `localhost`. Gateway setup, security limits, and the single-client limitation are covered in
[voice/CONNECTING.md](voice/CONNECTING.md).

## Demo (plan §8)

Pick 架空商事 + 営業 in the top bar and click the demo cards in order: Q1 納期 (conflict card) → Q2 電源要件
(click the spec chip to see the highlighted quote) → Q3 決定事項 → Q4 保守契約 (who to ask) → Q5 値引き率
(switches to 技術, restricted banner). Then switch the company to 見本工業 and click 「納期は？」.

### Demo cache

```bash
python scripts/warm_cache.py                  # all demo questions, or: --ids Q1 Q2 Q3 Q4 Q5 M1
CACHE_MODE=read streamlit run app/ui/streamlit_app.py
```

`warm_cache.py` answers each question in `eval/questions.yaml` live with its own company/role and stores it in
`cache/answers.json`. With `CACHE_MODE=read` those questions come back instantly with a 「キャッシュ」 badge and the
original answer time; anything else is answered live. The file is gitignored; at the freeze commit it with
`git add -f cache/answers.json`.

## Tests

```bash
pytest -q
```
