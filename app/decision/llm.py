"""ai& client (OpenAI-compatible) — JSON mode with fallback, backoff, tool-calling probe (plan §3 C1).

    chat_json(messages, schema)   -> validated pydantic model
    chat_text(messages)           -> plain text
    complete(messages, tools=...) -> raw assistant message (agent loop)
    supports_tools()              -> bool, probed once
    python -m app.decision.llm    -> self-check (never prints the key)

LLM_MODE=fake never touches the network: chat_json returns a fixed object, chat_text a fixed
string, complete() and the probes report "no".
Settings are read through `config.settings` at call time so tests can monkeypatch them.
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, TypeVar

import openai
from pydantic import BaseModel, ValidationError

from app import config

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

TIMEOUT_S = 25.0          # per HTTP call; callers may pass a smaller one (latency budget)
MAX_TRIES = 3             # 429 / 5xx / connection errors
BACKOFF_S = 1.0           # 1s, 2s (+ Retry-After if the server sends a small one)
JSON_ONLY = ("Reply with exactly one JSON object and nothing else: no prose, no markdown, "
             "no code fences.")


class LLMError(RuntimeError):
    """The LLM could not produce a usable reply (after retries / repair)."""


# Probe results and counters, shared by the whole process.
state: dict[str, Any] = {"json_mode": None, "tools": None, "reasoning": None}
stats: dict[str, int] = {"calls": 0, "retries": 0, "rate_limited": 0, "repairs": 0}

_client: openai.OpenAI | None = None
_sleep = time.sleep       # tests replace this


def is_fake() -> bool:
    return config.settings.LLM_MODE == "fake"


def client() -> openai.OpenAI:
    global _client
    if is_fake():
        raise LLMError("LLM_MODE=fake: no network")
    if _client is None:
        s = config.settings
        if not (s.AIAND_BASE_URL and s.AIAND_API_KEY and s.AIAND_MODEL):
            raise LLMError("AIAND_BASE_URL / AIAND_API_KEY / AIAND_MODEL must be set in .env")
        _client = openai.OpenAI(base_url=s.AIAND_BASE_URL, api_key=s.AIAND_API_KEY,
                                timeout=TIMEOUT_S, max_retries=0)
    return _client


def reset() -> None:
    """Forget the client and probe results (tests / settings change)."""
    global _client
    _client = None
    state.update(json_mode=None, tools=None, reasoning=None)


def _retry_after(e: openai.APIStatusError) -> float | None:
    try:
        v = float(e.response.headers.get("retry-after", ""))
        return v if 0 < v <= 10 else None
    except (ValueError, AttributeError):
        return None


def _create(messages: list[dict], timeout: float | None = None, effort: str | None = None, **kw):
    """One call. `effort` → `reasoning_effort` (ai&'s model is a reasoning model; "none" is ~3x
    faster). If ai& rejects the parameter, stop sending it for the rest of the process."""
    if effort and state["reasoning"] is not False:
        try:
            r = _create_raw(messages, timeout, reasoning_effort=effort, **kw)
            state["reasoning"] = True
            return r
        except (openai.BadRequestError, openai.UnprocessableEntityError):
            if state["reasoning"]:
                raise
            r = _create_raw(messages, timeout, **kw)      # raises if the 400 was about something else
            log.warning("ai& rejected reasoning_effort; not sending it from now on")
            state["reasoning"] = False
            return r
    return _create_raw(messages, timeout, **kw)


def _create_raw(messages: list[dict], timeout: float | None = None, **kw):
    """One chat.completions call with exponential backoff on 429 / 5xx / connection errors."""
    for attempt in range(MAX_TRIES):
        stats["calls"] += 1
        try:
            return client().chat.completions.create(
                model=config.settings.AIAND_MODEL, messages=messages,
                timeout=timeout or TIMEOUT_S, **kw)
        except openai.APITimeoutError:
            raise                                   # retrying a timeout would blow the budget
        except (openai.RateLimitError, openai.InternalServerError, openai.APIConnectionError) as e:
            if isinstance(e, openai.RateLimitError):
                stats["rate_limited"] += 1
            if attempt == MAX_TRIES - 1:
                raise
            delay = BACKOFF_S * 2 ** attempt
            if isinstance(e, openai.APIStatusError):
                delay = max(delay, _retry_after(e) or 0)
            stats["retries"] += 1
            log.warning("ai& %s, retry %d in %.1fs", type(e).__name__, attempt + 1, delay)
            _sleep(delay)
    raise AssertionError("unreachable")


# ---------------------------------------------------------------------------- JSON helpers
_THINK = re.compile(r"<think>.*?</think>", re.S)


def extract_json(text: str) -> str:
    """First balanced {...} in `text` (skips <think> blocks, prose and code fences)."""
    text = _THINK.sub("", text or "")
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    candidate = text[start:i + 1]
                    try:
                        json.loads(candidate)
                        return candidate
                    except json.JSONDecodeError:
                        break               # balanced but not JSON: try the next "{"
        start = text.find("{", start + 1)
    raise ValueError("no JSON object found in the reply")


def parse_json(text: str, schema: type[T]) -> T:
    return schema.model_validate_json(extract_json(text))


def _with_json_only(messages: list[dict]) -> list[dict]:
    msgs = [dict(m) for m in messages]
    if msgs and msgs[0]["role"] == "system":
        msgs[0]["content"] = f"{msgs[0]['content']}\n\n{JSON_ONLY}"
    else:
        msgs.insert(0, {"role": "system", "content": JSON_ONLY})
    return msgs


def _json_reply(messages: list[dict], timeout: float | None, effort: str | None = None) -> str:
    """Raw text of a reply that should be JSON; switches to prompt-only mode if JSON mode is rejected."""
    if state["json_mode"] is not False:
        try:
            r = _create(messages, timeout, effort, response_format={"type": "json_object"}, temperature=0)
            state["json_mode"] = True
            return r.choices[0].message.content or ""
        except (openai.BadRequestError, openai.UnprocessableEntityError, openai.NotFoundError) as e:
            if state["json_mode"] is True:
                raise                           # JSON mode worked before: this is another problem
            log.warning("ai& rejected JSON mode (%s); using JSON-only prompt from now on", e.status_code)
            state["json_mode"] = False
    r = _create(_with_json_only(messages), timeout, effort, temperature=0)
    return r.choices[0].message.content or ""


# ---------------------------------------------------------------------------- public API
def chat_json(messages: list[dict], schema: type[T], timeout: float | None = None,
              effort: str | None = None) -> T:
    """Validated `schema` instance. One repair retry that sends the validation error back."""
    if is_fake():
        return _fake_json(schema)
    text = _json_reply(messages, timeout, effort)
    try:
        return parse_json(text, schema)
    except (ValueError, ValidationError) as e:
        stats["repairs"] += 1
        err = str(e)[:800]
        log.warning("invalid JSON from ai&, repairing: %s", err.splitlines()[0])
        repair = messages + [
            {"role": "assistant", "content": text[:4000]},
            {"role": "user", "content": "Your reply was not valid for the required JSON schema.\n"
                                        f"Error: {err}\nReturn only the corrected JSON object."},
        ]
        text2 = _json_reply(repair, timeout, effort)
        try:
            return parse_json(text2, schema)
        except (ValueError, ValidationError) as e2:
            raise LLMError(f"invalid JSON after repair: {str(e2)[:300]}") from e2


def chat_text(messages: list[dict], timeout: float | None = None, effort: str | None = None) -> str:
    """Plain text. No max_tokens: on a reasoning model it also caps the hidden reasoning."""
    if is_fake():
        return "（fake）"
    r = _create(messages, timeout, effort, temperature=0.3)
    return _THINK.sub("", r.choices[0].message.content or "").strip()


def complete(messages: list[dict], tools: list[dict] | None = None, timeout: float | None = None,
             effort: str | None = None):
    """Raw assistant message (for the agent loop). Native tools when given."""
    if is_fake():
        raise LLMError("LLM_MODE=fake: no network")
    kw: dict[str, Any] = {"temperature": 0}
    if tools:
        kw.update(tools=tools, tool_choice="auto")
    return _create(messages, timeout, effort, **kw).choices[0].message


_PROBE_TOOL = [{"type": "function", "function": {
    "name": "ping", "description": "Echo a number back.",
    "parameters": {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"]}}}]


def supports_tools() -> bool:
    """Does ai& return native tool_calls? Probed once per process (cached)."""
    if state["tools"] is None:
        if is_fake():
            return False
        try:
            msg = complete([{"role": "user", "content": "Call the ping tool with x=1."}],
                           tools=_PROBE_TOOL, timeout=20)
            calls = getattr(msg, "tool_calls", None) or []
            state["tools"] = bool(calls) and calls[0].function.name == "ping"
        except (openai.BadRequestError, openai.UnprocessableEntityError, openai.NotFoundError):
            state["tools"] = False
        except (openai.APIError, LLMError) as e:
            log.warning("tool probe failed (%s); assuming no tool calling for now", e)
            return False                        # transient: don't cache
    return bool(state["tools"])


def _fake_json(schema: type[T]) -> T:
    from app.schema import AnswerCard
    if schema is AnswerCard:
        return schema(answer="（fake）LLM_MODE=fake のため固定の回答です。", found=False)  # type: ignore[return-value]
    try:
        return schema()
    except ValidationError as e:
        raise LLMError(f"LLM_MODE=fake has no canned {schema.__name__}") from e


# ---------------------------------------------------------------------------- self-check
def _self_check() -> None:
    class _Ok(BaseModel):
        ok: bool

    s = config.settings
    print(f"model:        {s.AIAND_MODEL or '(unset)'}")
    print(f"LLM_MODE:     {s.LLM_MODE}")
    if is_fake():
        print("LLM_MODE=fake: no network calls. Set LLM_MODE=real to probe ai&.")
        return
    t = time.perf_counter()
    r = _create([{"role": "user", "content": "Reply with the single word: pong"}])
    print(f"tiny call:    {(time.perf_counter() - t) * 1000:.0f} ms  -> {(r.choices[0].message.content or '').strip()[:40]!r}")
    t = time.perf_counter()
    try:
        ok = chat_json([{"role": "user", "content": 'Return the JSON object {"ok": true}.'}], _Ok)
        print(f"JSON mode:    {'yes' if state['json_mode'] else 'no (prompt-only fallback)'}  "
              f"parsed={ok.ok}  {(time.perf_counter() - t) * 1000:.0f} ms")
    except Exception as e:  # noqa: BLE001
        print(f"JSON:         FAILED {type(e).__name__}: {str(e)[:200]}")
    t = time.perf_counter()
    print(f"tool calling: {'yes' if supports_tools() else 'no (ReAct fallback)'}  "
          f"{(time.perf_counter() - t) * 1000:.0f} ms")
    t = time.perf_counter()
    _create([{"role": "user", "content": "Reply with the single word: pong"}], effort="none")
    print(f"reasoning_effort=none: {'accepted' if state['reasoning'] else 'rejected'}  "
          f"{(time.perf_counter() - t) * 1000:.0f} ms")
    print(f"stats:        {stats}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    _self_check()
