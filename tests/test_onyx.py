"""OnyxSearch mapping tests against a saved v5.1.4 /search response. No network (httpx.MockTransport)."""
import dataclasses
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root
os.environ.setdefault("SEARCH_BACKEND", "stub")

import httpx  # noqa: E402
import pytest  # noqa: E402

import app.search.onyx as onyx_mod  # noqa: E402
from app.search.onyx import SNIPPET_MAX, OnyxSearch, build_tags  # noqa: E402
from app.types import ROLE_CAN_SEE, SearchHit, scope_tag  # noqa: E402

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "onyx_search.json").read_text(encoding="utf-8"))


def _meta(doc_id, title, source, date, author, author_role, access):
    company, stem = doc_id.split("/")
    return {"doc_id": doc_id, "company": company, "title": title, "source": source, "date": date,
            "author": author, "author_role": author_role, "access": access,
            "link": f"https://corpus.local/{doc_id}", "path": f"corpus/{company}/{source}/{stem}.md"}


INDEX = {m["doc_id"]: m for m in [
    _meta("kakuu/mail-005", "Re: 納期変更のご相談", "mail", "2026-11-18T14:05:00+09:00", "山田 太郎", "営業", "all"),
    _meta("kakuu/min-002", "定例会議 議事録（2026/11/10）", "minutes", "2026-11-10T10:00:00+09:00", "佐藤 花子", "営業", "all"),
    _meta("kakuu/spec-002", "架空商事 サーバーラック設置仕様書 v2", "spec", "2026-11-12T09:30:00+09:00", "高橋 健", "技術", "all"),
    _meta("kakuu/memo-001", "【社外秘】架空商事 価格条件メモ", "memo", "2026-11-15T17:00:00+09:00", "伊藤 誠", "管理職", "manager"),
    _meta("mihon/mail-001", "見本工業様 納期のご連絡", "mail", "2026-11-08T11:20:00+09:00", "中村 翔", "営業", "all"),
]}


class FakeOnyx:
    """Records requests; /search/raw is absent (as in v5.1.4) unless raw=True; /admin/search is
    absent unless `admin` (its payload) is given, so the /search mapping tests stay on /search."""

    def __init__(self, payload=FIXTURE, raw=False, admin=None):
        self.payload, self.raw, self.admin, self.requests = payload, raw, admin, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path.endswith("/admin/search"):
            if self.admin is None:
                return httpx.Response(404, json={"detail": "Not Found"})
            return httpx.Response(200, json=self.admin)
        if request.url.path.endswith("/search/raw") and not self.raw:
            return httpx.Response(404, json={"detail": "Not Found"})
        return httpx.Response(200, json=self.payload)

    def bodies(self, path="/api/search"):
        return [json.loads(r.content) for r in self.requests if r.url.path == path]


@pytest.fixture(autouse=True)
def _reset_probe():
    OnyxSearch._path = None
    yield
    OnyxSearch._path = None


def make(fake=None, index=INDEX):
    fake = fake or FakeOnyx()
    client = httpx.Client(base_url="http://onyx.test/api", transport=httpx.MockTransport(fake))
    return OnyxSearch(client=client, index=index), fake


@pytest.mark.parametrize("company", ["kakuu", "mihon", "shisaku"])
@pytest.mark.parametrize("role", ["sales", "tech", "manager"])
def test_request_scope_tags(company, role):
    s, fake = make(FakeOnyx({"results": []}))
    s.search("納期", company, role)
    body = fake.bodies()[-1]
    assert body["query"] == "納期"
    assert body["skip_query_expansion"] is True
    assert {t["tag_key"] for t in body["tags"]} == {"scope"}
    assert {t["tag_value"] for t in body["tags"]} == {scope_tag(company, a) for a in ROLE_CAN_SEE[role]}


@pytest.mark.parametrize("role", ["sales", "tech", "manager"])
def test_request_scope_type_tags_with_source(role):
    s, fake = make(FakeOnyx({"results": []}))
    s.search("納期", "kakuu", role, source="minutes")
    tags = fake.bodies()[-1]["tags"]
    assert {t["tag_key"] for t in tags} == {"scope_type"}          # never mixed with "scope"
    assert {t["tag_value"] for t in tags} == {f"kakuu.{a}.minutes" for a in ROLE_CAN_SEE[role]}


def test_build_tags_sales():
    assert build_tags("kakuu", "sales") == [{"tag_key": "scope", "tag_value": "kakuu.all"},
                                            {"tag_key": "scope", "tag_value": "kakuu.sales"}]


