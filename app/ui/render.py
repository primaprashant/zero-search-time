"""Rendering of one AnswerResponse (plan §1.2) as Streamlit elements. HTML is always built from
escaped values (`esc`); only our own tags are unescaped."""
from __future__ import annotations

import html
import re
from pathlib import Path

import streamlit as st

import voice
from app.schema import AnswerResponse
from app.ui import data
from app.ui.labels import SOURCE_ICONS, role_label, source_label, t

# ---------------------------------------------------------------------------- icons (Lucide-style, 24px grid)
_PATHS = {
    "search":   '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "zap":      '<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>',
    "history":  '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
    "check":    '<circle cx="12" cy="12" r="9"/><path d="m8.5 12.2 2.4 2.4 4.6-5"/>',
    "tasks":    '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="m7 10 1.5 1.5L11 9M7 15.5 8.5 17 11 14.5M14 10h3M14 15.5h3"/>',
    "alert":    '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
    "user":     '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "users":    '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M21.5 20a6.5 6.5 0 0 0-4-6"/>',
    "file":     '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M8 13h8M8 17h5"/>',
    "lock":     '<rect x="4" y="11" width="16" height="10" rx="2.5"/><path d="M8 11V7.5a4 4 0 0 1 8 0V11"/>',
    "compass":  '<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5z"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2.5"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    "quote":    '<path d="M9.5 7H6a2 2 0 0 0-2 2v3a2 2 0 0 0 2 2h3.5v1.5A2.5 2.5 0 0 1 7 18M20 7h-3.5a2 2 0 0 0-2 2v3a2 2 0 0 0 2 2H20v1.5a2.5 2.5 0 0 1-2.5 2.5"/>',
    "shield":   '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="m9 12 2 2 4-4"/>',
    "database": '<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v13c0 1.7 3.6 3 8 3s8-1.3 8-3v-13M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "mic":      '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4M9 22h6"/>',
}
CAP_ICONS = {"conflict": "history", "quote": "quote", "actions": "tasks", "who": "users", "lock": "lock"}


def icon(name: str, size: int = 18, cls: str = "") -> str:
    return (f'<svg class="zi {cls}" aria-hidden="true" focusable="false" width="{size}" height="{size}" '
            f'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round">{_PATHS[name]}</svg>')


LOGO_PATH = Path(__file__).with_name("assets") / "logo-mark.svg"
_LOGO_SVG = LOGO_PATH.read_text(encoding="utf-8")


def logo(size: int = 38) -> str:
    """Inline the local Sakura mark; no external asset or network dependency."""
    return (_LOGO_SVG.replace(' role="img" aria-label="Sakura"', "")
            .replace("<svg ", f'<svg class="zst-logo" aria-hidden="true" focusable="false" '
                              f'width="{size}" height="{size}" ', 1))

