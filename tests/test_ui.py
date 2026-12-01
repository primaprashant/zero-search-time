import dataclasses
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["SEARCH_BACKEND"] = "stub"   # before importing app: load_dotenv won't override it
os.environ["LLM_MODE"] = "fake"

import pytest  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from app import config  # noqa: E402
from app.ui import data  # noqa: E402

APP = os.path.join(ROOT, "app", "ui", "streamlit_app.py")


@pytest.fixture(autouse=True)
def stub_settings(monkeypatch):
    monkeypatch.setattr(config, "settings", dataclasses.replace(
        config.settings, SEARCH_BACKEND="stub", LLM_MODE="fake", CACHE_MODE="off"))


def html(at: AppTest) -> str:
    return "\n".join(m.value for m in at.markdown)


def run_app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception, at.exception
    return at


def ask(at: AppTest, question: str) -> AppTest:
    at.text_input(key="question").input(question)
    at.button(key="ask").click().run()
    assert not at.exception, at.exception
    return at


def test_renders_without_exceptions():
    at = run_app()
    assert at.selectbox(key="company").value == "kakuu"
    assert at.radio(key="role").value == "sales"
    page = html(at)
    assert 'class="zst-logo"' in page and "社内専用" in page
    assert "fonts.googleapis.com" not in page
    labels = [b.label for b in at.button]
    assert any("架空商事案件の納期は？" in lbl for lbl in labels)
    assert not any(lbl.startswith("納期は？") for lbl in labels)       # mihon/shisaku demos filtered out


def test_kakuu_sales_shows_conflict():
    at = ask(run_app(), "架空商事案件の納期は？")
    page = html(at)
    assert "<del>2027/02/15</del>" in page
    assert "<strong>2027/03/01</strong>" in page
    assert "min-002 · 2026-11-10" in page and "mail-005 · 2026-11-18" in page
    assert 'class="zst-responsehead' in page and "営業権限" in page
    assert "秒で回答" in page and 'class="zst-restricted"' not in page


def test_kakuu_tech_discount_is_restricted():
    at = run_app()
    at.radio(key="role").set_value("tech").run()
    page = html(ask(at, "値引き率は？"))
    assert 'class="zst-restricted"' in page
    assert "12%" not in page


def test_demo_button_sets_role():
    at = run_app()
    at.button(key="demo_Q5").click().run()
    assert at.radio(key="role").value == "tech"
    assert 'class="zst-restricted"' in html(at)


def test_switching_company_clears_answer():
    at = ask(run_app(), "架空商事案件の納期は？")
    assert at.session_state["resp"] is not None
    at.selectbox(key="company").set_value("mihon").run()
    assert at.session_state["resp"] is None
    assert 'class="zst-answer' not in html(at)
    assert any(b.label.startswith("納期は？") for b in at.button)


def test_switching_role_clears_answer():
    at = ask(run_app(), "架空商事案件の納期は？")
    at.radio(key="role").set_value("manager").run()
    assert at.session_state["resp"] is None


def test_english_labels():
    at = run_app()
    at.radio(key="lang").set_value("en").run()
    page = html(ask(at, "架空商事案件の納期は？"))
    assert "Answered in" in page and "Latest" in page


def test_cached_badge(monkeypatch, tmp_path):
    from app.decision import cache
    monkeypatch.setattr(cache, "CACHE_PATH", tmp_path / "answers.json")
    cache.cached_answer("架空商事案件の納期は？", "kakuu", "sales", cache_mode="write")
    monkeypatch.setattr(config, "settings", dataclasses.replace(config.settings, CACHE_MODE="read"))
    page = html(ask(run_app(), "架空商事案件の納期は？"))
    assert 'zst-badge cache">キャッシュ<' in page


def test_highlight_escapes_then_marks():
    out, found = data.highlight("<b>納期</b> は 2027/03/01 & 確定", ["2027/03/01 & 確定", "missing"])
    assert found
    assert out == "&lt;b&gt;納期&lt;/b&gt; は <mark>2027/03/01 &amp; 確定</mark>"
    out, found = data.highlight("abc", ["mark"])
    assert out == "abc" and not found


def test_highlight_ignores_whitespace_differences():
    out, found = data.highlight("件名: 納期\n\n\n本文 <x>", ["件名: 納期\n本文 <x>"])
    assert found and out == "<mark>件名: 納期\n\n\n本文 &lt;x&gt;</mark>"


def test_excerpt_around_quote():
    text = "あ" * 200 + "納期は 2027/03/01" + "い" * 200
    ex = data.excerpt(text, ["納期は 2027/03/01"], context=10)
    assert ex == "…" + "あ" * 10 + "<mark>納期は 2027/03/01</mark>" + "い" * 10 + "…"
    assert data.excerpt(text, ["ない"]) is None


def test_demo_questions_filtered():
    assert {q["id"] for q in data.demo_questions("kakuu")} == {"Q1", "Q2", "Q3", "Q4", "Q5"}
    assert [q["role"] for q in data.demo_questions("mihon")] == ["sales"]


def test_companies_default_first():
    cs = data.companies()
    assert cs[0]["company"] == "kakuu" and cs[0]["name_ja"] == "架空商事"
    assert {c["company"] for c in cs} >= {"kakuu", "mihon", "shisaku"}