def test_probe_falls_back_to_search_once():
    s, fake = make()
    s.search("納期", "kakuu", "sales")
    s.search("電源要件", "kakuu", "sales")
    paths = [r.url.path for r in fake.requests]
    assert paths == ["/api/admin/search", "/api/search/raw", "/api/search", "/api/search"]
    assert all(r.headers["content-type"] == "application/json" for r in fake.requests)


def test_probe_uses_raw_when_present():
    s, fake = make(FakeOnyx(raw=True))
    assert s.search("納期", "kakuu", "sales")
    s.search("納期", "kakuu", "sales")
    assert [r.url.path for r in fake.requests] == ["/api/admin/search", "/api/search/raw", "/api/search/raw"]


def test_drops_cross_company_forbidden_and_unknown_and_dedupes():
    s, _ = make()
    hits = s.search("納期", "kakuu", "sales")
    assert [h["doc_id"] for h in hits] == ["kakuu/mail-005", "kakuu/min-002", "kakuu/spec-002"]
    # mail-005 appears twice in the response: the first (best-ranked) section wins
    assert hits[0]["snippet"].startswith("鈴木様")


def test_manager_sees_manager_doc_in_rank_order():
    s, _ = make()
    ids = [h["doc_id"] for h in s.search("納期", "kakuu", "manager")]
    assert ids == ["kakuu/mail-005", "kakuu/min-002", "kakuu/memo-001", "kakuu/spec-002"]


def test_tech_never_gets_manager_doc():
    s, _ = make()
    assert "kakuu/memo-001" not in [h["doc_id"] for h in s.search("値引き率", "kakuu", "tech")]


def test_other_company_sees_only_its_docs():
    s, _ = make()
    assert [h["doc_id"] for h in s.search("納期", "mihon", "manager")] == ["mihon/mail-001"]
    assert s.search("納期", "shisaku", "manager") == []


def test_source_filter_is_enforced_locally_too():
    s, _ = make()
    assert [h["doc_id"] for h in s.search("納期", "kakuu", "sales", source="mail")] == ["kakuu/mail-005"]


def test_snippet_truncated():
    s, _ = make()
    spec = next(h for h in s.search("電源要件", "kakuu", "sales") if h["doc_id"] == "kakuu/spec-002")
    raw = next(r["content"] for r in FIXTURE["results"] if r["link"].endswith("spec-002"))
    assert len(raw) > SNIPPET_MAX
    assert spec["snippet"] == raw.strip()[:SNIPPET_MAX]
    assert "200V / 30A × 2系統" in spec["snippet"]


def test_k_cap():
    s, _ = make()
    assert [h["doc_id"] for h in s.search("納期", "kakuu", "manager", k=2)] == ["kakuu/mail-005", "kakuu/min-002"]


def test_searchhit_shape():
    s, _ = make()
    for h in s.search("納期", "kakuu", "manager"):
        assert set(h) == set(SearchHit.__annotations__)
        meta = INDEX[h["doc_id"]]
        assert h["score"] is None
        for f in ("company", "title", "source", "date", "author", "author_role", "access"):
            assert h[f] == meta[f]
        assert isinstance(h["snippet"], str) and 0 < len(h["snippet"]) <= SNIPPET_MAX


def test_file_connector_excerpt_prefix_stripped():
    content = ('Only a short excerpt from this document is shown below. The complete file is available in the '
               'sandbox as "mail-005.md" — prefer the Python code interpreter to read, parse, or analyze it'
               '\n\nExcerpt: 納期を 2027/03/01 に変更')
    payload = {"results": [{"citation_id": 1, "title": "t", "content": content,
                            "link": "https://corpus.local/kakuu/mail-005", "source_type": "file", "updated_at": None}]}
    s, _ = make(FakeOnyx(payload))
    assert s.search("納期", "kakuu", "sales")[0]["snippet"] == "納期を 2027/03/01 に変更"


def test_empty_query_makes_no_call():
    s, fake = make()
    assert s.search("   ", "kakuu", "sales") == []
    assert fake.requests == []