# ---------------------------------------------------------------------------- design system
CSS = """
<style>
/* Hallmark · checked: 2026-12-01 · genre: modern-minimal (inferred)
 * built: the project · redesign: polish · v2.0.0 */
/* Hallmark · waive 39b · each transparent button matches its visible demo card · transparent controls keep each whole demo question clickable for pointer and touch input */
:root {
  --ink:#282229; --ink2:#544c55; --ink3:#706872; --line:#e8e2e7; --line2:#d9d1d8;
  --canvas:#faf8fa; --surface:#ffffff; --sunken:#f4f1f4;
  --accent:#b8285e; --accent-ink:#921b47; --accent-soft:#fbeaf1; --accent-border:#d9a9bc;
  --new:#21745a; --new-soft:#eaf5f0; --old:#a12636; --old-soft:#fceef0;
  --warn:#80500b; --warn-soft:#fff7df; --warn-ink:#5c3a07;
  --person:#3f6599; --person-soft:#ebf0f8; --neutral-soft:#eef0f4;
  --on-accent:#ffffff; --control-active:#f6f2f5; --track-old:#d5d9e2; --track-border:#c3c9d5;
  --cache-bg:#fff3d6; --cache-ink:#8a5a00; --quote-bg:#fffbea; --quote-ink:#3b3100; --mark:#ffe066;
  --old-strike:#b9757e; --person-border:#cdd9e9; --control-border:#8d828c;
  --font-ui:-apple-system, BlinkMacSystemFont, "Hiragino Kaku Gothic ProN", "Hiragino Sans",
    "Yu Gothic UI", "Yu Gothic", Meiryo, "Noto Sans JP", "Segoe UI", sans-serif;
  --r-lg:10px; --r-md:8px; --r-sm:6px;
}
#MainMenu, footer, [data-testid="stMainMenu"], [data-testid="stToolbarActions"], [data-testid="stDecoration"],
[data-testid="stAppDeployButton"], [data-testid="stStatusWidget"] {display:none !important;}
html, body {overflow-x:clip;}
[data-testid="stHeader"] {background:transparent;}
[data-testid="stAppViewContainer"] {background:var(--canvas);}
.block-container {padding:1.25rem 2rem 4rem; max-width:1280px;}
[data-testid="InputInstructions"] {display:none;}
.zi {flex:none; vertical-align:-3px;}
.stApp, .stApp input, .stApp button, .stApp textarea, .stApp select {font-family:var(--font-ui);}
.stApp {color:var(--ink); -webkit-font-smoothing:antialiased; line-height:1.6; line-break:strict;}
.stApp p, .stApp li {line-height:1.7;}
.stApp button, .stApp input, .stApp [role="radiogroup"], .stApp [data-baseweb="select"] > div {
  -webkit-tap-highlight-color:transparent;
}
.stApp :focus-visible {outline:3px solid var(--accent) !important; outline-offset:3px;}
.stApp button:active {border-color:var(--accent-ink);}
.stApp button:disabled {cursor:not-allowed;}
.stApp input {caret-color:var(--accent);}
.stApp ::selection {background:var(--accent-soft); color:var(--ink);}
.zst-logo {display:block; flex:none;}
.nobr {white-space:nowrap;}
.num, .zst-cardhead .count, .zst-status {font-variant-numeric:tabular-nums; font-feature-settings:"tnum";}

/* ---------- spinners float, so the page never shifts while an answer is computed ---------- */
.stMain [data-testid="stElementContainer"]:has(> [data-testid="stSpinner"]),
.stMain [data-testid="stElementContainer"]:has(> .stSpinner) {position:fixed !important; top:14px; left:50%;
  transform:translateX(-50%); z-index:1000; width:auto !important; margin:0 !important; pointer-events:none;}
.stMain [data-testid="stSpinner"] {background:var(--surface); border:1px solid var(--line2);
  border-radius:var(--r-md); padding:.45rem 1rem; box-shadow:none; color:var(--ink2); font-weight:600;
  font-size:.88rem; white-space:nowrap;}
[data-stale="true"] {opacity:1 !important; transition:none !important;}

/* ---------- top bar ---------- */
.st-key-topbar {padding:.15rem 0 1.25rem; border-bottom:1px solid var(--line);}
.zst-brand {display:flex; align-items:center; gap:.75rem; height:100%; min-height:48px;}
.zst-brand .name {font-weight:700; font-size:1.13rem; line-height:1.4; white-space:nowrap;}
.zst-brand .sub {display:flex; align-items:center; gap:.3rem; font-size:.75rem; color:var(--ink2); line-height:1.5;}
.zst-brand .sub .zi {color:var(--ink3);}
.st-key-topbar [data-testid="stWidgetLabel"] p {font-size:.75rem; font-weight:600; color:var(--ink2);}
.st-key-topbar [data-testid="stSelectbox"] [role="group"] {background:var(--surface); border:1px solid var(--control-border);
  border-radius:var(--r-md); box-shadow:none; min-height:44px;}
.st-key-topbar [data-testid="stSelectbox"] input {font-weight:600;}
.st-key-topbar [role="radiogroup"] {background:var(--sunken); padding:4px; border-radius:var(--r-md); gap:2px;
  flex-wrap:nowrap; width:max-content; min-height:44px;}
.st-key-topbar label[data-testid="stRadioOption"] {margin:0; padding:8px 12px; min-height:36px; border-radius:var(--r-sm);
  border:1px solid var(--sunken); cursor:pointer; transition:background .14s, color .14s;}
.st-key-topbar label[data-testid="stRadioOption"] > div > div:first-child {display:none;}
.st-key-topbar label[data-testid="stRadioOption"] p {font-size:.88rem; font-weight:600; color:var(--ink2); white-space:nowrap;}
.st-key-topbar label[data-testid="stRadioOption"][data-selected="true"] {background:var(--surface);
  border-color:var(--line2);}
.st-key-topbar label[data-testid="stRadioOption"][data-selected="true"] p {color:var(--accent-ink);}
.st-key-topbar label[data-testid="stRadioOption"]:not([data-selected="true"]):hover {background:var(--control-active);}

/* ---------- introduction ---------- */
.zst-hero {max-width:900px; margin:1.5rem auto 1rem; text-align:left;}
.zst-hero h1 {font-size:1.75rem; line-height:1.45; font-weight:700; margin:0 0 .5rem; padding:0;
  color:var(--ink); overflow-wrap:break-word; min-width:0; text-wrap:balance;}
.zst-hero p.lead {font-size:1rem; line-height:1.8; color:var(--ink2); margin:0; max-width:65ch;
  text-wrap:pretty; overflow-wrap:break-word;}

/* ---------- search bar ---------- */
.st-key-searchbar {max-width:900px; margin:0 auto; background:transparent; border:none; border-radius:var(--r-md);
  padding:0; box-shadow:none;}
.st-key-searchbar [data-testid="stTextInputRootElement"], .st-key-searchbar [data-baseweb="input"],
.st-key-searchbar [data-baseweb="base-input"] {border:none !important; background:transparent !important; box-shadow:none !important;}
.st-key-searchbar input {font-size:1rem; height:48px; padding-left:40px; color:var(--ink); background:
  url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='22' height='22' viewBox='0 0 24 24' fill='none' stroke='%23706872' stroke-width='2' stroke-linecap='round'%3E%3Ccircle cx='11' cy='11' r='7'/%3E%3Cpath d='m20 20-3.5-3.5'/%3E%3C/svg%3E")
  no-repeat 6px center !important; background-color:var(--surface) !important; border-radius:var(--r-sm);
  border:1px solid var(--control-border);}
.st-key-searchbar input::placeholder {color:var(--ink3); opacity:1;}
.st-key-searchbar button[kind="primary"], .st-key-searchbar [data-testid="stBaseButton-primary"] {
  min-height:48px; border-radius:var(--r-sm); border:1px solid var(--accent); font-weight:700; font-size:1rem;
  background:var(--accent); box-shadow:none; transition:background .14s, border-color .14s;}
.st-key-searchbar [data-testid="stBaseButton-primary"]:hover {border-color:var(--accent-ink); background:var(--accent-ink);}
.st-key-searchbar [data-testid="stAudioInput"], .st-key-searchbar [data-testid="stAudioInput"] > div:last-child {
  height:48px; min-height:48px; margin:0;}
.st-key-searchbar [data-testid="stAudioInput"] > div:last-child {display:flex; align-items:center; justify-content:center;
  padding:0; border:none; background:transparent;}
.st-key-searchbar [data-testid="stAudioInput"] [data-testid="stElementToolbar"],
.st-key-searchbar [data-testid="stAudioInputWaveSurfer"],
.st-key-searchbar [data-testid="stAudioInput"] div:has(> [data-testid="stAudioInputWaveSurfer"]),
.st-key-searchbar [data-testid="stAudioInputWaveformTimeCode"] {display:none !important;}
.st-key-searchbar [data-testid="stAudioInput"] div:has(> [data-testid="stAudioInputActionButton"]) {
  width:44px; height:44px; display:grid; place-items:center;}
.st-key-searchbar [data-testid="stAudioInputActionButton"] {width:44px; height:44px; border-radius:var(--r-sm); color:var(--ink2);}
.st-key-searchbar [data-testid="stAudioInputActionButton"] svg {width:20px; height:20px;}
.st-key-searchbar [data-testid="stAudioInputActionButton"]:hover {background:var(--accent-soft); color:var(--accent-ink);}
[class*="st-key-speech_"] {max-width:600px; margin:.35rem 0 .2rem;}
.zst-searchhelp {display:flex; justify-content:flex-start; align-items:center; flex-wrap:wrap; gap:.35rem .8rem;
  max-width:900px; margin:.65rem auto 0; color:var(--ink2); font-size:.78rem;}
.zst-searchhelp span {display:inline-flex; align-items:center; gap:.3rem;}
.zst-searchhelp .zi {color:var(--ink3);}

/* ---------- knowledge base summary ---------- */
.zst-kb {display:flex; justify-content:flex-start; flex-wrap:wrap; gap:.45rem 1rem; margin:1rem auto 0;
  max-width:900px; padding:.65rem .8rem; font-size:.84rem; color:var(--ink2);
  background:var(--surface); border:1px solid var(--line); border-radius:var(--r-md);}
.zst-kb .item {display:inline-flex; align-items:center; gap:.35rem;}
.zst-kb .item b, .zst-kb .item.strong {color:var(--ink); font-weight:600;}

/* ---------- demo cards ---------- */
.stApp .zst-demohead {margin:1.75rem 0 .65rem; padding:0; font-size:1.125rem; font-weight:700; line-height:1.5;
  color:var(--ink); text-wrap:balance;}
[class*="st-key-democard_"] {position:relative; height:100%;}
[class*="st-key-democard_"] [data-testid="stElementContainer"]:has(.stButton) {position:absolute; inset:0; z-index:0; margin:0;}
[class*="st-key-democard_"] .stButton, [class*="st-key-democard_"] .stButton > div,
[class*="st-key-democard_"] .stButton button {width:100%; height:100%;}
[class*="st-key-democard_"] .stButton button {opacity:0; cursor:pointer;}
.zst-demo {position:relative; z-index:1; pointer-events:none; background:var(--surface); border:1px solid var(--line);
  border-radius:var(--r-md); padding:1rem; height:100%; min-height:140px; display:flex; flex-direction:column; gap:.55rem;
  transition:border-color .14s;}
[class*="st-key-democard_"]:hover .zst-demo {border-color:var(--accent);}
[class*="st-key-democard_"]:focus-within .zst-demo {border-color:var(--accent);
  outline:3px solid var(--accent); outline-offset:3px;}
.zst-demo .cap {display:flex; align-items:center; gap:.45rem; font-size:.78rem; font-weight:600; color:var(--ink2);}
.zst-demo .q {font-size:1rem; font-weight:600; line-height:1.7; color:var(--ink); flex:1;}
.zst-demo .role {font-size:.78rem; color:var(--ink2); display:flex; align-items:center; gap:.3rem;}
.zst-demo.compact {min-height:0; padding:.7rem .85rem; gap:.3rem; background:var(--surface);}
.zst-demo.compact .q {font-size:.88rem; font-weight:600;}
.zst-demo.active {border-color:var(--accent); background:var(--accent-soft);}
.tile {display:inline-flex; align-items:center; flex:none;}
.tile.conflict {color:var(--old);}
.tile.quote {color:var(--accent-ink);}
.tile.actions {color:var(--new);}
.tile.who {color:var(--person);}
.tile.lock {color:var(--ink);}

/* ---------- cards ---------- */
.zst-card, [class*="st-key-zcard_"] {background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg);}
.zst-card {padding:1.25rem 1.35rem;}
[class*="st-key-zcard_"] {padding:1.25rem 1.35rem 1.1rem; gap:.6rem;}
.zst-cardhead {display:flex; align-items:center; gap:.55rem; font-size:.88rem; font-weight:700;
  color:var(--ink); margin-bottom:.9rem;}
[class*="st-key-zcard_"] .zst-cardhead {margin-bottom:0;}
.zst-cardhead .count {margin-left:auto; font-size:.78rem; color:var(--ink2); font-weight:600;
  font-variant-numeric:tabular-nums;}

/* ---------- response summary ---------- */
.zst-kpis {display:grid; grid-template-columns:1.6fr 1fr 1fr 1fr; background:var(--surface); border:1px solid var(--line);
  border-radius:var(--r-lg); margin-top:1.5rem; overflow:hidden;}
.zst-kpi {padding:1rem 1.2rem; position:relative;}
.zst-kpi + .zst-kpi::before {content:""; position:absolute; left:0; top:20%; bottom:20%; width:1px; background:var(--line2);}
.zst-kpi .lbl {font-size:.78rem; font-weight:600; color:var(--ink2); display:flex; align-items:center; gap:.4rem;}
.zst-kpi .val {font-size:1.5rem; font-weight:700; line-height:1.3; margin:.3rem 0 .15rem;}
.zst-kpi .val small {font-size:.9rem; font-weight:600; color:var(--ink2); margin-left:.2rem;}
.zst-kpi .hint {font-size:.82rem; color:var(--ink2);}
.zst-kpi.speed .headline {font-size:1.5rem; font-weight:700; line-height:1.3; margin:.3rem 0 .65rem;}
.zst-bars {display:grid; grid-template-columns:1fr auto; gap:.35rem .8rem; align-items:center; font-size:.8rem;}
.zst-bars .who {color:var(--ink2); font-weight:500;}
.zst-bars .t {font-weight:600; color:var(--ink); white-space:nowrap;}
.zst-badge {display:inline-flex; align-items:center; gap:.3rem; padding:.16rem .6rem; border-radius:999px;
  font-size:.74rem; font-weight:600; background:var(--neutral-soft); color:var(--ink2);}
.zst-badge.cache {background:var(--cache-bg); color:var(--cache-ink);}
.zst-badges {display:flex; flex-wrap:wrap; gap:.35rem; margin:.2rem 0 .6rem 0;}

/* ---------- answer context ---------- */
.zst-responsehead {display:flex; align-items:flex-end; justify-content:space-between; gap:1rem; margin:1.75rem 0 .75rem;}
.zst-responsehead h2 {font-size:1.25rem; line-height:1.65; font-weight:700; margin:0; padding:0;
  overflow-wrap:break-word; min-width:0; text-wrap:balance;}
.zst-context {display:flex; flex-wrap:wrap; justify-content:flex-end; gap:.4rem;}
.zst-context span {display:inline-flex; align-items:center; gap:.3rem; padding:.28rem .6rem; border:1px solid var(--line);
  border-radius:var(--r-sm); background:var(--surface); color:var(--ink2); font-size:.75rem; white-space:nowrap;}

/* ---------- answer ---------- */
.zst-answercard {padding:1.35rem 1.5rem;}
.zst-status {display:inline-flex; align-items:center; gap:.4rem; padding:.28rem .7rem .28rem .55rem; border-radius:999px;
  font-size:.8rem; font-weight:700; font-variant-numeric:tabular-nums;}
.zst-status.ok {background:var(--new-soft); color:var(--new);}
.zst-status.nf {background:var(--warn-soft); color:var(--warn);}
.zst-status.rs {background:var(--old-soft); color:var(--old);}
.zst-answer {font-size:1.25rem; line-height:1.8; font-weight:600; color:var(--ink); margin-top:.9rem;}
.zst-answer .fact {color:var(--ink); font-weight:700; text-decoration:underline; text-decoration-color:var(--accent-border);
  text-decoration-thickness:1px; text-underline-offset:3px;}
.zst-restricted {background:var(--old-soft); color:var(--old); border:1px solid var(--old); border-radius:var(--r-lg);
  padding:1.2rem 1.35rem; display:flex; gap:.8rem; align-items:flex-start; margin-bottom:1rem;}
.zst-restricted .lockring {display:grid; place-items:center; flex:none; margin-top:.2rem;}
.zst-restricted .ttl {font-size:1.1rem; font-weight:700;}
.zst-restricted .body {color:var(--ink2); margin-top:.3rem; line-height:1.75;}

/* ---------- conflict timeline ---------- */
.zst-conflict + .zst-conflict {margin-top:1.2rem; padding-top:1.2rem; border-top:1px solid var(--line);}
.zst-conflict .topic {font-size:1.05rem; font-weight:700; margin-bottom:.9rem;}
.zst-tl {display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); position:relative; padding-top:24px;}
.zst-tl::before {content:""; position:absolute; top:8px; left:8px; right:calc(50% - 8px); height:2px; background:var(--track-old);}
.zst-tl .node {position:relative; padding-right:1rem;}
.zst-tl .node::before {content:""; position:absolute; top:-24px; left:0; width:16px; height:16px; border-radius:50%;
  background:var(--surface); border:3px solid var(--track-border); box-sizing:border-box;}
.zst-tl .node.new::before {border-color:var(--new); background:var(--new);}
.zst-tl .val {font-size:1.35rem; font-weight:700; line-height:1.3; margin:.25rem 0 .3rem;}
.zst-tl .old .val del {color:var(--ink2); text-decoration-thickness:1px; text-decoration-color:var(--old-strike);}
.zst-tl .new .val strong {color:var(--new);}
.zst-tl .tag {display:inline-flex; font-size:.75rem; font-weight:600; padding:.1rem .5rem; border-radius:var(--r-sm);}
.zst-tl .old .tag {background:var(--old-soft); color:var(--old);}
.zst-tl .new .tag {background:var(--new-soft); color:var(--new);}
.zst-meta {color:var(--ink2); font-size:.82rem;}

/* ---------- decisions / cautions ---------- */
.zst-list {list-style:none; margin:0; padding:0;}
.zst-list li {display:flex; gap:.7rem; align-items:flex-start; padding:.7rem 0; font-size:1rem; line-height:1.7;}
.zst-list li + li {border-top:1px solid var(--line);}
.zst-list li .zi {color:var(--new); margin-top:4px;}
.zst-list li .ref {display:block; margin-top:.15rem;}
.zst-caution {display:flex; gap:.65rem; align-items:flex-start; background:var(--warn-soft); color:var(--warn-ink);
  padding:.75rem .9rem; border-radius:var(--r-sm); font-size:.98rem; line-height:1.7;}
.zst-caution + .zst-caution {margin-top:.5rem;}
.zst-caution .zi {color:var(--warn); margin-top:4px;}

/* ---------- next actions ---------- */
[class*="st-key-zact_"] {padding:.55rem 0; border-top:1px solid var(--line);}
.zst-task .act {font-size:1rem; font-weight:600; line-height:1.6;}
.zst-task .meta {display:flex; flex-wrap:wrap; gap:.35rem .9rem; margin-top:.3rem; font-size:.82rem; color:var(--ink2);
  align-items:center;}
.zst-task .meta span {display:inline-flex; align-items:center; gap:.35rem;}
.zst-task .meta .zi {color:var(--ink3);}
[class*="st-key-zact_"] [data-testid="stBaseButton-secondary"] {border-radius:var(--r-md); font-weight:600; font-size:.85rem;
  border:1px solid var(--line2); background:var(--surface); min-height:2.5rem;}
[class*="st-key-zact_"] [data-testid="stBaseButton-secondary"]:hover {border-color:var(--accent); color:var(--accent-ink);}
.av {display:inline-grid; place-items:center; border-radius:50%; font-weight:700; color:var(--on-accent); flex:none;}
.av.s {width:24px; height:24px; font-size:.65rem;}
.av.l {width:48px; height:48px; font-size:1rem;}

/* ---------- recommended contact ---------- */
.zst-ask .person {display:flex; gap:.8rem; align-items:center;}
.zst-ask .name {font-size:1.15rem; font-weight:700;}
.zst-ask .role {display:inline-flex; margin-top:.25rem; font-size:.78rem; font-weight:600; padding:.12rem .55rem;
  border-radius:var(--r-sm); background:var(--person-soft); color:var(--person);}
.zst-ask .reason {margin-top:.8rem; color:var(--ink2); line-height:1.7; font-size:.98rem;}
.zst-ask.primary {border-color:var(--person-border);}

/* ---------- sources ---------- */
[class*="st-key-zcard_sources"] [data-testid="stWidgetLabel"] p {font-size:.82rem; color:var(--ink2);}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] > div {flex-direction:column; flex-wrap:nowrap; gap:.45rem; width:100%;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button {width:100%; max-width:100%; justify-content:flex-start;
  height:auto; min-height:3rem; padding:.6rem .85rem; border-radius:var(--r-md); border:1px solid var(--line2);
  background:var(--surface); text-align:left; transition:border-color .15s, background .15s;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button * {white-space:normal !important; text-align:left;
  font-weight:600; font-size:.92rem;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button:hover {border-color:var(--accent); background:var(--canvas);}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button > div,
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button > div > span {justify-content:flex-start; width:100%;
  gap:.6rem; align-items:center;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button[aria-checked="true"] {background:var(--accent-soft);
  border-color:var(--accent); color:var(--accent-ink);}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] [data-testid="stIconMaterial"] {color:var(--ink3); font-size:1.2rem;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button[aria-checked="true"] [data-testid="stIconMaterial"] {
  color:var(--accent-ink);}
.zst-viewer-h {display:flex; align-items:center; gap:.6rem; margin-top:.4rem;}
.zst-viewer-h .ttl {font-weight:700; font-size:1rem; line-height:1.4;}
.zst-sub {font-size:.78rem; font-weight:600; color:var(--ink2); margin:.4rem 0; display:flex; align-items:center; gap:.4rem;}
.zst-excerpt {white-space:pre-wrap; font-size:1rem; line-height:1.75; background:var(--quote-bg); color:var(--quote-ink);
  padding:.85rem 1rem; border-radius:var(--r-md);}
.zst-doc {white-space:pre-wrap; font-size:.9rem; line-height:1.75; max-height:380px; overflow-y:auto; color:var(--ink2);
  background:var(--sunken); border-radius:var(--r-md); padding:.9rem 1rem;}
.zst-excerpt mark, .zst-doc mark {background:var(--mark); color:var(--ink); padding:.05rem .15rem; border-radius:3px;
  font-weight:700;}

/* ---------- trail ---------- */
.zst-trail {list-style:none; margin:0; padding:0; position:relative;}
.zst-trail li {display:grid; grid-template-columns:28px 1fr auto; gap:.7rem; align-items:start; padding:.45rem 0;
  position:relative; font-size:.93rem; line-height:1.5;}
.zst-trail li:not(:last-child)::after {content:""; position:absolute; left:13px; top:2.05rem; bottom:-.45rem; width:2px;
  background:var(--line2);}
.zst-trail .step {width:28px; height:28px; border-radius:50%; background:var(--sunken); color:var(--ink2);
  display:grid; place-items:center; font-size:.78rem; font-weight:700;}
.zst-trail li:last-child .step {background:var(--accent); color:var(--on-accent);}
.zst-trail .lbl {padding-top:.18rem; color:var(--ink); font-weight:500;}
.zst-trail .lbl small {display:block; color:var(--ink2); font-size:.8rem;}
.zst-trail .ms {padding-top:.2rem; color:var(--ink2); white-space:nowrap; font-variant-numeric:tabular-nums; font-size:.82rem;}

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] {border-right:1px solid var(--line);}
[data-testid="stSidebar"] h2 {font-size:.85rem; color:var(--ink2);}

/* ---------- controls / empty / spinner ---------- */
[data-testid="stBaseButton-secondary"] {min-height:44px; border-color:var(--line2);}
[data-testid="stBaseButton-secondary"]:hover {border-color:var(--accent-border); color:var(--accent-ink);}
[data-testid="stSpinner"] {justify-content:center; padding:1.4rem 0; color:var(--ink2); font-weight:600;}
[data-testid="stAlert"] {border-radius:var(--r-md); line-height:1.7;}

@media (max-width:1100px) {
  .zst-kpis {grid-template-columns:1fr 1fr;}
  .zst-kpi:nth-child(3), .zst-kpi:nth-child(4) {border-top:1px solid var(--line);}
}
@media (max-width:800px) {
  .block-container {padding:1rem 1.25rem 3rem;}
  .st-key-topbar [data-testid="stHorizontalBlock"] {display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr);
    gap:.65rem .8rem;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {width:auto !important; min-width:0;
    flex:none !important;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) {grid-column:1; grid-row:1;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) {display:none;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) {grid-column:1; grid-row:2;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(4) {grid-column:2; grid-row:2;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(5) {grid-column:2; grid-row:1;
    align-self:center; justify-self:end;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(5) [data-testid="stWidgetLabel"] {
    display:none;}
  .st-key-topbar [role="radiogroup"] {max-width:100%;}
  .zst-brand {padding-left:1.5rem;}
  .zst-hero {margin:1.25rem auto 1rem;}
  .zst-responsehead {align-items:flex-start; flex-direction:column; margin-top:1.5rem;}
  .zst-context {justify-content:flex-start;}
  .stApp .zst-demohead {margin-top:1.5rem;}
}
@media (max-width:600px) {
  .block-container {padding:.75rem 1rem 2.5rem;}
  .st-key-topbar {padding-bottom:1rem;}
  .zst-brand {min-height:44px;}
  .zst-brand .name {font-size:1.04rem;}
  .zst-hero {margin-top:1.25rem;}
  .zst-hero h1 {font-size:1.5rem; line-height:1.5;}
  .zst-hero p.lead {font-size:.94rem; line-height:1.8;}
  .st-key-searchbar [data-testid="stHorizontalBlock"] {display:grid; grid-template-columns:52px minmax(0,1fr); gap:.4rem;}
  .st-key-searchbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {width:auto !important; min-width:0;
    flex:none !important;}
  .st-key-searchbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) {grid-column:1 / -1;}
  .st-key-searchbar input, .st-key-searchbar [data-testid="stBaseButton-primary"] {min-height:48px; height:48px;}
  .st-key-searchbar [data-testid="stAudioInput"], .st-key-searchbar [data-testid="stAudioInput"] > div:last-child {
    height:48px; min-height:48px;}
  .zst-searchhelp {justify-content:flex-start; padding:0 .25rem;}
  .zst-kb {justify-content:flex-start;}
  .zst-kpis {grid-template-columns:1fr;}
  .zst-kpi + .zst-kpi::before {left:1rem; right:1rem; top:0; bottom:auto; width:auto; height:1px;}
  .zst-kpi:nth-child(2) {border-top:1px solid var(--line);}
  .zst-card, [class*="st-key-zcard_"] {padding:1.05rem;}
  .zst-answer {font-size:1.18rem; line-height:1.85;}
  .zst-tl {grid-template-columns:1fr; gap:1rem; padding-top:0;}
  .zst-tl::before, .zst-tl .node::before {display:none;}
  .zst-tl .node {padding:0 0 .8rem; border-bottom:1px solid var(--line);}
  .zst-tl .node.new {padding-bottom:0; border-bottom:0;}
  .zst-restricted {padding:1.2rem;}
  .zst-chathead {align-items:flex-start; flex-wrap:wrap;}
  .zst-chathead .model {width:100%; margin-left:1.7rem;}
}
@media (max-width:520px) {
  .st-key-topbar [data-testid="stHorizontalBlock"] {grid-template-columns:minmax(0,1fr) auto;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) {grid-column:1 / -1;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(4) {grid-column:1 / -1; grid-row:3;}
  .st-key-topbar [role="radiogroup"] {width:100%; justify-content:space-between;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(5) [role="radiogroup"] {
    width:max-content;}
  .st-key-topbar label[data-testid="stRadioOption"] {padding-left:12px; padding-right:12px;}
  .zst-brand {gap:.55rem; padding-left:1.25rem;}
  .zst-brand .sub {font-size:.65rem;}
}
@media (max-width:380px) {
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) {grid-column:1 / -1;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) {grid-row:3;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(4) {grid-row:4;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(5) {grid-column:1 / -1; grid-row:2;}
}
@media (prefers-reduced-motion:reduce) {
  *, *::before, *::after {scroll-behavior:auto !important; animation-duration:.01ms !important;
    animation-iteration-count:1 !important; transition-duration:.01ms !important;}
}
@media (prefers-contrast:more) {
  :root {--line:#b9afb8; --line2:#8d828c; --ink3:#544c55;}
}

/* ---------- follow-up chat ---------- */
.st-key-zchat {background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg);
  padding:1.1rem 1.25rem 1rem; margin-top:1.5rem; gap:.6rem;}
.zst-chathead {display:flex; align-items:center; gap:.55rem; padding-bottom:.75rem; border-bottom:1px solid var(--line);}
.zst-chathead > .zi {color:var(--ink3);}
.zst-chathead .ttl {font-weight:700; font-size:1rem; line-height:1.5;}
.zst-chathead .sub {font-size:.78rem; color:var(--ink2); margin-top:.15rem;}
.zst-chathead .model {margin-left:auto; font-size:.75rem; color:var(--ink2); white-space:nowrap;}
.zst-ctxchips {display:flex; flex-wrap:wrap; gap:.35rem; margin-top:.55rem;}
.zst-ctxchips span {display:inline-flex; align-items:center; gap:.3rem; font-size:.78rem; color:var(--ink2);
  background:var(--surface); border:1px solid var(--line); border-radius:var(--r-sm); padding:.2rem .55rem;}
.zst-ctxchips .zi {color:var(--ink3);}
.st-key-zchat [data-testid="stChatMessage"] {background:transparent; padding:.35rem 0; gap:.7rem;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessage"] {flex-direction:row-reverse; justify-content:flex-start;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessageContent"] {
  background:var(--sunken); color:var(--ink); border:1px solid var(--line); border-radius:var(--r-md);
  padding:.6rem 1rem; flex:0 1 auto; height:auto; min-height:0; max-width:82%; margin:0;}
[class*="st-key-zmsg_user"] p {color:var(--ink); margin:0 !important; line-height:1.7;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"] {margin:0; padding:0;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessageContent"] * {overflow:visible;}
[class*="st-key-zmsg_user"] [data-testid="stIconMaterial"] {color:var(--ink2);}
[class*="st-key-zmsg_assistant"] [data-testid="stChatMessageContent"] {background:transparent; padding:.6rem 0; max-width:92%;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessageAvatarCustom"],
[class*="st-key-zmsg_assistant"] [data-testid="stChatMessageAvatarCustom"] {background:var(--sunken); color:var(--ink2);}
.st-key-zchat_form [data-testid="stTextInputRootElement"] {border:none !important; background:transparent !important;}
.st-key-zchat_sugg {flex-direction:row; flex-wrap:wrap; gap:.4rem;}
.st-key-zchat_sugg .stButton button {border-radius:var(--r-sm); min-height:36px; padding:.25rem .8rem; font-size:.82rem;
  border:1px solid var(--line2); background:var(--surface); color:var(--ink2); font-weight:600;}
.st-key-zchat_sugg .stButton button:hover {background:var(--canvas); border-color:var(--accent); color:var(--accent-ink);}
.st-key-zchat_sugg [data-testid="stElementContainer"] {width:auto !important;}
.st-key-zchat_form {border:none; border-radius:var(--r-md); padding:0; background:transparent;}
.st-key-zchat_form [data-testid="stForm"] {border:none; padding:0;}
.st-key-zchat_form [data-baseweb="input"], .st-key-zchat_form [data-baseweb="base-input"] {border:none !important;
  background:transparent !important;}
.st-key-zchat_form input {height:44px; font-size:.98rem; background:var(--surface); border:1px solid var(--control-border);
  border-radius:var(--r-sm);}
.st-key-zchat_form [data-testid="stBaseButton-primaryFormSubmit"] {min-height:44px; border-radius:var(--r-sm);
  background:var(--accent); border-color:var(--accent); font-weight:700;}
.st-key-zchat_form [data-testid="stBaseButton-primaryFormSubmit"]:hover {background:var(--accent-ink);
  border-color:var(--accent-ink);}

/* ======================================================================== polish layer
 * Depth via layered hairline shadows, one restrained accent wash, quiet motion. */
:root {
  --r-lg:14px; --r-md:11px; --r-sm:8px;
  --line:#ece6eb; --canvas:#fbfafb;
  --sh-xs:0 1px 0 rgba(40,34,41,.03), 0 1px 2px rgba(40,34,41,.04);
  --sh-sm:0 1px 2px rgba(40,34,41,.04), 0 2px 6px -1px rgba(40,34,41,.05);
  --sh-md:0 1px 2px rgba(40,34,41,.04), 0 8px 20px -6px rgba(40,34,41,.10), 0 2px 6px -2px rgba(40,34,41,.05);
  --sh-lg:0 1px 2px rgba(40,34,41,.04), 0 18px 40px -12px rgba(146,27,71,.16), 0 6px 14px -6px rgba(40,34,41,.08);
  --ease:cubic-bezier(.2,.7,.2,1);
}
[data-testid="stAppViewContainer"] {
  background:
    radial-gradient(900px 420px at 50% -120px, rgba(184,40,94,.075), transparent 70%),
    radial-gradient(600px 300px at 88% 0, rgba(63,101,153,.05), transparent 70%),
    var(--canvas);
}
.block-container {padding-top:1rem;}
@keyframes zst-rise {from {opacity:0; transform:translateY(8px);} to {opacity:1; transform:none;}}
@keyframes zst-fade {from {opacity:0;} to {opacity:1;}}

/* top bar: quiet glass strip */
.st-key-topbar {border-bottom:1px solid rgba(40,34,41,.07); padding-bottom:1rem;}
.zst-brand .name {font-size:1.08rem; letter-spacing:-.01em;}
.zst-brand .zst-logo {filter:drop-shadow(0 4px 10px rgba(184,40,94,.22));}
.st-key-topbar [data-testid="stSelectbox"] [role="group"],
.st-key-topbar [data-testid="stSelectbox"] [data-baseweb="select"] > div {border-color:var(--line2); box-shadow:var(--sh-xs);
  border-radius:var(--r-md);}
.st-key-topbar [role="radiogroup"] {background:rgba(40,34,41,.045); border-radius:var(--r-md);
  box-shadow:inset 0 1px 2px rgba(40,34,41,.05);}
.st-key-topbar label[data-testid="stRadioOption"] {border-color:transparent; border-radius:var(--r-sm);
  transition:background .18s var(--ease), box-shadow .18s var(--ease), color .18s;}
.st-key-topbar label[data-testid="stRadioOption"][data-selected="true"] {border-color:transparent;
  box-shadow:0 1px 2px rgba(40,34,41,.08), 0 2px 8px -2px rgba(40,34,41,.10);}
.st-key-topbar label[data-testid="stRadioOption"]:not([data-selected="true"]):hover {background:rgba(255,255,255,.6);}

/* hero */
.zst-hero {margin:3.25rem auto 1.6rem; text-align:center; max-width:820px; animation:zst-rise .6s var(--ease) both;}
.zst-hero h1 {font-size:clamp(2.1rem, 4.2vw, 3rem); line-height:1.25; letter-spacing:-.025em; font-weight:800;
  margin:0 0 .85rem;}
.zst-hero h1 .accent {color:var(--accent);}
.zst-hero p.lead {margin:0 auto; font-size:1.05rem; color:var(--ink2); max-width:56ch;}

/* search: one elevated command bar */
.st-key-searchbar {max-width:820px; background:var(--surface); border:1px solid var(--line2); border-radius:16px;
  padding:6px 6px 6px 4px; box-shadow:var(--sh-lg); transition:box-shadow .25s var(--ease), border-color .25s;
  animation:zst-rise .6s .06s var(--ease) both;}
.st-key-searchbar:focus-within {border-color:var(--accent-border);
  box-shadow:0 0 0 4px rgba(184,40,94,.10), var(--sh-lg);}
.st-key-searchbar input {border:none !important; background-color:transparent !important; font-size:1.06rem;
  height:52px; padding-left:44px; background-position:10px center !important;}
.st-key-searchbar [data-testid="stHorizontalBlock"] {gap:.35rem;}
.st-key-searchbar [data-testid="stBaseButton-primary"] {min-height:52px; border-radius:12px; border:none;
  background:linear-gradient(180deg, #c8336b 0%, #b8285e 55%, #a7214f 100%);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.22), 0 1px 2px rgba(146,27,71,.3), 0 4px 12px -4px rgba(146,27,71,.45);
  letter-spacing:.02em; transition:transform .15s var(--ease), box-shadow .2s, filter .2s;}
.st-key-searchbar [data-testid="stBaseButton-primary"]:hover {filter:brightness(1.06); transform:translateY(-1px);
  background:linear-gradient(180deg, #c8336b 0%, #b8285e 55%, #a7214f 100%);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.22), 0 2px 4px rgba(146,27,71,.3), 0 8px 18px -6px rgba(146,27,71,.5);}
.st-key-searchbar [data-testid="stBaseButton-primary"]:active {transform:none; filter:brightness(.97);}
.st-key-searchbar [data-testid="stAudioInputActionButton"] {border-radius:12px;}
.zst-searchhelp {max-width:820px; justify-content:center; margin-top:.9rem; color:var(--ink3);
  animation:zst-fade .8s .15s both;}

/* knowledge base strip */
.zst-kb {max-width:820px; justify-content:center; background:rgba(255,255,255,.65); border-color:var(--line);
  border-radius:999px; padding:.55rem 1.1rem; box-shadow:var(--sh-xs); backdrop-filter:blur(6px);
  animation:zst-fade .8s .2s both;}
.zst-kb .item + .item {position:relative;}

/* demo cards */
.stApp .zst-demohead {margin:2.75rem 0 .85rem; font-size:.8rem; letter-spacing:.08em; text-transform:uppercase;
  color:var(--ink3); font-weight:700; text-align:center;}
.zst-demo {border-color:var(--line); border-radius:var(--r-lg); box-shadow:var(--sh-sm); padding:1.15rem 1.2rem;
  transition:transform .22s var(--ease), box-shadow .22s var(--ease), border-color .22s;
  animation:zst-rise .55s var(--ease) both;}
[class*="st-key-democard_"]:hover .zst-demo {transform:translateY(-3px); box-shadow:var(--sh-md);
  border-color:var(--accent-border);}
.zst-demo .cap .tile {width:26px; height:26px; justify-content:center; border-radius:8px; background:var(--sunken);}
.zst-demo .cap .tile.conflict {background:var(--old-soft);}
.zst-demo .cap .tile.quote {background:var(--accent-soft);}
.zst-demo .cap .tile.actions {background:var(--new-soft);}
.zst-demo .cap .tile.who {background:var(--person-soft);}
.zst-demo .q {font-size:1.04rem; letter-spacing:-.005em;}
.zst-demo:not(.compact)::after {content:"→"; position:absolute; right:1.1rem; bottom:.95rem; color:var(--accent);
  font-weight:700; opacity:0; transform:translateX(-6px); transition:opacity .2s, transform .22s var(--ease);}
[class*="st-key-democard_"]:hover .zst-demo::after {opacity:1; transform:none;}
.zst-demo.compact {border-radius:var(--r-md); box-shadow:var(--sh-xs);}
.zst-demo.compact .cap .tile {width:20px; height:20px; border-radius:6px;}
.zst-demo.active {box-shadow:0 0 0 3px rgba(184,40,94,.10), var(--sh-xs);}
[data-testid="stColumn"]:nth-child(2) .zst-demo {animation-delay:.06s;}
[data-testid="stColumn"]:nth-child(3) .zst-demo {animation-delay:.12s;}
[data-testid="stColumn"]:nth-child(4) .zst-demo {animation-delay:.18s;}
[data-testid="stColumn"]:nth-child(5) .zst-demo {animation-delay:.24s;}
[class*="st-key-democard_"] {margin-bottom:.35rem;}
[data-testid="stExpander"] details {border-radius:var(--r-lg); border-color:var(--line); background:var(--surface);
  box-shadow:var(--sh-xs);}

/* answer surfaces */
.zst-card, [class*="st-key-zcard_"], .st-key-zchat, .zst-kpis {border-color:var(--line); box-shadow:var(--sh-sm);
  animation:zst-rise .5s var(--ease) both;}
.zst-responsehead {animation:zst-rise .45s var(--ease) both;}
.zst-responsehead h2 {font-size:1.5rem; letter-spacing:-.015em; line-height:1.45;}
.zst-context span {border-radius:999px; box-shadow:var(--sh-xs);}
.zst-answercard {padding:1.5rem 1.65rem;}
.zst-answer {font-size:1.32rem; line-height:1.75; letter-spacing:-.005em;}
.zst-answer .fact {text-decoration:none; padding:0 .2em; border-radius:5px;
  background:linear-gradient(180deg, transparent 55%, rgba(184,40,94,.14) 55%);}
.zst-status {box-shadow:inset 0 0 0 1px currentColor;}
.zst-status.ok {box-shadow:inset 0 0 0 1px rgba(33,116,90,.22);}
.zst-status.nf {box-shadow:inset 0 0 0 1px rgba(128,80,11,.22);}
.zst-status.rs {box-shadow:inset 0 0 0 1px rgba(161,38,54,.22);}
.zst-cardhead {font-size:.8rem; letter-spacing:.04em; color:var(--ink2);}
.zst-cardhead .tile {width:26px; height:26px; justify-content:center; border-radius:8px; background:var(--sunken);}
.zst-cardhead .tile.conflict {background:var(--old-soft);}
.zst-cardhead .tile.quote {background:var(--accent-soft);}
.zst-cardhead .tile.actions {background:var(--new-soft);}
.zst-cardhead .tile.who {background:var(--person-soft);}
.zst-tl .new .val strong {background:var(--new-soft); padding:0 .3em; border-radius:6px;}
.zst-tl .node.new::before {box-shadow:0 0 0 4px rgba(33,116,90,.15);}
.zst-caution {border:1px solid rgba(128,80,11,.14);}
.av {box-shadow:0 0 0 2px #fff, 0 2px 6px -1px rgba(146,27,71,.35);
  background:linear-gradient(135deg, #d43a72, #921b47) !important;}

/* KPI strip: the "wow" number */
.zst-kpis {margin-top:1.75rem; background:linear-gradient(180deg, #fff, #fcfafc);}
.zst-kpi {padding:1.15rem 1.35rem;}
.zst-kpi.speed {background:linear-gradient(135deg, rgba(184,40,94,.06), rgba(184,40,94,0) 70%);}
.zst-kpi.speed .headline {color:var(--accent-ink); letter-spacing:-.02em; font-size:1.65rem;}
.zst-kpi .val {font-size:1.75rem; letter-spacing:-.02em;}
.zst-kpi .lbl {letter-spacing:.03em;}

/* sources + trail */
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button {border-color:var(--line); box-shadow:var(--sh-xs);
  transition:border-color .18s, background .18s, transform .18s var(--ease);}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button:hover {transform:translateX(2px);}
.zst-trail li:last-child .step {background:linear-gradient(135deg, #d43a72, #921b47);
  box-shadow:0 0 0 4px rgba(184,40,94,.12);}

/* buttons + chat */
[data-testid="stBaseButton-secondary"] {border-radius:var(--r-md); box-shadow:var(--sh-xs);
  transition:border-color .18s, color .18s, box-shadow .18s;}
[data-testid="stBaseButton-secondary"]:hover {box-shadow:var(--sh-sm);}
.st-key-zchat_form input {border-radius:var(--r-md); border-color:var(--line2);}
.st-key-zchat_form input:focus {box-shadow:0 0 0 4px rgba(184,40,94,.10);}
.st-key-zchat_form [data-testid="stBaseButton-primaryFormSubmit"] {border-radius:var(--r-md);
  background:linear-gradient(180deg, #c8336b, #a7214f); border:none;
  box-shadow:inset 0 1px 0 rgba(255,255,255,.2), 0 4px 12px -4px rgba(146,27,71,.45);}
.st-key-zchat_sugg .stButton button {border-radius:999px;}
.stMain [data-testid="stSpinner"] {border-radius:999px; box-shadow:var(--sh-md); border-color:var(--line);
  padding:.5rem 1.15rem;}

/* results reveal in reading order: question, answer column top-down, then the side column, then KPIs */
[class*="st-key-zresult_"] .zst-card, [class*="st-key-zresult_"] [class*="st-key-zcard_"],
[class*="st-key-zresult_"] .zst-kpis, [class*="st-key-zresult_"] .zst-responsehead {animation:none;}
[class*="st-key-zresult_"] > [data-testid="stElementContainer"],
[class*="st-key-zresult_"] [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > * {
  animation:zst-rise .5s var(--ease) both;}
[class*="st-key-zresult_"] [data-testid="stColumn"]:nth-child(1) > [data-testid="stVerticalBlock"] > :nth-child(1) {animation-delay:.08s;}
[class*="st-key-zresult_"] [data-testid="stColumn"]:nth-child(1) > [data-testid="stVerticalBlock"] > :nth-child(2) {animation-delay:.16s;}
[class*="st-key-zresult_"] [data-testid="stColumn"]:nth-child(1) > [data-testid="stVerticalBlock"] > :nth-child(3) {animation-delay:.26s;}
[class*="st-key-zresult_"] [data-testid="stColumn"]:nth-child(1) > [data-testid="stVerticalBlock"] > :nth-child(4) {animation-delay:.36s;}
[class*="st-key-zresult_"] [data-testid="stColumn"]:nth-child(1) > [data-testid="stVerticalBlock"] > :nth-child(5) {animation-delay:.46s;}
[class*="st-key-zresult_"] [data-testid="stColumn"]:nth-child(1) > [data-testid="stVerticalBlock"] > :nth-child(n+6) {animation-delay:.56s;}
[class*="st-key-zresult_"] [data-testid="stColumn"]:nth-child(2) > [data-testid="stVerticalBlock"] > :nth-child(1) {animation-delay:.2s;}
[class*="st-key-zresult_"] [data-testid="stColumn"]:nth-child(2) > [data-testid="stVerticalBlock"] > :nth-child(2) {animation-delay:.32s;}
[class*="st-key-zresult_"] [data-testid="stColumn"]:nth-child(2) > [data-testid="stVerticalBlock"] > :nth-child(n+3) {animation-delay:.44s;}
[class*="st-key-zresult_"] > [data-testid="stElementContainer"]:last-child {animation-delay:.62s;}

@media (max-width:800px) {
  .zst-hero {margin-top:1.75rem;}
  .zst-kb {border-radius:var(--r-md);}
}
</style>
"""

