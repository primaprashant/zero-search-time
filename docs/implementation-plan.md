# Implementation Plan: 「探す時間ゼロ」AI (Onyx search backend + our decision layer)

**Branch:** `onyx-implementation-plan` (team integration branch; it must always run)
**Supersedes:** the retrieval design in `brief.md` (custom BM25 + embeddings). Onyx now provides retrieval; our custom BM25 survives only as the fallback backend.
**Clock assumption:** T0 = 11:30. Shift all times if we start later. Hard stop 16:10.

---

## 0. What we verified in the Onyx source (read before coding)

Checked against a clone of `onyx-dot-app/onyx` (`main` at 74b57a5, 2026-12-01) and the latest release tag **v5.1.4**.

| Brief said | Verified | Impact |
|---|---|---|
| `POST /api/search` exists in the MIT edition | ✅ `backend/onyx/server/features/search/api.py` (not under `ee/`) | Use it. |
| Response: `results[{citation_id, title, content, link, source_type, updated_at}]` | ✅ exact shape in **v5.1.4**. `main` adds `metadata` (our tags) and `POST /api/search/raw` (no LLM, ≤10 sections) | Pin **v5.1.4**. `OnyxSearch` probes `/search/raw` and uses it if present, else `/search`. |
| `/api/search` may call an LLM | ✅ in v5.1.4 it runs LLM query expansion **and** LLM section selection ("chunk text the LLM saw") | Every Onyx search costs ai& calls + seconds. Send `skip_query_expansion: true`. Onyx needs a default LLM provider configured or search fails. |
| Must switch to multilingual embeddings via env vars | ❌ outdated. Default in v5.1.4 is `ibm-granite/granite-embedding-97m-multilingual-r2` | **No env change.** Only confirm in Admin → Search Settings before indexing. |
| ONYX_METADATA keys: `link,title,file_display_name,primary_owners,secondary_owners,doc_updated_at`; others → tags | ✅ (`process_onyx_metadata`). Also `id` overrides doc ID and `connector_type` overrides source | `primary_owners` is a list of **strings** (display names). Custom keys `access`, `source`, `author_role` become tags. |
| Zip upload | ✅ plus optional `.onyx_metadata.json` at zip root | We use the per-file header line (one source of truth per file, checked against `index.json`). |
| File connector has no permissions | ✅ "Everyone who can see the connector's documents … can see every file" | Role filtering is **ours**: tag filter (optimisation) + `index.json` check (guarantee). |
| Onyx Lite can't index | ✅ (`docker-compose.onyx-lite.yml`) | Use the full `docker-compose.yml`. |
| UI/API port | `nginx` → `localhost:3000` | `ONYX_API_URL=http://<onyx-host>:3000/api` |
| Auth: "service account / API key with `read:search`" | ⚠️ Onyx docs say service accounts need a **Business/Enterprise plan**. **Personal access tokens** (`/api/user/pats`, prefix `onyx_pat_`) are in the Community build, and the `read:search` scope is allowed on the Community tier (`SELECTABLE_PAT_SCOPES`, `min_tier=COMMUNITY`) | Use a **PAT** created by the admin user, sent as `Authorization: Bearer onyx_pat_…`. The admin's PAT sees every doc; our layer does the role filtering anyway. |
| Tag filter semantics | ✅ an OpenSearch `terms` query (`_get_tag_filter`): several tags = **OR** | Role filter = `tags: [{access: all}, {access: sales}]` works in one call. |
| `/api/search` LLM use | ⚠️ v5.1.4 always runs **LLM section selection** (`select_sections_for_expansion`), and also LLM filter auto-detection unless it is turned off. `skip_query_expansion` only skips expansion | 1–2 ai& calls and a few seconds per search. The selection step can **drop docs** (e.g. the older side of a conflict). Turn off **Auto-detect filters** (Admin → Chat Preferences). Agent searches per source (minutes, then mail) so both sides of a conflict survive. |
| Docker images | ✅ `onyx-backend`, `onyx-web-server` and `onyx-model-server` at `v5.1.4` exist for **amd64 and arm64** (Docker Hub, pushed 2026-11-30) | Apple Silicon is fine. |

Services in the full stack: api_server, background, web_server, inference_model_server, indexing_model_server, relational_db (Postgres), opensearch, nginx, cache (Redis), object-store, plus mcp/webhook servers. That is why it needs ~16 GB RAM.

