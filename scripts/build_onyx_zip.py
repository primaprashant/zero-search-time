"""Fallback when the ingestion API is refused: write dist/corpus.zip for Admin → Connectors → File.

Each file's line-1 ONYX_METADATA gets `id`, `link`, `company`, `scope`, `scope_type` injected
(authors never type these; plan §1.3 / §2.1), so tags and the link join match `sync_onyx.py`.

python scripts/build_onyx_zip.py [--index corpus/index.json] [--out dist/corpus.zip]
"""
import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.types import scope_tag  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from sync_onyx import load_index  # noqa: E402

HEADER = re.compile(r"^<!--\s*ONYX_METADATA=(\{.*\})\s*-->\s*$")


def with_injected_metadata(text: str, meta: dict) -> str:
    first, _, body = text.partition("\n")
    m = HEADER.match(first)
    if not m:
        raise ValueError(f"{meta['path']}: line 1 is not an ONYX_METADATA comment")
    md = json.loads(m.group(1))
    company, access, doc_type = meta["company"], meta["access"], meta["source"]
    md.update({"id": meta["doc_id"], "link": meta["link"], "company": company,
               "scope": scope_tag(company, access), "scope_type": scope_tag(company, access, doc_type)})
    return f"<!-- ONYX_METADATA={json.dumps(md, ensure_ascii=False)} -->\n{body}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=Path, default=ROOT / "corpus" / "index.json")
    ap.add_argument("--out", type=Path, default=ROOT / "dist" / "corpus.zip")
    args = ap.parse_args()

    index = load_index(args.index)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as z:
        for meta in index.values():
            src = ROOT / meta["path"]
            arcname = src.relative_to(ROOT / "corpus").as_posix() if src.is_relative_to(ROOT / "corpus") else src.name
            z.writestr(arcname, with_injected_metadata(src.read_text(encoding="utf-8"), meta))
    print(f"wrote {args.out} ({len(index)} docs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