FACT_RE = re.compile(
    r"(\d{4}[/-]\d{1,2}[/-]\d{1,2}|\d{1,2}/\d{1,2}"
    r"|\d+(?:\.\d+)?\s?(?:kW|V|A|U|%|円|万円|台|系統|名|営業日|日間|か月|ヶ月)(?![A-Za-z]))")
BLANK_LINES = re.compile(r"\n\s*\n+")


def esc(x) -> str:
    return html.escape(str(x if x is not None else ""))


def short_id(doc_id: str) -> str:
    return doc_id.split("/", 1)[-1]


def short_date(d: str | None) -> str:
    return (d or "")[:10].replace("-", "/")


def md(body: str) -> None:
    st.markdown(body, unsafe_allow_html=True)


def emphasize(text: str) -> str:
    """Escaped text with dates / quantities wrapped in <span class="fact">."""
    parts = FACT_RE.split(text or "")
    return "".join(f'<span class="fact num">{esc(p)}</span>' if i % 2 else esc(p) for i, p in enumerate(parts))


def initials(name: str) -> str:
    parts = (name or "?").split()
    if all(p.isascii() for p in parts):
        return "".join(p[0] for p in parts[:2]).upper() or "?"
    return parts[0][:2]


def avatar(name: str, size: str = "s") -> str:
    return f'<span class="av {size}" style="background:var(--accent)">{esc(initials(name))}</span>'


