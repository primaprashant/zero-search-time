"""Role / company guard (plan §3 D3). C's answer() calls these; it owns (b) and (c) itself.

count_restricted(query, company, role) -> int
    BM25 over THIS company's docs the role can NOT see (always the local corpus, any backend).
    A hidden doc counts when its score is >= MIN_SCORE and >= RATIO x the best score among the
    docs the role CAN see, i.e. the answer most likely lives in a doc the user isn't allowed to read.
    The ratio matters: 「保守契約の条件は誰に聞けばいい？」 matches the manager memo on 契約/条件 about as
    well as the visible mail-006 (ratio 1.1) and must not be flagged; 「値引き率は？」 is 3.9x.

filter_hits(hits, company, role) -> hits
    (a) before the LLM: keep only hits whose index.json entry is allowed (C's card.visible_hits).

final_check(resp) -> AnswerResponse
    (a) drop every hit / source / related doc / decision / conflict whose doc isn't
        corpus.allowed(meta, resp.company, resp.role) (unknown doc_ids included).
    (d) if the card's text contains a planted value of a doc the role can't see, block the answer.
        Planted values = number-like tokens (12%, 2027/03/01, 200V, 1,000kg …) found in this
        company's hidden docs and in none of the docs the role can see.

Both pass through (0 / unchanged response) when corpus/index.json doesn't exist (stub-only runs).
"""
import json
import logging
import re
import threading
import unicodedata

from app import corpus
from app.schema import AnswerCard, AnswerResponse
from app.types import ROLE_CAN_SEE, Company, Role

log = logging.getLogger(__name__)

MIN_SCORE = 2.0
RATIO = 1.5
RESTRICTED_MESSAGE = {
    "ja": "この情報は管理職向けの資料にあります。管理職にご確認ください。",
    "en": "This information is in a manager-only document. Please ask a manager.",
}
ALL_ACCESS = {"all", "sales", "tech", "manager"}

_UNIT = r"(?:%|kva|kw|kg|mm|cm|v|a|w|u|円|万円|千円|億円|台|件|名|人|ヶ月|か月|日間|年間|本|枚|個|時間|分)"
_NUM = re.compile(r"(?<![\d.,/])(\d+(?:[.,]\d+)*(?:/\d+)*)\s*(" + _UNIT + r")?(?![a-z0-9])")
_JA_DATE = re.compile(r"(\d{2,4})年\s*(\d{1,2})月\s*(\d{1,2})日")

_lock = threading.Lock()
_bm25 = None
_planted: dict[tuple[int, str, str], frozenset[str]] = {}
_planted_index: dict | None = None


def _backend():
    global _bm25
    with _lock:
        if _bm25 is None:
            from app.search.local_bm25 import LocalBM25Search
            _bm25 = LocalBM25Search()
        return _bm25


def _index_or_none() -> dict | None:
    try:
        return corpus.load_index()
    except FileNotFoundError:
        log.warning("guard: corpus/index.json missing; guard is a no-op (run `make ingest`)")
        return None


# --- (0) restricted count ------------------------------------------------------------------

def count_restricted(query: str, company: Company, role: Role) -> int:
    hidden = ALL_ACCESS - ROLE_CAN_SEE.get(role, set())
    if not hidden or not (query or "").strip() or _index_or_none() is None:
        return 0
    bm25 = _backend()
    restricted = bm25.rank_accesses(query, company, hidden)
    if not restricted:
        return 0
    visible = bm25.rank_accesses(query, company, ROLE_CAN_SEE.get(role, set()))
    best_visible = visible[0][1] if visible else 0.0
    return sum(1 for _, score, _ in restricted if score >= MIN_SCORE and score >= RATIO * best_visible)


# --- (d) planted values --------------------------------------------------------------------

def value_tokens(text: str) -> set[str]:
    """Number-like tokens, canonicalised: '１２ ％' -> '12%', '2027年3月1日' and '2027/03/01' -> '2027/3/1'.
    Bare 1–2 digit numbers are ignored (too common to mean anything)."""
    t = unicodedata.normalize("NFKC", text).lower()
    t = _JA_DATE.sub(lambda m: f"{m.group(1)}/{m.group(2)}/{m.group(3)}", t)
    out: set[str] = set()
    for num, unit in _NUM.findall(t):
        if "/" in num:
            num = "/".join(str(int(p)) for p in num.split("/"))
        elif not unit and len(num.replace(",", "").replace(".", "")) < 3:
            continue
        out.add(num + (unit or ""))
    return out


