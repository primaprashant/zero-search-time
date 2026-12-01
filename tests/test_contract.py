import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root, for plain `pytest`
os.environ["SEARCH_BACKEND"] = "stub"   # before importing app: load_dotenv won't override it
os.environ["LLM_MODE"] = "fake"

import pytest  # noqa: E402

from app.decision import answer  # noqa: E402
from app.schema import AnswerResponse  # noqa: E402
from app.search.stub import STUB_HITS, StubSearch  # noqa: E402
from app.types import ROLE_CAN_SEE, scope_tag  # noqa: E402

COMPANIES = ["kakuu", "mihon", "shisaku"]
ROLES = ["sales", "tech", "manager"]
QUERIES = ["納期は？", "値引き率は？", "電源要件", "", "unrelated english"]


def test_answer_kakuu_nouki_has_conflict():
    resp = answer("架空商事案件の納期は？", "kakuu", "sales")
    assert isinstance(resp, AnswerResponse)
    AnswerResponse.model_validate_json(resp.model_dump_json())
    assert resp.card.found
    assert len(resp.card.conflicts) >= 1
    assert resp.backend == "stub" and resp.lang == "ja"
    for s in resp.card.sources:   # quotes are verbatim from the hit snippets
        assert s.quote in resp.hits[s.doc_id]["snippet"]


@pytest.mark.parametrize("company", COMPANIES)
@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("query", QUERIES)
def test_stub_isolation(company, role, query):
    hits = StubSearch().search(query, company, role)
    assert hits, "every company has at least one visible doc"
    for h in hits:
        assert h["company"] == company
        assert h["doc_id"].startswith(f"{company}/")
        assert h["access"] in ROLE_CAN_SEE[role]


@pytest.mark.parametrize("role", ["sales", "tech"])
@pytest.mark.parametrize("company", COMPANIES)
def test_stub_hides_manager_docs(company, role):
    for q in QUERIES:
        assert all(h["access"] != "manager" for h in StubSearch().search(q, company, role))


def test_stub_manager_sees_memo():
    assert any(h["doc_id"] == "kakuu/memo-001" for h in StubSearch().search("値引き率", "kakuu", "manager"))
    assert any(h["access"] == "manager" for h in STUB_HITS)


def test_restricted_for_tech():
    resp = answer("値引き率は？", "kakuu", "tech")
    assert resp.card.restricted is True
    assert resp.card.found is False
    assert "12%" not in resp.model_dump_json()


def test_scope_tag():
    assert scope_tag("kakuu", "all") == "kakuu.all"
    assert scope_tag("kakuu", "all", "mail") == "kakuu.all.mail"