def card_head(title: str, ico: str, tone: str = "quote", count: str = "") -> str:
    right = f'<span class="count">{esc(count)}</span>' if count else ""
    return (f'<div class="zst-cardhead"><span class="tile {tone}">{icon(ico, 15)}</span>'
            f'{esc(title)}{right}</div>')


def doc_ref(doc_id: str, date: str | None, resp: AnswerResponse, lang: str) -> str:
    """'議事録 min-002 / 2026/11/10' (escaped)."""
    meta = data.doc_meta(doc_id, resp.hits)
    src = source_label(meta.get("source"), lang)
    parts = [p for p in (f"{src} {short_id(doc_id)}".strip(), short_date(date or meta.get("date"))) if p]
    return esc(" / ".join(parts))


# ---------------------------------------------------------------------------- page chrome
def brand(lang: str) -> None:
    name = esc(t("page_title", lang))
    md(f'<div class="zst-brand">{logo(38)}<div><div class="name">{name}</div>'
       f'<div class="sub">{icon("lock", 11)}{esc(t("private_workspace", lang))}</div></div></div>')


def hero(lang: str) -> None:
    lead = esc(t("hero_sub", lang))
    if lang == "ja":
        for term in ("横断検索", "最新情報", "根拠資料", "次のアクション", "画面"):
            lead = lead.replace(term, f'<span class="nobr">{term}</span>')
    title = esc(t("hero_title", lang))
    for word in ("ゼロ", "Zero"):
        title = title.replace(word, f'<span class="accent">{word}</span>', 1)
    md(f'<div class="zst-hero"><h1>{title}</h1><p class="lead">{lead}</p></div>')


