# 「探す時間ゼロ」AI

Ask a question about a (fictional) company's documents and get a cited answer card in seconds:
conflicts between old and new information, decisions, next actions, who to ask, and role-based restrictions.
Design: [docs/implementation-plan.md](docs/implementation-plan.md).

## Run

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env          # fill in ai& / Onyx values if you use them
streamlit run app/ui/streamlit_app.py
```

Without network or keys: `LLM_MODE=fake SEARCH_BACKEND=stub streamlit run app/ui/streamlit_app.py`.

| Env var | Values | Meaning |
|---|---|---|
| `SEARCH_BACKEND` | `stub` \| `bm25` \| `onyx` | canned hits / local BM25 over `corpus/` / Onyx server |
| `LLM_MODE` | `fake` \| `real` | canned card / ai& LLM |
| `AGENT_MODE` | `single` \| `agent` | one search + card / tool loop with a search trail |
| `CACHE_MODE` | `off` \| `write` \| `read` | see "Demo cache" |

After adding or editing docs in `corpus/<company>/`: `make ingest`, or the **再インデックス** button in the sidebar
(collapsed by default; open it with the `>` at the top left — it also shows the search/LLM/cache modes).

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
