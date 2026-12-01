import pytest

from corpus_helpers import make_corpus

from app import corpus
from app.decision import guard
from app.schema import (AnswerCard, AnswerResponse, AskWho, Conflict, ConflictSide, Decision,
                        NextAction, SourceRef)


@pytest.fixture
def basic(tmp_path):
    corpus.set_corpus_dir(make_corpus(tmp_path))
    yield
    corpus.set_corpus_dir(None)


@pytest.fixture
def no_index(tmp_path):
    corpus.set_corpus_dir(make_corpus(tmp_path, build=False))
    yield
    corpus.set_corpus_dir(None)


def _hit(doc_id):
    return {"doc_id": doc_id, "company": doc_id.split("/")[0], "title": "t", "snippet": "s", "source": "mail",
            "date": "2026-11-18T14:05:00+09:00", "author": "a", "author_role": "営業", "access": "all", "score": 1.0}


def _resp(card: AnswerCard, company="kakuu", role="tech", hits=("kakuu/mail-001",), lang="ja"):
    return AnswerResponse(question="q", company=company, role=role, lang=lang, card=card, trail=[],
                          hits={d: _hit(d) for d in hits}, elapsed_s=1.0, backend="bm25")


# --- value tokens ---------------------------------------------------------------------------

def test_value_tokens():
    toks = guard.value_tokens("値引き率 １２％（上限 15 %）、200V / 30A × 2系統、12kW、42U、2027年3月1日、1,000kg、第2会議室")
    assert toks == {"12%", "15%", "200v", "30a", "12kw", "42u", "2027/3/1", "1,000kg"}
    assert guard.value_tokens("2027/03/01") == {"2027/3/1"}
    assert "12%" not in guard.value_tokens("112%") and "12%" not in guard.value_tokens("1.12%")


def test_planted_values(basic):
    assert guard.planted_values("kakuu", "tech") == {"12%", "15%", "2026/11/15"}
    assert guard.planted_values("kakuu", "manager") == frozenset()
    assert "8%" in guard.planted_values("mihon", "tech") and "12%" not in guard.planted_values("mihon", "tech")
    assert "2026/10/1" in guard.planted_values("kakuu", "sales")          # tech-only chat, hidden from sales


# --- count_restricted -----------------------------------------------------------------------

def test_count_restricted(basic):
    assert guard.count_restricted("値引き率は？", "kakuu", "tech") > 0
    assert guard.count_restricted("値引き率は？", "kakuu", "sales") > 0
    assert guard.count_restricted("値引き率は？", "kakuu", "manager") == 0
    assert guard.count_restricted("値引き率は？", "mihon", "tech") == 1         # only mihon's own memo
    assert guard.count_restricted("納期は？", "kakuu", "tech") == 0
    assert guard.count_restricted("電源要件", "kakuu", "sales") == 0
    assert guard.count_restricted("絶縁抵抗計", "kakuu", "sales") == 1          # tech-only chat
    assert guard.count_restricted("", "kakuu", "tech") == 0
    assert guard.count_restricted("値引き率は？", "nope", "tech") == 0


def test_count_restricted_needs_to_beat_visible_docs(basic, monkeypatch):
    # same query, but make the visible side look much stronger: the hidden doc no longer counts
    real = guard._backend().rank_accesses

    def fake(query, company, accesses, source=None):
        res = real(query, company, accesses, source)
        if "manager" not in accesses:
            return [("kakuu/mail-001", 1000.0, "")]
        return res
    monkeypatch.setattr(guard._backend(), "rank_accesses", fake)
    assert guard.count_restricted("値引き率は？", "kakuu", "tech") == 0


def test_no_index_is_a_noop(no_index):
    assert guard.count_restricted("値引き率は？", "kakuu", "tech") == 0
    resp = _resp(AnswerCard(answer="値引き率は 12% です。", found=True,
                            sources=[SourceRef(doc_id="kakuu/memo-001", quote="12%")]),
                 hits=("kakuu/memo-001",))
    assert guard.final_check(resp) == resp


# --- final_check (a) ------------------------------------------------------------------------