def kb_strip(company_name: str, role: str, lang: str, stats: dict) -> None:
    if not stats.get("total"):
        return
    items = [f'<span class="item strong">{icon("database", 14)} {esc(company_name)}</span>',
             f'<span class="item">{icon("shield", 14)} {esc(t("kb_visible", lang, role=role_label(role, lang), n=stats["visible"]))}</span>']
    for src, n in sorted(stats["by_source"].items(), key=lambda kv: -kv[1]):
        items.append(f'<span class="item"><b class="num">{n}</b> {esc(source_label(src, lang) or src)}</span>')
    if stats.get("people"):
        items.append(f'<span class="item">{icon("users", 14)} {esc(t("kb_people", lang, n=stats["people"]))}</span>')
    md(f'<div class="zst-kb">{"".join(items)}</div>')


def search_support(lang: str) -> None:
    md(f'<div class="zst-searchhelp"><span>{icon("check", 13)}{esc(t("search_sources", lang))}</span>'
       f'<span>{esc(t("search_keyboard", lang))}</span>'
       f'<span>{icon("mic", 13)}{esc(t("voice_language", lang))}</span></div>')


def demo_rows(demos: list[dict]) -> list[tuple[list[float], list[int], list[dict]]]:
    """Balanced grid rows as (column weights, card slots, cards): never a half-empty trailing row.
    1-2 cards sit centred; 3-5 share one row; more wrap in equal rows of 3 or 4."""
    n = len(demos)
    if n == 1:
        return [([1, 1, 1], [1], demos)]
    if n == 2:
        return [([0.5, 1, 1, 0.5], [1, 2], demos)]
    if n <= 5:
        return [([1] * n, list(range(n)), demos)]
    per = 4 if n % 3 and not n % 4 else 3
    return [([1] * per, list(range(per)), demos[i:i + per]) for i in range(0, n, per)]


