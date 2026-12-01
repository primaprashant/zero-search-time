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
| Ingestion API for pushing docs from the repo | ✅ `POST /api/onyx-api/ingestion` in the Community build: upsert by `id`, `metadata` → tags, `sections[].link`; needs `manage:connectors` | `make ingest` syncs `corpus/` with no zip and no admin UI (§2.1). |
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
│   ├── corpus.py                # companies(), load_index(), read_doc(), can_access(), people(company)  [D]
│   ├── search/
│   │   ├── __init__.py          # get_backend() from SEARCH_BACKEND                  [D]
│   │   ├── local_bm25.py        # LocalBM25Search                                    [D]
│   │   ├── onyx.py              # OnyxSearch                                         [A]
│   │   └── stub.py              # StubSearch: canned hits for UI/LLM work            [D, first 15 min]
│   ├── decision/
│   │   ├── __init__.py          # answer(question, company, role) -> AnswerResponse  (UI calls only this)  [C]
│   │   ├── llm.py               # ai& OpenAI-compatible client, JSON mode, retries   [C]
│   │   ├── agent.py             # tool loop (native tools or ReAct fallback) + trail [C]
│   │   ├── card.py              # final answer-card call + post-validation          [C]
│   │   ├── guard.py             # company + role re-check, restricted flag, source validation [D]
│   │   ├── cache.py             # CACHE_MODE read/write of answers for demo Qs       [E]
│   │   └── prompts.py           # §5 prompts                                         [C]
│   └── ui/
│       ├── streamlit_app.py     # `streamlit run app/ui/streamlit_app.py`           [E]
│       └── labels.py            # JP/EN label dictionary                             [E]
├── corpus/                      # one folder per company = one isolated workspace (§2.1)
│   ├── kakuu/                   # 架空商事 — main demo company, ~20 docs              [B]
│   │   ├── company.json         # {"name_ja": "架空商事", "name_en": "Kakuu Shoji"}
│   │   ├── people.json          # Person list for who-to-ask (this company only)
│   │   └── mail/ minutes/ proposals/ specs/ chat/ memo/   # *.md
│   ├── mihon/                   # 見本工業 — ~5 docs, same topics, different values  [B]
│   ├── shisaku/                 # 試作電機 — ~5 docs, same topics, different values  [B]
│   └── index.json               # GENERATED by scripts/build_index.py — never edit by hand
├── eval/
│   ├── questions.yaml           # demo Qs (with company + role) + expected results   [B]
│   └── run_eval.py              # end-to-end + retrieval-only + isolation checks     [D]
├── scripts/
│   ├── onyx_setup.sh            # clone pinned Onyx into .onyx/, compose up          [A]
│   ├── build_index.py           # scan corpus/<company>/**/*.md -> index.json, validate headers [D]
│   ├── sync_onyx.py             # push every doc to Onyx ingestion API (upsert by id) [A]
│   ├── build_onyx_zip.py        # fallback: corpus -> dist/corpus.zip for manual upload [A]
│   ├── onyx_smoke.py            # JP query, link round-trip, scope-tag isolation test [A]
│   └── warm_cache.py            # writes cache/answers.json for the demo Qs          [E]
├── Makefile                     # `make ingest` = build_index + sync_onyx            [A]
└── cache/                       # answers.json (demo fallback), gitignored until freeze
```

The Onyx codebase is **not** vendored into this repo (12k files). `scripts/onyx_setup.sh` clones it into `.onyx/` (gitignored) on the Onyx host only.

### 1.1 `app/types.py` (frozen)

```python
from typing import Literal, Protocol, TypedDict

Company = str                                        # corpus folder name: "kakuu" | "mihon" | "shisaku"
Role = Literal["sales", "tech", "manager"]          # 営業 / 技術 / 管理職
Source = Literal["mail", "minutes", "proposal", "spec", "chat", "memo"]
Access = Literal["all", "sales", "tech", "manager"]

