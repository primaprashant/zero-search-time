import dataclasses
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root
os.environ.setdefault("SEARCH_BACKEND", "stub")
os.environ.setdefault("LLM_MODE", "fake")

import pytest  # noqa: E402

import app.decision  # noqa: E402
from app import config  # noqa: E402
from app.decision import cache  # noqa: E402
from app.schema import AnswerCard, AnswerResponse  # noqa: E402

Q1 = "架空商事案件の納期は？"


def fake_response(question: str, company: str, role: str, elapsed: float = 4.2) -> AnswerResponse:
    return AnswerResponse(question=question, company=company, role=role, lang="ja",
                          card=AnswerCard(answer=f"live:{question}", found=True), trail=[], hits={},
                          elapsed_s=elapsed, backend="stub")


@pytest.fixture
def live(monkeypatch):
    """Replace app.decision.answer; count calls."""
    calls = []

    def answer(question, company, role):
        calls.append((question, company, role))
        return fake_response(question, company, role)

    monkeypatch.setattr(app.decision, "answer", answer)
    return calls


@pytest.fixture
def path(tmp_path):
    return tmp_path / "cache" / "answers.json"


def set_mode(monkeypatch, mode):
    monkeypatch.setattr(config, "settings", dataclasses.replace(config.settings, CACHE_MODE=mode))


@pytest.mark.parametrize("raw", ["架空商事案件の納期は？", "  架空商事案件の納期は?  ", "架空商事案件の納期は", "架空商事案件の納期は？？"])
def test_key_normalization(raw):
    assert cache.cache_key(raw, "kakuu", "sales") == "kakuu|sales|架空商事案件の納期は"


def test_key_nfkc_and_scope():
    assert cache.normalize_question("ＡＢＣ１２３？") == "ABC123"
    assert cache.cache_key("納期は？", "kakuu", "sales") != cache.cache_key("納期は？", "mihon", "sales")
    assert cache.cache_key("納期は？", "kakuu", "sales") != cache.cache_key("納期は？", "kakuu", "tech")


def test_off_is_live_and_writes_nothing(monkeypatch, live, path):
    set_mode(monkeypatch, "off")
    r = cache.cached_answer(Q1, "kakuu", "sales", path=path)
    assert r.cached is False and live == [(Q1, "kakuu", "sales")]
    assert not path.exists()


def test_write_then_read(monkeypatch, live, path):
    set_mode(monkeypatch, "write")
    w = cache.cached_answer(Q1, "kakuu", "sales", path=path)
    assert w.cached is False and path.exists()
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert list(stored) == ["kakuu|sales|架空商事案件の納期は"]

    set_mode(monkeypatch, "read")
    r = cache.cached_answer("架空商事案件の納期は?", "kakuu", "sales", path=path)
    assert r.cached is True
    assert r.elapsed_s == 4.2                   # the original time, not the lookup time
    assert r.card.answer == f"live:{Q1}"
    assert len(live) == 1                       # served from the cache, no live call


def test_read_miss_falls_back_to_live(monkeypatch, live, path):
    set_mode(monkeypatch, "read")
    r = cache.cached_answer("顧客の電源要件は？", "kakuu", "sales", path=path)
    assert r.cached is False and len(live) == 1
    assert not path.exists()                    # read mode never writes


def test_read_is_scoped_by_company_and_role(live, path):
    cache.cached_answer(Q1, "kakuu", "sales", cache_mode="write", path=path)
    r = cache.cached_answer(Q1, "kakuu", "tech", cache_mode="read", path=path)
    assert r.cached is False and len(live) == 2


@pytest.mark.parametrize("content", ["{not json", "[1, 2, 3]", "", '{"kakuu|sales|架空商事案件の納期は": {"bad": 1}}'])
def test_corrupt_file_is_ignored(live, path, content):
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")
    r = cache.cached_answer(Q1, "kakuu", "sales", cache_mode="read", path=path)
    assert r.cached is False and len(live) == 1
    cache.cached_answer(Q1, "kakuu", "sales", cache_mode="write", path=path)   # overwrites cleanly
    assert cache.cached_answer(Q1, "kakuu", "sales", cache_mode="read", path=path).cached is True


def test_atomic_write_leaves_no_temp_files(live, path):
    for q in ("a", "b", "c"):
        cache.cached_answer(q, "kakuu", "sales", cache_mode="write", path=path)
    assert sorted(p.name for p in path.parent.iterdir()) == ["answers.json"]
    assert len(cache.load(path)) == 3


def test_unknown_mode_is_off(monkeypatch, live, path):
    set_mode(monkeypatch, "bogus")
    assert cache.mode() == "off"


def test_real_answer_round_trip(path):
    """With the real (stub/fake) decision layer: the full response survives JSON."""
    w = cache.cached_answer(Q1, "kakuu", "sales", cache_mode="write", path=path)
    r = cache.cached_answer(Q1, "kakuu", "sales", cache_mode="read", path=path)
    assert r.cached and r.model_copy(update={"cached": False}) == w