def demo_card(item: dict, lang: str, compact: bool, active: bool) -> str:
    cap = data.capability(item)
    cls = "zst-demo" + (" compact" if compact else "") + (" active" if active else "")
    role = esc(t("as_role", lang, role=role_label(item["role"], lang)))
    if compact:
        return (f'<div class="{cls}"><div class="cap"><span class="tile {cap}">'
                f'{icon(CAP_ICONS[cap], 13)}</span>{esc(t("cap_" + cap, lang))}</div>'
                f'<div class="q">{esc(item["question"])}</div></div>')
    return (f'<div class="{cls}"><div class="cap"><span class="tile {cap}">{icon(CAP_ICONS[cap], 16)}</span>'
            f'{esc(t("cap_" + cap, lang))}</div><div class="q">{esc(item["question"])}</div>'
            f'<div class="role">{icon("user", 12)}{role}</div></div>')


def badges(items: list[tuple[str, str]]) -> None:
    md('<div class="zst-badges">' + "".join(
        f'<span class="zst-badge {esc(cls)}">{esc(text)}</span>' for text, cls in items) + "</div>")


# ---------------------------------------------------------------------------- answer context + KPI strip
def response_context(resp: AnswerResponse, lang: str) -> None:
    company = data.company_name(resp.company, lang)
    md(f'<div class="zst-responsehead"><h2>{esc(resp.question)}</h2><div class="zst-context">'
       f'<span>{icon("database", 13)}{esc(company)}</span>'
       f'<span>{icon("shield", 13)}{esc(t("context_role", lang, role=role_label(resp.role, lang)))}</span>'
       f'</div></div>')


