"""Push every doc in corpus/index.json to Onyx's ingestion API (upsert by id). Plan §2.1.

python scripts/sync_onyx.py [--dry-run] [--delete-missing] [--index corpus/index.json]
"""
import argparse
import json
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.config import settings  # noqa: E402
from app.types import scope_tag  # noqa: E402


def load_index(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {m["doc_id"]: m for m in data}


def read_body(meta: dict) -> str:
    """File at `path` minus line 1 (the ONYX_METADATA comment)."""
    text = (ROOT / meta["path"]).read_text(encoding="utf-8")
    return text.split("\n", 1)[1] if "\n" in text else ""


def payload(meta: dict) -> dict:
    company, access, doc_type = meta["company"], meta["access"], meta["source"]
    return {"document": {
        "id": meta["doc_id"],
        "semantic_identifier": meta["title"],
        "sections": [{"text": read_body(meta), "link": meta["link"]}],
        "metadata": {"scope": scope_tag(company, access), "scope_type": scope_tag(company, access, doc_type),
                     "company": company, "access": access, "doc_type": doc_type, "author_role": meta["author_role"]},
        "doc_updated_at": meta["date"],
        "primary_owners": [{"display_name": meta["author"]}],
    }}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print payloads, no HTTP")
    ap.add_argument("--delete-missing", action="store_true", help="delete ingested docs not in index.json")
    ap.add_argument("--index", type=Path, default=ROOT / "corpus" / "index.json")
    args = ap.parse_args()

    index = load_index(args.index)
    if args.dry_run:
        for meta in index.values():
            print(json.dumps(payload(meta), ensure_ascii=False))
        print(f"dry run: {len(index)} docs", file=sys.stderr)
        return 0
    if settings.SEARCH_BACKEND != "onyx":
        print(f"SEARCH_BACKEND={settings.SEARCH_BACKEND}: skipping Onyx sync")
        return 0
    if not settings.ONYX_ADMIN_TOKEN:
        print("ONYX_ADMIN_TOKEN is not set (.env)", file=sys.stderr)
        return 1

    import httpx
    base = settings.ONYX_API_URL.rstrip("/") + "/onyx-api/ingestion"
    with httpx.Client(headers={"Authorization": f"Bearer {settings.ONYX_ADMIN_TOKEN}"}, timeout=120) as http:
        for i, meta in enumerate(index.values(), 1):
            r = http.post(base, json=payload(meta))
            if r.status_code in (401, 403):
                print(f"{r.status_code} on ingestion: the admin PAT lacks manage:connectors. "
                      "Fallback: python scripts/build_onyx_zip.py + File connector upload.", file=sys.stderr)
                return 1
            r.raise_for_status()
            print(f"[{i}/{len(index)}] {meta['doc_id']} {'updated' if r.json().get('already_existed') else 'new'}")

        r = http.get(base)
        r.raise_for_status()
        in_onyx = {d["document_id"] for d in r.json()}
        missing = sorted(in_onyx - index.keys())
        if args.delete_missing:
            for doc_id in missing:
                # Our ids contain "/"; FastAPI's `{document_id}` param may not match it even as %2F (→ 404).
                d = http.delete(f"{base}/{quote(doc_id, safe='')}")
                print(f"delete {doc_id}: {d.status_code}")
        elif missing:
            print(f"{len(missing)} ingested docs not in index.json (use --delete-missing): {missing}")
        print(f"synced {len(index)} docs; Onyx has {len(in_onyx & index.keys())}/{len(index)} of them")
    return 0


if __name__ == "__main__":
    sys.exit(main())
