"""agent.py on the stub backend with a scripted LLM and a fake clock (no network)."""
import dataclasses
import json

import openai
import pytest

from test_llm import api_error, fixture, reply, tool_call, use_real_llm  # noqa: F401

from app import config
from app.decision import agent, answer, llm
from app.decision import card as card_mod
from app.schema import AnswerResponse
from app.search.stub import StubSearch

Q1 = "架空商事案件の納期は？"
CARD = json.dumps(fixture("llm_card_q1.json"), ensure_ascii=False)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def advance(clock: Clock, seconds: float, item):
    """Script item that moves the fake clock forward when the LLM is called."""
    def f(_kw):
        clock.t += seconds
        return item
    return f


def react(action, **args):
    return json.dumps({"thought": "t", "action": action, "args": args}, ensure_ascii=False)


@pytest.fixture
def agent_llm(use_real_llm, monkeypatch):
    monkeypatch.setattr(config, "settings", dataclasses.replace(
        config.settings, AGENT_MODE="agent", AGENT_MAX_STEPS=4))

    def install(script, tools: bool, card=CARD):
        """`script` feeds the loop turns only; the §5.2 card call always gets `card`."""
        loop = list(script)

        def route(kw):
            if kw["messages"][0]["content"].startswith("You answer questions"):
                return card(kw) if callable(card) else card
            if not loop:
                raise AssertionError("loop asked for more turns than scripted")
            item = loop.pop(0)
            return item(kw) if callable(item) else item

        fc = use_real_llm([route] * 50)
        llm.state["tools"] = tools
        return fc
    return install


# ---------------------------------------------------------------------------- ReAct parser
@pytest.mark.parametrize("text,expected", [
    ('{"thought": "x", "action": "search", "args": {"query": "納期", "source": "mail"}}',
     ("search", {"query": "納期", "source": "mail"})),
    ('```json\n{"action": "open_doc", "args": {"doc_id": "kakuu/mail-005"}}\n```',
     ("open_doc", {"doc_id": "kakuu/mail-005"})),
    ('I will search. {"action": "search", "query": "電源 要件"}', ("search", {"query": "電源 要件"})),
    ('{"thought": "enough", "action": "FINISH", "args": {}}', ("finish", {})),
])
def test_parse_react_ok(text, expected):
    assert agent.parse_react(text) == expected


@pytest.mark.parametrize("text", [
    "I think I have enough.",
    '{"thought": "x"}',
    '{"action": "delete_all", "args": {}}',
    '{"action": "search", "args": {"query": "  "}}',
    '{"action": "search", "args": "納期"}',
    '{"action": "open_doc", "args": {}}',
    '{"action": "search", "args": {"query": "納期"',
])
def test_parse_react_malformed(text):
    with pytest.raises(agent.ReactParseError):
        agent.parse_react(text)