**Still unverified (assumptions, checked live by owner in §9):** `link` round-trip unchanged in results (code passes `source_links[0]` through, so expected ✅), latency per `/api/search` call with ai& as Onyx's LLM, how many sections the LLM selection step returns, and everything about the ai& API itself.

---

## 1. Repo layout

```
zero-search-time/
├── README.md                    # how to run (E writes at freeze)
├── brief.md                     # original brief (historical)
├── docs/implementation-plan.md  # this file
├── .env.example                 # all env vars in §4, no secrets
├── .gitignore                   # .env, .onyx/, dist/, cache/*.json, __pycache__
├── requirements.txt             # streamlit openai httpx pydantic rank-bm25 python-dotenv pyyaml
├── app/
│   ├── types.py                 # shared types (§1.1) — FROZEN after 11:45
│   ├── schema.py                # AnswerCard pydantic models (§1.2) — FROZEN after 11:45
│   ├── config.py                # reads env vars once
│   ├── corpus.py                # load_index(), read_doc(), can_access(), people()   [D]
│   ├── search/
│   │   ├── __init__.py          # get_backend() from SEARCH_BACKEND                  [D]
│   │   ├── local_bm25.py        # LocalBM25Search                                    [D]
│   │   ├── onyx.py              # OnyxSearch                                         [A]
│   │   └── stub.py              # StubSearch: canned hits for UI/LLM work            [D, first 15 min]
│   ├── decision/
│   │   ├── __init__.py          # answer(question, role) -> AnswerResponse  (UI calls only this)  [C]
│   │   ├── llm.py               # ai& OpenAI-compatible client, JSON mode, retries   [C]
│   │   ├── agent.py             # tool loop (native tools or ReAct fallback) + trail [C]
│   │   ├── card.py              # final answer-card call + post-validation          [C]
│   │   ├── guard.py             # role filter re-check, restricted flag, source validation [D]
│   │   ├── cache.py             # CACHE_MODE read/write of answers for demo Qs       [E]
│   │   └── prompts.py           # §5 prompts                                         [C]
│   └── ui/
│       ├── streamlit_app.py     # `streamlit run app/ui/streamlit_app.py`           [E]
│       └── labels.py            # JP/EN label dictionary                             [E]
├── corpus/
│   ├── mail/ minutes/ proposals/ specs/ chat/ memo/   # ~20 *.md                     [B]
│   ├── index.json               # one DocMeta per doc                                [B]
│   └── people.json              # Person list for who-to-ask                         [B]
├── eval/
│   ├── questions.yaml           # 5 demo Qs + expected results                       [B]
│   └── run_eval.py              # end-to-end + retrieval-only checks                 [D]
├── scripts/
│   ├── onyx_setup.sh            # clone pinned Onyx into .onyx/, compose up          [A]
│   ├── build_onyx_zip.py        # corpus/ -> dist/corpus.zip, validates headers      [A]
│   ├── onyx_smoke.py            # JP query, link round-trip, tag-filter test         [A]
│   ├── check_corpus.py          # header ↔ index.json consistency                   [B]
│   └── warm_cache.py            # writes cache/answers.json for the 5 Qs             [E]
└── cache/                       # answers.json (demo fallback), gitignored until freeze
```

The Onyx codebase is **not** vendored into this repo (12k files). `scripts/onyx_setup.sh` clones it into `.onyx/` (gitignored) on the Onyx host only.

### 1.1 `app/types.py` (frozen)

