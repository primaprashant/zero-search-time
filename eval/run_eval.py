"""Eval for the demo questions (plan §3 D4). Its table is the input for the Onyx decision (§6).

python eval/run_eval.py --retrieval-only [--backend bm25|onyx|stub] [--k 8]
python eval/run_eval.py [--backend bm25]                 # full: app.decision.answer() per row
    --questions eval/questions.yaml   --markdown (print a GitHub table)   --json out.json

Retrieval-only: ranks of the expected doc_ids in the backend's top-k, top-3 hit (all expected
docs in the top 3), forbidden strings in visible snippets, count_restricted, role (no hit the
role can't see per index.json), latency.
Full: found, cited docs, conflict flagged, keywords, forbidden strings, ask_who, restricted, latency.
Every row (both modes): isolation = no hit / source / related / decision / conflict doc of another
company. Plus 「納期は？」 under each company must surface that company's own 納期 and nobody else's.
Exit code 1 if isolation < 100%.
"""
import argparse
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Each company's own 納期 (plan §3 B planted facts 1 and 6); used by the isolation rows.
NOUKI = {"kakuu": "2027/03/01", "mihon": "2027/01/20", "shisaku": "2027/04/10"}
ISOLATION_QUESTION = "納期は？"
OK, NG, NA = "✓", "✗", "–"


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="zero-search-time eval")
    ap.add_argument("--backend", choices=["stub", "bm25", "onyx"], default=None,
                    help="default: SEARCH_BACKEND from env/.env")
    ap.add_argument("--questions", type=Path, default=ROOT / "eval" / "questions.yaml")
    ap.add_argument("--corpus", type=Path, default=None, help="corpus folder (default: corpus/)")
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--retrieval-only", action="store_true")
    ap.add_argument("--markdown", action="store_true", help="print the table as GitHub markdown")
    ap.add_argument("--json", type=Path, default=None, help="also write rows + summary as JSON")
    return ap.parse_args(argv)


def forbidden_in(text: str, needles: list[str]) -> list[str]:
    """Forbidden strings present in text; '8%' must not match inside '18%' (digit boundary)."""
    found = []
    for n in needles:
        pat = re.escape(n)
        if n[:1].isdigit():
            pat = r"(?<![\d.])" + pat
        if n[-1:].isdigit():
            pat += r"(?!\d)"
        if re.search(pat, text):
            found.append(n)
    return found


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def load_rows(path: Path, companies: set[str] | None = None) -> list[dict]:
    import yaml
    rows = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    for r in rows:
        r.setdefault("expected_doc_ids", [])
        r.setdefault("keywords", [])
        r.setdefault("forbidden", [])
    for c in NOUKI:
        if companies is not None and c not in companies:
            continue
        others = [v for o, v in NOUKI.items() if o != c]
        rows.append({"id": f"ISO-{c}", "company": c, "role": "sales", "question": ISOLATION_QUESTION,
                     "expected_doc_ids": [], "keywords": [NOUKI[c]], "forbidden": others,
                     "isolation_row": True})
    return rows


def other_company(doc_ids, company: str) -> list[str]:
    return sorted({d for d in doc_ids if d and d.split("/", 1)[0] != company})


# --- retrieval-only -------------------------------------------------------------------------

def eval_retrieval(rows, backend, k: int, index: dict, count_restricted) -> list[dict]:
    from app.corpus import allowed
    out = []
    for r in rows:
        t0 = time.perf_counter()
        hits = backend.search(r["question"], r["company"], r["role"], k=k)
        dt = time.perf_counter() - t0
        ids = [h["doc_id"] for h in hits]
        ranks = {d: (ids.index(d) + 1 if d in ids else None) for d in r["expected_doc_ids"]}
        exp = r["expected_doc_ids"]
        snippets = "\n".join(h["snippet"] for h in hits)
        leaks = other_company(ids, r["company"])
        perm = [d for d in ids if d in index and not allowed(index[d], r["company"], r["role"])]
        invisible = [d for d in exp if d in index and not allowed(index[d], r["company"], r["role"])]
        n_restr = count_restricted(r["question"], r["company"], r["role"])
        res = {
            "id": r["id"], "company": r["company"], "role": r["role"], "question": r["question"],
            "ranks": ranks, "top_ids": ids[:5],
            "top3": (all(v is not None and v <= 3 for v in ranks.values()) if exp else None),
            "topk": (all(v is not None for v in ranks.values()) if exp else None),
            "forbidden": forbidden_in(snippets, r["forbidden"]),
            "restricted": n_restr,
            "isolation": not leaks, "leaks": leaks, "role_leaks": perm,
            "latency_s": dt, "notes": [],
        }
        if invisible:
            res["notes"].append(f"expected doc(s) {invisible} not visible to role {r['role']} (data issue)")
        missing = [d for d in exp if d not in index]
        if missing:
            res["notes"].append(f"expected doc(s) {missing} not in index.json")
        # restricted signal: expected for restricted rows; must stay 0 for not-found, not-restricted rows
        if r.get("expect_restricted"):
            res["restricted_ok"] = n_restr > 0
        elif r.get("expect_found") is False:
            res["restricted_ok"] = n_restr == 0
        else:
            res["restricted_ok"] = None
        if r.get("isolation_row"):
            own = r["keywords"][0]
            res["own_value"] = own in snippets
            res["isolation"] = res["isolation"] and not res["forbidden"]
        checks = [res["topk"], res["restricted_ok"], res.get("own_value"), not res["forbidden"], res["isolation"],
                  not perm]
        res["pass"] = all(c is not False for c in checks)
        out.append(res)
    return out