ROLE_LABELS = {"sales": "営業", "tech": "技術", "manager": "管理職"}
ROLE_CAN_SEE: dict[str, set[str]] = {
    "sales":   {"all", "sales"},
    "tech":    {"all", "tech"},
    "manager": {"all", "sales", "tech", "manager"},
}

def scope_tag(company: str, access: str, doc_type: str | None = None) -> str:
    """Onyx filter tag value (§2.1). key "scope" without doc_type, "scope_type" with it."""
    return f"{company}.{access}" + (f".{doc_type}" if doc_type else "")   # "kakuu.all", "kakuu.all.mail"

class CompanyInfo(TypedDict):
    company: Company; name_ja: str; name_en: str

class DocMeta(TypedDict):
    doc_id: str          # "kakuu/mail-003" = "<company>/<file stem>"; globally unique
    company: Company     # from the folder name, never typed by authors
    title: str
    source: Source
    date: str            # ISO 8601 with +09:00, e.g. "2026-11-18T14:05:00+09:00"
    author: str          # "山田 太郎"
    author_role: str     # "営業" / "技術" / "管理職" / "顧客"
    access: Access
    link: str            # "https://corpus.local/kakuu/mail-003"  (stable ID for the Onyx join)
    path: str            # "corpus/kakuu/mail/mail-003.md"

class Person(TypedDict):
    name: str; role: str; dept: str; topics: list[str]   # topics in Japanese

class SearchHit(TypedDict):
    doc_id: str
    company: Company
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
    def search(self, query: str, company: Company, role: Role,
               source: Source | None = None, k: int = 8) -> list[SearchHit]:
        """Return ≤k hits, best first, ONLY docs of `company` that `role` can see. One hit per doc_id."""
        ...

# Restricted-doc detection is NOT a backend method: guard.py always runs it on the local
# corpus (BM25 over this company's docs the role can't see) so it costs no extra Onyx/ai& call.
def count_restricted(query: str, company: Company, role: Role) -> int: ...   # app/decision/guard.py
```

`app/corpus.py` (D) exposes: `companies() -> list[CompanyInfo]`, `load_index() -> dict[str, DocMeta]` (reads the generated `corpus/index.json`), `read_doc(doc_id) -> str` (body without the metadata line), `can_access(role, access) -> bool`, `allowed(meta, company, role) -> bool` (= same company **and** `can_access`), `people(company) -> list[Person]`, `doc_id_from_link(link) -> str | None` (`https://corpus.local/(.+)$` → `kakuu/mail-003`).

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
    company: str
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
def answer(question: str, company: Company, role: Role) -> AnswerResponse: ...
```

### 1.3 Corpus file format (B)

Authors write only what a person knows; scripts derive everything else from the path.

```markdown
<!-- ONYX_METADATA={"title": "Re: 納期変更のご相談", "primary_owners": ["山田 太郎"], "doc_updated_at": "2026-11-18T14:05:00+09:00", "access": "all", "doc_type": "mail", "author_role": "営業"} -->
件名: Re: 納期変更のご相談
差出人: 山田 太郎 (営業部)
宛先: 架空商事 鈴木様
日付: 2026/11/18 14:05

