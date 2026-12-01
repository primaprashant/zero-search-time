"""AGENT_MODE=agent: §5.1 tool loop (native tools or ReAct JSON), then the §5.2 card call (plan §3 C4/C5).

Budget: ≤ max_steps tool calls, ≤ max_steps + 2 LLM turns, and the loop stops starting new turns
after SOFT_DEADLINE_S (20 s); the card call gets what is left of TOTAL_BUDGET_S (30 s).
open_doc only accepts doc_ids that a search in this request returned.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable

import openai

from app.decision import (_response, answer_step, card as _card, llm, open_step, prompts,
                          search_step)
from app.decision.fake import detect_lang
from app.schema import AnswerResponse
from app.types import Company, Role, SearchBackend, SearchHit

log = logging.getLogger(__name__)

SOFT_DEADLINE_S = 20.0
TOTAL_BUDGET_S = 30.0
MIN_CALL_TIMEOUT_S = 3.0
SEARCH_K = 8
AGENT_EFFORT: str | None = "none"   # reasoning_effort for loop turns (tool choice is easy; ~3x faster)
OBS_DOC_CHARS = 3000
SOURCES = {"mail", "minutes", "proposal", "spec", "chat", "memo"}
ACTIONS = {"search", "open_doc", "finish"}


class ReactParseError(ValueError):
    pass


def parse_react(text: str) -> tuple[str, dict]:
    """§5.1 ReAct reply → (action, args). Lenient about args placement, strict about content."""
    try:
        obj = json.loads(llm.extract_json(text))
    except ValueError as e:
        raise ReactParseError(f"no JSON object: {e}") from e
    action = obj.get("action")
    action = action.strip().lower() if isinstance(action, str) else action
    if action not in ACTIONS:
        raise ReactParseError(f'"action" must be one of {sorted(ACTIONS)}, got {action!r}')
    args = obj.get("args")
    if args is None:                       # {"action": "search", "query": "..."} — flat form
        args = {k: v for k, v in obj.items() if k not in ("thought", "action")}
    if not isinstance(args, dict):
        raise ReactParseError('"args" must be a JSON object')
    if action == "search" and not str(args.get("query") or "").strip():
        raise ReactParseError('search needs args.query')
    if action == "open_doc" and not str(args.get("doc_id") or "").strip():
        raise ReactParseError('open_doc needs args.doc_id')
    return action, args


class _Run:
    """Tool state for one request: every hit seen, opened texts, trail."""

    def __init__(self, company: Company, role: Role, backend: SearchBackend, clock: Callable[[], float]):
        self.company, self.role, self.backend, self.clock = company, role, backend, clock
        self.collected: dict[str, SearchHit] = {}       # doc_id -> hit, in order of first appearance
        self.opened: dict[str, str] = {}                # doc_id -> full text
        self.trail = []
        self.tool_calls = 0

    def call(self, name: str, args: dict) -> str:
        self.tool_calls += 1
        if name == "search":
            src = args.get("source")
            return self.search(str(args.get("query") or "").strip(), src if src in SOURCES else None)
        if name == "open_doc":
            return self.open_doc(str(args.get("doc_id") or "").strip())
        return f"ERROR: unknown tool {name!r}. Use search or open_doc."

    def search(self, query: str, source: str | None) -> str:
        if not query:
            return "ERROR: empty query."
        t = self.clock()
        hits = _card.visible_hits(
            self.backend.search(query, self.company, self.role, source=source, k=SEARCH_K),
            self.company, self.role)
        ms = int((self.clock() - t) * 1000)
        for h in hits:
            self.collected.setdefault(h["doc_id"], h)
        self.trail.append(search_step(len(self.trail) + 1, query, source, len(hits), ms))
        log.info("agent search %r source=%s → %d hits, %d ms", query, source, len(hits), ms)
        if not hits:
            return "0 hits."
        return f"{len(hits)} hits:\n\n" + "\n\n".join(
            f"[{h['doc_id']} | {h['source']} | {str(h.get('date', ''))[:10]} | {h.get('author', '')}] "
            f"{h.get('title', '')}\n{h['snippet']}" for h in hits)

    def resolve(self, doc_id: str) -> str | None:
        for cand in (doc_id, f"{self.company}/{doc_id}"):
            if cand in self.collected:
                return cand
        return None

    def open_doc(self, doc_id: str) -> str:
        known = self.resolve(doc_id)
        if known is None:
            log.warning("agent tried to open unseen doc_id %r", doc_id)
            return (f"ERROR: {doc_id!r} was not returned by any search in this session. "
                    "Only open doc_ids from search results.")
        t = self.clock()
        text = self.opened.get(known) or _card.read_doc(known) or self.collected[known]["snippet"]
        ms = int((self.clock() - t) * 1000)
        self.opened[known] = text
        self.trail.append(open_step(len(self.trail) + 1, known, ms))
        return f"{known}\n{text[:OBS_DOC_CHARS]}"

    def evidence_docs(self) -> list[tuple[SearchHit, str]]:
        """Opened docs first (full text), then the other hits in order of first appearance."""
        first = [(self.collected[d], t) for d, t in self.opened.items()]
        rest = [(h, h["snippet"]) for d, h in self.collected.items() if d not in self.opened]
        return first + rest


def _native_turn(run: _Run, messages: list[dict], max_steps: int, timeout: float, out_of_time) -> bool:
    msg = llm.complete(messages, tools=prompts.AGENT_TOOLS, timeout=timeout, effort=AGENT_EFFORT)
    calls = getattr(msg, "tool_calls", None) or []
    if not calls:
        return True                                         # the model is done
    messages.append({"role": "assistant", "content": msg.content or "", "tool_calls": [
        {"id": tc.id, "type": "function",
         "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"}}
        for tc in calls]})
    for tc in calls:                                        # every tool_call needs a tool reply
        if run.tool_calls >= max_steps or out_of_time():
            obs = "Not executed: tool-call limit reached."
        else:
            try:
                args = json.loads(tc.function.arguments or "{}")
                if not isinstance(args, dict):
                    raise ValueError("not an object")
            except ValueError:
                run.tool_calls += 1
                obs = "ERROR: arguments must be a JSON object."
            else:
                obs = run.call(tc.function.name, args)
        messages.append({"role": "tool", "tool_call_id": tc.id, "content": obs})
    return False


def _react_turn(run: _Run, messages: list[dict], timeout: float) -> bool:
    text = llm.complete(messages, timeout=timeout, effort=AGENT_EFFORT).content or ""
    messages.append({"role": "assistant", "content": text})
    try:
        action, args = parse_react(text)
    except ReactParseError as e:
        messages.append({"role": "user", "content":
                         f"OBSERVATION (step {run.tool_calls + 1}): ERROR: invalid reply ({e}). "
                         "Reply with exactly one JSON object and nothing else."})
        return False
    if action == "finish":
        return True
    obs = run.call(action, args)
    messages.append({"role": "user", "content": f"OBSERVATION (step {run.tool_calls}): {obs}"})
    return False


def run_agent(question: str, company: Company, role: Role, backend: SearchBackend, *,
              max_steps: int, clock: Callable[[], float] = time.perf_counter) -> AnswerResponse:
    t0 = clock()
    lang = detect_lang(question)
    run = _Run(company, role, backend, clock)

    def elapsed() -> float:
        return clock() - t0

    native = llm.supports_tools()
    system = prompts.AGENT_SYSTEM.format(company_name_ja=_card.company_name(company, "ja"),
                                         max_steps=max_steps)
    messages = [{"role": "system", "content": system + ("" if native else prompts.REACT_SUFFIX)},
                {"role": "user", "content": question}]
    turns = 0
    try:
        while run.tool_calls < max_steps and turns < max_steps + 2:
            remaining = SOFT_DEADLINE_S - elapsed()
            if remaining <= 0:
                log.warning("agent loop passed %.0f s after %d tool calls; answering with what it has",
                            SOFT_DEADLINE_S, run.tool_calls)
                break
            turns += 1
            timeout = max(MIN_CALL_TIMEOUT_S, remaining)
            done = (_native_turn(run, messages, max_steps, timeout, lambda: elapsed() >= SOFT_DEADLINE_S)
                    if native else _react_turn(run, messages, timeout))
            if done:
                break
    except (llm.LLMError, openai.APIError) as e:
        log.warning("agent loop stopped by LLM error: %s: %s", type(e).__name__, e)
    if not run.collected:                                   # never answer from nothing
        run.search(question, None)

    t = clock()
    card, shown = _card.make_card(question, company, role, lang, run.evidence_docs(),
                                  timeout=max(5.0, TOTAL_BUDGET_S - elapsed() - 1))
    card_ms = int((clock() - t) * 1000)
    trail = run.trail + [answer_step(len(run.trail) + 1, card_ms)]
    log.info("agent %d tool calls, %d turns, %.2fs, steps=%s", run.tool_calls, turns, elapsed(),
             [(s.action, s.ms) for s in trail])
    return _response(question, company, role, lang, card, trail, list(run.collected.values()), shown)
