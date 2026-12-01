"""Non-Streamlit helpers for the UI: companies, demo questions, docs, quote highlighting, re-index.

Everything here degrades gracefully while Workstreams C/D are not merged.
"""
from __future__ import annotations

import html
import json
import re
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


def capability(item: dict) -> str:
    """Which feature a demo question shows off: lock | conflict | who | actions | quote."""
    if item.get("expect_restricted"):
        return "lock"
    if item.get("expect_conflict"):
        return "conflict"
    if item.get("expect_ask_who"):
        return "who"
    if any(w in item.get("question", "") for w in ("決定", "アクション", "decision", "action")):
        return "actions"
    return "quote"


def kb_stats(company: str, role: str) -> dict:
    """{total, visible, by_source{source: n visible}, people} for the hero strip; zeros when unavailable."""
    out: dict = {"total": 0, "visible": 0, "by_source": {}, "people": 0}
    if _corpus is None:
        return out
    try:
        docs = [m for m in _corpus.load_index().values() if m.get("company") == company]
        out["total"] = len(docs)
        for m in docs:
            if _corpus.allowed(m, company, role):
                out["visible"] += 1
                out["by_source"][m.get("source", "")] = out["by_source"].get(m.get("source", ""), 0) + 1
        out["people"] = len(_corpus.people(company))
    except Exception:  # noqa: BLE001  (no index yet, missing people.json…)
        pass
    return out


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


def quote_spans(text: str, quotes: list[str]) -> list[tuple[int, int]]:
    """Merged (start, end) spans of every quote in `text`: exact match first, else the same
    characters with any whitespace in between (search snippets collapse blank lines)."""
    spans: list[tuple[int, int]] = []
    for q in {q for q in quotes if q and q.strip()}:
        start, before = text.find(q), len(spans)
        while start != -1:
            spans.append((start, start + len(q)))
            start = text.find(q, start + len(q))
        if len(spans) == before:
            pattern = r"\s*".join(re.escape(c) for c in q if not c.isspace())
            spans += [m.span() for m in re.finditer(pattern, text)]
    merged: list[tuple[int, int]] = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def _marked(text: str, spans: list[tuple[int, int]], lo: int = 0, hi: int | None = None) -> str:
    """HTML of text[lo:hi]; escape each piece separately so <mark> never lands inside an entity."""
    hi = len(text) if hi is None else hi
    parts, pos = [], lo
    for s, e in spans:
        s, e = max(s, lo), min(e, hi)
        if s >= e:
            continue
        parts += [html.escape(text[pos:s]), "<mark>", html.escape(text[s:e]), "</mark>"]
        pos = e
    parts.append(html.escape(text[pos:hi]))
    return "".join(parts)


def highlight(text: str, quotes: list[str]) -> tuple[str, bool]:
    """HTML-escape `text` with every quote wrapped in <mark>. Returns (html, any_quote_found)."""
    spans = quote_spans(text, quotes)
    return _marked(text, spans), bool(spans)


def excerpt(text: str, quotes: list[str], context: int = 80) -> str | None:
    """Highlighted HTML around the first quote (± `context` chars), or None if no quote matches."""
    spans = quote_spans(text, quotes)
    if not spans:
        return None
    lo, hi = max(0, spans[0][0] - context), min(len(text), spans[0][1] + context)
    return ("…" if lo else "") + _marked(text, spans, lo, hi).strip() + ("…" if hi < len(text) else "")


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
