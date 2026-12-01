"""Live Onyx smoke test (plan §2 step 7, §9 items 4–9, A6).

- JP queries 「納期」「電源要件」: result count, latency, `link` round-trips as https://corpus.local/<company>/<id>
- per-company `scope` tag queries (every role): zero results from another company
- `scope_type` (source) queries: only that company + doc type
- A6: 「架空商事案件の納期は？」 — how many results survive LLM selection; are kakuu/min-002 and kakuu/mail-005 both there
- p50 latency per /search call

python scripts/onyx_smoke.py [--repeat 3] [--save-fixture tests/fixtures/onyx_search_live.json]
"""
import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.config import settings  # noqa: E402
from app.search.onyx import OnyxSearch, build_tags  # noqa: E402
from app.types import ROLE_CAN_SEE  # noqa: E402

LINK = re.compile(r"^https://corpus\.local/([^/]+)/([^/]+)$")
latencies: list[float] = []
failures: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("  OK   " if ok else "  FAIL ") + msg)
    if not ok:
        failures.append(msg)


def search(http: httpx.Client, query: str, tags: list | None = None) -> tuple[list[dict], dict]:
    body = {"query": query, "skip_query_expansion": True, **({"tags": tags} if tags else {})}
    t0 = time.perf_counter()
    r = http.post("/search", json=body)
    ms = (time.perf_counter() - t0) * 1000
    latencies.append(ms)
    r.raise_for_status()
    data = r.json()
    print(f"  {query!r} tags={[t['tag_value'] for t in tags or []]} → {len(data['results'])} results, {ms:.0f} ms")
    return data["results"], data


def companies_of(results: list[dict]) -> set[str]:
    return {m.group(1) for r in results if (m := LINK.match(r.get("link") or ""))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=Path, default=ROOT / "corpus" / "index.json")
    ap.add_argument("--repeat", type=int, default=3, help="extra timed calls for p50")
    ap.add_argument("--save-fixture", type=Path, help="save the raw kakuu 「納期」 response here")
    args = ap.parse_args()
    if not settings.ONYX_API_TOKEN:
        print("ONYX_API_TOKEN is not set (.env)", file=sys.stderr)
        return 1
    index = json.loads(args.index.read_text(encoding="utf-8")) if args.index.exists() else {}
    if isinstance(index, list):
        index = {m["doc_id"]: m for m in index}
    companies = sorted({m["company"] for m in index.values()}) or ["kakuu", "mihon", "shisaku"]
    print(f"index: {len(index)} docs, companies {companies}")

    with httpx.Client(base_url=settings.ONYX_API_URL.rstrip("/"), timeout=120,
                      headers={"Authorization": f"Bearer {settings.ONYX_API_TOKEN}"}) as http:
        print("version:", http.get("/version").json())
        probe = http.post("/search/raw", json={"query": "納期"})
        print(f"/search/raw → {probe.status_code} ({'absent, using /search' if probe.status_code in (404, 405) else 'present'})")

        print("\n1. JP queries, no tags (link round-trip)")
        for q in ["納期", "電源要件"]:
            results, _ = search(http, q)
            for r in results[:5]:
                print(f"     [{r['citation_id']}] {r['title']}  {r['link']}  {r['updated_at']}")
            check(bool(results), f"{q}: has results")
            bad = [r.get("link") for r in results if not LINK.match(r.get("link") or "")]
            check(not bad, f"{q}: every link is https://corpus.local/<company>/<id> (bad: {bad})")
            if index:
                unknown = [r["link"] for r in results if LINK.match(r.get("link") or "")
                           and r["link"].removeprefix("https://corpus.local/") not in index]
                check(not unknown, f"{q}: every link maps to a doc_id in index.json (unknown: {unknown})")

        print("\n2. Isolation: scope tags per company × role")
        for company in companies:
            for role in ROLE_CAN_SEE:
                results, raw = search(http, "納期", build_tags(company, role))
                if company == "kakuu" and role == "sales" and args.save_fixture:
                    args.save_fixture.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
                    print(f"     saved {args.save_fixture}")
                others = companies_of(results) - {company}
                check(not others, f"{company}/{role}: no cross-company hit (got {sorted(others)})")
                if index:
                    leaked = [d for r in results if (d := (r.get("link") or "").removeprefix("https://corpus.local/")) in index
                              and index[d]["access"] not in ROLE_CAN_SEE[role]]
                    check(not leaked, f"{company}/{role}: no forbidden access level (got {leaked})")

        print("\n3. scope_type tags (source filter)")
        for company in companies:
            results, _ = search(http, "納期", build_tags(company, "manager", "minutes"))
            doc_ids = [(r.get("link") or "").removeprefix("https://corpus.local/") for r in results]
            wrong = [d for d in doc_ids if not d.startswith(f"{company}/")
                     or (d in index and index[d]["source"] != "minutes")]
            check(not wrong, f"{company} minutes: only {company} minutes (wrong: {wrong})")

        print("\n4. A6: 「架空商事案件の納期は？」 kakuu/sales")
        results, _ = search(http, "架空商事案件の納期は？", build_tags("kakuu", "sales"))
        ids = [r["link"].removeprefix("https://corpus.local/") for r in results if r.get("link")]
        print(f"     {len(results)} sections, {len(set(ids))} docs: {ids}")
        for d in ("kakuu/min-002", "kakuu/mail-005"):
            print(f"     {d}: {'present' if d in ids else 'MISSING'}")
        for src in ("minutes", "mail"):
            res, _ = search(http, "納期", build_tags("kakuu", "sales", src))
            print(f"     per-source {src}: {[r['link'].removeprefix('https://corpus.local/') for r in res if r.get('link')]}")

        print("\n5. OnyxSearch end to end (kakuu/sales 「納期」)")
        t0 = time.perf_counter()
        hits = OnyxSearch().search("納期", "kakuu", "sales")
        print(f"  {len(hits)} hits in {(time.perf_counter() - t0) * 1000:.0f} ms: {[h['doc_id'] for h in hits]}")
        check(all(h["company"] == "kakuu" for h in hits), "OnyxSearch: only kakuu")

        for _ in range(args.repeat):
            search(http, "顧客の電源要件は？", build_tags("kakuu", "tech"))

    print(f"\n/search latency: n={len(latencies)} p50={statistics.median(latencies):.0f} ms "
          f"min={min(latencies):.0f} max={max(latencies):.0f}")
    print(f"{'ALL OK' if not failures else f'{len(failures)} FAILURES'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
