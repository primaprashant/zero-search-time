"""Corpus helpers (plan §1.1, §1.3, §2.1). Everything reads the generated corpus/index.json
(`python scripts/build_index.py` / `make ingest`) plus each company's company.json / people.json.

Loads are cached; `reload()` drops every cache (UI 再インデックス button, tests).
"""
import json
import re
import threading
from functools import lru_cache
from pathlib import Path

from app.types import ROLE_CAN_SEE, CompanyInfo, DocMeta, Person

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CORPUS_DIR = ROOT / "corpus"
INDEX_NAME = "index.json"

_LINK = re.compile(r"^https://corpus\.local/(.+)$")
_COMPANY = re.compile(r"^[a-z0-9_-]+$")

_corpus_dir: Path = DEFAULT_CORPUS_DIR
_lock = threading.Lock()


def corpus_dir() -> Path:
    return _corpus_dir


def index_path() -> Path:
    return _corpus_dir / INDEX_NAME


def set_corpus_dir(path: str | Path | None) -> None:
    """Point every helper at another corpus folder (tests, eval). None = the repo's corpus/."""
    global _corpus_dir
    _corpus_dir = Path(path).resolve() if path else DEFAULT_CORPUS_DIR
    reload()


def reload() -> None:
    """Drop all cached loads; the next call re-reads index.json and the JSON files."""
    with _lock:
        _load_index.cache_clear()
        _companies.cache_clear()
        _people.cache_clear()
        _read_doc.cache_clear()


# --- index -------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _load_index(path: Path) -> dict[str, DocMeta]:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found: run `python scripts/build_index.py` (or `make ingest`)")
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {m["doc_id"]: m for m in data}


def load_index() -> dict[str, DocMeta]:
    """doc_id -> DocMeta from corpus/index.json. Raises FileNotFoundError if it was never built.
    Returns the same dict object until reload(), so callers may key their own caches on it."""
    return _load_index(index_path())


def _resolve(rel: str) -> Path:
    p = Path(rel)
    if p.is_absolute():
        return p
    for base in (_corpus_dir.parent, ROOT):
        if (base / p).exists():
            return base / p
    return ROOT / p


@lru_cache(maxsize=512)
def _read_doc(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return text.split("\n", 1)[1] if "\n" in text else ""


def read_doc(doc_id: str) -> str:
    """Full document body without line 1 (the ONYX_METADATA comment). KeyError if unknown."""
    return _read_doc(_resolve(load_index()[doc_id]["path"]))


# --- access ------------------------------------------------------------------------------

def can_access(role: str, access: str) -> bool:
    return access in ROLE_CAN_SEE.get(role, set())


def allowed(meta: DocMeta | None, company: str, role: str) -> bool:
    """Same company AND an access level the role can see. Unknown docs (None) are never allowed."""
    if not meta:
        return False
    return (meta.get("company") == company
            and str(meta.get("doc_id", "")).split("/", 1)[0] == company
            and can_access(role, meta.get("access", "")))


def doc_id_from_link(link: str | None) -> str | None:
    """https://corpus.local/kakuu/mail-003 -> kakuu/mail-003 (None for any other link)."""
    m = _LINK.match((link or "").strip())
    if not m:
        return None
    return m.group(1).rstrip("/") or None


# --- companies / people ------------------------------------------------------------------

@lru_cache(maxsize=1)
def _companies(root: Path) -> tuple[CompanyInfo, ...]:
    out: list[CompanyInfo] = []
    if not root.is_dir():
        return ()
    for d in sorted(p for p in root.iterdir() if p.is_dir() and (p / "company.json").exists()):
        info = json.loads((d / "company.json").read_text(encoding="utf-8"))
        out.append({"company": d.name, "name_ja": info.get("name_ja", d.name),
                    "name_en": info.get("name_en", d.name)})
    return tuple(out)


def companies() -> list[CompanyInfo]:
    """Every corpus/<company>/ that has a company.json, sorted by folder name (kakuu first)."""
    return [dict(c) for c in _companies(_corpus_dir)]  # type: ignore[misc]


@lru_cache(maxsize=16)
def _people(path: Path) -> tuple[Person, ...]:
    if not path.exists():
        return ()
    return tuple(json.loads(path.read_text(encoding="utf-8")))


def people(company: str) -> list[Person]:
    """This company's people.json only ([] for an unknown company)."""
    if not _COMPANY.match(company or ""):
        return []
    return [dict(p) for p in _people(_corpus_dir / company / "people.json")]  # type: ignore[misc]