def timing(resp: AnswerResponse, lang: str) -> None:
    s = f"{resp.elapsed_s:.1f}"
    headline = esc(t("elapsed", lang, s=resp.elapsed_s)).replace(s, f'<span class="num">{s}</span>', 1)
    cache = f' <span class="zst-badge cache">{esc(t("cached", lang))}</span>' if resp.cached else ""
    n_src, n_conf = len(source_ids(resp)), len(resp.card.conflicts)
    n_search = sum(st_.n_results or 0 for st_ in resp.trail if st_.action == "search") or len(resp.hits)
    n_steps = sum(1 for st_ in resp.trail if st_.action == "search")
    unit = esc(t("kpi_unit", lang)) if lang == "ja" else ""
    conf_hint = t("kpi_resolved" if n_conf else "kpi_no_conflict", lang)
    conf_color = ' style="color:var(--old)"' if n_conf else ""
    md(f'<div class="zst-kpis">'
       f'<div class="zst-kpi speed"><div class="lbl">{icon("zap", 14)}{esc(t("kpi_time", lang))}{cache}</div>'
       f'<div class="headline">{headline}</div>'
       f'<div class="zst-bars">'
       f'<span class="who">{esc(t("bar_ai", lang))}</span><span class="t num">{s}s</span>'
       f'<span class="who">{esc(t("bar_manual", lang))}</span><span class="t">{esc(t("manual_time", lang))}</span>'
       f'</div></div>'
       f'<div class="zst-kpi"><div class="lbl">{icon("file", 14)}{esc(t("kpi_sources", lang))}</div>'
       f'<div class="val num">{n_src}<small>{unit}</small></div><div class="hint">{esc(t("kpi_cited", lang))}</div></div>'
       f'<div class="zst-kpi"><div class="lbl">{icon("history", 14)}{esc(t("kpi_conflicts", lang))}</div>'
       f'<div class="val num"{conf_color}>{n_conf}<small>{unit}</small></div><div class="hint">{esc(conf_hint)}</div></div>'
       f'<div class="zst-kpi"><div class="lbl">{icon("search", 14)}{esc(t("kpi_searched", lang))}</div>'
       f'<div class="val num">{n_search}<small>{unit}</small></div>'
       f'<div class="hint">{esc(t("kpi_steps", lang, n=max(n_steps, 1)))}</div></div>'
       f'</div>')


# ---------------------------------------------------------------------------- speech
def clear_speech() -> None:
    ss = st.session_state
    ss.speech_audio, ss.speech_nonce = None, None
    ss.speech_autoplay, ss.speech_error = False, None


def create_speech(resp: AnswerResponse, lang: str, nonce: int) -> None:
    """Prepare Japanese answer audio only; never read citations or private source text."""
    clear_speech()
    if resp.lang != "ja":
        return
    try:
        with st.spinner(t("speech_preparing", lang)):
            audio = voice.speak(resp.card.answer, language="ja")
    except voice.VoiceError:
        st.session_state.speech_error = t("voice_unavailable", lang)
    else:
        ss = st.session_state
        ss.speech_audio, ss.speech_nonce, ss.speech_autoplay = audio, nonce, True


def speech_controls(resp: AnswerResponse, lang: str, nonce: int) -> None:
    """User-initiated Japanese playback with native pause/seek and an explicit stop control."""
    if resp.lang != "ja":
        return
    if st.button(t("listen", lang), icon=":material/volume_up:", key=f"listen_{nonce}"):
        create_speech(resp, lang, nonce)
    if st.session_state.speech_error:
        st.warning(st.session_state.speech_error)
    if st.session_state.speech_audio is None or st.session_state.speech_nonce != nonce:
        return
    with st.container(key=f"speech_{nonce}"):
        player, stop = st.columns([5, 1], vertical_alignment="center", gap="small")
        player.audio(st.session_state.speech_audio, format="audio/wav",
                     autoplay=st.session_state.speech_autoplay)
        stop.button(t("stop", lang), icon=":material/stop:", key=f"stop_speech_{nonce}",
                    on_click=clear_speech, use_container_width=True)
        # Autoplay only on the initiating run, not after selecting a source or changing a control.
        st.session_state.speech_autoplay = False


# ---------------------------------------------------------------------------- card (E2)
def answer_block(resp: AnswerResponse, lang: str) -> None:
    card = resp.card
    if card.restricted:
        md(f'<div class="zst-restricted"><div class="lockring">{icon("lock", 24)}</div><div>'
           f'<div class="ttl">{esc(t("restricted_title", lang))}</div>'
           f'<div class="body">{esc(t("restricted_body", lang, role=role_label(resp.role, lang)))}</div></div></div>')
        status = f'<span class="zst-status rs">{icon("lock", 14)}{esc(t("status_restricted", lang))}</span>'
    elif not card.found:
        status = f'<span class="zst-status nf">{icon("search", 14)}{esc(t("not_found_title", lang))}</span>'
    else:
        status = f'<span class="zst-status ok">{icon("check", 14)}{esc(t("status_found", lang))}</span>'
    cls = "zst-answer restricted" if card.restricted else "zst-answer"
    md(f'<div class="zst-card zst-answercard"><div class="zst-cardhead" style="margin-bottom:0">'
       f'{icon("file", 16)}{esc(t("answer", lang))}<span style="margin-left:auto">{status}</span></div>'
       f'<div class="{cls}">{emphasize(card.answer)}</div></div>')


def conflicts(resp: AnswerResponse, lang: str) -> None:
    if not resp.card.conflicts:
        return
    rows = []
    for c in resp.card.conflicts:
        rows.append(
            f'<div class="zst-conflict"><div class="topic">{esc(c.topic)}</div><div class="zst-tl">'
            f'<div class="node old"><span class="tag">{esc(t("older", lang))}（{esc(t("superseded", lang))}）</span>'
            f'<div class="val num"><del>{esc(c.older.value)}</del></div>'
            f'<div class="zst-meta">{doc_ref(c.older.doc_id, c.older.date, resp, lang)}</div></div>'
            f'<div class="node new"><span class="tag">{esc(t("newer", lang))}</span>'
            f'<div class="val num"><strong>{esc(c.newer.value)}</strong></div>'
            f'<div class="zst-meta">{doc_ref(c.newer.doc_id, c.newer.date, resp, lang)}</div></div>'
            f'</div></div>')
    md(f'<div class="zst-card">{card_head(t("conflicts", lang), "history", "conflict")}{"".join(rows)}</div>')


