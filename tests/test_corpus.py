import pytest

from corpus_helpers import make_corpus

from app import corpus


@pytest.fixture
def basic(tmp_path):
    corpus.set_corpus_dir(make_corpus(tmp_path))
    yield
    corpus.set_corpus_dir(None)


def test_load_index_and_cache(basic):
    idx = corpus.load_index()
    assert len(idx) == 7 and idx["kakuu/memo-001"]["access"] == "manager"
    assert corpus.load_index() is idx                 # cached
    corpus.reload()
    assert corpus.load_index() is not idx and corpus.load_index() == idx


def test_missing_index_raises_clearly(tmp_path):
    corpus.set_corpus_dir(make_corpus(tmp_path, build=False))
    try:
        with pytest.raises(FileNotFoundError, match="build_index"):
            corpus.load_index()
    finally:
        corpus.set_corpus_dir(None)


def test_read_doc_strips_metadata_line(basic):
    body = corpus.read_doc("kakuu/mail-001")
    assert body.startswith("件名: Re: 納期変更のご相談")
    assert "ONYX_METADATA" not in body and "2027/03/01" in body
    with pytest.raises(KeyError):
        corpus.read_doc("kakuu/nope-001")


def test_companies_and_people(basic):
    assert corpus.companies() == [
        {"company": "kakuu", "name_ja": "架空商事", "name_en": "Kakuu Shoji"},
        {"company": "mihon", "name_ja": "見本工業", "name_en": "Mihon Kogyo"},
    ]
    assert [p["name"] for p in corpus.people("kakuu")] == ["山田 太郎", "佐藤 花子"]
    assert [p["name"] for p in corpus.people("mihon")] == ["中村 翔"]
    assert corpus.people("nope") == [] and corpus.people("../kakuu") == []


@pytest.mark.parametrize("role, access, ok", [
    ("sales", "all", True), ("sales", "sales", True), ("sales", "tech", False), ("sales", "manager", False),
    ("tech", "tech", True), ("tech", "sales", False), ("tech", "manager", False),
    ("manager", "manager", True), ("manager", "sales", True), ("manager", "tech", True),
    ("ceo", "all", False),
])
def test_can_access(role, access, ok):
    assert corpus.can_access(role, access) is ok


def test_allowed_needs_same_company_and_access(basic):
    idx = corpus.load_index()
    assert corpus.allowed(idx["kakuu/mail-001"], "kakuu", "sales")
    assert not corpus.allowed(idx["kakuu/mail-001"], "mihon", "manager")     # other company
    assert not corpus.allowed(idx["kakuu/memo-001"], "kakuu", "tech")        # access
    assert corpus.allowed(idx["kakuu/memo-001"], "kakuu", "manager")
    assert not corpus.allowed(None, "kakuu", "manager")
    forged = {**idx["mihon/mail-001"], "company": "kakuu"}                   # doc_id prefix disagrees
    assert not corpus.allowed(forged, "kakuu", "manager")


@pytest.mark.parametrize("link, doc_id", [
    ("https://corpus.local/kakuu/mail-003", "kakuu/mail-003"),
    ("https://corpus.local/kakuu/mail-003/", "kakuu/mail-003"),
    ("https://example.com/kakuu/mail-003", None),
    ("", None), (None, None), ("https://corpus.local/", None),
])
def test_doc_id_from_link(link, doc_id):
    assert corpus.doc_id_from_link(link) == doc_id


def test_onyx_uses_app_corpus():
    from app.search import onyx
    assert onyx.allowed is corpus.allowed and onyx.load_index is corpus.load_index
