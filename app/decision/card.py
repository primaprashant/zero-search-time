"""Final answer-card call (§5.2) + deterministic post-validation, shared by single and agent mode."""
from __future__ import annotations

import importlib
import json
import logging
import re
from pathlib import Path

import openai

from app.decision import llm, prompts
from app.schema import AnswerCard, AnswerResponse
from app.search.stub import query_terms
from app.types import ROLE_CAN_SEE, ROLE_LABELS, Company, Person, Role, SearchHit

log = logging.getLogger(__name__)

EVIDENCE_MAX_CHARS = 8000
MIN_DOC_CHARS = 120          # don't add a doc if less than this fits in the budget
CARD_EFFORT: str | None = "low"  # reasoning_effort for the card call; "low" keeps gpt-oss-120b at ~1-4 s
DRAFT_EFFORT: str | None = "none"
WEAK_OVERLAP = 0.3           # top hits sharing < 30% of the question's terms = weak evidence
_CORPUS = Path(__file__).resolve().parents[2] / "corpus"

try:
    from app import corpus as _corpus  # type: ignore[attr-defined]
except ImportError:
    _corpus = None


# ---------------------------------------------------------------------------- corpus helpers
def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def company_name(company: Company, lang: str = "ja") -> str:
    key = "name_en" if lang == "en" else "name_ja"
    if _corpus is not None:
        for c in _corpus.companies():
            if c["company"] == company:
                return c.get(key) or company
        return company
    # TODO: switch to app.corpus when D merges
    info = _read_json(_CORPUS / company / "company.json") or {}
    return info.get(key) or company


def people(company: Company) -> list[Person]:
    if _corpus is not None:
        return list(_corpus.people(company))
    # TODO: switch to app.corpus when D merges
    data = _read_json(_CORPUS / company / "people.json")
    return data if isinstance(data, list) else []


def read_doc(doc_id: str) -> str | None:
    """Full body via app.corpus (None until D merges or if the doc is missing)."""
    if _corpus is None:
        return None
    try:
        return _corpus.read_doc(doc_id)
    except Exception as e:  # noqa: BLE001  (missing file, bad id)
        log.warning("read_doc(%s) failed: %s", doc_id, e)
        return None


def visible_hits(hits: list[SearchHit], company: Company, role: Role) -> list[SearchHit]:
    """Defence in depth before the LLM sees anything: same company and an access level the role can see.
    If D's guard provides filter_hits(hits, company, role), it runs too."""
    out = [h for h in hits if h.get("company") == company
           and h.get("doc_id", "").startswith(f"{company}/")
           and h.get("access") in ROLE_CAN_SEE[role]]
    guard = guard_module()
    if guard is not None and hasattr(guard, "filter_hits"):
        out = list(guard.filter_hits(out, company, role))
    return out


def guard_module():
    """app.decision.guard (Workstream D) if it exists, else None."""
    try:
        return importlib.import_module("app.decision.guard")
    except ModuleNotFoundError as e:
        if e.name != "app.decision.guard":
            raise
        return None


# ---------------------------------------------------------------------------- evidence
def _header(h: SearchHit) -> str:
    return (f"[doc_id: {h['doc_id']} | source: {h['source']} | date: {str(h.get('date', ''))[:10]} | "
            f"author: {h.get('author', '')} ({h.get('author_role', '')})]")


def build_evidence(docs: list[tuple[SearchHit, str]], limit: int = EVIDENCE_MAX_CHARS
                   ) -> tuple[str, dict[str, str]]:
    """docs = [(hit, text)] in priority order. Returns (EVIDENCE block, doc_id -> text actually shown)."""
    parts: list[str] = []
    shown: dict[str, str] = {}
    used = 0
    for h, text in docs:
        if h["doc_id"] in shown:
            continue
        header = _header(h)
        room = limit - used - len(header) - 2
        if room < MIN_DOC_CHARS:
            break
        body = (text or "").strip()[:room]
        parts.append(f"{header}\n{body}")
        shown[h["doc_id"]] = body
        used += len(header) + len(body) + 2
    return "\n\n".join(parts), shown


def is_weak(question: str, hits: list[SearchHit]) -> bool:
    """Weak evidence: no hits, or the top 3 share few terms with the question."""
    terms = query_terms(question)
    if not hits or not terms:
        return True
    best = max(sum(1 for t in terms if t in (h.get("title", "") + h.get("snippet", "")).lower())
               for h in hits[:3])
    return best / len(terms) < WEAK_OVERLAP


def asks_who(question: str) -> bool:
    return "誰" in question or "だれ" in question or bool(re.search(r"\bwho\b", question, re.I))