```python
from typing import Literal, Protocol, TypedDict

Role = Literal["sales", "tech", "manager"]          # 営業 / 技術 / 管理職
Source = Literal["mail", "minutes", "proposal", "spec", "chat", "memo"]
Access = Literal["all", "sales", "tech", "manager"]

ROLE_LABELS = {"sales": "営業", "tech": "技術", "manager": "管理職"}
ROLE_CAN_SEE: dict[str, set[str]] = {
    "sales":   {"all", "sales"},
    "tech":    {"all", "tech"},
    "manager": {"all", "sales", "tech", "manager"},
}

class DocMeta(TypedDict):
    doc_id: str          # "mail-003"  (prefix = source: mail|min|prop|spec|chat|memo)
    title: str
    source: Source
    date: str            # ISO 8601 with +09:00, e.g. "2026-11-18T14:05:00+09:00"
    author: str          # "山田 太郎"
    author_role: str     # "営業" / "技術" / "管理職" / "顧客"
    access: Access
    link: str            # "https://corpus.local/mail-003"  (stable ID for the Onyx join)
    path: str            # "corpus/mail/mail-003.md"

class Person(TypedDict):
    name: str; role: str; dept: str; topics: list[str]   # topics in Japanese

class SearchHit(TypedDict):
    doc_id: str
    title: str
    snippet: str         # ≤ 600 chars, original Japanese
    source: Source
    date: str
    author: str
    author_role: str
    access: Access
    score: float | None  # None for Onyx (rank order only)

class SearchBackend(Protocol):
    name: str            # "onyx" | "bm25" | "stub"
    def search(self, query: str, role: Role, source: Source | None = None, k: int = 8) -> list[SearchHit]:
        """Return ≤k hits, best first, ONLY docs the role can see. One hit per doc_id."""
        ...

# Restricted-doc detection is NOT a backend method: guard.py always runs it on the local
# corpus (BM25 over docs the role can't see) so it costs no extra Onyx/ai& call.
def count_restricted(query: str, role: Role) -> int: ...   # app/decision/guard.py
```

`app/corpus.py` (D) exposes: `load_index() -> dict[str, DocMeta]`, `read_doc(doc_id) -> str` (body without the metadata line), `can_access(role, access) -> bool`, `people() -> list[Person]`, `doc_id_from_link(link) -> str | None` (`https://corpus.local/(.+)$`).

### 1.2 `app/schema.py` (frozen) — answer-card JSON

```python
from pydantic import BaseModel

class SourceRef(BaseModel):    doc_id: str; quote: str             # quote = verbatim Japanese from the doc
class Decision(BaseModel):     text: str; doc_id: str; date: str
class NextAction(BaseModel):   action: str; owner: str | None = None; due: str | None = None
class ConflictSide(BaseModel): doc_id: str; date: str; value: str
class Conflict(BaseModel):     topic: str; older: ConflictSide; newer: ConflictSide
class AskWho(BaseModel):       name: str; role: str; reason: str

class AnswerCard(BaseModel):           # produced by the LLM (fields below `ask_who`)
    answer: str
    found: bool
    sources: list[SourceRef] = []
    related_docs: list[str] = []        # doc_ids
    decisions: list[Decision] = []
    cautions: list[str] = []
    conflicts: list[Conflict] = []
    next_actions: list[NextAction] = []
    ask_who: AskWho | None = None
    restricted: bool = False            # set by guard.py, never by the LLM

class TrailStep(BaseModel):
    step: int
    action: str                         # "search" | "open_doc" | "answer"
    query: str | None = None
    source: str | None = None
    doc_id: str | None = None
    n_results: int | None = None
    ms: int
    label_ja: str                       # 「メールを検索: 納期」 / 「mail-005 を開く」
    label_en: str

class AnswerResponse(BaseModel):
    question: str
    role: str
    lang: str                           # "ja" | "en"
    card: AnswerCard
    trail: list[TrailStep]
    hits: dict[str, dict]               # doc_id -> SearchHit, for source chips
    elapsed_s: float
    backend: str
    cached: bool = False
```

**Single entry point** (C owns, everyone codes against it):

```python
# app/decision/__init__.py
def answer(question: str, role: Role) -> AnswerResponse: ...
```

### 1.3 Corpus file format (B)

```markdown
<!-- ONYX_METADATA={"link": "https://corpus.local/mail-005", "title": "Re: 納期変更のご相談", "primary_owners": ["山田 太郎"], "doc_updated_at": "2026-11-18T14:05:00+09:00", "access": "all", "doc_type": "mail", "author_role": "営業"} -->
件名: Re: 納期変更のご相談
差出人: 山田 太郎 (営業部)
宛先: 架空商事 鈴木様
日付: 2026/11/18 14:05

（本文）
```

Line 1 must be the metadata comment on **one line**. The tag is `doc_type` (not `source`) to stay clear of Onyx's own `source_type`. `index.json` is the source of truth; `scripts/check_corpus.py` fails if a header disagrees with it.

---

## 2. Pulling and running Onyx (Workstream A runbook)

