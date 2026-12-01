"""Rendering of one AnswerResponse (plan §1.2) as Streamlit elements. HTML is always built from
escaped values (`esc`); only our own tags are unescaped."""
from __future__ import annotations

import html

import streamlit as st

from app.schema import AnswerResponse
from app.ui import data
from app.ui.labels import SOURCE_ICONS, source_label, t

CSS = """
<style>
#MainMenu, footer, [data-testid="stToolbar"] {visibility: hidden;}
.block-container {padding-top: 2.2rem; padding-bottom: 2rem; max-width: 1400px;}
.stButton button * {white-space: normal !important; overflow: visible !important; text-overflow: clip !important;}
.stButton button {min-height: 2.6rem;}
[data-testid="stButtonGroup"] > div {flex-wrap: wrap; overflow-x: visible; row-gap: .4rem;}
[data-testid="stButtonGroup"] button {max-width: 100%; height: auto;}
[data-testid="stButtonGroup"] button * {white-space: normal !important; text-align: left;}
.zst-title {font-size: 1.9rem; font-weight: 800; margin: 0;}
.zst-tagline {color: #5b6472; margin: 0 0 .4rem 0;}
.zst-badges {display: flex; flex-wrap: wrap; gap: .35rem; margin: .2rem 0 .6rem 0;}
.zst-badge {display: inline-block; padding: .15rem .55rem; border-radius: 999px; font-size: .8rem;
  font-weight: 600; background: #eef1f5; color: #1f2937; border: 1px solid #d5dbe3;}
.zst-badge.cache {background: #fff4d6; color: #7a4b00; border-color: #f0c55a;}
.zst-timing {display: flex; align-items: center; gap: .8rem; flex-wrap: wrap; background: #e9f7ef;
  border: 1px solid #9ad3b0; color: #0f5132; border-radius: 10px; padding: .55rem 1rem;
  margin-bottom: .8rem; font-size: 1.15rem;}
.zst-timing b {font-size: 1.45rem;}
.zst-timing .usual {color: #4b5563; text-decoration: line-through; font-size: 1rem;}
.zst-answer {font-size: 1.5rem; line-height: 1.65; font-weight: 600; color: #111827; background: #ffffff;
  border: 1px solid #d5dbe3; border-left: 6px solid #2563eb; border-radius: 10px; padding: .9rem 1.1rem;
  margin-bottom: .9rem;}
.zst-restricted {background: #b91c1c; color: #ffffff; border-radius: 10px; padding: .9rem 1.1rem;
  font-size: 1.35rem; font-weight: 800; margin-bottom: .7rem;}
.zst-restricted + .zst-answer, .zst-answer.restricted {border-left-color: #b91c1c;}
.zst-notfound {background: #fff7e6; color: #7a4b00; border: 2px solid #f0a500; border-radius: 10px;
  padding: .6rem 1rem; font-size: 1.15rem; font-weight: 700; margin-bottom: .7rem;}
.zst-section {font-size: 1.05rem; font-weight: 800; color: #374151; margin: .9rem 0 .35rem 0;
  text-transform: none;}
.zst-conflict {background: #fff1f2; border: 2px solid #e11d48; border-radius: 10px; padding: .7rem 1rem;
  margin-bottom: .5rem;}
.zst-conflict .topic {font-weight: 800; color: #9f1239; margin-bottom: .3rem;}
.zst-conflict .row {display: flex; align-items: center; gap: 1rem; flex-wrap: wrap;}
.zst-conflict .old del {color: #6b7280; font-size: 1.35rem; text-decoration-thickness: 3px;
  text-decoration-color: #e11d48;}
.zst-conflict .new strong {color: #065f46; font-size: 1.6rem;}
.zst-conflict .arrow {font-size: 1.6rem; color: #9f1239; font-weight: 800;}
.zst-conflict .meta {display: block; font-size: .85rem; color: #4b5563;}
.zst-list {margin: 0; padding-left: 1.2rem; font-size: 1.05rem; line-height: 1.6;}
.zst-meta {color: #4b5563; font-size: .85rem; white-space: nowrap;}
.zst-caution {background: #fffbeb; border-left: 5px solid #f59e0b; padding: .45rem .8rem; margin: .25rem 0;
  border-radius: 6px; font-size: 1.02rem;}
.zst-ask {background: #eff6ff; border: 2px solid #2563eb; border-radius: 10px; padding: .7rem 1rem;
  margin-bottom: .8rem;}
.zst-ask .name {font-size: 1.35rem; font-weight: 800; color: #1e3a8a;}
.zst-ask .role {font-weight: 600; color: #1e40af; margin-left: .4rem;}
.zst-ask .reason {margin-top: .2rem; color: #1f2937;}
.zst-th {font-weight: 700; color: #4b5563; font-size: .85rem; border-bottom: 1px solid #d5dbe3;}
.zst-td {font-size: 1.02rem; padding-top: .35rem;}
.zst-doc {white-space: pre-wrap; font-size: .95rem; line-height: 1.7; max-height: 420px; overflow-y: auto;
  background: #fafafa; border: 1px solid #e5e7eb; border-radius: 8px; padding: .7rem .9rem;}
.zst-excerpt {white-space: pre-wrap; font-size: 1.05rem; line-height: 1.7; border-left: 5px solid #facc15;
  background: #fffbea; padding: .5rem .8rem; margin-bottom: .6rem; border-radius: 6px;}
.zst-excerpt mark, .zst-doc mark {background: #fde047; color: #111827; padding: 0 .1rem; font-weight: 700;}
.zst-trail {margin: 0; padding-left: 0; list-style: none; font-size: .95rem;}
.zst-trail li {display: flex; justify-content: space-between; gap: .6rem; padding: .25rem 0;
  border-bottom: 1px dashed #e5e7eb;}
.zst-trail .ms {color: #4b5563; white-space: nowrap; font-variant-numeric: tabular-nums;}
</style>
"""