# ---------------------------------------------------------------------------- native tools
def test_native_q1_finds_both_conflict_docs(agent_llm):
    fc = agent_llm([
        reply(None, [tool_call("search", {"query": "納期"}, "c1")]),
        reply(None, [tool_call("search", {"query": "納期 変更", "source": "mail"}, "c2"),
                     tool_call("open_doc", {"doc_id": "mail-005"}, "c3")]),
        reply("done"),
    ], tools=True)
    resp = answer(Q1, "kakuu", "sales")
    AnswerResponse.model_validate_json(resp.model_dump_json())
    assert [t.action for t in resp.trail] == ["search", "search", "open_doc", "answer"]
    assert resp.trail[1].label_ja == "メールを検索: 納期 変更" and resp.trail[1].label_en == "Search mail: 納期 変更"
    assert resp.trail[2].label_ja == "mail-005 を開く" and resp.trail[2].doc_id == "kakuu/mail-005"
    assert {"kakuu/min-002", "kakuu/mail-005"} <= set(resp.hits)
    assert resp.card.conflicts and resp.card.restricted is False
    assert fc.calls[0]["tools"] and "Maximum 4 tool calls" in fc.calls[0]["messages"][0]["content"]
    assert fc.calls[0]["reasoning_effort"] == "none" and fc.calls[3].get("reasoning_effort") == card_mod.CARD_EFFORT
    tool_msgs = [m for m in fc.calls[2]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["c1", "c2", "c3"]
    card_prompt = fc.calls[3]["messages"][0]["content"]
    assert card_prompt.index("[doc_id: kakuu/mail-005") < card_prompt.index("[doc_id: kakuu/min-002")  # opened first


def test_native_respects_max_steps(agent_llm):
    search = lambda kw: reply(None, [tool_call("search", {"query": "納期"}, f"c{len(kw['messages'])}a"),   # noqa: E731
                                     tool_call("search", {"query": "電源"}, f"c{len(kw['messages'])}b"),
                                     tool_call("search", {"query": "会議"}, f"c{len(kw['messages'])}c")])
    fc = agent_llm([search, search], tools=True)
    resp = answer(Q1, "kakuu", "sales")
    assert sum(t.action == "search" for t in resp.trail) == 4
    assert len(fc.calls) == 3                                    # 2 loop turns + card
    second_turn = fc.calls[1]["messages"]                        # saw the 3 replies of turn 1
    assert sum(m["role"] == "tool" for m in second_turn) == 3
    # the 2nd turn's 3 parallel calls: 1 executed (step 4), 2 refused, each still answered
    assert sum(t.action == "search" for t in resp.trail) == 4


def test_native_bad_arguments(agent_llm):
    agent_llm([reply(None, [tool_call("search", "{not json", "c1")]), reply("done")], tools=True)
    resp = answer(Q1, "kakuu", "sales")
    assert [t.action for t in resp.trail] == ["search", "answer"]   # fallback search on the question
    assert resp.trail[0].query == Q1


# ---------------------------------------------------------------------------- ReAct loop
def test_react_refuses_unseen_doc_and_recovers_from_malformed(agent_llm):
    fc = agent_llm([
        react("open_doc", doc_id="kakuu/mail-999"),          # invented: refused, counts as a step
        "I should search first.",                             # malformed: error observation
        react("search", query="納期"),
        react("open_doc", doc_id="kakuu/mail-005"),
        react("finish"),
    ], tools=False)
    resp = answer(Q1, "kakuu", "sales")
    assert [t.action for t in resp.trail] == ["search", "open_doc", "answer"]
    assert "tools" not in fc.calls[0]
    assert '"action": "search" | "open_doc" | "finish"' in fc.calls[0]["messages"][0]["content"]
    obs = [m["content"] for m in fc.calls[4]["messages"] if m["role"] == "user"][1:]
    assert obs[0].startswith("OBSERVATION (step 1): ERROR: 'kakuu/mail-999' was not returned")
    assert obs[1].startswith("OBSERVATION (step 2): ERROR: invalid reply")
    assert obs[2].startswith("OBSERVATION (step 2): ") and "kakuu/min-002" in obs[2]
    assert "kakuu/mail-999" not in resp.hits
    AnswerResponse.model_validate_json(resp.model_dump_json())


def test_react_max_steps(agent_llm):
    fc = agent_llm([react("search", query=f"納期 {i}") for i in range(10)], tools=False)
    resp = agent.run_agent(Q1, "kakuu", "sales", StubSearch(), max_steps=2)
    assert sum(t.action == "search" for t in resp.trail) == 2
    assert len(fc.calls) == 3


def test_react_turns_bounded_when_always_malformed(agent_llm):
    fc = agent_llm(["nope"] * 10, tools=False)
    resp = agent.run_agent(Q1, "kakuu", "sales", StubSearch(), max_steps=2)
    assert len(fc.calls) == 2 + 2 + 1                           # max_steps + 2 turns, then the card
    assert [t.action for t in resp.trail] == ["search", "answer"]


def test_20s_cutoff_with_fake_clock(agent_llm):
    clock = Clock()
    fc = agent_llm([advance(clock, 8, react("search", query="納期")),
                    advance(clock, 8, react("search", query="納期 変更", source="mail")),
                    advance(clock, 8, react("search", query="電源")),       # now at 24 s
                    advance(clock, 8, react("search", query="never asked"))],
                   tools=False, card=advance(clock, 3, CARD))
    resp = agent.run_agent(Q1, "kakuu", "sales", StubSearch(), max_steps=4, clock=clock)
    assert sum(t.action == "search" for t in resp.trail) == 3
    assert len(fc.calls) == 4                                   # 3 loop turns + card
    assert fc.calls[1]["timeout"] == pytest.approx(12)          # remaining budget passed down
    assert fc.calls[3]["timeout"] == pytest.approx(5)           # card: max(5, 30 - 24 - 1)
    assert resp.trail[-1].action == "answer" and resp.trail[-1].ms == 3000


def test_llm_error_mid_loop_still_answers(agent_llm):
    agent_llm([react("search", query="納期"), api_error(openai.InternalServerError, 500),
               api_error(openai.InternalServerError, 500), api_error(openai.InternalServerError, 500)],
              tools=False)
    resp = answer(Q1, "kakuu", "sales")
    assert [t.action for t in resp.trail] == ["search", "answer"] and resp.card.found


def test_immediate_finish_falls_back_to_question_search(agent_llm):
    agent_llm([react("finish")], tools=False)
    resp = answer(Q1, "kakuu", "sales")
    assert resp.trail[0].query == Q1 and resp.hits


def test_agent_never_sees_restricted_or_other_company(agent_llm):
    fc = agent_llm([react("search", query="値引き率 納期 見本工業"), react("open_doc", doc_id="kakuu/memo-001"),
                    react("finish")], tools=False, card='{"answer": "ありません", "found": false}')
    resp = answer("値引き率は？", "kakuu", "sales")
    assert all(d.startswith("kakuu/") for d in resp.hits) and "kakuu/memo-001" not in resp.hits
    assert "12%" not in json.dumps([c["messages"] for c in fc.calls], ensure_ascii=False)