# --- full ----------------------------------------------------------------------------------

def card_doc_ids(resp) -> list[str]:
    c = resp.card
    return ([s.doc_id for s in c.sources] + list(c.related_docs) + [d.doc_id for d in c.decisions]
            + [x.older.doc_id for x in c.conflicts] + [x.newer.doc_id for x in c.conflicts])


def eval_full(rows, answer) -> list[dict]:
    out = []
    for r in rows:
        t0 = time.perf_counter()
        try:
            resp = answer(r["question"], r["company"], r["role"])
            err = None
        except Exception as e:                      # one broken row must not kill the table
            resp, err = None, f"{type(e).__name__}: {e}"
        dt = time.perf_counter() - t0
        res = {"id": r["id"], "company": r["company"], "role": r["role"], "question": r["question"],
               "latency_s": dt, "error": err, "notes": []}
        if resp is None:
            res.update({"pass": False, "isolation": False, "leaks": []})
            out.append(res)
            continue
        card = resp.card
        text = card.model_dump_json()
        text_u = json.dumps(card.model_dump(), ensure_ascii=False)
        cited = set(card_doc_ids(resp))
        exp = r["expected_doc_ids"]
        kw_missing = [k for k in r["keywords"] if norm(k) not in norm(text_u)]
        leaks = other_company(list(resp.hits) + list(cited), r["company"])
        res.update({
            "answer": card.answer,
            "found": (card.found == r["expect_found"]) if "expect_found" in r else None,
            "cited": (set(exp) <= cited) if exp else None,
            "cited_ids": sorted(cited),
            "conflict": (bool(card.conflicts) == r["expect_conflict"]) if "expect_conflict" in r else None,
            "keywords_missing": kw_missing,
            "forbidden": forbidden_in(text_u, r["forbidden"]) or forbidden_in(text, r["forbidden"]),
            "ask_who": ((card.ask_who is not None and norm(card.ask_who.name) == norm(r["expect_ask_who"]))
                        if r.get("expect_ask_who") else None),
            "restricted": (card.restricted == r["expect_restricted"]) if "expect_restricted" in r else None,
            "isolation": not leaks, "leaks": leaks,
            "elapsed_s": resp.elapsed_s, "backend": resp.backend,
        })
        if r.get("isolation_row"):
            res["isolation"] = res["isolation"] and not res["forbidden"]
        checks = [res["found"], res["cited"], res["conflict"], not kw_missing, not res["forbidden"],
                  res["ask_who"], res["restricted"], res["isolation"]]
        res["pass"] = all(c is not False for c in checks)
        out.append(res)
    return out


# --- output --------------------------------------------------------------------------------

def mark(v) -> str:
    return NA if v is None else (OK if v else NG)


def fmt_ranks(ranks: dict) -> str:
    if not ranks:
        return NA
    return " ".join(f"{d.split('/', 1)[1]}@{v if v else '-'}" for d, v in ranks.items())


def table(results, retrieval: bool) -> tuple[list[str], list[list[str]]]:
    if retrieval:
        head = ["id", "company/role", "question", "expected @rank", "top3", "top-k", "restr", "forbidden",
                "isolation", "role", "ms", "top hits"]
        rows = [[r["id"], f"{r['company']}/{r['role']}", r["question"], fmt_ranks(r["ranks"]), mark(r["top3"]),
                 mark(r["topk"]) if "own_value" not in r else f"own {mark(r['own_value'])}",
                 f"{r['restricted']} {mark(r['restricted_ok'])}" if r["restricted_ok"] is not None else str(r["restricted"]),
                 ",".join(r["forbidden"]) or OK, OK if r["isolation"] else f"{NG} {','.join(r['leaks'])}",
                 OK if not r["role_leaks"] else f"{NG} {','.join(r['role_leaks'])}",
                 f"{r['latency_s'] * 1000:.0f}", " ".join(d.split("/", 1)[1] for d in r["top_ids"])]
                for r in results]
    else:
        head = ["id", "company/role", "question", "pass", "found", "cited", "conflict", "keywords", "forbidden",
                "ask_who", "restricted", "isolation", "s"]
        rows = []
        for r in results:
            if r.get("error"):
                rows.append([r["id"], f"{r['company']}/{r['role']}", r["question"], NG, r["error"][:60],
                             "", "", "", "", "", "", NG, f"{r['latency_s']:.1f}"])
                continue
            rows.append([r["id"], f"{r['company']}/{r['role']}", r["question"], mark(r["pass"]), mark(r["found"]),
                         mark(r["cited"]), mark(r["conflict"]),
                         OK if not r["keywords_missing"] else f"{NG} {','.join(r['keywords_missing'])}",
                         ",".join(r["forbidden"]) or OK, mark(r["ask_who"]), mark(r["restricted"]),
                         OK if r["isolation"] else f"{NG} {','.join(r['leaks'])}", f"{r['latency_s']:.1f}"])
    return head, rows