def esc(x) -> str:
    return html.escape(str(x if x is not None else ""))


def short_id(doc_id: str) -> str:
    return doc_id.split("/", 1)[-1]


def short_date(d: str | None) -> str:
    return (d or "")[:10]


def md(body: str) -> None:
    st.markdown(body, unsafe_allow_html=True)


def section(title: str) -> None:
    md(f'<div class="zst-section">{esc(title)}</div>')


def doc_ref(doc_id: str, date: str | None, resp: AnswerResponse, lang: str) -> str:
    """'議事録 min-002 · 2026-11-10' (escaped)."""
    meta = data.doc_meta(doc_id, resp.hits)
    src = source_label(meta.get("source"), lang)
    parts = [p for p in (f"{src} {short_id(doc_id)}".strip(), short_date(date or meta.get("date"))) if p]
    return esc(" · ".join(parts))


# ---------------------------------------------------------------------------- header / timing
def badges(items: list[tuple[str, str]]) -> None:
    md('<div class="zst-badges">' + "".join(
        f'<span class="zst-badge {esc(cls)}">{esc(text)}</span>' for text, cls in items) + "</div>")


def timing(resp: AnswerResponse, lang: str) -> None:
    cache = f'<span class="zst-badge cache">{esc(t("cached", lang))}</span>' if resp.cached else ""
    md(f'<div class="zst-timing">⏱ <b>{esc(t("elapsed", lang, s=resp.elapsed_s))}</b>'
       f'<span class="usual">{esc(t("usual", lang))}</span>{cache}</div>')


# ---------------------------------------------------------------------------- card (E2)
def answer_block(resp: AnswerResponse, lang: str) -> None:
    card = resp.card
    if card.restricted:
        md(f'<div class="zst-restricted">🔒 {esc(t("restricted_title", lang))}</div>')
    elif not card.found:
        md(f'<div class="zst-notfound">🔎 {esc(t("not_found_title", lang))}</div>')
    cls = "zst-answer restricted" if card.restricted else "zst-answer"
    md(f'<div class="{cls}">{esc(card.answer)}</div>')


def conflicts(resp: AnswerResponse, lang: str) -> None:
    if not resp.card.conflicts:
        return
    section("⚠️ " + t("conflicts", lang))
    for c in resp.card.conflicts:
        md(f'<div class="zst-conflict"><div class="topic">{esc(c.topic)}</div><div class="row">'
           f'<div class="old"><del>{esc(c.older.value)}</del>'
           f'<span class="meta">{esc(t("older", lang))}: {doc_ref(c.older.doc_id, c.older.date, resp, lang)}</span></div>'
           f'<div class="arrow">→</div>'
           f'<div class="new"><strong>{esc(c.newer.value)}</strong>'
           f'<span class="meta">{esc(t("newer", lang))}: {doc_ref(c.newer.doc_id, c.newer.date, resp, lang)}</span></div>'
           f'</div></div>')


def decisions(resp: AnswerResponse, lang: str) -> None:
    if not resp.card.decisions:
        return
    section("✅ " + t("decisions", lang))
    md('<ul class="zst-list">' + "".join(
        f'<li>{esc(d.text)} <span class="zst-meta">（{doc_ref(d.doc_id, d.date, resp, lang)}）</span></li>'
        for d in resp.card.decisions) + "</ul>")


def cautions(resp: AnswerResponse, lang: str) -> None:
    if not resp.card.cautions:
        return
    section("⚠️ " + t("cautions", lang))
    md("".join(f'<div class="zst-caution">{esc(c)}</div>' for c in resp.card.cautions))


