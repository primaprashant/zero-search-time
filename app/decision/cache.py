"""Answer cache for the demo questions (plan §3 E5, §6 15:15, §7 fallback 2).

CACHE_MODE (env, read at call time):
  off   → always live (`app.decision.answer`)
  write → live, then store the response
  read  → stored response with cached=True and the ORIGINAL elapsed_s; live on a miss

The UI calls only `cached_answer()`. Stored in cache/answers.json (gitignored until the freeze,
then committed with `git add -f cache/answers.json`).
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import unicodedata
from pathlib import Path

from app import config
from app.schema import AnswerResponse
from app.types import Company, Role

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
CACHE_PATH = ROOT / "cache" / "answers.json"
MODES = ("off", "read", "write")
_lock = threading.Lock()


def normalize_question(question: str) -> str:
    """strip + NFKC + drop trailing ？/? (NFKC turns ？ into ?)."""
    q = unicodedata.normalize("NFKC", question or "").strip()
    return q.rstrip("?？ \t").strip()


def cache_key(question: str, company: Company, role: Role) -> str:
    return f"{company}|{role}|{normalize_question(question)}"


def _path(path: Path | None) -> Path:
    return Path(path) if path is not None else CACHE_PATH


def load(path: Path | None = None) -> dict[str, dict]:
    """key -> AnswerResponse dict. A missing or corrupt file is an empty cache."""
    p = _path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning("ignoring unreadable cache %s: %s", p, e)
        return {}
    return data if isinstance(data, dict) else {}


def _write_atomic(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def store(resp: AnswerResponse, path: Path | None = None, key: str | None = None) -> str:
    key = key or cache_key(resp.question, resp.company, resp.role)
    with _lock:
        data = load(path)
        data[key] = resp.model_copy(update={"cached": False}).model_dump(mode="json")
        _write_atomic(_path(path), data)
    return key


def lookup(question: str, company: Company, role: Role, path: Path | None = None) -> AnswerResponse | None:
    raw = load(path).get(cache_key(question, company, role))
    if raw is None:
        return None
    try:
        return AnswerResponse.model_validate(raw).model_copy(update={"cached": True})
    except ValueError as e:
        log.warning("ignoring invalid cache entry for %r: %s", question, e)
        return None


def mode() -> str:
    m = (config.settings.CACHE_MODE or "off").lower()
    return m if m in MODES else "off"


def cached_answer(question: str, company: Company, role: Role, *,
                  cache_mode: str | None = None, path: Path | None = None) -> AnswerResponse:
    """`app.decision.answer` with the CACHE_MODE behaviour above. `cache_mode` overrides the env."""
    m = cache_mode or mode()
    if m == "read":
        hit = lookup(question, company, role, path)
        if hit is not None:
            return hit
    from app.decision import answer   # late import: app.decision may import this module
    resp = answer(question, company, role)
    if m == "write":
        try:
            store(resp, path, key=cache_key(question, company, role))
        except OSError as e:
            log.warning("could not write cache: %s", e)
    return resp
