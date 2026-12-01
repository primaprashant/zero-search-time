import dataclasses

import pytest

from corpus_helpers import make_corpus

from app import corpus
from app.search import local_bm25
from app.search.local_bm25 import LocalBM25Search, chunk_text, tokenize
from app.types import ROLE_CAN_SEE

COMPANIES = ["kakuu", "mihon"]
ROLES = ["sales", "tech", "manager"]
QUERIES = ["納期は？", "値引き率は？", "電源要件", "検査", "unrelated english", "200V"]


@pytest.fixture
def backend(tmp_path):
    corpus.set_corpus_dir(make_corpus(tmp_path))
    yield LocalBM25Search()
    corpus.set_corpus_dir(None)


def test_tokenize_bigrams_ascii_and_nfkc():
    assert tokenize("電源要件") == ["電源", "源要", "要件"]
    assert tokenize("２００Ｖ / 30A") == ["200v", "30a"]
    assert tokenize("納期は？ 3") == ["3", "納期", "期は"]
    assert "値" in tokenize("値 です")                    # single-char runs kept as unigrams
    assert tokenize("") == []


def test_chunk_text_sizes():
    body = "\n\n".join(["あ" * 150] * 6)
    chunks = chunk_text(body)
    assert len(chunks) == 3 and all(len(c) <= 400 for c in chunks)
    long = "い" * 1000 + "。" + "う" * 50
    assert all(len(c) <= 400 for c in chunk_text(long))
    assert "".join(chunk_text(long)).replace("\n", "") == long


def test_name_and_hit_shape(backend):
    assert backend.name == "bm25"
    hits = backend.search("電源要件", "kakuu", "sales")
    h = hits[0]
    assert h["doc_id"] == "kakuu/spec-001"
    assert set(h) == {"doc_id", "company", "title", "snippet", "source", "date", "author",
                      "author_role", "access", "score"}
    assert "200V / 30A × 2系統" in h["snippet"] and len(h["snippet"]) <= 600
    assert isinstance(h["score"], float) and h["score"] > 0
    assert [x["score"] for x in hits] == sorted((x["score"] for x in hits), reverse=True)


def test_best_chunk_is_snippet_for_long_doc(backend):
    snip = backend.search("200V", "kakuu", "sales")[0]["snippet"]
    assert "12kW" in snip and not snip.startswith("サーバーラック設置仕様書")   # not the doc head


@pytest.mark.parametrize("company", COMPANIES)
@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("query", QUERIES)
def test_isolation_and_roles(backend, company, role, query):
    hits = backend.search(query, company, role)
    ids = [h["doc_id"] for h in hits]
    assert len(ids) == len(set(ids))                                   # one hit per doc
    for h in hits:
        assert h["company"] == company and h["doc_id"].startswith(company + "/")
        assert h["access"] in ROLE_CAN_SEE[role]


def test_restricted_doc_never_ranked_for_tech(backend):
    assert all(h["doc_id"] != "kakuu/memo-001" for h in backend.search("値引き率 12%", "kakuu", "tech"))
    assert backend.search("値引き率", "kakuu", "manager")[0]["doc_id"] == "kakuu/memo-001"
    assert backend.search("絶縁抵抗計", "kakuu", "sales") == []        # tech-only chat
    assert backend.search("絶縁抵抗計", "kakuu", "tech")[0]["doc_id"] == "kakuu/chat-001"


def test_each_company_gets_its_own_nouki(backend):
    k = backend.search("納期は？", "kakuu", "sales")
    m = backend.search("納期は？", "mihon", "sales")
    assert {h["doc_id"] for h in k} >= {"kakuu/mail-001", "kakuu/min-001"}
    assert [h["doc_id"] for h in m] == ["mihon/mail-001"] and "2027/01/20" in m[0]["snippet"]
    assert not any("2027/01/20" in h["snippet"] for h in k)


def test_source_filter_and_k(backend):
    hits = backend.search("納期", "kakuu", "manager", source="minutes")
    assert [h["doc_id"] for h in hits] == ["kakuu/min-001"]
    assert len(backend.search("納期 検査 電源", "kakuu", "manager", k=1)) == 1
    assert backend.search("納期", "kakuu", "manager", k=0) == []
    assert backend.search("   ", "kakuu", "manager") == []
    assert backend.search("納期", "nope", "manager") == []


def test_recency_word_prefers_newer(backend, monkeypatch):
    # min-001 (11/10, 2027/02/15) vs mail-001 (11/18, 2027/03/01): the boost only applies with a recency word
    plain = backend.search("納期", "kakuu", "sales")
    recent = backend.search("最新の納期", "kakuu", "sales")
    assert {h["doc_id"] for h in plain} == {h["doc_id"] for h in recent}
    s_plain = {h["doc_id"]: h["score"] for h in plain}
    s_recent = {h["doc_id"]: h["score"] for h in backend.search("納期 最新", "kakuu", "sales")}
    assert s_recent["kakuu/mail-001"] / s_plain["kakuu/mail-001"] > s_recent["kakuu/min-001"] / s_plain["kakuu/min-001"]


def test_lazy_per_company_and_reload(backend, tmp_path):
    backend.search("納期", "kakuu", "sales")
    assert set(backend._companies) == {"kakuu"}
    doc = tmp_path / "corpus/kakuu/mail/mail-009.md"
    doc.write_text((tmp_path / "corpus/kakuu/mail/mail-001.md").read_text(encoding="utf-8")
                   .replace("Re: 納期変更のご相談", "追加: 免震架台のご案内") + "\n免震架台を追加します。\n", encoding="utf-8")
    from corpus_helpers import load_build_index
    assert load_build_index().main(["--corpus", str(tmp_path / "corpus")]) == 0
    assert backend.search("免震架台", "kakuu", "sales") == []          # cached until reload
    backend.reload()
    assert backend.search("免震架台", "kakuu", "sales")[0]["doc_id"] == "kakuu/mail-009"


def test_get_backend_bm25(backend, monkeypatch):
    import app.search as search_pkg
    monkeypatch.setattr(search_pkg, "settings", dataclasses.replace(search_pkg.settings, SEARCH_BACKEND="bm25"))
    b = search_pkg.get_backend()
    assert isinstance(b, local_bm25.LocalBM25Search)
    assert all(h["company"] == "mihon" for h in b.search("納期", "mihon", "sales"))