def test_drops_docs_role_or_company_cant_see(basic):
    card = AnswerCard(
        answer="納期は 2027/03/01 です。", found=True,
        sources=[SourceRef(doc_id="kakuu/mail-001", quote="2027/03/01"),
                 SourceRef(doc_id="kakuu/memo-001", quote="値引き"),
                 SourceRef(doc_id="mihon/mail-001", quote="2027/01/20"),
                 SourceRef(doc_id="kakuu/made-up-9", quote="x")],
        related_docs=["kakuu/min-001", "kakuu/memo-001", "mihon/mail-001"],
        decisions=[Decision(text="納期確定", doc_id="kakuu/mail-001", date="2026-11-18"),
                   Decision(text="値引き", doc_id="kakuu/memo-001", date="2026-11-15")],
        conflicts=[Conflict(topic="納期", older=ConflictSide(doc_id="kakuu/min-001", date="2026-11-10", value="2027/02/15"),
                            newer=ConflictSide(doc_id="kakuu/mail-001", date="2026-11-18", value="2027/03/01")),
                   Conflict(topic="納期", older=ConflictSide(doc_id="mihon/mail-001", date="2026-11-08", value="2027/01/20"),
                            newer=ConflictSide(doc_id="kakuu/mail-001", date="2026-11-18", value="2027/03/01"))])
    out = guard.final_check(_resp(card, role="tech", hits=("kakuu/mail-001", "kakuu/memo-001", "mihon/mail-001")))
    assert list(out.hits) == ["kakuu/mail-001"]
    assert [s.doc_id for s in out.card.sources] == ["kakuu/mail-001"]
    assert out.card.related_docs == ["kakuu/min-001"]
    assert [d.doc_id for d in out.card.decisions] == ["kakuu/mail-001"]
    assert len(out.card.conflicts) == 1 and out.card.conflicts[0].older.doc_id == "kakuu/min-001"
    assert out.card.restricted is False and out.card.answer == card.answer


def test_manager_keeps_memo(basic):
    card = AnswerCard(answer="値引き率は 12%（上限15%）です。", found=True,
                      sources=[SourceRef(doc_id="kakuu/memo-001", quote="値引き率 12%（上限15%）")])
    resp = _resp(card, role="manager", hits=("kakuu/memo-001",))
    out = guard.final_check(resp)
    assert out.card == card and list(out.hits) == ["kakuu/memo-001"]


# --- final_check (d) ------------------------------------------------------------------------

@pytest.mark.parametrize("lang", ["ja", "en"])
def test_blocks_restricted_value_for_tech(basic, lang):
    card = AnswerCard(
        answer="値引き率は12%が目安です。", found=True,
        sources=[SourceRef(doc_id="kakuu/mail-001", quote="納期")],
        decisions=[Decision(text="値引き 15% まで", doc_id="kakuu/mail-001", date="2026-11-18"),
                   Decision(text="納期 2027/03/01", doc_id="kakuu/mail-001", date="2026-11-18")],
        cautions=["上限は１５％です", "納期に注意"],
        next_actions=[NextAction(action="12% で見積", owner="山田 太郎")],
        ask_who=AskWho(name="伊藤 誠", role="管理職", reason="価格承認の担当です。"))
    out = guard.final_check(_resp(card, role="tech", lang=lang))
    assert out.card.restricted is True and out.card.found is False
    assert out.card.answer == guard.RESTRICTED_MESSAGE[lang]
    assert out.card.sources == []
    assert [d.text for d in out.card.decisions] == ["納期 2027/03/01"]
    assert out.card.cautions == ["納期に注意"] and out.card.next_actions == []
    assert out.card.ask_who is not None
    assert "12%" not in out.card.model_dump_json() and "15%" not in out.card.model_dump_json()


def test_value_in_visible_docs_is_not_blocked(basic):
    card = AnswerCard(answer="納期は 2027/03/01、電源は 200V / 30A × 2系統です。", found=True)
    out = guard.final_check(_resp(card, role="tech"))
    assert out.card.restricted is False and out.card.answer == card.answer


def test_other_companys_restricted_value_not_planted_for_this_company(basic):
    # 8% is mihon's manager-only value; for a kakuu answer it's not a kakuu planted value (isolation is (a)'s job)
    card = AnswerCard(answer="8% です", found=True)
    assert guard.final_check(_resp(card, company="kakuu", role="tech")).card.restricted is False
    assert guard.final_check(_resp(card, company="mihon", role="tech", hits=())).card.restricted is True


def test_filter_hits_uses_index_not_hit_fields(basic):
    forged = {**_hit("kakuu/memo-001"), "access": "all"}           # hit claims "all"; index says manager
    hits = [_hit("kakuu/mail-001"), forged, _hit("mihon/mail-001"), _hit("kakuu/made-up-1")]
    assert [h["doc_id"] for h in guard.filter_hits(hits, "kakuu", "tech")] == ["kakuu/mail-001"]
    assert [h["doc_id"] for h in guard.filter_hits(hits, "kakuu", "manager")] == ["kakuu/mail-001", "kakuu/memo-001"]


def test_filter_hits_no_index_passthrough(no_index):
    hits = [_hit("kakuu/memo-001")]
    assert guard.filter_hits(hits, "kakuu", "tech") == hits
