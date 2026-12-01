"""llm.py without network: JSON extraction/repair, JSON-mode fallback, backoff, tool probe, fake mode.
Also home of FakeClient / use_real_llm, which test_card.py and test_agent.py import."""
import dataclasses
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["SEARCH_BACKEND"] = "stub"
os.environ["LLM_MODE"] = "fake"

import httpx  # noqa: E402
import openai  # noqa: E402
import pytest  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from app import config  # noqa: E402
from app.decision import llm  # noqa: E402
from app.schema import AnswerCard  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def api_error(cls, status: int):
    req = httpx.Request("POST", "http://aiand.test/v1/chat/completions")
    return cls(f"HTTP {status}", response=httpx.Response(status, request=req), body=None)


def tool_call(name: str, args: dict | str, id_: str = "call_1"):
    a = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
    return SimpleNamespace(id=id_, type="function", function=SimpleNamespace(name=name, arguments=a))


def reply(content: str | None = None, tool_calls=None):
    msg = SimpleNamespace(content=content, tool_calls=tool_calls, role="assistant")
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class FakeClient:
    """Stands in for openai.OpenAI. `script` items: str (content), a reply(), an exception, or a
    callable(kwargs) -> any of those. Every create() kwargs dict is kept in .calls."""

    def __init__(self, script):
        self.script = list(script)
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        kw = {**kw, "messages": [dict(m) for m in kw.get("messages", [])]}   # snapshot: callers mutate
        self.calls.append(kw)
        if not self.script:
            raise AssertionError("FakeClient: no scripted reply left")
        item = self.script.pop(0)
        if callable(item) and not isinstance(item, type):
            item = item(kw)
        if isinstance(item, Exception):
            raise item
        return reply(item) if isinstance(item, str) else item


@pytest.fixture
def use_real_llm(monkeypatch):
    """LLM_MODE=real with a FakeClient: returns install(script) -> FakeClient."""
    monkeypatch.setattr(config, "settings", dataclasses.replace(
        config.settings, LLM_MODE="real", AIAND_BASE_URL="http://aiand.test/v1",
        AIAND_API_KEY="test-key", AIAND_MODEL="test-model"))
    monkeypatch.setattr(llm, "_sleep", lambda s: None)
    llm.reset()

    def install(script) -> FakeClient:
        fc = FakeClient(script)
        monkeypatch.setattr(llm, "_client", fc)
        return fc

    yield install
    llm.reset()


class Ok(BaseModel):
    ok: bool
    n: int = 0


# ---------------------------------------------------------------------------- extraction
@pytest.mark.parametrize("text", fixture("llm_messy.json"))
def test_extract_json_messy(text):
    assert Ok.model_validate_json(llm.extract_json(text)) == Ok(ok=True, n=2)


def test_extract_json_none():
    with pytest.raises(ValueError):
        llm.extract_json("sorry, I can't do that")


# ---------------------------------------------------------------------------- chat_json
def test_json_mode_used(use_real_llm):
    fc = use_real_llm(['{"ok": true, "n": 2}'])
    assert llm.chat_json([{"role": "user", "content": "json"}], Ok) == Ok(ok=True, n=2)
    assert fc.calls[0]["response_format"] == {"type": "json_object"}
    assert llm.state["json_mode"] is True


def test_json_mode_fallback(use_real_llm):
    fc = use_real_llm([api_error(openai.BadRequestError, 400),
                       'Sure! ```json\n{"ok": true, "n": 2}\n```', '{"ok": true, "n": 3}'])
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}]
    assert llm.chat_json(msgs, Ok).n == 2
    assert llm.state["json_mode"] is False
    assert "response_format" not in fc.calls[1]
    assert llm.JSON_ONLY in fc.calls[1]["messages"][0]["content"]
    assert msgs[0]["content"] == "sys"                     # caller's messages untouched
    assert llm.chat_json(msgs, Ok).n == 3                  # switched permanently: no JSON-mode try
    assert len(fc.calls) == 3 and "response_format" not in fc.calls[2]