Prereqs on the Onyx host: **Docker is not installed on the plan author's Mac (arm64, 32 GB RAM, 54 GB free) — install Docker Desktop (or OrbStack) first.** Docker Desktop with **≥ 12 GB (prefer 16 GB) memory** assigned, ~30 GB free disk (assumption), wired or strong Wi-Fi. Start the pull **at T0**; it takes 15+ min.

```bash
# scripts/onyx_setup.sh (what it does)
git clone --depth 1 --branch v5.1.4 https://github.com/onyx-dot-app/onyx.git .onyx
cd .onyx/deployment/docker_compose
cp env.template .env
sed -i '' 's/^IMAGE_TAG=.*/IMAGE_TAG=v5.1.4/' .env     # pin; never "latest" mid-hackathon
docker compose pull
docker compose up -d
docker compose ps                                       # wait until api_server is healthy
```

One-time admin setup in the browser at `http://localhost:3000` (A does this by hand; record each value in the team's private notes, never in git):

1. Create the first user (becomes admin).
2. **Admin → Language Models → custom / OpenAI-compatible**: LiteLLM provider `openai`, API base = `AIAND_BASE_URL` (ends in `/v1`), key = `AIAND_API_KEY`, model = `AIAND_MODEL`. Set as default. *(Search fails without a default LLM.)*
3. **Admin → Search Settings**: confirm the embedding model is multilingual (`granite-embedding-97m-multilingual-r2` expected). Do not change it after upload.
4. **Admin → Connectors → File**: upload `dist/corpus.zip` (`python scripts/build_onyx_zip.py`). Wait for indexing; doc count must equal `len(index.json)`.
5. **Admin → Chat Preferences**: turn **off** "Auto-detect filters" (setting `auto_detect_search_filters`), so Onyx doesn't add LLM-guessed time/source filters (e.g. from 「前回の会議」) and saves one ai& call per search.
6. **User settings → Access tokens** (`/api/user/pats`): create a personal access token with scope `read:search` → `ONYX_API_TOKEN` (`onyx_pat_…`). Not a service account: those need a paid plan.
7. `python scripts/onyx_smoke.py` — prints top results for 「納期」「電源要件」, asserts `link` comes back as `https://corpus.local/<id>`, tests `tags:[{"tag_key":"access","tag_value":"all"},{"tag_key":"access","tag_value":"sales"}]` (expect OR), prints the number of results and latency per call.

Re-upload after corpus changes: delete and re-create the File connector (simplest; 20 docs index in a minute or two — assumption).

Teammates reach it at `http://<onyx-host-LAN-IP>:3000/api`. Everyone else develops on `SEARCH_BACKEND=bm25` so LAN problems block nobody.

---

## 3. Workstreams

Rule for all: code against §1 types; test alone with `SEARCH_BACKEND=stub` and/or `LLM_MODE=fake`; small PRs into `onyx-implementation-plan`.

### A — Onyx setup + `OnyxSearch` (critical for the decision point, not for v0)
| # | Task | Done when |
|---|---|---|
| A1 | T0: run `onyx_setup.sh` (pull in background) | containers healthy |
| A2 | `build_onyx_zip.py` (zip `corpus/**/*.md`, validate line-1 header) | zip builds from B's first 5 docs |
| A3 | Admin setup steps 1–6 | PAT works with curl |
| A4 | `onyx_smoke.py` + answer the §0 unknowns; post results in team chat | link round-trip + tag semantics known |
| A5 | `app/search/onyx.py`: POST `/search/raw` if it exists else `/search` (`skip_query_expansion: true`), map `link → doc_id → index.json`, drop docs the role can't see, dedupe per doc_id, truncate snippet, `source` filter via tag `doc_type`, role filter via `access` tags (OR) | passes `eval/run_eval.py --retrieval-only --backend onyx` |
| A6 | Measure how many results `/search` returns after LLM selection and whether both conflict docs survive for Q1; report to C | C knows if per-source searches are needed |
| A7 | After decision point: help C with latency (Onyx LLM selection time) or join E on pitch | |

- **Test alone:** `onyx_smoke.py`; unit-test the mapping with a saved JSON response (`tests/fixtures/onyx_search.json`).
- **AI agents:** A2, A5 mapping code + fixture test, A6. Humans: Docker, admin UI, key handling.
- **Depends on:** B's first docs (for the zip), ai& details (for step 2).

### B — Corpus + `index.json` + people + expected answers (v0 critical path)
| # | Task | Done when |
|---|---|---|
| B1 | T+15: 5 signal docs covering all 5 planted facts + `index.json` + `people.json` | D/C can run end to end |
| B2 | T+60: all ~20 docs (6 mail, 4 minutes, 2 proposals, 3 specs, 4 chat, 1 memo) | `check_corpus.py` passes |
| B3 | `eval/questions.yaml` with expected answer, expected doc_ids, keywords | D's eval runs |
| B4 | Re-check planted facts after any doc edit; hand the zip to A | |

Planted facts (exact values, so eval can assert them):
1. **Conflict:** `min-002` (2026-11-10 定例議事録) 納期 **2027/02/15**; `mail-005` (2026-11-18) 顧客都合で **2027/03/01** に変更. Make an older chat still mention 2/15 as noise.
2. **Plain retrieval:** `spec-002` section 4.3 (middle of a long spec): **200V / 30A × 2系統、1ラックあたり最大 12kW、42U**.
3. **Decisions/actions:** `min-003` (latest meeting, 2026-11-25) decisions + owners/due; one extra action in `chat-003` after the meeting.
4. **Permissions:** `memo-001` `access: manager`: 値引き率 **12%（上限15%）**. No other doc mentions the number.
5. **Who-to-ask:** no doc states 保守契約の条件. `mail-006` says 「保守条件は管理部の佐藤さんと別途調整」; `people.json` has 佐藤 花子 (管理部, topics: 保守契約, 契約書).

- Fictional names/companies only. Dates in Nov 2026.
- **Test alone:** `python scripts/check_corpus.py`; read each doc for one planted fact only.
- **AI agents:** draft all 20 docs from a per-doc spec table (B reviews Japanese quality and planted values). Humans: the planted-fact table and the final read-through.

### C — Decision layer + prompts + schema
| # | Task | Done when |
|---|---|---|
| C1 | T+15: `llm.py` — OpenAI client on `AIAND_BASE_URL`; `chat_json(messages, schema)` with JSON mode if supported, else "JSON only" prompt + extract first `{…}` + one repair retry; `LLM_MODE=fake` returns a fixed card | fake + real call both work |
| C2 | T+45: **v0 single pass** (`AGENT_MODE=single`): `backend.search(question, role, k=8)` → card call → `AnswerResponse` | UI shows a real card |
| C3 | Conflict rule + who-to-ask in the card prompt (§5.2); pass `people.json` to the prompt only when `found` is weak | Q1, Q4 pass |
| C4 | `AGENT_MODE=agent`: tool loop ≤ 4 steps, native `tools` if ai& supports it else ReAct JSON (§5.1); every step → `TrailStep` | trail shows 2–4 steps for Q1 |
| C5 | Latency budget: total < 30 s; if the loop exceeds 20 s, stop and answer with what it has | eval latency column green |
| C6 | Stretch: "draft follow-up email" for one next action (one extra LLM call, text only) | button works |

- **Test alone:** `SEARCH_BACKEND=stub` (canned hits incl. both conflict docs and a restricted count) + `pytest tests/test_card.py` that validates output with `AnswerCard.model_validate`.
- **AI agents:** `llm.py`, JSON extraction/repair, ReAct parser, tool-loop scaffolding, tests. Humans: prompt wording and judging answers on the 5 questions.

### D — `LocalBM25Search` + corpus helpers + role guard + eval (v0 critical path)
| # | Task | Done when |
|---|---|---|
| D1 | T+15: `stub.py` (fixed hits from §1.1 shape) + `corpus.py` | C and E unblocked |
| D2 | T+40: `local_bm25.py` — paragraph chunks of ~400 chars, character bigram tokens, `rank_bm25.BM25Okapi`, **role filter before ranking**, best chunk per doc as snippet, `source` filter | Q2 retrieves `spec-002` top-3 |
| D3 | `guard.py` — (0) `count_restricted(query, role)`: BM25 over the local docs the role can NOT see, count hits above a score threshold (used for every backend); (a) re-check `can_access` on every hit and opened doc before the LLM sees it; (b) set `card.restricted=True` and replace the answer with 「この情報は管理職向けの資料にあります。管理職にご確認ください。」 when `found=false` and `count_restricted>0`; (c) drop `sources`/`related_docs` whose doc_id was not in the evidence; (d) final scan: if the answer contains any string from a restricted doc's planted value list → block | Q5 never shows 12% |
| D4 | `eval/run_eval.py` — `--retrieval-only` (expected doc_ids in top-k, per backend) and full mode (found, cited docs, conflict flagged, keywords, forbidden strings, ask_who name, latency) → table | runs on both backends |
| D5 | Run eval hourly and post the table; this table **is** the Onyx decision input | |

- **Test alone:** fully local, no LLM needed for D1–D3 and `--retrieval-only`.
- **AI agents:** all of D1, D2, D4 code; D3 tests. Humans: thresholds and forbidden-string list.

### E — Streamlit UI, cache, then pitch
| # | Task | Done when |
|---|---|---|
| E1 | T+20: UI against `LLM_MODE=fake` + stub: question box, 5 demo-question buttons, role selector (営業/技術/管理職), JP/EN toggle | renders a card |
| E2 | Answer card: answer, decisions, **conflicts highlighted** (older value struck through → newer), cautions, next actions (owner/due), who-to-ask box, restricted banner | |
| E3 | Source chips → expander with full doc (`corpus.read_doc`) and the quote highlighted (`<mark>` if substring found) | |
| E4 | Search-trail panel from `trail[]`; elapsed time 「4.2秒で回答 / 通常 10–20分」; backend badge (Onyx / BM25) | |
| E5 | `cache.py` + `warm_cache.py`: `CACHE_MODE=write` stores responses for the 5 Qs; `read` serves them instantly (UI shows the original elapsed time) | demo works offline |
| E6 | From 14:30: pitch slides (3), demo script §7, backup video at 15:45 | |

- **Test alone:** `LLM_MODE=fake SEARCH_BACKEND=stub streamlit run app/ui/streamlit_app.py`.
- **AI agents:** most Streamlit code, labels dictionary, cache. Humans: layout decisions, pitch.

### Dependency summary
```
B1 ──► D2 ──► C2 ──► v0 (E1–E4 already built on stub/fake)
A1 ─(pull)─► A3 ──► A4 ──► A5 ──► decision point (needs D4 eval)
ai& facts (open items) ──► C1, A3
```

---

## 4. Integration contract

### Env vars (`.env.example`)
| Var | Values / example | Owner |
|---|---|---|
| `SEARCH_BACKEND` | `bm25` (default) \| `onyx` \| `stub` | D |
| `ONYX_API_URL` | `http://localhost:3000/api` | A |
| `ONYX_API_TOKEN` | personal access token `onyx_pat_…` (scope `read:search`) | A |
| `ONYX_SEARCH_PATH` | auto \| `/search` \| `/search/raw` | A |
| `AIAND_BASE_URL` | `https://…/v1` (TBC) | C |
| `AIAND_API_KEY` | secret | C |
| `AIAND_MODEL` | TBC | C |
| `LLM_MODE` | `real` (default) \| `fake` | C |
| `AGENT_MODE` | `single` (v0 default) \| `agent` | C |
| `AGENT_MAX_STEPS` | `4` | C |
| `CACHE_MODE` | `off` \| `read` \| `write` | E |

### Git workflow
- `onyx-implementation-plan` is the integration branch and **always runs** (`SEARCH_BACKEND=bm25 streamlit run …` must work after every merge).
- Feature branches `a/…`, `b/…`, … off it; PRs touch one workstream's files; merge as soon as green, and at least at **12:30, 13:30, 14:30**.
- `app/types.py` and `app/schema.py` change only by team agreement (announce in chat, C merges).
- No secrets in git. `.env` is gitignored.
- At freeze (15:00) merge into `main` and tag `demo`.

---

## 5. Prompt drafts (`app/decision/prompts.py`)

### 5.1 Agent loop (system)

```
You are the search agent for Tomorrow Net's internal knowledge base. The documents are in Japanese
(emails, meeting minutes, proposals, specs, chat logs, memos) about the fictional deal
「架空商事 GPUサーバ導入案件」.

Goal: collect the evidence needed to answer the user's question. You do NOT write the final answer.

Tools:
- search(query: str, source?: "mail"|"minutes"|"proposal"|"spec"|"chat"|"memo")
  Returns up to 8 hits: doc_id, title, source, date, author, snippet.
- open_doc(doc_id: str) → full text of one document.

Rules:
- Write search queries in Japanese keywords (e.g. 「納期 変更」「電源 要件 ラック」), even if the question is English.
- Decisions change over time. When you find a decision (date, price, spec, owner), search once more for a
  later change (e.g. source "mail" or "chat" with 変更/延期/修正).
- Open a document only if the snippet is not enough.
- Stop as soon as you have enough evidence. Maximum {max_steps} tool calls.
- Never guess document contents.
```

ReAct fallback (if ai& has no native tool calling) — append:
```
Reply with exactly one JSON object and nothing else:
{"thought": "<short reason>", "action": "search" | "open_doc" | "finish", "args": {...}}
```
Each observation is fed back as a user message: `OBSERVATION (step n): <hits or doc text>`.

### 5.2 Final answer card (system)

```
You answer questions for staff at Tomorrow Net using ONLY the evidence below.
Answer language: {lang}  ("ja" = Japanese, "en" = English). Quotes always stay in the original Japanese.
User role: {role_label}

Return one JSON object matching this schema and nothing else:
{schema_json}

Rules:
1. Grounding: every claim must come from the evidence. Each item in "sources" must quote a short verbatim
   span (≤ 60 chars) from that document. If the evidence does not answer the question, set "found": false
   and say so plainly in "answer". Do not invent.
2. Freshness and conflicts: each document has a date. When documents disagree, the NEWEST one wins.
   State the current value in "answer" and add an entry to "conflicts" with the older and newer
   doc_id, date and value (e.g. 11/10 議事録: 2/15 → 11/18 メール: 3/1).
3. Decisions and next actions: list decisions with their doc_id and date. List next actions with owner and
   due date when the evidence names them. Prefer the latest meeting.
4. Who to ask: if "found" is false or the evidence is weak, fill "ask_who" with a person from PEOPLE or
   from the document authors whose topics best match the question, and give a one-line reason.
   Otherwise "ask_who": null.
5. Cautions: risks, open questions or assumptions a busy salesperson must not miss (≤ 3).
6. Keep "answer" to 1–3 sentences.

EVIDENCE (only documents this role may see):
[doc_id: mail-005 | source: mail | date: 2026-11-18 | author: 山田 太郎 (営業)]
<snippet or full text>
...

PEOPLE:
<people.json, only when the top evidence is weak or the question asks 誰>
```
User message: the question verbatim.

Language detection (in code, not the LLM): any Hiragana/Katakana/CJK character → `ja`, else `en`.

---

## 6. Milestones

| Time | Milestone | Exit check |
|---|---|---|
| 11:30 (T0) | Plan agreed; A starts Onyx pull; open items assigned | |
| 11:45 | `types.py`, `schema.py`, `.env.example`, stub backend, fake LLM merged | everyone codes against them |
| 12:00 | 5 signal docs + index.json; BM25 works; UI renders fake card | |
| **12:30 (T+1h)** | **v0 end to end**: real ai& + BM25 + all signal docs + basic card. First eval table | Q1–Q3 answer something sensible |
| **12:30–12:45** | **Onyx decision point**: compare `--retrieval-only` tables. Use Onyx if it gets the expected doc in top-3 for ≥ 4 of 5 Qs **and** p50 search latency < 8 s; else stay on BM25 and A moves to stretch/pitch | decision posted in chat |
| 12:45–14:30 | Stretch in parallel: agent loop + trail (C), conflicts/who-to-ask tuning (C+B), permissions guard (D), Onyx polish (A), UI polish (E). Merge at 13:30 and 14:30 | eval table improves each hour |
| **15:00** | **Feature freeze.** Merge to `main`, tag `demo`. Only fixes for the 5 Qs (retrieval first, then prompt) | 5/5 pass twice in a row |
| 15:15 | `CACHE_MODE=write` run for the 5 Qs on both roles used in the demo | `cache/answers.json` committed |
| 15:30–16:10 | Rehearse twice; record backup video by 15:50; final run on the demo laptop | |

---

## 7. Risk register

| Risk | Signal | Fallback |
|---|---|---|
| Onyx doesn't come up (RAM, pull time, arm64) | not healthy by 12:15 | Stay on `SEARCH_BACKEND=bm25`. Pitch says "Onyx-ready backend interface"; show the adapter code. |
| Poor Japanese retrieval in Onyx | eval retrieval-only < 4/5 | BM25 (char bigrams) for the demo; keep Onyx as the "production path" slide |
| Onyx `/search` slow (its own LLM calls) | p50 > 8 s | `/search/raw` if present; `AGENT_MODE=single`; else BM25 |
| Onyx's LLM selection drops the older conflict doc | Q1 retrieval-only misses `min-002` | Agent searches minutes and mail separately (`doc_type` tag); else BM25 for Q1 |
| Onyx multiplies ai& load (1–2 calls per search × up to 4 searches per question) | 429s / slow | Same as rate-limit row; `AGENT_MAX_STEPS=2` on Onyx |
| ai& has no tool calling | C1 test | ReAct JSON loop (§5.1) |
| ai& has no JSON mode | C1 test | JSON-only prompt + extract + 1 repair retry |
| ai& rate limits for 5 people | 429s | Devs use `LLM_MODE=fake` for UI/plumbing; only C and D eval hit the real API; exponential backoff in `llm.py` |
| ai& slow → > 60 s | eval latency | `AGENT_MODE=single`, `AGENT_MAX_STEPS=2`, shorter evidence (≤ 8k chars) |
| Wi-Fi drops | | Onyx runs locally on the demo laptop if possible; `CACHE_MODE=read`; backup video |
| Restricted info leaks | Q5 eval forbidden-string check | guard.py final scan blocks the answer |
| LLM hallucinates doc IDs/quotes | eval cited-docs check | guard drops unknown doc_ids; UI highlights only exact matches |
| Demo-day failure | | 1) live, 2) `CACHE_MODE=read`, 3) backup video. Decide in 10 s; don't debug on stage. |