def card_messages(question: str, company: Company, role: Role, lang: str, evidence: str,
                  persons: list[Person] | None) -> list[dict]:
    system = prompts.CARD_SYSTEM.format(
        company_name_ja=company_name(company, "ja"), lang=lang, role_label=ROLE_LABELS.get(role, role),
        schema_json=prompts.CARD_SCHEMA_JSON, evidence=evidence or "(no documents found)")
    if persons:
        lines = "\n".join(f"- {p['name']} | {p.get('role', '')} | {p.get('dept', '')} | "
                          f"topics: {'、'.join(p.get('topics', []))}" for p in persons)
        system += prompts.PEOPLE_BLOCK.format(people=lines)
    return [{"role": "system", "content": system}, {"role": "user", "content": question}]


# ---------------------------------------------------------------------------- post-validation
_QUOTE_MARKS = "「」『』\"'“”"


def verbatim(quote: str, text: str) -> str | None:
    """The exact span of `text` that `quote` matches (whitespace-insensitive), else None."""
    q = quote.strip().strip(_QUOTE_MARKS).strip()
    if not q:
        return None
    if q in text:
        return q
    chars = [re.escape(c) for c in q if not c.isspace()]
    m = re.search(r"\s*".join(chars), text) if chars else None
    return m.group(0) if m else None


def post_validate(card: AnswerCard, shown: dict[str, str]) -> AnswerCard:
    """Deterministic checks after the LLM: only evidence doc_ids, only verbatim quotes, never restricted."""
    sources = []
    for s in card.sources:
        span = verbatim(s.quote, shown[s.doc_id]) if s.doc_id in shown else None
        if span is None:
            log.info("dropped source %s (unknown doc or non-verbatim quote)", s.doc_id)
            continue
        if all((s.doc_id, span) != (x.doc_id, x.quote) for x in sources):
            sources.append(s.model_copy(update={"quote": span}))
    related = list(dict.fromkeys(d for d in card.related_docs if d in shown))
    decisions = [d for d in card.decisions if d.doc_id in shown]
    conflicts = [c for c in card.conflicts if c.older.doc_id in shown and c.newer.doc_id in shown]
    return card.model_copy(update={
        "sources": sources, "related_docs": related, "decisions": decisions, "conflicts": conflicts,
        "restricted": False, "found": card.found and bool(sources)})


def fallback_card(lang: str, shown: dict[str, str], err: Exception) -> AnswerCard:
    """When ai& fails or times out: an honest card that still points at the documents found."""
    log.error("card call failed: %s: %s", type(err).__name__, err)
    msg = ("回答の生成に失敗しました。関連資料を確認してください。" if lang == "ja"
           else "Could not generate an answer. Please check the related documents.")
    return AnswerCard(answer=msg, found=False, related_docs=list(shown)[:5])


def make_card(question: str, company: Company, role: Role, lang: str,
              docs: list[tuple[SearchHit, str]], timeout: float | None = None,
              ) -> tuple[AnswerCard, dict[str, str]]:
    """Evidence → §5.2 card call → post-validation. Returns (card, doc_id -> text the LLM saw)."""
    evidence, shown = build_evidence(docs)
    hits = [h for h, _ in docs]
    persons = people(company) if (asks_who(question) or is_weak(question, hits)) else None
    try:
        card = llm.chat_json(card_messages(question, company, role, lang, evidence, persons),
                             AnswerCard, timeout=timeout, effort=CARD_EFFORT)
    except (llm.LLMError, openai.APIError) as e:
        return fallback_card(lang, shown, e), shown
    return post_validate(card, shown), shown


# ---------------------------------------------------------------------------- C6 follow-up draft
def draft_followup(resp: AnswerResponse, action_index: int) -> str:
    """Short Japanese follow-up email for one next action (text only; one extra LLM call)."""
    actions = resp.card.next_actions
    if not 0 <= action_index < len(actions):
        raise IndexError(f"no next action #{action_index}")
    a = actions[action_index]
    name = company_name(resp.company, "ja")
    if llm.is_fake():
        return (f"件名: 【ご確認】{a.action}について\n\n"
                f"{a.owner or 'ご担当者'}様\n\nお疲れさまです。{name}案件の件です。\n"
                f"「{a.action}」について" + (f"、期限の {a.due} までに" if a.due else "") +
                "ご対応状況をご共有いただけますでしょうか。\n\nよろしくお願いいたします。")
    facts = [f"質問: {resp.question}", f"回答: {resp.card.answer}",
             f"次のアクション: {a.action}", f"担当: {a.owner or '未定'}", f"期限: {a.due or '未定'}"]
    facts += [f"決定事項: {d.text}（{d.date}）" for d in resp.card.decisions[:3]]
    msgs = [{"role": "system", "content": prompts.FOLLOWUP_SYSTEM.format(company_name_ja=name)},
            {"role": "user", "content": "\n".join(facts)}]
    text = llm.chat_text(msgs, timeout=20, effort=DRAFT_EFFORT)
    if not text:
        raise llm.LLMError("empty follow-up draft")
    return text
