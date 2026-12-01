"""card.py + single pass (AGENT_MODE=single) on the stub backend with a mocked LLM."""
import dataclasses
import json
import sys
import types

import openai
import pytest

from test_llm import api_error, fixture, use_real_llm  # noqa: F401  (fixture re-export)

from app import config
from app.decision import RESTRICTED_EN, RESTRICTED_JA, answer, card, draft_followup
from app.schema import AnswerCard, AnswerResponse, NextAction
from app.search.stub import STUB_HITS, StubSearch

Q1 = "架空商事案件の納期は？"


def _hits(*ids):
    by_id = {h["doc_id"]: h for h in STUB_HITS}
    return [by_id[i] for i in ids]


def _single(monkeypatch):
    monkeypatch.setattr(config, "settings", dataclasses.replace(config.settings, AGENT_MODE="single"))


# ---------------------------------------------------------------------------- evidence
def test_evidence_header_and_budget():
    docs = [(h, h["snippet"]) for h in _hits("kakuu/mail-005", "kakuu/min-002")]
    ev, shown = card.build_evidence(docs)
    assert ev.startswith("[doc_id: kakuu/mail-005 | source: mail | date: 2026-11-18 | author: 山田 太郎 (営業)]\n")
    assert list(shown) == ["kakuu/mail-005", "kakuu/min-002"]
    long = [(h, "あ" * 5000) for h in _hits("kakuu/mail-005", "kakuu/min-002", "kakuu/spec-002")]
    ev, shown = card.build_evidence(long)
    assert len(ev) <= card.EVIDENCE_MAX_CHARS
    assert len(shown) == 2 and len(shown["kakuu/min-002"]) < 5000


def test_people_only_when_weak_or_who():
    hits = StubSearch().search(Q1, "kakuu", "sales")
    assert not card.is_weak(Q1, hits)
    assert card.is_weak("保守契約の条件は？", StubSearch().search("保守契約の条件は？", "kakuu", "sales"))
    assert card.is_weak("anything", [])
    assert card.asks_who("保守契約の条件は誰に聞けばいい？") and card.asks_who("Who handles this?")
    msgs = card.card_messages(Q1, "kakuu", "sales", "ja", "EV", [
        {"name": "佐藤 花子", "role": "契約管理担当", "dept": "管理部", "topics": ["保守契約", "契約書"]}])
    assert "PEOPLE:\n- 佐藤 花子 | 契約管理担当 | 管理部 | topics: 保守契約、契約書" in msgs[0]["content"]
    assert "PEOPLE:" not in card.card_messages(Q1, "kakuu", "sales", "ja", "EV", None)[0]["content"]


def test_visible_hits_drops_other_company_and_restricted():
    hits = _hits("kakuu/mail-005", "kakuu/memo-001", "mihon/mail-001")
    assert [h["doc_id"] for h in card.visible_hits(hits, "kakuu", "sales")] == ["kakuu/mail-005"]
    assert len(card.visible_hits(hits, "kakuu", "manager")) == 2


# ---------------------------------------------------------------------------- post-validation
def test_post_validate():
    raw = AnswerCard.model_validate(fixture("llm_card_q1.json"))
    shown = {h["doc_id"]: h["snippet"] for h in _hits("kakuu/mail-005", "kakuu/min-002", "kakuu/min-003")}
    out = card.post_validate(raw, shown)
    assert [(s.doc_id, s.quote) for s in out.sources] == [
        ("kakuu/mail-005", "納期を 2027/03/01 に変更することで承知いたしました。"),  # 「」 stripped
        ("kakuu/min-002", "納期は 2027/02/15 で合意。"),   # whitespace-insensitive → exact span
    ]                                                    # min-003 paraphrase + invented mail-999 dropped
    assert out.related_docs == ["kakuu/min-003"]
    assert [d.doc_id for d in out.decisions] == ["kakuu/min-003"]
    assert len(out.conflicts) == 1
    assert out.restricted is False and out.found is True
    for s in out.sources:
        assert s.quote in shown[s.doc_id]


def test_post_validate_found_false_without_sources():
    raw = AnswerCard(answer="x", found=True, sources=[{"doc_id": "kakuu/mail-005", "quote": "でっち上げ"}])
    out = card.post_validate(raw, {"kakuu/mail-005": "本文"})
    assert out.sources == [] and out.found is False


def test_post_validate_drops_conflict_with_unknown_doc():
    raw = AnswerCard.model_validate(fixture("llm_card_q1.json"))
    out = card.post_validate(raw, {"kakuu/mail-005": STUB_HITS[1]["snippet"]})
    assert out.conflicts == []


