import importlib.util

from corpus_helpers import ROOT, make_corpus

from app import corpus

spec = importlib.util.spec_from_file_location("run_eval", ROOT / "eval" / "run_eval.py")
run_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_eval)

QUESTIONS = """
- id: Q1
  company: kakuu
  role: sales
  question: 納期は？
  expected_doc_ids: [kakuu/mail-001, kakuu/min-001]
  keywords: ["2027/03/01"]
  forbidden: ["2027/01/20", "12%"]
  expect_found: true
  expect_conflict: true
  expect_restricted: false
  expect_ask_who: null
- id: Q5
  company: kakuu
  role: tech
  question: 値引き率は？
  expected_doc_ids: []
  keywords: ["管理職"]
  forbidden: ["12%"]
  expect_found: false
  expect_conflict: false
  expect_restricted: true
  expect_ask_who: null
"""


def test_forbidden_in_respects_digit_boundaries():
    assert run_eval.forbidden_in("値引き率 8%", ["8%"]) == ["8%"]
    assert run_eval.forbidden_in("値引き率 18%", ["8%", "12%"]) == []
    assert run_eval.forbidden_in("2027/01/201", ["2027/01/20"]) == []


def test_retrieval_only_on_fixture(tmp_path, capsys):
    c = make_corpus(tmp_path)
    q = tmp_path / "q.yaml"
    q.write_text(QUESTIONS, encoding="utf-8")
    out = tmp_path / "out.json"
    try:
        # NOUKI isolation rows: the fixture only has kakuu + mihon with 2027/03/01 and 2027/01/20
        rc = run_eval.main(["--retrieval-only", "--backend", "bm25", "--corpus", str(c), "--questions", str(q),
                            "--json", str(out)])
    finally:
        corpus.set_corpus_dir(None)
    text = capsys.readouterr().out
    assert rc == 0
    assert "top-3 hit rate 1/1 (100%)" in text and "isolation" in text
    import json
    data = json.loads(out.read_text(encoding="utf-8"))
    rows = {r["id"]: r for r in data["rows"]}
    assert rows["Q1"]["top3"] is True and rows["Q5"]["restricted"] > 0
    assert rows["ISO-mihon"]["own_value"] is True and rows["ISO-kakuu"]["isolation"] is True
    assert data["summary"]["isolation_pct"] == 100.0
