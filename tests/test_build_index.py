import json

import pytest

from corpus_helpers import load_build_index, make_corpus

bi = load_build_index()


def _rewrite_header(path, **changes):
    first, rest = path.read_text(encoding="utf-8").split("\n", 1)
    meta = json.loads(first.removeprefix("<!-- ONYX_METADATA=").removesuffix(" -->"))
    meta.update(changes)
    for k, v in changes.items():
        if v is None:
            meta.pop(k)
    path.write_text(f"<!-- ONYX_METADATA={json.dumps(meta, ensure_ascii=False)} -->\n{rest}", encoding="utf-8")


def _errors(corpus):
    with pytest.raises(bi.CorpusError) as e:
        bi.build_index(corpus)
    return "\n".join(e.value.errors)


def test_builds_index_with_derived_fields(tmp_path):
    corpus = make_corpus(tmp_path, build=False)
    index = bi.build_index(corpus)
    assert len(index) == 7
    m = index["kakuu/mail-001"]
    assert m == {
        "doc_id": "kakuu/mail-001", "company": "kakuu", "title": "Re: 納期変更のご相談", "source": "mail",
        "date": "2026-11-18T14:05:00+09:00", "author": "山田 太郎", "author_role": "顧客", "access": "all",
        "link": "https://corpus.local/kakuu/mail-001", "path": "corpus/kakuu/mail/mail-001.md",
    }
    assert index["kakuu/spec-001"]["source"] == "spec"          # folder "specs" -> doc_type "spec"
    assert index["mihon/memo-001"]["access"] == "manager"
    assert list(index) == sorted(index)


def test_main_writes_and_check_does_not(tmp_path, capsys):
    corpus = make_corpus(tmp_path, build=False)
    assert bi.main(["--corpus", str(corpus), "--check"]) == 0
    assert not (corpus / "index.json").exists()
    out = tmp_path / "out.json"
    assert bi.main(["--corpus", str(corpus), "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert set(data) == set(bi.build_index(corpus))
    assert "kakuu 5, mihon 2" in capsys.readouterr().out


def test_real_corpus_is_valid():
    """B's corpus (if present) must always pass."""
    if not (bi.ROOT / "corpus").is_dir():
        pytest.skip("no corpus/ in this checkout")
    index = bi.build_index(bi.ROOT / "corpus")
    assert {m["company"] for m in index.values()} >= {"kakuu"}


@pytest.mark.parametrize("change, expected", [
    ({"access": "public"}, "unknown access 'public'"),
    ({"doc_type": "fax"}, "unknown doc_type 'fax'"),
    ({"doc_type": "memo"}, "doesn't match folder 'mail'"),
    ({"author_role": "社長"}, "unknown author_role '社長'"),
    ({"title": None}, "missing title"),
    ({"primary_owners": []}, "primary_owners"),
    ({"doc_updated_at": "2026/11/18"}, "not ISO 8601"),
    ({"doc_updated_at": "2026-11-18T14:05:00"}, "with a timezone"),
])
def test_rejects_bad_header_fields(tmp_path, change, expected):
    corpus = make_corpus(tmp_path, build=False)
    _rewrite_header(corpus / "kakuu/mail/mail-001.md", **change)
    errs = _errors(corpus)
    assert "kakuu/mail/mail-001.md" in errs and expected in errs


def test_rejects_missing_and_broken_header(tmp_path):
    corpus = make_corpus(tmp_path, build=False)
    (corpus / "kakuu/mail/mail-002.md").write_text("件名: ヘッダーなし\n本文\n", encoding="utf-8")
    (corpus / "kakuu/mail/mail-003.md").write_text('<!-- ONYX_METADATA={"title": "x", -->\n本文\n', encoding="utf-8")
    p = corpus / "kakuu/mail/mail-004.md"
    p.write_text('<!-- ONYX_METADATA={"title": "x",\n "access": "all"} -->\n', encoding="utf-8")  # two lines
    errs = _errors(corpus)
    assert "mail-002.md: line 1 is not" in errs
    assert "mail-003.md: line 1 is not" in errs or "mail-003.md: ONYX_METADATA is not valid JSON" in errs
    assert "mail-004.md: line 1 is not" in errs


def test_reports_every_error_not_just_the_first(tmp_path):
    corpus = make_corpus(tmp_path, build=False)
    _rewrite_header(corpus / "kakuu/mail/mail-001.md", access="nobody")
    _rewrite_header(corpus / "mihon/mail/mail-001.md", doc_type="chat")
    errs = _errors(corpus)
    assert "kakuu/mail/mail-001.md" in errs and "mihon/mail/mail-001.md" in errs


def test_rejects_duplicate_doc_id(tmp_path):
    corpus = make_corpus(tmp_path, build=False)
    src = corpus / "kakuu/mail/mail-001.md"
    dup = corpus / "kakuu/memo/mail-001.md"
    dup.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    _rewrite_header(dup, doc_type="memo")
    assert "duplicate doc_id kakuu/mail-001" in _errors(corpus)


def test_same_stem_in_two_companies_is_fine(tmp_path):
    corpus = make_corpus(tmp_path, build=False)
    index = bi.build_index(corpus)
    assert "kakuu/memo-001" in index and "mihon/memo-001" in index


@pytest.mark.parametrize("missing", ["company.json", "people.json"])
def test_rejects_company_without_json(tmp_path, missing):
    corpus = make_corpus(tmp_path, build=False)
    (corpus / "mihon" / missing).unlink()
    assert f"mihon/: missing {missing}" in _errors(corpus)


def test_rejects_unknown_folder_and_loose_file(tmp_path):
    corpus = make_corpus(tmp_path, build=False)
    (corpus / "kakuu/misc").mkdir()
    src = (corpus / "kakuu/mail/mail-001.md").read_text(encoding="utf-8")
    (corpus / "kakuu/misc/x-001.md").write_text(src, encoding="utf-8")
    (corpus / "kakuu/loose-001.md").write_text(src, encoding="utf-8")
    errs = _errors(corpus)
    assert "unknown folder 'misc'" in errs
    assert "kakuu/loose-001.md: must live in a type folder" in errs


def test_cli_fails_loudly(tmp_path, capsys):
    corpus = make_corpus(tmp_path, build=False)
    _rewrite_header(corpus / "kakuu/mail/mail-001.md", access="public")
    assert bi.main(["--corpus", str(corpus)]) == 1
    assert "unknown access 'public'" in capsys.readouterr().err
    assert not (corpus / "index.json").exists()