def test_http_error_raises():
    s, _ = make(FakeOnyx())
    OnyxSearch._path = "/search"
    s._client = httpx.Client(base_url="http://onyx.test/api",
                             transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(httpx.HTTPStatusError):
        s.search("納期", "kakuu", "sales")


def test_default_client_uses_settings(monkeypatch):
    fake = dataclasses.replace(onyx_mod.settings, ONYX_API_URL="http://h:3000/api/", ONYX_API_TOKEN="tok",
                               ONYX_SEARCH_PATH="/search")
    monkeypatch.setattr(onyx_mod, "settings", fake)
    s = OnyxSearch()
    assert s.name == "onyx"
    assert str(s._client.base_url) == "http://h:3000/api/"
    assert s._client.headers["Authorization"] == "Bearer tok"
    assert OnyxSearch._path == "/search"        # forced path skips the probe


def test_get_backend_returns_onyx(monkeypatch):
    import app.search as search_pkg
    monkeypatch.setattr(search_pkg, "settings", dataclasses.replace(search_pkg.settings, SEARCH_BACKEND="onyx"))
    assert search_pkg.get_backend().name == "onyx"


def test_index_loaded_from_corpus_when_not_injected(monkeypatch):
    monkeypatch.setattr(onyx_mod, "load_index", lambda: INDEX)
    s, _ = make(index=None)
    assert [h["doc_id"] for h in s.search("納期", "kakuu", "sales")][:1] == ["kakuu/mail-005"]


@pytest.mark.skipif(not hasattr(onyx_mod, "_INDEX"), reason="app.corpus merged; fallback unused")
def test_fallback_helpers(tmp_path, monkeypatch):
    p = tmp_path / "index.json"
    p.write_text(json.dumps(INDEX, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(onyx_mod, "_INDEX", p)
    assert onyx_mod.load_index() == INDEX
    assert onyx_mod.doc_id_from_link("https://corpus.local/kakuu/mail-005") == "kakuu/mail-005"
    assert onyx_mod.doc_id_from_link("https://example.com/x") is None
    assert onyx_mod.doc_id_from_link(None) is None
    assert onyx_mod.allowed(INDEX["kakuu/memo-001"], "kakuu", "manager")
    assert not onyx_mod.allowed(INDEX["kakuu/memo-001"], "kakuu", "sales")
    assert not onyx_mod.allowed(INDEX["mihon/mail-001"], "kakuu", "manager")


# ---------------------------------------------------------------------------- /admin/search (no LLM)
ADMIN = {"documents": [
    {"document_id": "kakuu%2Fmail-005", "chunk_ind": 0, "link": "https://corpus.local/kakuu/mail-005", "blurb": "件名"},
    {"document_id": "mihon%2Fmail-001", "chunk_ind": 0, "link": "https://corpus.local/mihon/mail-001", "blurb": "x"},
    {"document_id": "kakuu%2Fmemo-001", "chunk_ind": 0, "link": "https://corpus.local/kakuu/memo-001", "blurb": "x"},
    {"document_id": "kakuu%2Fmail-005", "chunk_ind": 1, "link": "https://corpus.local/kakuu/mail-005", "blurb": "x"},
    {"document_id": "kakuu%2Fmin-002", "chunk_ind": 2, "link": "https://corpus.local/kakuu/min-002", "blurb": "x"},
]}


@pytest.fixture
def local_chunks(monkeypatch):
    calls = []

    def fake(query, company, results, index):
        calls.append(query)
        return {"kakuu/mail-005": "鈴木様 納期を 2027/03/01 に変更", "kakuu/min-002": "x" * (SNIPPET_MAX + 50)}

    monkeypatch.setattr(onyx_mod, "_best_chunks", fake)
    return calls


def test_admin_search_preferred_when_present(local_chunks):
    s, fake = make(FakeOnyx(admin=ADMIN))
    hits = s.search("納期", "kakuu", "sales")
    s.search("納期", "kakuu", "sales")
    assert [r.url.path for r in fake.requests] == ["/api/admin/search", "/api/admin/search"]
    body = fake.bodies("/api/admin/search")[0]
    assert body == {"query": "納期", "filters": {"tags": build_tags("kakuu", "sales")}}
    assert [h["doc_id"] for h in hits] == ["kakuu/mail-005", "kakuu/min-002"]   # dedupe + isolation + access
    assert hits[0]["snippet"] == "鈴木様 納期を 2027/03/01 に変更"
    assert len(hits[1]["snippet"]) == SNIPPET_MAX
    assert len(local_chunks) == 2                                               # once per search, not per hit


def test_admin_search_source_tags(local_chunks):
    s, fake = make(FakeOnyx(admin=ADMIN))
    s.search("納期", "kakuu", "sales", source="mail")
    tags = fake.bodies("/api/admin/search")[-1]["filters"]["tags"]
    assert {t["tag_key"] for t in tags} == {"scope_type"}


def test_best_chunks_reads_local_corpus():
    from app import corpus
    index = corpus.load_index()
    if "kakuu/spec-002" not in index:
        pytest.skip("corpus/index.json not built")
    res = [{"link": "https://corpus.local/kakuu/spec-002"}, {"link": "https://corpus.local/kakuu/mail-001"}]
    best = onyx_mod._best_chunks("電源要件", "kakuu", res, index)
    assert set(best) == {"kakuu/spec-002", "kakuu/mail-001"}
    assert "200V" in best["kakuu/spec-002"]
