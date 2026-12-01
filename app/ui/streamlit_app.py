"""「探す時間ゼロ」AI — Streamlit UI.  Run:  streamlit run app/ui/streamlit_app.py

Develop with LLM_MODE=fake SEARCH_BACKEND=stub. The UI calls only app.decision.cache.cached_answer().
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:   # `streamlit run` puts app/ui on sys.path, not the repo root
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

import app.decision as decision  # noqa: E402
from app import config  # noqa: E402
from app.decision.cache import cached_answer  # noqa: E402
from app.ui import data, render  # noqa: E402
from app.ui.labels import LANG_LABELS, role_label, t  # noqa: E402

ROLES = ["sales", "tech", "manager"]
BACKEND_NAMES = {"stub": "Stub", "bm25": "BM25", "onyx": "Onyx"}

ss = st.session_state
ss.setdefault("lang", "ja")
st.set_page_config(page_title=t("page_title", ss.lang), page_icon="🔎", layout="wide")
render.md(render.CSS)

COMPANIES = data.companies()
COMPANY_IDS = [c["company"] for c in COMPANIES]
ss.setdefault("company", data.DEFAULT_COMPANY if data.DEFAULT_COMPANY in COMPANY_IDS else COMPANY_IDS[0])
ss.setdefault("role", "sales")
ss.setdefault("question", "")
ss.setdefault("resp", None)
ss.setdefault("ctx", None)
ss.setdefault("nonce", 0)
ss.setdefault("pending", False)
ss.setdefault("error", None)
DRAFT_FN = getattr(decision, "draft_followup", None)


# ---------------------------------------------------------------------------- callbacks
def clear_answer() -> None:
    ss.resp, ss.ctx, ss.error = None, None, None
    ss.drafts = {}


def submit() -> None:
    ss.pending = True


def ask_demo(item: dict) -> None:
    if ss.role != item["role"] or ss.company != item["company"]:
        clear_answer()
    ss.company, ss.role, ss.question = item["company"], item["role"], item["question"]
    ss.pending = True


# ---------------------------------------------------------------------------- sidebar
with st.sidebar:
    lang = ss.lang
    st.header(t("settings", lang))
    st.selectbox(t("company", lang), COMPANY_IDS, key="company", on_change=clear_answer,
                 format_func=lambda c, lang=lang: data.company_name(c, lang, COMPANIES))
    st.radio(t("role", lang), ROLES, key="role", on_change=clear_answer, horizontal=True,
             format_func=lambda r, lang=lang: role_label(r, lang))
    st.radio(t("ui_lang", lang), list(LANG_LABELS), key="lang", horizontal=True,
             format_func=LANG_LABELS.get)
    s = config.settings
    render.badges([
        (f'{t("backend", lang)}: {BACKEND_NAMES.get(s.SEARCH_BACKEND, s.SEARCH_BACKEND)}', ""),
        (f'{t("llm", lang)}: {s.LLM_MODE}', ""),
        (f'{t("cache_mode", lang)}: {s.CACHE_MODE}', "cache" if s.CACHE_MODE == "read" else ""),
    ])
    if st.button("🔄 " + t("reindex", lang), help=t("reindex_help", lang), use_container_width=True):
        with st.spinner(t("reindex_running", lang)):
            ss.reindex_result = data.reindex()
    res = ss.get("reindex_result")
    if res:
        (st.success if res["ok"] else st.warning)(t("reindex_ok" if res["ok"] else "reindex_failed", lang))
        st.caption(t("reindex_reloaded", lang, what=", ".join(res["reloaded"])) if res["reloaded"]
                   else t("reindex_nothing", lang))
        with st.expander(t("reindex_log", lang)):
            st.code(res["log"] or "-", language=None)
    if not data.has_corpus_module():
        st.caption("ℹ️ " + t("notice_no_corpus", lang))  # TODO: remove when D merges
    if DRAFT_FN is None:
        st.caption("ℹ️ " + t("notice_no_draft", lang))   # TODO: remove when C merges

lang = ss.lang
company, role = ss.company, ss.role
if ss.ctx is not None and ss.ctx != (company, role):   # belt and braces for clear_answer()
    clear_answer()

# ---------------------------------------------------------------------------- header + question
render.md(f'<p class="zst-title">🔎 {render.esc(t("page_title", lang))}'
          f' <span class="zst-badge">{render.esc(data.company_name(company, lang, COMPANIES))}'
          f' · {render.esc(role_label(role, lang))}</span></p>'
          f'<p class="zst-tagline">{render.esc(t("tagline", lang))}</p>')

q_col, b_col = st.columns([6, 1], vertical_alignment="bottom")
q_col.text_input(t("question", lang), key="question", placeholder=t("question_ph", lang),
                 on_change=submit, label_visibility="collapsed")
b_col.button(t("ask", lang), type="primary", on_click=submit, use_container_width=True, key="ask")

demos = data.demo_questions(company)
if demos:
    st.caption(t("demo_questions", lang))
    per_row = min(len(demos), 5)
    for start in range(0, len(demos), per_row):
        row = demos[start:start + per_row]
        for col, item in zip(st.columns(per_row), row):
            col.button(f'{item["question"]}（{role_label(item["role"], lang)}）', key=f'demo_{item.get("id", start)}',
                       help=item.get("id"), on_click=ask_demo, args=(item,), use_container_width=True)
else:
    st.caption(t("no_demo_questions", lang))

# ---------------------------------------------------------------------------- answer
if ss.pending:
    ss.pending = False
    question = (ss.question or "").strip()
    if not question:
        st.warning(t("empty_question", lang))
    else:
        clear_answer()
        with st.spinner(t("thinking", lang)):
            try:
                ss.resp = cached_answer(question, company, role)
                ss.ctx = (company, role)
                ss.nonce += 1
            except Exception as e:  # noqa: BLE001  (backend not merged, LLM down…)
                ss.error = f"{type(e).__name__}: {e}"

st.divider()
if ss.error:
    st.error(t("answer_error", lang, err=ss.error))
elif ss.resp is not None:
    render.response(ss.resp, lang, ss.nonce, DRAFT_FN)
else:
    st.info(t("start_hint", lang))
