"""Validate corpus/<company>/**/*.md and write corpus/index.json (doc_id -> DocMeta). Plan §1.3, §2.1.

python scripts/build_index.py [--corpus corpus] [--out corpus/index.json] [--check]

Fails (exit 1, every problem listed) on: a company folder without company.json / people.json,
a missing or invalid ONYX_METADATA line 1, unknown access / doc_type / author_role, a doc_type
that doesn't match its folder, a bad date, or a duplicate doc_id.
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import get_args

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.types import Access, DocMeta, Source  # noqa: E402

ACCESS = set(get_args(Access))
DOC_TYPES = set(get_args(Source))
AUTHOR_ROLES = {"営業", "技術", "管理職", "顧客"}
# folder under corpus/<company>/ -> the doc_type its files must declare
FOLDER_TYPES = {"mail": "mail", "minutes": "minutes", "proposals": "proposal", "proposal": "proposal",
                "specs": "spec", "spec": "spec", "chat": "chat", "memo": "memo"}
HEADER = re.compile(r"^<!--\s*ONYX_METADATA=(\{.*\})\s*-->\s*$")
LINK_BASE = "https://corpus.local/"
PERSON_KEYS = {"name": str, "role": str, "dept": str, "topics": list}


class CorpusError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__(f"{len(errors)} corpus error(s):\n" + "\n".join(f"  - {e}" for e in errors))


def _rel(path: Path, corpus: Path) -> str:
    """Repo-relative path ("corpus/kakuu/mail/mail-003.md") when inside the repo."""
    for base in (ROOT, corpus.parent):
        try:
            return path.resolve().relative_to(base.resolve()).as_posix()
        except ValueError:
            continue
    return path.resolve().as_posix()


def _check_company(d: Path, errors: list[str]) -> None:
    cj, pj = d / "company.json", d / "people.json"
    if not cj.exists():
        errors.append(f"{d.name}/: missing company.json")
    else:
        try:
            info = json.loads(cj.read_text(encoding="utf-8"))
            if not (isinstance(info, dict) and info.get("name_ja") and info.get("name_en")):
                errors.append(f"{d.name}/company.json: needs non-empty name_ja and name_en")
        except json.JSONDecodeError as e:
            errors.append(f"{d.name}/company.json: invalid JSON ({e})")
    if not pj.exists():
        errors.append(f"{d.name}/: missing people.json")
    else:
        try:
            ppl = json.loads(pj.read_text(encoding="utf-8"))
            if not isinstance(ppl, list):
                errors.append(f"{d.name}/people.json: must be a JSON list")
            else:
                for i, p in enumerate(ppl):
                    bad = [k for k, t in PERSON_KEYS.items() if not isinstance(p, dict) or not isinstance(p.get(k), t)]
                    if bad:
                        errors.append(f"{d.name}/people.json[{i}]: missing/invalid {', '.join(bad)}")
        except json.JSONDecodeError as e:
            errors.append(f"{d.name}/people.json: invalid JSON ({e})")


def parse_doc(path: Path, company: str, corpus: Path, errors: list[str]) -> DocMeta | None:
    rel = path.relative_to(corpus).as_posix()
    parts = path.relative_to(corpus / company).parts
    if len(parts) < 2:
        errors.append(f"{rel}: must live in a type folder (corpus/{company}/<{'|'.join(sorted(FOLDER_TYPES))}>/)")
        return None
    folder = parts[0]
    first = path.read_text(encoding="utf-8").split("\n", 1)[0].lstrip("﻿")
    m = HEADER.match(first)
    if not m:
        errors.append(f"{rel}: line 1 is not a one-line <!-- ONYX_METADATA={{...}} --> comment")
        return None
    try:
        h = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        errors.append(f"{rel}: ONYX_METADATA is not valid JSON ({e})")
        return None
    if not isinstance(h, dict):
        errors.append(f"{rel}: ONYX_METADATA must be a JSON object")
        return None

    n = len(errors)
    title = h.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append(f"{rel}: missing title")
    owners = h.get("primary_owners")
    if not (isinstance(owners, list) and owners and all(isinstance(o, str) and o.strip() for o in owners)):
        errors.append(f"{rel}: primary_owners must be a non-empty list of names")
    date = h.get("doc_updated_at")
    try:
        if not isinstance(date, str) or datetime.fromisoformat(date).tzinfo is None:
            raise ValueError
    except ValueError:
        errors.append(f"{rel}: doc_updated_at {date!r} is not ISO 8601 with a timezone (e.g. 2026-11-18T14:05:00+09:00)")
    access = h.get("access")
    if access not in ACCESS:
        errors.append(f"{rel}: unknown access {access!r} (expected one of {sorted(ACCESS)})")
    doc_type = h.get("doc_type")
    if doc_type not in DOC_TYPES:
        errors.append(f"{rel}: unknown doc_type {doc_type!r} (expected one of {sorted(DOC_TYPES)})")
    elif folder not in FOLDER_TYPES:
        errors.append(f"{rel}: unknown folder {folder!r} (expected one of {sorted(FOLDER_TYPES)})")
    elif FOLDER_TYPES[folder] != doc_type:
        errors.append(f"{rel}: doc_type {doc_type!r} doesn't match folder {folder!r} (expects {FOLDER_TYPES[folder]!r})")
    author_role = h.get("author_role")
    if author_role not in AUTHOR_ROLES:
        errors.append(f"{rel}: unknown author_role {author_role!r} (expected one of {sorted(AUTHOR_ROLES)})")
    if len(errors) > n:
        return None

    doc_id = f"{company}/{path.stem}"
    return {
        "doc_id": doc_id, "company": company, "title": title.strip(), "source": doc_type,
        "date": date, "author": owners[0].strip(), "author_role": author_role, "access": access,
        "link": LINK_BASE + doc_id, "path": _rel(path, corpus),
    }


def build_index(corpus: Path) -> dict[str, DocMeta]:
    """Parse + validate the whole corpus. Raises CorpusError listing every problem."""
    corpus = Path(corpus)
    if not corpus.is_dir():
        raise CorpusError([f"{corpus}: corpus folder not found"])
    errors: list[str] = []
    index: dict[str, DocMeta] = {}
    seen: dict[str, str] = {}
    company_dirs = sorted(d for d in corpus.iterdir() if d.is_dir() and not d.name.startswith((".", "_")))
    if not company_dirs:
        errors.append(f"{corpus}: no company folders")
    for d in company_dirs:
        _check_company(d, errors)
        for path in sorted(d.rglob("*.md")):
            meta = parse_doc(path, d.name, corpus, errors)
            if meta is None:
                continue
            rel = path.relative_to(corpus).as_posix()
            if meta["doc_id"] in seen:
                errors.append(f"{rel}: duplicate doc_id {meta['doc_id']} (also {seen[meta['doc_id']]})")
                continue
            seen[meta["doc_id"]] = rel
            index[meta["doc_id"]] = meta
    if errors:
        raise CorpusError(errors)
    return dict(sorted(index.items()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--corpus", type=Path, default=ROOT / "corpus")
    ap.add_argument("--out", type=Path, default=None, help="default: <corpus>/index.json")
    ap.add_argument("--check", action="store_true", help="validate only, don't write")
    args = ap.parse_args(argv)
    try:
        index = build_index(args.corpus)
    except CorpusError as e:
        print(f"build_index: FAILED\n{e}", file=sys.stderr)
        return 1
    counts = Counter(m["company"] for m in index.values())
    summary = ", ".join(f"{c} {n}" for c, n in sorted(counts.items()))
    if args.check:
        print(f"ok: {len(index)} docs ({summary}); --check, nothing written")
        return 0
    out = args.out or args.corpus / "index.json"
    out.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}: {len(index)} docs ({summary})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