（本文）
```

- File path `corpus/kakuu/mail/mail-005.md` gives `company=kakuu`, `doc_id=kakuu/mail-005`, `link=https://corpus.local/kakuu/mail-005`, `scope=kakuu.all`. Authors never type these.
- Line 1 must be the metadata comment on **one line**. The tag is `doc_type` (not `source`) to stay clear of Onyx's own `source_type`.
- The **file is the source of truth**. `corpus/index.json` is generated by `scripts/build_index.py`, which fails on a missing/invalid header, an unknown `access`/`doc_type`, or a duplicate doc_id.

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
4. **Load the docs:** `make ingest` (§2.1). Fallback if the ingestion API is refused: Admin → Connectors → File → upload `dist/corpus.zip` from `python scripts/build_onyx_zip.py`. Either way, doc count must equal `len(index.json)`.
5. **Admin → Chat Preferences**: turn **off** "Auto-detect filters" (setting `auto_detect_search_filters`), so Onyx doesn't add LLM-guessed time/source filters (e.g. from 「前回の会議」) and saves one ai& call per search.
6. **User settings → Access tokens** (`/api/user/pats`), logged in as the admin, create two personal access tokens (not service accounts: those need a paid plan):
   - `ONYX_API_TOKEN`: scope `read:search`. The app uses this one.
   - `ONYX_ADMIN_TOKEN`: **no scope** (inherits the admin's permissions). Only `sync_onyx.py` uses it, because the ingestion API needs `manage:connectors`, which a scoped token can't carry. *Assumption: an unscoped admin PAT passes that check — verify with the first `make ingest`.*
7. `python scripts/onyx_smoke.py` — prints top results for 「納期」「電源要件」, asserts `link` comes back as `https://corpus.local/kakuu/<id>`, runs the same query with `scope` tags for each company and asserts **no result from another company**, prints the number of results and latency per call.

After any corpus change: `make ingest` again (upsert by doc_id; unchanged docs are simply re-written).

Teammates reach it at `http://<onyx-host-LAN-IP>:3000/api`. Everyone else develops on `SEARCH_BACKEND=bm25` so LAN problems block nobody.

### 2.1 Multi-company workspaces and ingestion

**Goal:** three fictional companies, each with its own docs, fully isolated: a user picks a company (simulates logging in to that company's workspace) and never sees another company's docs.

**How it works (one rule per layer):**

| Layer | Mechanism |
|---|---|
| Repo | One folder per company: `corpus/<company>/…`. Adding a company = adding a folder with `company.json` + `people.json`. |
| Index | `scripts/build_index.py` walks `corpus/*/**/*.md`, reads line 1, adds `company`, `doc_id`, `link`, `path` from the path, writes `corpus/index.json`. |
| Onyx | Every doc carries a combined tag `scope = "<company>.<access>"` (plus `scope_type`, below). Search sends `tags = [{"tag_key": "scope", "tag_value": scope_tag(company, a)} for a in ROLE_CAN_SEE[role]]`. |
| BM25 | One BM25 index **per company**, built at startup; a search only touches that company's index, then drops docs the role can't see. |
| Guard | Before the LLM sees anything: `corpus.allowed(meta, company, role)` on every hit and opened doc (same company **and** allowed access). Drops anything else. |
| UI | Company selector above the role selector. Changing company clears the answer. |

**Why one combined `scope` tag:** verified in the Onyx v5.1.4 source (`_get_tag_filter`): every tag in a request goes into one OpenSearch `terms` clause, so all tags are **OR-ed, even across different keys**. Separate `company=kakuu` + `access=all` tags would also match *other* companies' `access=all` docs. A single `scope` value per doc makes the OR list exactly "this company, these access levels".

For source-filtered searches (agent's `search(query, source="minutes")`), each doc also carries `scope_type = "<company>.<access>.<doc_type>"`, e.g. `kakuu.all.minutes`. A request uses **either** the `scope` list **or** the `scope_type` list, never both.

**Ingestion — `make ingest`:**
```make
ingest:
	python scripts/build_index.py      # validate + regenerate corpus/index.json
	python scripts/sync_onyx.py        # skipped automatically when SEARCH_BACKEND != onyx
```
`scripts/sync_onyx.py` (~40 lines): for each doc in `index.json`, `POST {ONYX_API_URL}/onyx-api/ingestion` with `Authorization: Bearer $ONYX_ADMIN_TOKEN`:
```json
{"document": {
  "id": "kakuu/mail-005",
  "semantic_identifier": "Re: 納期変更のご相談",
  "sections": [{"text": "<body without line 1>", "link": "https://corpus.local/kakuu/mail-005"}],
  "metadata": {"scope": "kakuu.all", "scope_type": "kakuu.all.mail", "company": "kakuu", "access": "all", "doc_type": "mail", "author_role": "営業"},
  "doc_updated_at": "2026-11-18T14:05:00+09:00",
  "primary_owners": [{"display_name": "山田 太郎"}]
}}
```
Request shape verified against v5.1.4 (`IngestionDocument{document: DocumentBase, cc_pair_id?}`; upsert keyed by `id`). Optional: `--delete-missing` calls `DELETE /onyx-api/ingestion/{doc_id}` for ids Onyx has that the repo no longer has.

**Adding a document:** drop the `.md` into `corpus/<company>/<type>/` → `make ingest` → searchable. The BM25 backend picks it up on the UI's **再インデックス / Re-index** button (re-reads `index.json`, rebuilds indexes); that button also runs `make ingest` when the backend is Onyx. This is the "live ingestion" demo moment.

**The three companies (all fictional):**

| Folder | Company | Docs | Purpose |
|---|---|---|---|
| `kakuu` | 架空商事 | ~20 | All 5 planted facts (§3 B) |
| `mihon` | 見本工業 | ~5 | Same topics (納期, 電源, 値引き) with **different values**, e.g. 納期 2027/01/20 |
| `shisaku` | 試作電機 | ~5 | Same; its own 値引き率 in an `access: manager` memo |

Overlapping topics are deliberate: asking 「納期は？」 under each company must return that company's own value, which makes isolation visible and testable.

---

## 3. Workstreams

Rule for all: code against §1 types; test alone with `SEARCH_BACKEND=stub` and/or `LLM_MODE=fake`; small PRs into `onyx-implementation-plan`.

### A — Onyx setup + `OnyxSearch` (critical for the decision point, not for v0)
| # | Task | Done when |
|---|---|---|
| A1 | T0: run `onyx_setup.sh` (pull in background) | containers healthy |
| A2 | `sync_onyx.py` + `Makefile` `ingest` target (§2.1); `build_onyx_zip.py` as the manual fallback | `make ingest` loads B's first docs for all 3 companies |
| A3 | Admin setup steps 1–6 (both tokens) | both PATs work with curl |
| A4 | `onyx_smoke.py` + answer the §0 unknowns; post results in team chat | link round-trip + **no cross-company hit** confirmed |
| A5 | `app/search/onyx.py`: POST `/search/raw` if it exists else `/search` (`skip_query_expansion: true`), `tags` = `scope` list for (company, role) (§2.1), map `link → doc_id → index.json`, drop anything `corpus.allowed()` rejects, dedupe per doc_id, truncate snippet. With a `source`: send `scope_type` tags instead of `scope` (never mix keys: they would be OR-ed) | passes `eval/run_eval.py --retrieval-only --backend onyx` |
| A6 | Measure how many results `/search` returns after LLM selection and whether both conflict docs survive for Q1; report to C | C knows if per-source searches are needed |
| A7 | After decision point: help C with latency (Onyx LLM selection time) or join E on pitch | |

- **Test alone:** `onyx_smoke.py`; unit-test the mapping with a saved JSON response (`tests/fixtures/onyx_search.json`).
- **AI agents:** A2, A5 mapping code + fixture test, A6. Humans: Docker, admin UI, key handling.
- **Depends on:** B's first docs (for the zip), ai& details (for step 2).

### B — Corpus + `index.json` + people + expected answers (v0 critical path)
| # | Task | Done when |
|---|---|---|
| B1 | T+15: `corpus/kakuu/`: 5 signal docs covering all 5 planted facts + `company.json` + `people.json` | `build_index.py` passes; D/C can run end to end |
| B2 | T+60: all ~20 kakuu docs (6 mail, 4 minutes, 2 proposals, 3 specs, 4 chat, 1 memo) | `build_index.py` passes |
| B2b | T+90: `corpus/mihon/` and `corpus/shisaku/`, ~5 docs each: same topics as kakuu (納期, 電源, 値引き, 会議) with **different values**, own `people.json`; shisaku has a manager-only 値引き memo | isolation eval rows have data |
| B3 | `eval/questions.yaml`: each item has `company`, `role`, expected answer, expected doc_ids, keywords, forbidden strings (incl. other companies' values) | D's eval runs |
| B4 | Re-check planted facts after any doc edit; run `make ingest` | |

Planted facts (exact values, so eval can assert them):
All in `corpus/kakuu/` (doc_ids below are short for `kakuu/<id>`):
1. **Conflict:** `min-002` (2026-11-10 定例議事録) 納期 **2027/02/15**; `mail-005` (2026-11-18) 顧客都合で **2027/03/01** に変更. Make an older chat still mention 2/15 as noise.
2. **Plain retrieval:** `spec-002` section 4.3 (middle of a long spec): **200V / 30A × 2系統、1ラックあたり最大 12kW、42U**.
3. **Decisions/actions:** `min-003` (latest meeting, 2026-11-25) decisions + owners/due; one extra action in `chat-003` after the meeting.
4. **Permissions:** `memo-001` `access: manager`: 値引き率 **12%（上限15%）**. No other doc mentions the number.
5. **Who-to-ask:** no doc states 保守契約の条件. `mail-006` says 「保守条件は管理部の佐藤さんと別途調整」; `people.json` has 佐藤 花子 (管理部, topics: 保守契約, 契約書).

- Fictional names/companies only. Dates in Nov 2026.
6. **Isolation:** `mihon/mail-001` sets 見本工業's 納期 to **2027/01/20**; `shisaku/memo-001` (`access: manager`) sets 試作電機's 値引き率 **8%**. These values must never appear in a kakuu answer, and vice versa.

- **Test alone:** `python scripts/build_index.py`; read each doc for one planted fact only.
- **AI agents:** draft all 30 docs from a per-doc spec table (B reviews Japanese quality and planted values). Humans: the planted-fact table and the final read-through.

### C — Decision layer + prompts + schema
| # | Task | Done when |
|---|---|---|
| C1 | T+15: `llm.py` — OpenAI client on `AIAND_BASE_URL`; `chat_json(messages, schema)` with JSON mode if supported, else "JSON only" prompt + extract first `{…}` + one repair retry; `LLM_MODE=fake` returns a fixed card | fake + real call both work |
| C2 | T+45: **v0 single pass** (`AGENT_MODE=single`): `backend.search(question, company, role, k=8)` → card call → `AnswerResponse` | UI shows a real card |
| C3 | Conflict rule + who-to-ask in the card prompt (§5.2); pass `corpus.people(company)` to the prompt only when `found` is weak | Q1, Q4 pass |
| C4 | `AGENT_MODE=agent`: tool loop ≤ 4 steps, native `tools` if ai& supports it else ReAct JSON (§5.1); every step → `TrailStep` | trail shows 2–4 steps for Q1 |
| C5 | Latency budget: total < 30 s; if the loop exceeds 20 s, stop and answer with what it has | eval latency column green |
| C6 | Stretch: "draft follow-up email" for one next action (one extra LLM call, text only) | button works |

- **Test alone:** `SEARCH_BACKEND=stub` (canned hits incl. both conflict docs and a restricted count) + `pytest tests/test_card.py` that validates output with `AnswerCard.model_validate`.
- **AI agents:** `llm.py`, JSON extraction/repair, ReAct parser, tool-loop scaffolding, tests. Humans: prompt wording and judging answers on the 5 questions.

### D — `LocalBM25Search` + corpus helpers + role guard + eval (v0 critical path)
| # | Task | Done when |
|---|---|---|
| D1 | T+15: `stub.py` (fixed hits from §1.1 shape) + `scripts/build_index.py` (§2.1) + `corpus.py` | C and E unblocked |
| D2 | T+40: `local_bm25.py` — **one BM25 index per company**, paragraph chunks of ~400 chars, character bigram tokens, `rank_bm25.BM25Okapi`, **role filter before ranking**, best chunk per doc as snippet, `source` filter; `reload()` for the Re-index button | Q2 retrieves `spec-002` top-3 |
| D3 | `guard.py` — (0) `count_restricted(query, company, role)`: BM25 over this company's docs the role can NOT see, count hits above a score threshold (used for every backend); (a) re-check `corpus.allowed(meta, company, role)` on every hit and opened doc before the LLM sees it; (b) set `card.restricted=True` and replace the answer with 「この情報は管理職向けの資料にあります。管理職にご確認ください。」 when `found=false` and `count_restricted>0`; (c) drop `sources`/`related_docs` whose doc_id was not in the evidence; (d) final scan: if the answer contains any string from a restricted doc's planted value list → block | Q5 never shows 12% |
| D4 | `eval/run_eval.py` — `--retrieval-only` (expected doc_ids in top-k, per backend) and full mode (found, cited docs, conflict flagged, keywords, forbidden strings, ask_who name, latency) → table. **Isolation check** on every row: no hit, source or related doc whose doc_id prefix ≠ the row's company; plus 「納期は？」 under each of the 3 companies returns that company's value | runs on both backends; isolation 100% |
| D5 | Run eval hourly and post the table; this table **is** the Onyx decision input | |

- **Test alone:** fully local, no LLM needed for D1–D3 and `--retrieval-only`.
- **AI agents:** all of D1, D2, D4 code; D3 tests. Humans: thresholds and forbidden-string list.

### E — Streamlit UI, cache, then pitch
| # | Task | Done when |
|---|---|---|
| E1 | T+20: UI against `LLM_MODE=fake` + stub: question box, demo-question buttons, **company selector** (from `corpus.companies()`, default 架空商事), role selector (営業/技術/管理職), JP/EN toggle, **再インデックス** button (`make ingest` + backend `reload()`) | renders a card |
| E2 | Answer card: answer, decisions, **conflicts highlighted** (older value struck through → newer), cautions, next actions (owner/due), who-to-ask box, restricted banner | |
| E3 | Source chips → expander with full doc (`corpus.read_doc`) and the quote highlighted (`<mark>` if substring found) | |
| E4 | Search-trail panel from `trail[]`; elapsed time 「4.2秒で回答 / 通常 10–20分」; backend badge (Onyx / BM25) | |
| E5 | `cache.py` + `warm_cache.py`: `CACHE_MODE=write` stores responses for the 5 Qs; `read` serves them instantly (UI shows the original elapsed time) | demo works offline |
| E6 | From 14:30: pitch slides (3), demo script §7, backup video at 15:45 | |

- **Test alone:** `LLM_MODE=fake SEARCH_BACKEND=stub streamlit run app/ui/streamlit_app.py`.
- **AI agents:** most Streamlit code, labels dictionary, cache. Humans: layout decisions, pitch.

### Dependency summary
```
B1 ──► D1 (build_index) ──► D2 ──► C2 ──► v0 (E1–E4 already built on stub/fake)
A1 ─(pull)─► A3 ──► A2 (make ingest) ──► A4 ──► A5 ──► decision point (needs D4 eval)
B2b (other 2 companies) ──► isolation eval rows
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
| `ONYX_ADMIN_TOKEN` | unscoped admin PAT, used only by `scripts/sync_onyx.py` | A |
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
You are the search agent for the internal knowledge base of {company_name_ja}. The documents are in
Japanese (emails, meeting minutes, proposals, specs, chat logs, memos). You can only see this company's
documents; never mention or guess about other companies.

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
You answer questions for staff at {company_name_ja} using ONLY the evidence below.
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
[doc_id: kakuu/mail-005 | source: mail | date: 2026-11-18 | author: 山田 太郎 (営業)]
<snippet or full text>
...

PEOPLE:
<corpus.people(company), only when the top evidence is weak or the question asks 誰>
```
User message: the question verbatim.

Language detection (in code, not the LLM): any Hiragana/Katakana/CJK character → `ja`, else `en`.

---

## 6. Milestones

| Time | Milestone | Exit check |
|---|---|---|
| 11:30 (T0) | Plan agreed; A starts Onyx pull; open items assigned | |
| 11:45 | `types.py`, `schema.py`, `.env.example`, stub backend, fake LLM merged | everyone codes against them |
| 12:00 | 5 kakuu signal docs + `build_index.py`; BM25 works; UI renders fake card | |
| 13:00 | mihon + shisaku docs in; `make ingest` loads all 3 companies; isolation eval green | |
| **12:30 (T+1h)** | **v0 end to end**: real ai& + BM25 + all signal docs + basic card. First eval table | Q1–Q3 answer something sensible |
| **12:30–12:45** | **Onyx decision point**: compare `--retrieval-only` tables. Use Onyx if it gets the expected doc in top-3 for ≥ 4 of 5 Qs **and** p50 search latency < 8 s; else stay on BM25 and A moves to stretch/pitch | decision posted in chat |
| 12:45–14:30 | Stretch in parallel: agent loop + trail (C), conflicts/who-to-ask tuning (C+B), permissions guard (D), Onyx polish (A), UI polish (E). Merge at 13:30 and 14:30 | eval table improves each hour |
| **15:00** | **Feature freeze.** Merge to `main`, tag `demo`. Only fixes for the 5 Qs (retrieval first, then prompt) | 5/5 pass twice in a row |
| 15:15 | `CACHE_MODE=write` run for the 5 Qs + the 見本工業 isolation Q, with the exact company/role used in the demo | `cache/answers.json` committed |
| 15:30–16:10 | Rehearse twice; record backup video by 15:50; final run on the demo laptop | |

---

## 7. Risk register

| Risk | Signal | Fallback |
|---|---|---|
| Onyx doesn't come up (RAM, pull time, arm64) | not healthy by 12:15 | Stay on `SEARCH_BACKEND=bm25`. Pitch says "Onyx-ready backend interface"; show the adapter code. |
| Poor Japanese retrieval in Onyx | eval retrieval-only < 4/5 | BM25 (char bigrams) for the demo; keep Onyx as the "production path" slide |
| Onyx `/search` slow (its own LLM calls) | p50 > 8 s | `/search/raw` if present; `AGENT_MODE=single`; else BM25 |
| Onyx's LLM selection drops the older conflict doc | Q1 retrieval-only misses `min-002` | Agent searches minutes and mail separately (`scope_type` tags, §2.1); else BM25 for Q1 |
| Cross-company leak | isolation eval row fails | Onyx: `scope` tags; always: `guard.py` drops any doc whose company ≠ selected company before the LLM sees it. If Onyx ever leaks in eval, run the demo on BM25 (per-company indexes cannot leak). |
| Ingestion API refuses the admin PAT | `make ingest` gets 401/403 | Upload `dist/corpus.zip` in the File connector UI (same metadata line, plus `company`/`scope`/`scope_type` injected by `build_onyx_zip.py`) |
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
| 1:30–1:42 | Switch to 技術, Q5 「値引き率は？」 | blocked: 管理職に確認 banner, no number | Real-world adoption (permissions) |
| 1:42–1:50 | Switch company to 見本工業, ask 「納期は？」 | 2027/01/20 from 見本工業's own docs; no 架空商事 doc anywhere | Real-world adoption (tenant isolation) |
| 1:50–2:00 | Architecture slide: Onyx (hybrid multilingual search) + ai& LLM + our decision layer; "new company = new folder + `make ingest`" | | Tech stack |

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
| 8 | Unscoped admin PAT can call `POST /api/onyx-api/ingestion` (needs `manage:connectors`) | A | first `make ingest` |
| 9 | Docs pushed via the ingestion API are searchable and their `scope` tag filter isolates companies | A | `onyx_smoke.py` |
