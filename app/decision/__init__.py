"""Decision layer entry point. The UI calls only `answer()` (signature frozen, plan §1.2).

Modes (env, read at call time):
  LLM_MODE=fake          → fake_answer() on the backend's hits (no network)
  AGENT_MODE=single      → one search(question, k=8) + one §5.2 card call            (default)
  AGENT_MODE=agent       → §5.1 tool loop (≤ AGENT_MAX_STEPS tool calls, 20 s cutoff) + card call

GUARD HOOK — what Workstream D provides in app/decision/guard.py (all optional; missing = pass-through):

  def count_restricted(query: str, company: Company, role: Role) -> int
      # frozen in app/types.py. Number of this company's docs the role can NOT see that match the
      # query. When > 0 and card.found is False, _apply_guard() sets card.restricted=True and
      # replaces card.answer with RESTRICTED_JA / RESTRICTED_EN (by resp.lang).

  def final_check(resp: AnswerResponse) -> AnswerResponse | None
      # last look at the finished response (e.g. block planted restricted values). Return a
      # (possibly modified) response, or None to keep `resp` as is. Runs after count_restricted.

  def filter_hits(hits: list[SearchHit], company: Company, role: Role) -> list[SearchHit]
      # re-check corpus.allowed() on every search result before the LLM sees it (card.visible_hits).

Post-validation in card.py already drops unknown doc_ids / non-verbatim quotes and forces
restricted=False on the LLM output; only the guard sets restricted=True.
"""
from __future__ import annotations

import logging
import time

from app import config
from app.decision import card as _card
from app.decision.fake import detect_lang, fake_answer
from app.schema import AnswerResponse, TrailStep
from app.search import get_backend
from app.types import Company, Role, SearchHit

log = logging.getLogger(__name__)

RESTRICTED_JA = "この情報は管理職向けの資料にあります。管理職にご確認ください。"
RESTRICTED_EN = "This information is in a manager-only document. Please ask a manager."
TOTAL_BUDGET_S = 30.0
SEARCH_K = 8

draft_followup = _card.draft_followup   # C6, re-exported for the UI


def answer(question: str, company: Company, role: Role) -> AnswerResponse:
    t0 = time.perf_counter()
    backend = get_backend()
    s = config.settings
    if s.LLM_MODE == "fake":
        hits = backend.search(question, company, role)
        resp = fake_answer(question, company, role, hits)
    elif s.AGENT_MODE == "agent":
        from app.decision.agent import run_agent
        resp = run_agent(question, company, role, backend, max_steps=s.AGENT_MAX_STEPS)
    else:
        resp = _single_pass(question, company, role, backend)
    resp = _apply_guard(resp, question, company, role)
    elapsed = round(time.perf_counter() - t0, 3)
    log.info("answer %.2fs mode=%s/%s steps=%s", elapsed, s.LLM_MODE, s.AGENT_MODE,
             [(t.action, t.ms) for t in resp.trail])
    return resp.model_copy(update={"elapsed_s": elapsed, "backend": backend.name})


def _single_pass(question: str, company: Company, role: Role, backend) -> AnswerResponse:
    """v0: search the question once (k=8), then one card call."""
    lang = detect_lang(question)
    t = time.perf_counter()
    hits = _card.visible_hits(backend.search(question, company, role, k=SEARCH_K), company, role)
    search_ms = int((time.perf_counter() - t) * 1000)
    t = time.perf_counter()
    card, shown = _card.make_card(question, company, role, lang, [(h, h["snippet"]) for h in hits],
                                  timeout=TOTAL_BUDGET_S - 5)
    card_ms = int((time.perf_counter() - t) * 1000)
    trail = [search_step(1, question, None, len(hits), search_ms), answer_step(2, card_ms)]
    return _response(question, company, role, lang, card, trail, hits, shown)


def _response(question, company, role, lang, card, trail, hits: list[SearchHit],
              shown: dict[str, str]) -> AnswerResponse:
    by_id = {h["doc_id"]: dict(h) for h in hits}
    return AnswerResponse(question=question, company=company, role=role, lang=lang, card=card,
                          trail=trail, hits={d: by_id[d] for d in shown if d in by_id},
                          elapsed_s=0.0, backend="")


# ---------------------------------------------------------------------------- trail labels
SOURCE_JA = {"mail": "メール", "minutes": "議事録", "proposal": "提案書", "spec": "仕様書",
             "chat": "チャット", "memo": "メモ"}
SOURCE_EN = {"mail": "mail", "minutes": "minutes", "proposal": "proposals", "spec": "specs",
             "chat": "chat", "memo": "memos"}


def search_step(n: int, query: str, source: str | None, n_results: int, ms: int) -> TrailStep:
    ja = f"{SOURCE_JA.get(source, '社内文書')}を検索: {query}" if source else f"社内文書を検索: {query}"
    en = f"Search {SOURCE_EN.get(source, source)}: {query}" if source else f"Search documents: {query}"
    return TrailStep(step=n, action="search", query=query, source=source, n_results=n_results,
                     ms=ms, label_ja=ja, label_en=en)


def open_step(n: int, doc_id: str, ms: int) -> TrailStep:
    short = doc_id.split("/", 1)[-1]
    return TrailStep(step=n, action="open_doc", doc_id=doc_id, ms=ms,
                     label_ja=f"{short} を開く", label_en=f"Open {short}")


def answer_step(n: int, ms: int) -> TrailStep:
    return TrailStep(step=n, action="answer", ms=ms, label_ja="回答を作成", label_en="Write answer")


# ---------------------------------------------------------------------------- guard hook
def _apply_guard(resp: AnswerResponse, question: str, company: Company, role: Role) -> AnswerResponse:
    """D's guard (see module docstring). Pass-through until app/decision/guard.py exists."""
    guard = _card.guard_module()
    if guard is None:
        return resp
    if hasattr(guard, "count_restricted") and not resp.card.found:
        if guard.count_restricted(question, company, role) > 0:
            msg = RESTRICTED_EN if resp.lang == "en" else RESTRICTED_JA
            resp = resp.model_copy(update={
                "card": resp.card.model_copy(update={"restricted": True, "answer": msg})})
    if hasattr(guard, "final_check"):
        checked = guard.final_check(resp)
        if checked is not None:
            resp = checked
    return resp
