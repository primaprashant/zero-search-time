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

try:   # voice/ is optional: without it the UI is text-only
    import voice  # noqa: E402
except ImportError:
    voice = None

ROLES = ["sales", "tech", "manager"]
BACKEND_NAMES = {"stub": "Stub", "bm25": "BM25", "onyx": "Onyx"}

ss = st.session_state
ss.setdefault("lang", "ja")
st.set_page_config(page_title=t("page_title", ss.lang), page_icon=str(render.LOGO_PATH), layout="wide",
                   initial_sidebar_state="collapsed")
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
ss.setdefault("voice_reply", False)   # the current question came from the mic -> speak the answer
ss.setdefault("voice_wav", None)      # (nonce, wav) of the spoken answer
ss.setdefault("voice_error", None)
DRAFT_FN = getattr(decision, "draft_followup", None)


# ---------------------------------------------------------------------------- callbacks
def clear_answer() -> None:
    ss.resp, ss.ctx, ss.error = None, None, None
    ss.drafts = {}
    ss.voice_wav = None


def submit() -> None:
    ss.pending, ss.voice_reply = True, False


def ask_by_voice() -> None:
    """Mic recording -> STT (voice.listen) -> the normal question flow; the answer is then spoken."""
    rec = ss.get("voice_rec")
    ss.voice_error = None
    if rec is None:
        return
    try:
        text = voice.listen(rec.getvalue())
    except voice.VoiceError as e:
        ss.voice_error = t("voice_error", ss.lang, err=e)
        return
    if not text:
        ss.voice_error = t("voice_empty", ss.lang)
        return
    ss.question, ss.pending, ss.voice_reply = text, True, True


def ask_demo(item: dict) -> None:
    if ss.role != item["role"] or ss.company != item["company"]:
        clear_answer()
    ss.company, ss.role, ss.question = item["company"], item["role"], item["question"]
    ss.pending, ss.voice_reply = True, False


# ---------------------------------------------------------------------------- sidebar (system / ops)
with st.sidebar:
    lang = ss.lang
    st.header(t("system", lang))
    s = config.settings
    render.badges([
        (f'{t("backend", lang)}: {BACKEND_NAMES.get(s.SEARCH_BACKEND, s.SEARCH_BACKEND)}', ""),
        (f'{t("llm", lang)}: {s.LLM_MODE}', ""),
        (f'{t("cache_mode", lang)}: {s.CACHE_MODE}', "cache" if s.CACHE_MODE == "read" else ""),
    ])
    if st.button(t("reindex", lang), icon=":material/sync:", help=t("reindex_help", lang),
                 use_container_width=True):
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
        st.caption(t("notice_no_corpus", lang))  # TODO: remove when D merges
    if DRAFT_FN is None:
        st.caption(t("notice_no_draft", lang))   # TODO: remove when C merges

# ---------------------------------------------------------------------------- top bar
with st.container(key="topbar"):
    lang = ss.lang
    c_brand, _, c_company, c_role, c_lang = st.columns([3.4, 0.6, 2.2, 2.6, 1.7], vertical_alignment="bottom")
    with c_brand:
        render.brand(lang)
    c_company.selectbox(t("workspace", lang), COMPANY_IDS, key="company", on_change=clear_answer,
                        format_func=lambda c, lang=lang: data.company_name(c, lang, COMPANIES))
    c_role.radio(t("role", lang), ROLES, key="role", on_change=clear_answer, horizontal=True,
                 format_func=lambda r, lang=lang: role_label(r, lang))
    c_lang.radio(t("ui_lang", lang), list(LANG_LABELS), key="lang", horizontal=True,
                 format_func=lambda code: {"ja": "日本語", "en": "EN"}[code])

lang = ss.lang
company, role = ss.company, ss.role
if ss.ctx is not None and ss.ctx != (company, role):   # belt and braces for clear_answer()
    clear_answer()

# ---------------------------------------------------------------------------- answer (computed before layout)
warning = None
if ss.pending:
    ss.pending = False
    question = (ss.question or "").strip()
    if not question:
        warning = t("empty_question", lang)
    else:
        clear_answer()
        with st.spinner(t("thinking", lang)):
            try:
                ss.resp = cached_answer(question, company, role)
                ss.ctx = (company, role)
                ss.nonce += 1
            except Exception as e:  # noqa: BLE001  (backend not merged, LLM down…)
                ss.error = f"{type(e).__name__}: {e}"
has_answer = ss.resp is not None or ss.error is not None

# ---------------------------------------------------------------------------- hero + question
company_name = data.company_name(company, lang, COMPANIES)
demos = data.demo_questions(company)
placeholder = (("例: " if lang == "ja" else "e.g. ") + demos[0]["question"]) if demos else t("question_ph", lang)
if not has_answer:
    render.hero(lang)

with st.container(key="searchbar"):
    q_col, b_col = st.columns([6, 1.15], vertical_alignment="center", gap="small")
    q_col.text_input(t("question", lang), key="question", placeholder=placeholder,
                     on_change=submit, label_visibility="collapsed")
    b_col.button(t("ask", lang), type="primary", on_click=submit, use_container_width=True, key="ask")

if voice is not None:
    with st.container(key="voicebar"):
        st.audio_input(t("voice_ask", lang), key="voice_rec", sample_rate=16000, on_change=ask_by_voice,
                       help=t("voice_ask_help", lang))
    if ss.voice_error:
        st.warning(ss.voice_error)

render.search_support(lang)
if not has_answer:
    render.kb_strip(company_name, role, lang, data.kb_stats(company, role))
if warning:
    st.warning(warning)

current_q = ss.resp.question if ss.resp is not None else None
if demos:
    demo_area = st.expander(t("try_next", lang), expanded=False) if has_answer else st.container()
    with demo_area:
        if not has_answer:
            render.md(f'<div class="zst-overline zst-demohead">{render.icon("sparkle", 13)}'
                      f'{render.esc(t("try_these", lang))}</div>')
        n_cols = min(len(demos), 5 if has_answer else 3)
        for start in range(0, len(demos), n_cols):
            for col, item in zip(st.columns(n_cols, gap="small"), demos[start:start + n_cols]):
                with col, st.container(key=f'democard_{item.get("id", item["question"])}'):
                    render.md(render.demo_card(item, lang, compact=has_answer,
                                               active=item["question"] == current_q and item["role"] == role))
                    st.button(f'{item["question"]}（{role_label(item["role"], lang)}）', key=f'demo_{item.get("id")}',
                              on_click=ask_demo, args=(item,), use_container_width=True)
elif not has_answer:
    st.caption(t("no_demo_questions", lang))

# ---------------------------------------------------------------------------- answer
if ss.error:
    st.error(t("answer_error", lang, err=ss.error))
elif ss.resp is not None:
    render.response(ss.resp, lang, ss.nonce, DRAFT_FN)

# ---------------------------------------------------------------------------- spoken answer (after the text is on screen)
if voice is not None and ss.resp is not None and ss.voice_reply:
    fresh = ss.voice_wav is None or ss.voice_wav[0] != ss.nonce
    if fresh:
        with st.spinner(t("voice_speaking", lang)):
            try:
                ss.voice_wav = (ss.nonce, voice.speak(ss.resp.card.answer))
            except voice.VoiceError as e:
                ss.voice_reply = False
                st.warning(t("voice_error", lang, err=e))
    if ss.voice_wav is not None and ss.voice_wav[0] == ss.nonce:
        with st.container(key="voiceanswer"):
            st.caption(t("voice_answer", lang))
            st.audio(ss.voice_wav[1], format="audio/wav", autoplay=fresh)