def next_actions(resp: AnswerResponse, lang: str, nonce: int, draft_fn) -> None:
    """Table (action / owner / due) + a draft-email button per row when `draft_fn` exists."""
    actions = resp.card.next_actions
    if not actions:
        return
    section("➡️ " + t("next_actions", lang))
    widths = [4, 2, 2, 3] if draft_fn else [5, 2, 2]
    head = st.columns(widths, vertical_alignment="bottom")
    for col, key in zip(head, ("col_action", "col_owner", "col_due")):
        col.markdown(f'<div class="zst-th">{esc(t(key, lang))}</div>', unsafe_allow_html=True)
    drafts: dict = st.session_state.setdefault("drafts", {})
    for i, a in enumerate(actions):
        cols = st.columns(widths, vertical_alignment="center")
        cols[0].markdown(f'<div class="zst-td">{esc(a.action)}</div>', unsafe_allow_html=True)
        cols[1].markdown(f'<div class="zst-td">{esc(a.owner or t("unknown", lang))}</div>', unsafe_allow_html=True)
        cols[2].markdown(f'<div class="zst-td">{esc(a.due or t("unknown", lang))}</div>', unsafe_allow_html=True)
        if draft_fn and cols[3].button("✉️ " + t("draft_email", lang), key=f"draft_{nonce}_{i}"):
            try:
                drafts[(nonce, i)] = ("ok", draft_fn(resp, i))
            except Exception as e:  # noqa: BLE001  (LLM down, index error…)
                drafts[(nonce, i)] = ("err", str(e))
        if (nonce, i) in drafts:
            status, text = drafts[(nonce, i)]
            if status == "ok":
                with st.expander(t("draft_title", lang, action=a.action), expanded=True):
                    st.code(text, language=None, wrap_lines=True)
            else:
                st.warning(t("draft_error", lang, err=text))


def ask_who(resp: AnswerResponse, lang: str) -> None:
    a = resp.card.ask_who
    if not a:
        return
    md(f'<div class="zst-ask"><div class="zst-section" style="margin-top:0">🙋 {esc(t("ask_who", lang))}</div>'
       f'<span class="name">{esc(a.name)}</span><span class="role">{esc(a.role)}</span>'
       f'<div class="reason">{esc(a.reason)}</div></div>')


# ---------------------------------------------------------------------------- sources (E3)
def source_ids(resp: AnswerResponse) -> list[str]:
    seen: list[str] = []
    for d in [s.doc_id for s in resp.card.sources] + list(resp.card.related_docs):
        if d not in seen:
            seen.append(d)
    return seen


def chip_label(doc_id: str, resp: AnswerResponse, lang: str) -> str:
    meta = data.doc_meta(doc_id, resp.hits)
    icon = SOURCE_ICONS.get(meta.get("source", ""), "📄")
    bits = [meta.get("title") or short_id(doc_id), source_label(meta.get("source"), lang),
            short_date(meta.get("date"))]
    return f"{icon} " + " · ".join(b for b in bits if b)


def sources(resp: AnswerResponse, lang: str, nonce: int) -> None:
    ids = source_ids(resp)
    section("📎 " + t("sources", lang))
    if not ids:
        st.caption(t("no_sources", lang))
        return
    picked = st.pills(t("source_pick", lang), ids, selection_mode="single", key=f"src_{nonce}",
                      format_func=lambda d: chip_label(d, resp, lang))
    if picked:
        doc_viewer(picked, resp, lang)


def doc_viewer(doc_id: str, resp: AnswerResponse, lang: str) -> None:
    meta = data.doc_meta(doc_id, resp.hits)
    text, full = data.read_doc(doc_id, resp.hits)
    with st.expander(t("viewer_title", lang, title=meta.get("title") or doc_id), expanded=True):
        if text is None:
            st.info(t("doc_missing", lang))
            return
        quotes = [s.quote for s in resp.card.sources if s.doc_id == doc_id]
        body, found = data.highlight(text, quotes)
        if not full:
            st.caption(t("snippet_only", lang))
        elif found:
            md(f'<div class="zst-excerpt">{data.excerpt(text, quotes)}</div>')
        md(f'<div class="zst-doc">{body}</div>')
        if quotes and not found:
            st.caption(t("quote_not_found", lang))


# ---------------------------------------------------------------------------- trail (E4)
def trail(resp: AnswerResponse, lang: str) -> None:
    if not resp.trail:
        return
    section("🧭 " + t("trail", lang))
    rows = []
    for s in resp.trail:
        label = s.label_en if lang == "en" else s.label_ja
        extra = f' · {esc(t("n_results", lang, n=s.n_results))}' if s.n_results is not None else ""
        rows.append(f'<li><span>{s.step}. {esc(label)}{extra}</span>'
                    f'<span class="ms">{esc(t("ms", lang, ms=s.ms))}</span></li>')
    md('<ul class="zst-trail">' + "".join(rows) + "</ul>")


# ---------------------------------------------------------------------------- whole response
def response(resp: AnswerResponse, lang: str, nonce: int, draft_fn) -> None:
    timing(resp, lang)
    left, right = st.columns([3, 2], gap="large")
    with left:
        answer_block(resp, lang)
        conflicts(resp, lang)
        decisions(resp, lang)
        next_actions(resp, lang, nonce, draft_fn)
        cautions(resp, lang)
    with right:
        ask_who(resp, lang)
        sources(resp, lang, nonce)
        trail(resp, lang)