def decisions(resp: AnswerResponse, lang: str) -> None:
    if not resp.card.decisions:
        return
    items = "".join(f'<li>{icon("check", 18)}<div>{emphasize(d.text)}'
                    f'<span class="zst-meta ref">{doc_ref(d.doc_id, d.date, resp, lang)}</span></div></li>'
                    for d in resp.card.decisions)
    md(f'<div class="zst-card">{card_head(t("decisions", lang), "check", "actions", str(len(resp.card.decisions)))}'
       f'<ul class="zst-list">{items}</ul></div>')


def cautions(resp: AnswerResponse, lang: str) -> None:
    if not resp.card.cautions:
        return
    items = "".join(f'<div class="zst-caution">{icon("alert", 17)}<div>{emphasize(c)}</div></div>'
                    for c in resp.card.cautions)
    md(f'<div class="zst-card">{card_head(t("cautions", lang), "alert", "conflict")}{items}</div>')


def next_actions(resp: AnswerResponse, lang: str, nonce: int, draft_fn) -> None:
    """Task list (action / owner / due) + a draft-email button per row when `draft_fn` exists."""
    actions = resp.card.next_actions
    if not actions:
        return
    drafts: dict = st.session_state.setdefault("drafts", {})
    with st.container(key=f"zcard_actions_{nonce}"):
        md(card_head(t("next_actions", lang), "tasks", "quote", str(len(actions))))
        for i, a in enumerate(actions):
            with st.container(key=f"zact_{nonce}_{i}"):
                cols = st.columns([4, 1.7] if draft_fn else [1], vertical_alignment="center")
                owner = a.owner or t("unknown", lang)
                meta = (f'<span>{avatar(owner) if a.owner else icon("user", 14)}{esc(t("owner", lang))}: {esc(owner)}</span>'
                        f'<span>{icon("calendar", 14)}{esc(t("due", lang))}: '
                        f'<b class="num">{esc(a.due or t("unknown", lang))}</b></span>')
                cols[0].markdown(f'<div class="zst-task"><div>'
                                 f'<div class="act">{esc(a.action)}</div><div class="meta">{meta}</div></div></div>',
                                 unsafe_allow_html=True)
                if draft_fn and cols[1].button(t("draft_email", lang), icon=":material/mail:",
                                               key=f"draft_{nonce}_{i}", use_container_width=True):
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
    primary = " primary" if not resp.card.found or resp.card.restricted else ""
    md(f'<div class="zst-card zst-ask{primary}">{card_head(t("ask_who", lang), "users", "who")}'
       f'<div class="person">{avatar(a.name, "l")}<div><div class="name">{esc(a.name)}</div>'
       f'<span class="role">{esc(a.role)}</span></div></div>'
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
    ico = SOURCE_ICONS.get(meta.get("source", ""), ":material/description:")
    bits = [meta.get("title") or short_id(doc_id), source_label(meta.get("source"), lang),
            short_date(meta.get("date"))]
    return f"{ico} " + " / ".join(b for b in bits if b)


def sources(resp: AnswerResponse, lang: str, nonce: int) -> None:
    ids = source_ids(resp)
    with st.container(key=f"zcard_sources_{nonce}"):
        md(card_head(t("sources", lang), "file", "quote", str(len(ids)) if ids else ""))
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
    if text is None:
        st.info(t("doc_missing", lang))
        return
    quotes = [s.quote for s in resp.card.sources if s.doc_id == doc_id]
    body, found = data.highlight(text, quotes)
    if not full:
        st.caption(t("snippet_only", lang))
    elif found:
        snippet = BLANK_LINES.sub("\n", data.excerpt(text, quotes) or "")
        md(f'<div class="zst-sub">{icon("quote", 13)}{esc(t("viewer_quote", lang))}</div>'
           f'<div class="zst-excerpt">{snippet}</div>')
    md(f'<div class="zst-sub">{icon("file", 13)}{esc(t("viewer_title", lang, title=meta.get("title") or doc_id))}</div>'
       f'<div class="zst-doc">{body}</div>')
    if quotes and not found:
        st.caption(t("quote_not_found", lang))


# ---------------------------------------------------------------------------- trail (E4)
def trail(resp: AnswerResponse, lang: str) -> None:
    if not resp.trail:
        return
    rows = []
    for s in resp.trail:
        label = s.label_en if lang == "en" else s.label_ja
        extra = f'<small>{esc(t("n_results", lang, n=s.n_results))}</small>' if s.n_results is not None else ""
        rows.append(f'<li><span class="step">{s.step}</span><span class="lbl">{esc(label)}{extra}</span>'
                    f'<span class="ms">{esc(t("ms", lang, ms=s.ms))}</span></li>')
    md(f'<div class="zst-card">{card_head(t("trail", lang), "compass", "quote")}'
       f'<ul class="zst-trail">{"".join(rows)}</ul></div>')


# ---------------------------------------------------------------------------- whole response
def response(resp: AnswerResponse, lang: str, nonce: int, draft_fn) -> None:
    # keyed per answer so a new answer remounts and replays the staggered reveal (CSS: .st-key-zresult_*)
    with st.container(key=f"zresult_{nonce}"):
        response_context(resp, lang)
        left, right = st.columns([3, 2], gap="medium")
        with left:
            answer_block(resp, lang)
            speech_controls(resp, lang, nonce)
            conflicts(resp, lang)
            decisions(resp, lang)
            next_actions(resp, lang, nonce, draft_fn)
            cautions(resp, lang)
        with right:
            ask_who(resp, lang)
            sources(resp, lang, nonce)
            trail(resp, lang)
        timing(resp, lang)
    chat(resp, lang, nonce)


# ---------------------------------------------------------------------------- follow-up chat
_MSG_N = [0]


def _bubble(role: str):
    _MSG_N[0] += 1
    box = st.container(key=f"zmsg_{role}_{_MSG_N[0]}")
    return box.chat_message(role, avatar=":material/forum:" if role == "assistant" else ":material/person:")


def chat(resp: AnswerResponse, lang: str, nonce: int) -> None:
    from app.decision import chat as chat_llm

    ss = st.session_state
    if ss.get("chat_nonce") != nonce:
        ss.chat_nonce = nonce
        ss.chat_seed = chat_llm.seed_messages(resp, lang, data.read_doc)
        ss.chat_history = []
    history: list[dict] = ss.chat_history
    ids = chat_llm._doc_ids(resp)

    with st.container(key="zchat"):
        chips = "".join(f'<span>{icon("file", 12)}{esc(data.doc_meta(d, resp.hits).get("title") or short_id(d))}</span>'
                        for d in ids)
        md(f'<div class="zst-chathead">{icon("quote", 18)}<div>'
           f'<div class="ttl">{esc(t("chat_title", lang))}</div>'
           f'<div class="sub">{esc(t("chat_sub", lang, n=len(ids)))}</div></div>'
           f'<span class="model">{esc(chat_llm.model() or "LLM")}</span></div>')

        _MSG_N[0] = 0
        with _bubble("assistant"):
            st.markdown(t("chat_intro", lang))
            if chips:
                md(f'<div class="zst-ctxchips">{chips}</div>')
        for m in history:
            with _bubble(m["role"]):
                st.markdown(m["content"])

        live = st.container()
        prompt = None
        if not history:
            with st.container(key="zchat_sugg"):
                for i in (1, 2, 3):
                    if st.button(t(f"chat_s{i}", lang), key=f"zchat_s{i}_{nonce}"):
                        prompt = t(f"chat_s{i}", lang)

        with st.container(key="zchat_form"):
            with st.form(key=f"zchat_f_{nonce}", clear_on_submit=True, border=False):
                c1, c2 = st.columns([8, 1.3], vertical_alignment="center", gap="small")
                typed = c1.text_input(t("chat_ph", lang), placeholder=t("chat_ph", lang),
                                      label_visibility="collapsed")
                sent = c2.form_submit_button(t("ask", lang), type="primary", icon=":material/send:",
                                             use_container_width=True)
            if sent and typed.strip():
                prompt = typed.strip()

        if prompt:
            history.append({"role": "user", "content": prompt})
            with live:
                with _bubble("user"):
                    st.markdown(prompt)
                with _bubble("assistant"):
                    try:
                        reply = st.write_stream(chat_llm.stream_reply(ss.chat_seed + history))
                        history.append({"role": "assistant",
                                        "content": reply if isinstance(reply, str) else "".join(map(str, reply))})
                    except Exception as e:  # noqa: BLE001
                        history.pop()
                        st.error(t("chat_error", lang, err=f"{type(e).__name__}: {e}"))
            if history and history[-1]["role"] == "assistant":
                st.rerun()

        if history and st.button(t("chat_clear", lang), icon=":material/restart_alt:", key=f"zchat_clear_{nonce}",
                                 type="tertiary"):
            ss.chat_history = []
            st.rerun()