---

## 8. Two-minute demo script

| Time | Action (role) | Shows | Criterion |
|---|---|---|---|
| 0:00–0:15 | Problem: 10–20 min per search, several times a day; people ask whoever knows | | Challenge fit |
| 0:15–0:40 | Q1 「架空商事案件の納期は？」 (営業) | answer 3/1 + **conflict card** 2/15 (11/10 議事録) → 3/1 (11/18 メール), source chips, trail, 「4.2秒で回答」 | Challenge fit, works |
| 0:40–0:55 | Q2 「顧客の電源要件は？」 | spec quote highlighted in the source viewer | Works |
| 0:55–1:15 | Q3 「前回の会議の決定事項と次のアクションは？」 | decisions + next actions with owners/due, from minutes **and** chat | Challenge fit |
| 1:15–1:30 | Q4 「保守契約の条件は誰に聞けばいい？」 | "not in the documents" + 佐藤 花子 (管理部) with reason | Real-world adoption (honest when unknown) |
| 1:30–1:45 | Switch to 技術, Q5 「値引き率は？」 | blocked: 管理職に確認 banner, no number | Real-world adoption (permissions) |
| 1:45–2:00 | Architecture slide: Onyx (hybrid multilingual search) + ai& LLM + our decision layer | | Tech stack |

