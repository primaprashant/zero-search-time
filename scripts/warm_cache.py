"""Write cache/answers.json for the demo questions (plan §3 E5, §6 15:15).

    python scripts/warm_cache.py                 # every item in eval/questions.yaml
    python scripts/warm_cache.py --ids Q1 Q5 M1  # only these

Runs each question live with its exact company/role (CACHE_MODE=write, whatever the env says)
and prints a summary table. Serve the result with CACHE_MODE=read.
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.decision import cache  # noqa: E402
from app.ui.data import QUESTIONS_PATH, demo_questions  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ids", nargs="*", help="question ids from eval/questions.yaml (default: all)")
    ap.add_argument("--questions", type=Path, default=QUESTIONS_PATH)
    ap.add_argument("--out", type=Path, default=cache.CACHE_PATH)
    args = ap.parse_args(argv)

    items = demo_questions(path=args.questions)
    if args.ids:
        known = {q.get("id") for q in items}
        missing = [i for i in args.ids if i not in known]
        if missing:
            print(f"unknown ids: {' '.join(missing)}", file=sys.stderr)
            return 2
        items = [q for q in items if q.get("id") in args.ids]
    if not items:
        print("no questions to warm", file=sys.stderr)
        return 2

    s = config.settings
    print(f"backend={s.SEARCH_BACKEND} llm={s.LLM_MODE} agent={s.AGENT_MODE} -> {args.out}\n")
    rows, failed = [], 0
    for q in items:
        t0 = time.perf_counter()
        try:
            r = cache.cached_answer(q["question"], q["company"], q["role"], cache_mode="write", path=args.out)
            c = r.card
            status = "ok"
            if q.get("expect_restricted") is not None and c.restricted != q["expect_restricted"]:
                status = "CHECK restricted"
            elif q.get("expect_found") is not None and c.found != q["expect_found"]:
                status = "CHECK found"
            rows.append([q.get("id", ""), q["company"], q["role"], q["question"], str(c.found),
                         str(len(c.conflicts)), str(c.restricted), f"{r.elapsed_s:.1f}", status])
        except Exception as e:  # noqa: BLE001
            failed += 1
            rows.append([q.get("id", ""), q["company"], q["role"], q["question"], "-", "-", "-",
                         f"{time.perf_counter() - t0:.1f}", f"FAIL {type(e).__name__}: {e}"[:80]])

    head = ["id", "company", "role", "question", "found", "conflicts", "restricted", "s", "status"]
    widths = [max(_w(r[i]) for r in rows + [head]) for i in range(len(head))]
    for r in [head, ["-" * w for w in widths]] + rows:
        print("  ".join(_pad(v, w) for v, w in zip(r, widths)).rstrip())
    print(f"\n{len(rows) - failed}/{len(rows)} cached in {args.out}")
    return 1 if failed else 0


def _w(s: str) -> int:   # display width: CJK / full-width chars take two columns
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


def _pad(s: str, w: int) -> str:
    return s + " " * (w - _w(s))


if __name__ == "__main__":
    sys.exit(main())