# ---------------------------------------------------------------------------- single pass
def test_single_pass_q1(use_real_llm, monkeypatch):
    _single(monkeypatch)
    fc = use_real_llm([json.dumps(fixture("llm_card_q1.json"), ensure_ascii=False)])
    resp = answer(Q1, "kakuu", "sales")
    AnswerResponse.model_validate_json(resp.model_dump_json())
    assert resp.lang == "ja" and resp.backend == "stub" and resp.elapsed_s >= 0
    assert resp.card.found and len(resp.card.conflicts) >= 1
    c = resp.card.conflicts[0]
    assert (c.older.value, c.newer.value) == ("2027/02/15", "2027/03/01")
    assert {"kakuu/min-002", "kakuu/mail-005"} <= set(resp.hits)
    assert all(d.startswith("kakuu/") for d in resp.hits)
    assert [t.action for t in resp.trail] == ["search", "answer"]
    assert resp.trail[0].n_results == len(resp.hits) and resp.trail[0].label_ja.startswith("社内文書を検索")
    sys_prompt = fc.calls[0]["messages"][0]["content"]
    assert "架空商事" in sys_prompt and "User role: 営業" in sys_prompt
    assert "[doc_id: kakuu/mail-005 | source: mail | date: 2026-11-18" in sys_prompt
    assert "memo-001" not in sys_prompt and "mihon" not in sys_prompt
    assert fc.calls[0]["messages"][1] == {"role": "user", "content": Q1}


def test_single_pass_english(use_real_llm, monkeypatch):
    _single(monkeypatch)
    fc = use_real_llm(['{"answer": "Not in the documents.", "found": false, "ask_who": null}'])
    resp = answer("What is the warranty?", "kakuu", "sales")
    assert resp.lang == "en" and resp.card.found is False
    assert "Answer language: en" in fc.calls[0]["messages"][0]["content"]
    AnswerResponse.model_validate_json(resp.model_dump_json())


def test_single_pass_llm_failure_gives_fallback_card(use_real_llm, monkeypatch):
    _single(monkeypatch)
    use_real_llm([api_error(openai.InternalServerError, 500)] * 3)
    resp = answer(Q1, "kakuu", "sales")
    assert resp.card.found is False and resp.card.related_docs
    AnswerResponse.model_validate_json(resp.model_dump_json())


# ---------------------------------------------------------------------------- guard hook
@pytest.fixture
def fake_guard(monkeypatch):
    g = types.ModuleType("app.decision.guard")
    g.count_restricted = lambda q, c, r: 1 if "値引" in q else 0
    g.final_check = lambda resp: None
    monkeypatch.setitem(sys.modules, "app.decision.guard", g)
    return g


def test_guard_sets_restricted(use_real_llm, monkeypatch, fake_guard):
    _single(monkeypatch)
    use_real_llm(['{"answer": "資料にありません。", "found": false, "restricted": false}'] * 2)
    resp = answer("値引き率は？", "kakuu", "tech")
    assert resp.card.restricted is True and resp.card.answer == RESTRICTED_JA
    resp = answer("Discount 値引 rate?", "kakuu", "tech")
    assert resp.card.answer == RESTRICTED_JA        # lang ja (contains kanji)


def test_guard_english_and_final_check(use_real_llm, monkeypatch, fake_guard):
    _single(monkeypatch)
    fake_guard.count_restricted = lambda q, c, r: 2
    fake_guard.final_check = lambda resp: resp.model_copy(update={"card": resp.card.model_copy(
        update={"cautions": ["checked"]})})
    use_real_llm(['{"answer": "No.", "found": false}'])
    resp = answer("What is the discount rate?", "kakuu", "tech")
    assert resp.card.restricted and resp.card.answer == RESTRICTED_EN and resp.card.cautions == ["checked"]


def test_guard_not_applied_when_found(use_real_llm, monkeypatch, fake_guard):
    _single(monkeypatch)
    fake_guard.count_restricted = lambda q, c, r: 5
    use_real_llm([json.dumps(fixture("llm_card_q1.json"), ensure_ascii=False)])
    assert answer(Q1, "kakuu", "sales").card.restricted is False


def test_guard_wired():
    """D's guard is merged: answer() must find every hook it calls."""
    g = card.guard_module()
    assert g is not None
    assert all(hasattr(g, f) for f in ("count_restricted", "final_check", "filter_hits"))


# ---------------------------------------------------------------------------- fake mode + C6
def test_fake_mode_unchanged():
    assert config.settings.LLM_MODE == "fake"
    resp = answer(Q1, "kakuu", "sales")
    assert resp.card.found and resp.card.conflicts and resp.backend == "stub"


def test_draft_followup_fake():
    resp = answer(Q1, "kakuu", "sales")
    text = draft_followup(resp, 0)
    assert "件名" in text and resp.card.next_actions[0].action in text
    with pytest.raises(IndexError):
        draft_followup(resp, 99)


def test_draft_followup_real(use_real_llm):
    fc = use_real_llm(["件名: 搬入経路の件\n\n高橋さん ..."])
    resp = AnswerResponse(question=Q1, company="kakuu", role="sales", lang="ja",
                          card=AnswerCard(answer="3/1", found=True,
                                          next_actions=[NextAction(action="搬入経路の事前確認", owner="高橋 健")]),
                          trail=[], hits={}, elapsed_s=0, backend="stub")
    assert draft_followup(resp, 0).startswith("件名")
    assert "搬入経路の事前確認" in fc.calls[0]["messages"][1]["content"]