def planted_values(company: Company, role: Role) -> frozenset[str]:
    """Value tokens in this company's docs the role can't see that appear in no doc it can see."""
    global _planted_index
    index = _index_or_none()
    if index is None:
        return frozenset()
    with _lock:
        if index is not _planted_index:
            _planted.clear()
            _planted_index = index
        key = (id(index), company, role)
        if key in _planted:
            return _planted[key]
    hidden: set[str] = set()
    seen: set[str] = set()
    for doc_id, meta in index.items():
        if meta["company"] != company:
            continue
        toks = value_tokens(meta["title"] + "\n" + corpus.read_doc(doc_id))
        (seen if corpus.allowed(meta, company, role) else hidden).update(toks)
    result = frozenset(hidden - seen)
    with _lock:
        _planted[key] = result
    return result


def _card_text(card: AnswerCard) -> str:
    return json.dumps(card.model_dump(), ensure_ascii=False)


def leaked_values(card: AnswerCard, company: Company, role: Role) -> set[str]:
    planted = planted_values(company, role)
    return set(value_tokens(_card_text(card)) & planted) if planted else set()


# --- (a) before the LLM ----------------------------------------------------------------------

def filter_hits(hits: list, company: Company, role: Role) -> list:
    """Keep only hits whose doc (per index.json, not the hit's own fields) is allowed for company+role.
    C's card.visible_hits() calls this before the LLM sees any evidence."""
    index = _index_or_none()
    if index is None:
        return list(hits)
    kept = [h for h in hits if corpus.allowed(index.get(h.get("doc_id", "")), company, role)]
    if len(kept) < len(hits):
        log.warning("guard: dropped %d hit(s) not allowed for %s/%s", len(hits) - len(kept), company, role)
    return kept


# --- final check ---------------------------------------------------------------------------

def final_check(resp: AnswerResponse) -> AnswerResponse:
    index = _index_or_none()
    if index is None:
        return resp
    company, role = resp.company, resp.role

    def ok(doc_id: str | None) -> bool:
        return bool(doc_id) and corpus.allowed(index.get(doc_id), company, role)

    card = resp.card
    dropped = ([d for d in resp.hits if not ok(d)] + [s.doc_id for s in card.sources if not ok(s.doc_id)]
               + [d for d in card.related_docs if not ok(d)])
    if dropped:
        log.warning("guard: dropped docs not allowed for %s/%s: %s", company, role, sorted(set(dropped)))
    card = card.model_copy(update={
        "sources": [s for s in card.sources if ok(s.doc_id)],
        "related_docs": [d for d in card.related_docs if ok(d)],
        "decisions": [x for x in card.decisions if ok(x.doc_id)],
        "conflicts": [c for c in card.conflicts if ok(c.older.doc_id) and ok(c.newer.doc_id)],
    })
    hits = {d: h for d, h in resp.hits.items() if ok(d)}

    leaked = leaked_values(card, company, role)
    if leaked:
        log.warning("guard: blocked answer for %s/%s, restricted values %s", company, role, sorted(leaked))

        def clean(x) -> bool:
            return not (value_tokens(json.dumps(x.model_dump() if hasattr(x, "model_dump") else x,
                                                ensure_ascii=False)) & leaked)

        card = card.model_copy(update={
            "answer": RESTRICTED_MESSAGE.get(resp.lang, RESTRICTED_MESSAGE["ja"]),
            "found": False,
            "restricted": True,
            "sources": [],
            "decisions": [x for x in card.decisions if clean(x)],
            "cautions": [x for x in card.cautions if clean(x)],
            "conflicts": [x for x in card.conflicts if clean(x)],
            "next_actions": [x for x in card.next_actions if clean(x)],
            "ask_who": card.ask_who if card.ask_who is None or clean(card.ask_who) else None,
        })
    return resp.model_copy(update={"card": card, "hits": hits})