**Path to production (one line):** swap the File connector for Onyx's M365/Slack/Drive connectors with permission sync, so the same decision layer runs on real company data with each user's existing access rights.

Mention AMD hardware only if the ai& team confirms it (open item 2).

---

## 9. Open items to verify first

| # | Item | Owner | By |
|---|---|---|---|
| 1 | ai& API: base URL, auth header, model names, context window, rate limit for 5 people, tool calling, JSON mode | C (asks organizers) | 11:45 |
| 2 | Which hardware serves ai& (AMD?) — for the pitch only | E | 13:00 |
| 3 | Onyx host: install Docker (missing on the author's Mac; that Mac has 32 GB / arm64 / 54 GB free = OK), set Docker memory ≥ 16 GB, bandwidth for ~3–5 GB of images | A | 11:40 |
| 4 | Running Onyx = v5.1.4; `/api/search` request/response matches §0 (`/search/raw` is not in v5.1.4; the probe should fall back) | A | 12:15 |
| 5 | `link` from ONYX_METADATA returned unchanged; tag OR filter works live (verified in code) | A | 12:15 |
| 6 | p50 latency of one `/api/search` call with ai& as Onyx's LLM | A | 12:20 |
| 7 | Embedding model shown in Search Settings is multilingual before first upload | A | before upload |