def test_repair_retry_sends_error_back(use_real_llm):
    fc = use_real_llm(['{"ok": "maybe"}', 'Here you go: {"ok": false}'])
    assert llm.chat_json([{"role": "user", "content": "q"}], Ok) == Ok(ok=False)
    repair = fc.calls[1]["messages"]
    assert repair[-2] == {"role": "assistant", "content": '{"ok": "maybe"}'}
    assert "ok" in repair[-1]["content"] and "Error" in repair[-1]["content"]


def test_only_one_repair(use_real_llm):
    use_real_llm(["no json here", "still none"])
    with pytest.raises(llm.LLMError):
        llm.chat_json([{"role": "user", "content": "q"}], Ok)


def test_backoff_on_429_and_5xx(use_real_llm, monkeypatch):
    slept = []
    monkeypatch.setattr(llm, "_sleep", slept.append)
    fc = use_real_llm([api_error(openai.RateLimitError, 429), api_error(openai.InternalServerError, 503),
                       '{"ok": true}'])
    assert llm.chat_json([{"role": "user", "content": "q"}], Ok).ok
    assert slept == [1.0, 2.0] and len(fc.calls) == 3


def test_backoff_gives_up_after_3(use_real_llm):
    use_real_llm([api_error(openai.RateLimitError, 429)] * 3)
    with pytest.raises(openai.RateLimitError):
        llm.chat_json([{"role": "user", "content": "q"}], Ok)


def test_timeout_passed_through(use_real_llm):
    fc = use_real_llm(['{"ok": true}'])
    llm.chat_json([{"role": "user", "content": "q"}], Ok, timeout=7)
    assert fc.calls[0]["timeout"] == 7


def test_supports_tools_cached(use_real_llm):
    fc = use_real_llm([reply(None, [tool_call("ping", {"x": 1})])])
    assert llm.supports_tools() is True
    assert llm.supports_tools() is True
    assert len(fc.calls) == 1


def test_supports_tools_rejected(use_real_llm):
    use_real_llm([api_error(openai.BadRequestError, 400)])
    assert llm.supports_tools() is False


# ---------------------------------------------------------------------------- fake mode
def test_fake_mode_no_network(monkeypatch):
    monkeypatch.setattr(llm, "_client", None)
    llm.reset()
    assert config.settings.LLM_MODE == "fake"
    card = llm.chat_json([{"role": "user", "content": "q"}], AnswerCard)
    assert isinstance(card, AnswerCard) and card.found is False
    assert llm.supports_tools() is False
    with pytest.raises(llm.LLMError):
        llm.client()
    assert llm._client is None


# ---------------------------------------------------------------------------- reasoning_effort
def test_reasoning_effort_sent(use_real_llm):
    fc = use_real_llm(['{"ok": true}'])
    llm.chat_json([{"role": "user", "content": "q"}], Ok, effort="none")
    assert fc.calls[0]["reasoning_effort"] == "none" and llm.state["reasoning"] is True


def test_reasoning_effort_rejected_then_dropped(use_real_llm):
    fc = use_real_llm([api_error(openai.BadRequestError, 400), "hello", "again"])
    assert llm.chat_text([{"role": "user", "content": "q"}], effort="none") == "hello"
    assert "reasoning_effort" not in fc.calls[1] and llm.state["reasoning"] is False
    assert llm.chat_text([{"role": "user", "content": "q"}], effort="none") == "again"
    assert "reasoning_effort" not in fc.calls[2] and len(fc.calls) == 3


def test_reasoning_and_json_mode_both_rejected(use_real_llm):
    bad = api_error(openai.BadRequestError, 400)
    fc = use_real_llm([bad, bad, '{"ok": true}'])
    assert llm.chat_json([{"role": "user", "content": "q"}], Ok, effort="none").ok
    assert llm.state["json_mode"] is False and llm.state["reasoning"] is True
    assert fc.calls[2]["reasoning_effort"] == "none" and "response_format" not in fc.calls[2]


def test_no_max_tokens_on_text(use_real_llm):
    fc = use_real_llm(["x"])
    llm.chat_text([{"role": "user", "content": "q"}])
    assert "max_tokens" not in fc.calls[0]