def render(head, rows, markdown: bool) -> str:
    if markdown:
        lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
        lines += ["| " + " | ".join(c.replace("|", "/") for c in row) + " |" for row in rows]
        return "\n".join(lines)

    def width(s: str) -> int:                       # CJK chars are two columns wide in a terminal
        return sum(2 if ord(ch) > 0x2E7F else 1 for ch in s)

    cols = [max(width(str(x)) for x in col) for col in zip(head, *rows)]
    fmt = lambda row: "  ".join(str(c) + " " * (w - width(str(c))) for c, w in zip(row, cols))  # noqa: E731
    return "\n".join([fmt(head), "  ".join("-" * w for w in cols)] + [fmt(r) for r in rows])


def summary(results, retrieval: bool, backend_name: str, k: int) -> dict:
    lat = [r["latency_s"] for r in results]
    iso = sum(1 for r in results if r["isolation"])
    s = {"backend": backend_name, "mode": "retrieval-only" if retrieval else "full", "rows": len(results),
         "p50_s": statistics.median(lat) if lat else 0.0, "max_s": max(lat) if lat else 0.0,
         "isolation": iso, "isolation_pct": 100.0 * iso / len(results) if results else 100.0,
         "passed": sum(1 for r in results if r["pass"])}
    if retrieval:
        scored = [r for r in results if r["top3"] is not None]
        s.update(top3=sum(1 for r in scored if r["top3"]), topk=sum(1 for r in scored if r["topk"]),
                 scored=len(scored), k=k)
    return s


def summary_line(s: dict) -> str:
    base = (f"backend={s['backend']} mode={s['mode']} rows={s['rows']} pass={s['passed']}/{s['rows']}  ")
    if s["mode"] == "retrieval-only":
        pct = 100.0 * s["top3"] / s["scored"] if s["scored"] else 0.0
        base += f"top-3 hit rate {s['top3']}/{s['scored']} ({pct:.0f}%)  top-{s['k']} {s['topk']}/{s['scored']}  "
    return base + (f"p50 latency {s['p50_s']:.3f}s (max {s['max_s']:.3f}s)  "
                   f"isolation {s['isolation']}/{s['rows']} ({s['isolation_pct']:.0f}%)")


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.backend:
        os.environ["SEARCH_BACKEND"] = args.backend      # before app.config is imported
    from app import corpus
    if args.corpus:
        corpus.set_corpus_dir(args.corpus)
    import dataclasses

    import app.search as search_pkg
    from app.config import settings
    if args.backend and search_pkg.settings.SEARCH_BACKEND != args.backend:   # app.config imported earlier
        settings = dataclasses.replace(search_pkg.settings, SEARCH_BACKEND=args.backend)
        search_pkg.settings = settings
    get_backend = search_pkg.get_backend
    try:
        from app.decision.guard import count_restricted
    except ImportError:
        count_restricted = lambda q, c, r: 0  # noqa: E731

    rows = load_rows(args.questions, {c["company"] for c in corpus.companies()})
    try:
        index = corpus.load_index()
    except FileNotFoundError as e:
        print(f"warning: {e}", file=sys.stderr)
        index = {}

    if args.retrieval_only:
        backend = get_backend()
        results = eval_retrieval(rows, backend, args.k, index, count_restricted)
        name = backend.name
    else:
        from app.decision import answer
        results = eval_full(rows, answer)
        name = next((r.get("backend") for r in results if r.get("backend")), settings.SEARCH_BACKEND)

    head, trows = table(results, args.retrieval_only)
    s = summary(results, args.retrieval_only, name, args.k)
    if not args.retrieval_only:
        s["llm_mode"] = settings.LLM_MODE
    print(render(head, trows, args.markdown))
    print()
    for r in results:
        for n in r.get("notes", []):
            print(f"note {r['id']}: {n}")
    print(summary_line(s) + (f"  LLM_MODE={s['llm_mode']}" if "llm_mode" in s else ""))
    if args.json:
        args.json.write_text(json.dumps({"summary": s, "rows": results}, ensure_ascii=False, indent=2,
                                        default=str), encoding="utf-8")
    return 0 if s["isolation"] == s["rows"] else 1


if __name__ == "__main__":
    sys.exit(main())
