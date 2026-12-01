"""Non-Streamlit helpers for the UI: companies, demo questions, docs, quote highlighting, re-index.

Everything here degrades gracefully while Workstreams C/D are not merged.
"""
from __future__ import annotations

import html
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CORPUS_DIR = ROOT / "corpus"
QUESTIONS_PATH = ROOT / "eval" / "questions.yaml"
DEFAULT_COMPANY = "kakuu"

try:
    from app import corpus as _corpus  # type: ignore[attr-defined]
except ImportError:  # TODO: remove when D merges
    _corpus = None


def has_corpus_module() -> bool:
    return _corpus is not None


# ---------------------------------------------------------------------------- companies
def companies() -> list[dict]:
    """[{company, name_ja, name_en}], default company first."""
    out: list[dict] = []
    if _corpus is not None:
        try:
            out = [dict(c) for c in _corpus.companies()]
        except Exception:  # noqa: BLE001
            out = []
    if not out:  # TODO: remove when D merges
        for d in sorted(p for p in CORPUS_DIR.iterdir() if (p / "company.json").is_file()):
            try:
                info = json.loads((d / "company.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                info = {}
            out.append({"company": d.name, "name_ja": info.get("name_ja", d.name),
                        "name_en": info.get("name_en", d.name)})
    out.sort(key=lambda c: (c["company"] != DEFAULT_COMPANY, c["company"]))
    return out


def company_name(company: str, lang: str = "ja", infos: list[dict] | None = None) -> str:
    for c in infos if infos is not None else companies():
        if c["company"] == company:
            return c.get("name_en" if lang == "en" else "name_ja") or company
    return company


# ---------------------------------------------------------------------------- demo questions
def demo_questions(company: str | None = None, path: Path = QUESTIONS_PATH) -> list[dict]:
    """Items of eval/questions.yaml ({id, company, role, question, ...}), optionally for one company."""
    try:
        items = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    except (OSError, yaml.YAMLError):
        return []
    items = [q for q in items if isinstance(q, dict) and q.get("question") and q.get("company")]
    if company is not None:
        items = [q for q in items if q["company"] == company]
    return items


# ---------------------------------------------------------------------------- documents
def doc_meta(doc_id: str, hits: dict[str, dict]) -> dict:
    """title / source / date for a chip: from resp.hits, else corpus index, else the doc_id."""
    if doc_id in hits:
        return hits[doc_id]
    if _corpus is not None:
        try:
            meta = _corpus.load_index().get(doc_id)
            if meta:
                return dict(meta)
        except Exception:  # noqa: BLE001
            pass
    return {"doc_id": doc_id, "title": doc_id.split("/", 1)[-1]}


def read_doc(doc_id: str, hits: dict[str, dict]) -> tuple[str | None, bool]:
    """(text, is_full). Full body via corpus.read_doc, else the hit's snippet, else (None, False)."""
    if _corpus is not None:
        try:
            return _corpus.read_doc(doc_id), True
        except Exception:  # noqa: BLE001  (unknown id, missing index or file)
            pass
    snippet = hits.get(doc_id, {}).get("snippet")  # TODO: remove when D merges
    return (snippet, False) if snippet else (None, False)


def highlight(text: str, quotes: list[str]) -> tuple[str, bool]:
    """HTML-escape `text`, then wrap every exact occurrence of each quote in <mark>.
    Returns (html, any_quote_found)."""
    spans: list[tuple[int, int]] = []
    for q in {q for q in quotes if q and q.strip()}:
        start = text.find(q)
        while start != -1:
            spans.append((start, start + len(q)))
            start = text.find(q, start + len(q))
    merged: list[list[int]] = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    parts, pos = [], 0
    for s, e in merged:   # escape each piece separately, so <mark> never lands inside an entity
        parts += [html.escape(text[pos:s]), "<mark>", html.escape(text[s:e]), "</mark>"]
        pos = e
    parts.append(html.escape(text[pos:]))
    return "".join(parts), bool(merged)


# ---------------------------------------------------------------------------- re-index
def reindex(timeout: int = 300) -> dict:
    """`make ingest`, then corpus.reload() and the backend's reload(). Never raises."""
    result: dict = {"ok": False, "log": "", "reloaded": []}
    try:
        p = subprocess.run(["make", "ingest", f"PYTHON={sys.executable}"], cwd=ROOT,
                           capture_output=True, text=True, timeout=timeout)
        result["ok"] = p.returncode == 0
        result["log"] = f"$ make ingest  (exit {p.returncode})\n{p.stdout}\n{p.stderr}".strip()
    except (OSError, subprocess.SubprocessError) as e:
        result["log"] = f"$ make ingest\n{type(e).__name__}: {e}"
    if _corpus is not None and hasattr(_corpus, "reload"):
        try:
            _corpus.reload()
            result["reloaded"].append("corpus")
        except Exception as e:  # noqa: BLE001
            result["log"] += f"\ncorpus.reload(): {e}"
    try:
        from app.search import get_backend
        backend = get_backend()
        if hasattr(backend, "reload"):
            backend.reload()
            result["reloaded"].append(getattr(backend, "name", "backend"))
    except Exception as e:  # noqa: BLE001
        result["log"] += f"\nbackend.reload(): {e}"
    return result
