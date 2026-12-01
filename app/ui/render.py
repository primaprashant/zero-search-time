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
    "arrow":    '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "quote":    '<path d="M9.5 7H6a2 2 0 0 0-2 2v3a2 2 0 0 0 2 2h3.5v1.5A2.5 2.5 0 0 1 7 18M20 7h-3.5a2 2 0 0 0-2 2v3a2 2 0 0 0 2 2H20v1.5a2.5 2.5 0 0 1-2.5 2.5"/>',
    "shield":   '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="m9 12 2 2 4-4"/>',
    "database": '<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v13c0 1.7 3.6 3 8 3s8-1.3 8-3v-13M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "sparkle":  '<path d="M12 3c.6 4.2 2.8 6.4 7 7-4.2.6-6.4 2.8-7 7-.6-4.2-2.8-6.4-7-7 4.2-.6 6.4-2.8 7-7z"/>',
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
:root {
  --ink:#282229; --ink2:#544c55; --ink3:#706872; --line:#e8e2e7; --line2:#d9d1d8;
  --canvas:#faf8fa; --surface:#ffffff; --sunken:#f4f1f4;
  --accent:#b8285e; --accent-ink:#921b47; --accent-soft:#fbeaf1; --accent-border:#efccd9;
  --new:#21745a; --new-soft:#eaf5f0; --old:#a12636; --old-soft:#fceef0;
  --warn:#80500b; --warn-soft:#fff7df; --person:#3f6599; --person-soft:#ebf0f8;
  --r-lg:16px; --r-md:12px; --r-sm:10px;
  --shadow:0 5px 18px rgba(47,31,41,.045);
  --shadow-lg:0 12px 34px rgba(47,31,41,.065);
}
#MainMenu, footer, [data-testid="stMainMenu"], [data-testid="stToolbarActions"], [data-testid="stDecoration"],
[data-testid="stAppDeployButton"], [data-testid="stStatusWidget"] {display:none !important;}
[data-testid="stHeader"] {background:transparent;}
[data-testid="stAppViewContainer"] {background:var(--canvas);}
.block-container {padding:1.25rem 2rem 4rem; max-width:1280px;}
[data-testid="InputInstructions"] {display:none;}
.zi {flex:none; vertical-align:-3px;}
.stApp, .stApp input, .stApp button, .stApp textarea, .stApp select {
  font-family:-apple-system, BlinkMacSystemFont, "Hiragino Kaku Gothic ProN", "Hiragino Sans",
    "Yu Gothic UI", "Yu Gothic", Meiryo, "Noto Sans JP", "Segoe UI", sans-serif;
}
.stApp {color:var(--ink); -webkit-font-smoothing:antialiased; line-height:1.6;}
.stApp p, .stApp li {line-height:1.7;}
.stApp button, .stApp input, .stApp [role="radiogroup"], .stApp [data-baseweb="select"] > div {
  -webkit-tap-highlight-color:transparent;
}
.stApp :focus-visible {outline:3px solid rgba(184,40,94,.28) !important; outline-offset:3px;}
.zst-logo {display:block; flex:none;}
.num {font-variant-numeric:tabular-nums; font-feature-settings:"tnum";}

@keyframes zrise {from {opacity:0; transform:translateY(6px);} to {opacity:1; transform:none;}}
@keyframes zgrow {from {transform:scaleX(0);} to {transform:scaleX(1);}}
.zr {animation:zrise .35s cubic-bezier(.2,.7,.2,1) both;}
.d1 {animation-delay:.05s} .d2 {animation-delay:.12s} .d3 {animation-delay:.19s} .d4 {animation-delay:.26s}
.d5 {animation-delay:.33s} .d6 {animation-delay:.40s}

/* ---------- spinners float, so the page never shifts while an answer is computed ---------- */
.stMain [data-testid="stElementContainer"]:has(> [data-testid="stSpinner"]),
.stMain [data-testid="stElementContainer"]:has(> .stSpinner) {position:fixed !important; top:14px; left:50%;
  transform:translateX(-50%); z-index:1000; width:auto !important; margin:0 !important; pointer-events:none;}
.stMain [data-testid="stSpinner"] {background:var(--surface); border:1px solid var(--accent-border);
  border-radius:999px; padding:.45rem 1rem; box-shadow:var(--shadow-lg); color:var(--accent-ink); font-weight:600;
  font-size:.88rem; white-space:nowrap;}
[data-stale="true"] {opacity:1 !important; transition:none !important;}

/* ---------- top bar ---------- */
.st-key-topbar {padding:.15rem 0 1.25rem; border-bottom:1px solid var(--line);}
.zst-brand {display:flex; align-items:center; gap:.75rem; height:100%; min-height:48px;}
.zst-brand .name {font-weight:750; font-size:1.13rem; letter-spacing:-.015em; line-height:1.4;}
.zst-brand .name strong {color:var(--accent); font-weight:800;}
.zst-brand .sub {display:flex; align-items:center; gap:.3rem; font-size:.72rem; color:var(--ink3);
  font-weight:550; letter-spacing:0; line-height:1.5;}
.zst-brand .sub .zi {color:var(--accent);}
.st-key-topbar [data-testid="stWidgetLabel"] p {font-size:.73rem; font-weight:650; color:var(--ink3);
  letter-spacing:.025em;}
.st-key-topbar [data-testid="stSelectbox"] [role="group"] {background:var(--surface); border:1px solid var(--line2);
  border-radius:10px; box-shadow:none; min-height:44px;}
.st-key-topbar [data-testid="stSelectbox"] [role="group"]:focus-within {border-color:var(--accent);
  box-shadow:0 0 0 3px var(--accent-soft);}
.st-key-topbar [data-testid="stSelectbox"] input {font-weight:600;}
.st-key-topbar [role="radiogroup"] {background:var(--sunken); padding:3px; border-radius:10px; gap:2px;
  flex-wrap:nowrap; width:max-content; min-height:44px;}
.st-key-topbar label[data-testid="stRadioOption"] {margin:0; padding:6px 13px; min-height:36px; border-radius:8px;
  cursor:pointer; transition:background .14s, color .14s;}
.st-key-topbar label[data-testid="stRadioOption"] > div > div:first-child {display:none;}
.st-key-topbar label[data-testid="stRadioOption"] p {font-size:.88rem; font-weight:600; color:var(--ink2); white-space:nowrap;}
.st-key-topbar label[data-testid="stRadioOption"][data-selected="true"] {background:var(--surface);
  box-shadow:0 1px 3px rgba(47,31,41,.12);}
.st-key-topbar label[data-testid="stRadioOption"][data-selected="true"] p {color:var(--accent-ink);}
.st-key-topbar label[data-testid="stRadioOption"]:not([data-selected="true"]):hover {background:rgba(255,255,255,.65);}

/* ---------- hero ---------- */
.zst-hero {text-align:center; max-width:820px; margin:2.5rem auto 1.5rem;}
.zst-kicker {display:inline-flex; align-items:center; gap:.45rem; padding:.3rem .75rem; border-radius:999px;
  background:var(--accent-soft); border:1px solid var(--accent-border); font-size:.78rem; font-weight:650;
  color:var(--accent-ink);}
.zst-kicker .dot {width:7px; height:7px; border-radius:50%; background:var(--accent);}
.zst-hero h1 {font-size:clamp(2.25rem,4.2vw,3.5rem); line-height:1.3; font-weight:800; letter-spacing:-.035em;
  margin:1rem 0 .75rem; padding:0; color:var(--ink); text-wrap:balance;}
.zst-hero h1 em {font-style:normal; color:var(--accent);}
.zst-hero p.lead {font-size:1.02rem; line-height:1.9; color:var(--ink2); margin:0 auto; max-width:730px;
  text-wrap:balance; overflow-wrap:anywhere;}

/* ---------- search bar ---------- */
.st-key-searchbar {max-width:900px; margin:0 auto; background:var(--surface); border:1px solid var(--line2);
  border-radius:16px; padding:7px 7px 7px 12px; box-shadow:var(--shadow-lg); transition:box-shadow .14s, border-color .14s;}
.st-key-searchbar:focus-within {border-color:var(--accent); box-shadow:0 0 0 4px var(--accent-soft);}
.st-key-searchbar [data-testid="stTextInputRootElement"], .st-key-searchbar [data-baseweb="input"],
.st-key-searchbar [data-baseweb="base-input"] {border:none !important; background:transparent !important; box-shadow:none !important;}
.st-key-searchbar input {font-size:1.12rem; height:52px; padding-left:40px; color:var(--ink); background:
  url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='22' height='22' viewBox='0 0 24 24' fill='none' stroke='%23706872' stroke-width='2' stroke-linecap='round'%3E%3Ccircle cx='11' cy='11' r='7'/%3E%3Cpath d='m20 20-3.5-3.5'/%3E%3C/svg%3E")
  no-repeat 6px center !important;}
.st-key-searchbar input::placeholder {color:#7d737e; opacity:1;}
.st-key-searchbar button[kind="primary"], .st-key-searchbar [data-testid="stBaseButton-primary"] {
  min-height:52px; border-radius:11px; border:1px solid var(--accent); font-weight:700; font-size:1rem;
  background:var(--accent); box-shadow:none; transition:background .14s, border-color .14s;}
.st-key-searchbar [data-testid="stBaseButton-primary"]:hover {border-color:var(--accent-ink); background:var(--accent-ink);}
.st-key-searchbar [data-testid="stAudioInput"], .st-key-searchbar [data-testid="stAudioInput"] > div:last-child {
  height:52px; min-height:52px; margin:0;}
.st-key-searchbar [data-testid="stAudioInput"] > div:last-child {display:flex; align-items:center; justify-content:center;
  padding:0; border:none; background:transparent;}
.st-key-searchbar [data-testid="stAudioInput"] [data-testid="stElementToolbar"],
.st-key-searchbar [data-testid="stAudioInputWaveSurfer"],
.st-key-searchbar [data-testid="stAudioInput"] div:has(> [data-testid="stAudioInputWaveSurfer"]),
.st-key-searchbar [data-testid="stAudioInputWaveformTimeCode"] {display:none !important;}
.st-key-searchbar [data-testid="stAudioInput"] div:has(> [data-testid="stAudioInputActionButton"]) {
  width:44px; height:44px; display:grid; place-items:center;}
.st-key-searchbar [data-testid="stAudioInputActionButton"] {width:44px; height:44px; border-radius:11px; color:var(--ink2);}
.st-key-searchbar [data-testid="stAudioInputActionButton"] svg {width:20px; height:20px;}
.st-key-searchbar [data-testid="stAudioInputActionButton"]:hover {background:var(--accent-soft); color:var(--accent-ink);}
[class*="st-key-speech_"] {max-width:600px; margin:.35rem 0 .2rem;}
.zst-searchhelp {display:flex; justify-content:center; align-items:center; flex-wrap:wrap; gap:.35rem .8rem;
  margin:.65rem auto 0; color:var(--ink3); font-size:.76rem;}
.zst-searchhelp span {display:inline-flex; align-items:center; gap:.3rem;}
.zst-searchhelp .zi {color:var(--accent);}

/* ---------- knowledge base strip ---------- */
.zst-kb {display:flex; justify-content:center; flex-wrap:wrap; gap:.5rem .55rem; margin: 1.1rem auto 0 auto;
  max-width:1100px; font-size:.84rem; color:var(--ink2);}
.zst-kb .item {display:inline-flex; align-items:center; gap:.35rem; padding:.25rem .65rem; border-radius:999px;
  background:rgba(255,255,255,.7); border:1px solid var(--line);}
.zst-kb .item b {color:var(--ink); font-weight:700;}
.zst-kb .item.strong {background:var(--accent-soft); color:var(--accent-ink); border-color:var(--accent-border);}
.zst-kb .item.strong b {color:var(--accent-ink);}

/* ---------- demo cards ---------- */
.zst-overline {font-size:.74rem; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:var(--ink3);
  display:flex; align-items:center; gap:.45rem; margin:0;}
.zst-demohead {text-align:center; justify-content:center; margin: 2.6rem 0 .3rem 0;}
.zst-demohead.compact {justify-content:flex-start; text-align:left; margin: 1.4rem 0 -.2rem 0;}
[class*="st-key-democard_"] {position:relative; height:100%;}
[class*="st-key-democard_"] [data-testid="stElementContainer"]:has(.stButton) {position:absolute; inset:0; z-index:3; margin:0;}
[class*="st-key-democard_"] .stButton, [class*="st-key-democard_"] .stButton > div,
[class*="st-key-democard_"] .stButton button {width:100%; height:100%;}
[class*="st-key-democard_"] .stButton button {opacity:0; cursor:pointer;}
.zst-demo {background:var(--surface); border:1px solid var(--line); border-radius:var(--r-md); padding:1rem 1rem .95rem 1rem;
  box-shadow:var(--shadow); height:100%; min-height:148px; display:flex; flex-direction:column; gap:.55rem;
  transition: transform .18s cubic-bezier(.2,.7,.2,1), box-shadow .18s, border-color .18s;}
[class*="st-key-democard_"]:hover .zst-demo {transform:translateY(-2px); border-color:var(--accent-border);
  box-shadow:0 10px 26px -16px rgba(184,40,94,.4);}
[class*="st-key-democard_"]:focus-within .zst-demo {border-color:var(--accent);
  outline:3px solid rgba(184,40,94,.22); outline-offset:3px;}
.zst-demo .cap {display:flex; align-items:center; gap:.5rem; font-size:.78rem; font-weight:700; color:var(--ink2);}
.zst-demo .cap .tile {width:28px; height:28px; border-radius:9px; display:grid; place-items:center;}
.zst-demo .q {font-size:1.02rem; font-weight:650; line-height:1.5; color:var(--ink); flex:1;}
.zst-demo .role {font-size:.74rem; color:var(--ink3); font-weight:600; display:flex; align-items:center; gap:.3rem;}
.zst-demo.compact {min-height:0; padding:.7rem .85rem; gap:.3rem; box-shadow:none; background:rgba(255,255,255,.75);}
.zst-demo.compact .q {font-size:.88rem; font-weight:600;}
.zst-demo.active {border-color:rgba(184,40,94,.55); background:var(--accent-soft); box-shadow:0 0 0 3px rgba(184,40,94,.10);}
.tile.conflict {background:var(--old-soft); color:var(--old);}
.tile.quote {background:var(--accent-soft); color:var(--accent);}
.tile.actions {background:var(--new-soft); color:var(--new);}
.tile.who {background:var(--person-soft); color:var(--person);}
.tile.lock {background:#eef0f4; color:var(--ink);}

/* ---------- cards ---------- */
.zst-card, [class*="st-key-zcard_"] {background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg);
  box-shadow:var(--shadow);}
.zst-card {padding:1.35rem 1.5rem;}
[class*="st-key-zcard_"] {padding:1.35rem 1.5rem 1.2rem 1.5rem; gap:.6rem;
  animation: zrise .55s cubic-bezier(.2,.7,.2,1) both; animation-delay:.2s;}
.zst-cardhead {display:flex; align-items:center; gap:.55rem; font-size:.8rem; font-weight:700; letter-spacing:.06em;
  text-transform:uppercase; color:var(--ink3); margin-bottom:.9rem;}
[class*="st-key-zcard_"] .zst-cardhead {margin-bottom:0;}
.zst-cardhead .count {margin-left:auto; font-size:.78rem; letter-spacing:0; text-transform:none; color:var(--ink3);
  font-weight:600;}
.zst-cardhead .tile {width:26px; height:26px; border-radius:8px; display:grid; place-items:center;}

/* ---------- KPI strip ---------- */
.zst-kpis {display:grid; grid-template-columns: 1.9fr 1fr 1fr 1fr; background:var(--surface); border:1px solid var(--line);
  border-radius:var(--r-lg); box-shadow:var(--shadow); margin-top:1.6rem; overflow:hidden;}
.zst-kpi {padding:1.2rem 1.4rem; position:relative;}
.zst-kpi + .zst-kpi::before {content:""; position:absolute; left:0; top:22%; bottom:22%; width:1px; background:var(--line2);}
.zst-kpi .lbl {font-size:.74rem; font-weight:700; letter-spacing:.07em; text-transform:uppercase; color:var(--ink3);
  display:flex; align-items:center; gap:.4rem;}
.zst-kpi .val {font-size:2.15rem; font-weight:800; letter-spacing:-.03em; line-height:1.1; margin:.35rem 0 .15rem 0;}
.zst-kpi .val small {font-size:1rem; font-weight:700; color:var(--ink2); margin-left:.2rem; letter-spacing:0;}
.zst-kpi .hint {font-size:.82rem; color:var(--ink3); font-weight:500;}
.zst-kpi.speed {background:linear-gradient(120deg,var(--accent-soft) 0%,var(--surface) 75%);}
.zst-kpi.speed .headline {font-size:1.7rem; font-weight:800; letter-spacing:-.02em; margin:.3rem 0 .75rem 0;}
.zst-kpi.speed .headline b {font-size:2.6rem; color:var(--accent); letter-spacing:-.04em;}
.zst-bars {display:grid; grid-template-columns:auto 1fr auto; gap:.45rem .8rem; align-items:center; font-size:.8rem;}
.zst-bars .who {color:var(--ink2); font-weight:600; white-space:nowrap;}
.zst-bars .track {height:8px; border-radius:99px; background:transparent; position:relative;}
.zst-bars .fill {position:absolute; inset:0 auto 0 0; border-radius:99px; transform-origin:left;
  animation: zgrow 1.1s cubic-bezier(.2,.7,.2,1) both .25s;}
.zst-bars .fill.ai {width:6px; background:var(--accent); box-shadow:0 0 0 4px rgba(184,40,94,.15);}
.zst-bars .fill.manual {width:100%; background: repeating-linear-gradient(-45deg, #d8dce6 0 6px, #e6e9f0 6px 12px);}
.zst-bars .t {font-weight:700; color:var(--ink); white-space:nowrap;}
.zst-bars .t.muted {color:var(--ink3); text-decoration:line-through; text-decoration-color:rgba(217,67,79,.6);}
.zst-badge {display:inline-flex; align-items:center; gap:.3rem; padding:.16rem .6rem; border-radius:999px;
  font-size:.74rem; font-weight:700; background:#eef0f4; color:var(--ink2); letter-spacing:0; text-transform:none;}
.zst-badge.cache {background:#fff3d6; color:#8a5a00;}
.zst-badges {display:flex; flex-wrap:wrap; gap:.35rem; margin:.2rem 0 .6rem 0;}

/* ---------- answer context ---------- */
.zst-responsehead {display:flex; align-items:flex-end; justify-content:space-between; gap:1rem; margin:2rem 0 .25rem;}
.zst-responsehead .overline {color:var(--accent); font-size:.72rem; font-weight:750; letter-spacing:.08em;}
.zst-responsehead h2 {font-size:1.25rem; line-height:1.65; letter-spacing:-.015em; margin:.25rem 0 0; padding:0;
  overflow-wrap:anywhere;}
.zst-context {display:flex; flex-wrap:wrap; justify-content:flex-end; gap:.4rem;}
.zst-context span {display:inline-flex; align-items:center; gap:.3rem; padding:.28rem .6rem; border:1px solid var(--line);
  border-radius:999px; background:var(--surface); color:var(--ink2); font-size:.75rem; white-space:nowrap;}

/* ---------- answer ---------- */
.zst-answercard {padding:1.6rem 1.8rem 1.7rem; border-top:3px solid var(--accent);}
.zst-status {display:inline-flex; align-items:center; gap:.4rem; text-transform:none; letter-spacing:0; padding:.28rem .7rem .28rem .55rem; border-radius:999px;
  font-size:.8rem; font-weight:700;}
.zst-status.ok {background:var(--new-soft); color:var(--new);}
.zst-status.nf {background:var(--warn-soft); color:var(--warn);}
.zst-status.rs {background:var(--ink); color:#fff;}
.zst-answer {font-size:1.45rem; line-height:1.75; font-weight:600; letter-spacing:-.005em; color:var(--ink); margin-top:.9rem;}
.zst-answer .fact {background: linear-gradient(transparent 58%, rgba(184,40,94,.16) 58%); color:var(--accent-ink);
  font-weight:750; padding:0 .08em; border-radius:2px;}
.zst-restricted {background:var(--accent-ink); color:#fff; border-radius:var(--r-lg); padding:1.5rem 1.7rem;
  display:flex; gap:1.1rem; align-items:flex-start;
  box-shadow:var(--shadow-lg); margin-bottom:1rem;}
.zst-restricted .lockring {width:52px; height:52px; border-radius:16px; display:grid; place-items:center; flex:none;
  background:rgba(255,255,255,.08); border:1px solid rgba(255,255,255,.16);}
.zst-restricted .ttl {font-size:1.3rem; font-weight:800; letter-spacing:-.01em;}
.zst-restricted .body {color:rgba(255,255,255,.72); margin-top:.3rem; line-height:1.65;}

/* ---------- conflict timeline ---------- */
.zst-conflict + .zst-conflict {margin-top:1.2rem; padding-top:1.2rem; border-top:1px solid var(--line);}
.zst-conflict .topic {font-size:1.05rem; font-weight:750; margin-bottom:.9rem;}
.zst-tl {display:grid; grid-template-columns: 1fr 1fr; position:relative; padding-top:22px;}
.zst-tl::before {content:""; position:absolute; top:7px; left:8px; right:calc(50% - 8px); height:2px;
  background: linear-gradient(90deg, #d5d9e2, var(--new));}
.zst-tl .node {position:relative; padding-right:1rem;}
.zst-tl .node::before {content:""; position:absolute; top:-22px; left:0; width:16px; height:16px; border-radius:50%;
  background:var(--surface); border:3px solid #c3c9d5; box-sizing:border-box;}
.zst-tl .node.new::before {border-color:var(--new); background:var(--new);}
.zst-tl .val {font-size:1.6rem; font-weight:800; letter-spacing:-.02em; line-height:1.2; margin:.25rem 0 .3rem 0;}
.zst-tl .old .val del {color:var(--ink3); text-decoration-thickness:2px; text-decoration-color:var(--old);}
.zst-tl .new .val strong {color:var(--new);}
.zst-tl .tag {display:inline-flex; font-size:.72rem; font-weight:800; padding:.1rem .5rem; border-radius:6px;
  letter-spacing:.02em;}
.zst-tl .old .tag {background:var(--old-soft); color:var(--old);}
.zst-tl .new .tag {background:var(--new-soft); color:var(--new);}
.zst-meta {color:var(--ink3); font-size:.82rem; font-weight:500;}

/* ---------- decisions / cautions ---------- */
.zst-list {list-style:none; margin:0; padding:0;}
.zst-list li {display:flex; gap:.7rem; align-items:flex-start; padding:.7rem 0; font-size:1.02rem; line-height:1.55;}
.zst-list li + li {border-top:1px solid var(--line);}
.zst-list li .zi {color:var(--new); margin-top:3px;}
.zst-list li .ref {display:block; margin-top:.15rem;}
.zst-caution {display:flex; gap:.65rem; align-items:flex-start; background:var(--warn-soft); color:#5c3a07;
  padding:.75rem .9rem; border-radius:var(--r-sm); font-size:.98rem; line-height:1.6;}
.zst-caution + .zst-caution {margin-top:.5rem;}
.zst-caution .zi {color:var(--warn); margin-top:3px;}

/* ---------- next actions ---------- */
[class*="st-key-zact_"] {padding:.55rem 0; border-top:1px solid var(--line);}
.zst-task {display:flex; gap:.8rem; align-items:center;}
.zst-task .ring {width:20px; height:20px; border-radius:50%; border:2px solid #c3c9d5; flex:none;}
.zst-task .act {font-size:1.02rem; font-weight:650; line-height:1.45;}
.zst-task .meta {display:flex; flex-wrap:wrap; gap:.35rem .9rem; margin-top:.3rem; font-size:.82rem; color:var(--ink2);
  align-items:center;}
.zst-task .meta span {display:inline-flex; align-items:center; gap:.35rem;}
.zst-task .meta .zi {color:var(--ink3);}
[class*="st-key-zact_"] [data-testid="stBaseButton-secondary"] {border-radius:10px; font-weight:600; font-size:.85rem;
  border:1px solid var(--line2); background:var(--surface); min-height:2.3rem;}
[class*="st-key-zact_"] [data-testid="stBaseButton-secondary"]:hover {border-color:var(--accent); color:var(--accent);}
.av {display:inline-grid; place-items:center; border-radius:50%; font-weight:700; color:#fff; flex:none; letter-spacing:-.02em;}
.av.s {width:22px; height:22px; font-size:.62rem;}
.av.l {width:60px; height:60px; font-size:1.15rem; border-radius:18px;}

/* ---------- who to ask ---------- */
.zst-ask .person {display:flex; gap:1rem; align-items:center;}
.zst-ask .name {font-size:1.4rem; font-weight:800; letter-spacing:-.01em;}
.zst-ask .role {display:inline-flex; margin-top:.25rem; font-size:.78rem; font-weight:700; padding:.12rem .55rem;
  border-radius:6px; background:var(--person-soft); color:var(--person);}
.zst-ask .reason {margin-top:1rem; color:var(--ink2); line-height:1.7; font-size:.98rem;}
.zst-ask.primary {background:linear-gradient(160deg,var(--person-soft) 0%,var(--surface) 65%); border-color:#cdd9e9;}

/* ---------- sources ---------- */
[class*="st-key-zcard_sources"] [data-testid="stWidgetLabel"] p {font-size:.82rem; color:var(--ink3);}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] > div {flex-direction:column; flex-wrap:nowrap; gap:.45rem; width:100%;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button {width:100%; max-width:100%; justify-content:flex-start;
  height:auto; min-height:3rem; padding:.6rem .85rem; border-radius:12px; border:1px solid var(--line2);
  background:var(--surface); text-align:left; transition: border-color .15s, background .15s, transform .15s;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button * {white-space:normal !important; text-align:left;
  font-weight:600; font-size:.92rem;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button:hover {border-color:rgba(184,40,94,.45);
  background:var(--canvas); transform:translateX(2px);}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button > div,
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button > div > span {justify-content:flex-start; width:100%;
  gap:.6rem; align-items:center;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button[aria-checked="true"] {background:var(--accent-soft);
  border-color:rgba(184,40,94,.6); color:var(--accent-ink); box-shadow:0 0 0 3px rgba(184,40,94,.10);}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] [data-testid="stIconMaterial"] {color:var(--accent);
  font-size:1.2rem; width:30px; height:30px; border-radius:9px; background:var(--accent-soft); display:grid; place-items:center;}
[class*="st-key-zcard_sources"] [data-testid="stButtonGroup"] button[aria-checked="true"] [data-testid="stIconMaterial"] {
  background:var(--accent); color:#fff;}
.zst-viewer-h {display:flex; align-items:center; gap:.6rem; margin-top:.4rem;}
.zst-viewer-h .ttl {font-weight:750; font-size:1rem; line-height:1.4;}
.zst-sub {font-size:.72rem; font-weight:700; letter-spacing:.07em; text-transform:uppercase; color:var(--ink3);
  margin:.2rem 0 .4rem 0; display:flex; align-items:center; gap:.4rem;}
.zst-excerpt {white-space:pre-wrap; font-size:1rem; line-height:1.75; background:#fffbea; color:#3b3100;
  padding:.85rem 1rem; border-radius:12px;}
.zst-doc {white-space:pre-wrap; font-size:.9rem; line-height:1.75; max-height:380px; overflow-y:auto; color:var(--ink2);
  background:var(--sunken); border-radius:12px; padding:.9rem 1rem;}
.zst-excerpt mark, .zst-doc mark {background:#ffe066; color:var(--ink); padding:.05rem .15rem; border-radius:3px;
  font-weight:700; box-shadow:0 0 0 2px #ffe066;}

/* ---------- trail ---------- */
.zst-trail {list-style:none; margin:0; padding:0; position:relative;}
.zst-trail li {display:grid; grid-template-columns:28px 1fr auto; gap:.7rem; align-items:start; padding:.45rem 0;
  position:relative; font-size:.93rem; line-height:1.5;}
.zst-trail li:not(:last-child)::after {content:""; position:absolute; left:13px; top:2.05rem; bottom:-.45rem; width:2px;
  background:var(--line2);}
.zst-trail .step {width:28px; height:28px; border-radius:50%; background:var(--accent-soft); color:var(--accent);
  display:grid; place-items:center; font-size:.78rem; font-weight:800;}
.zst-trail li:last-child .step {background:var(--accent); color:#fff;}
.zst-trail .lbl {padding-top:.18rem; color:var(--ink); font-weight:550;}
.zst-trail .lbl small {display:block; color:var(--ink3); font-size:.8rem; font-weight:500;}
.zst-trail .ms {padding-top:.2rem; color:var(--ink3); white-space:nowrap; font-variant-numeric:tabular-nums; font-size:.82rem;}

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] {border-right:1px solid var(--line);}
[data-testid="stSidebar"] h2 {font-size:.8rem; letter-spacing:.08em; text-transform:uppercase; color:var(--ink3);}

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
  .zst-hero {margin:1.8rem auto 1.25rem;}
  .zst-responsehead {align-items:flex-start; flex-direction:column; margin-top:1.5rem;}
  .zst-context {justify-content:flex-start;}
  .zst-demohead {margin-top:1.8rem;}
}
@media (max-width:600px) {
  .block-container {padding:.75rem 1rem 2.5rem;}
  .st-key-topbar {padding-bottom:1rem;}
  .zst-brand {min-height:44px;}
  .zst-brand .name {font-size:1.04rem;}
  .zst-hero {margin-top:1.5rem;}
  .zst-hero h1 {font-size:2rem; line-height:1.45;}
  .zst-hero p.lead {font-size:.94rem; line-height:1.8;}
  .zst-kicker {font-size:.72rem;}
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
  .zst-restricted .lockring {width:44px; height:44px;}
}
@media (max-width:520px) {
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) {grid-column:1 / -1;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(4) {grid-column:1 / -1; grid-row:3;}
  .st-key-topbar [role="radiogroup"] {width:100%; justify-content:space-between;}
  .st-key-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(5) [role="radiogroup"] {
    width:max-content;}
  .st-key-topbar label[data-testid="stRadioOption"] {padding-left:11px; padding-right:11px;}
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
  box-shadow:var(--shadow-lg); padding:1.1rem 1.25rem 1rem; margin-top:1.5rem; gap:.6rem;}
.zst-chathead {display:flex; align-items:center; gap:.75rem; padding-bottom:.85rem; border-bottom:1px solid var(--line);}
.zst-chathead .orb {width:38px; height:38px; border-radius:12px; display:grid; place-items:center; flex:none;
  background:linear-gradient(135deg,var(--accent),#e0679a); color:#fff; box-shadow:0 6px 16px -8px rgba(184,40,94,.7);}
.zst-chathead .ttl {font-weight:750; font-size:1.02rem; letter-spacing:-.01em; line-height:1.3;}
.zst-chathead .sub {font-size:.76rem; color:var(--ink3); display:flex; align-items:center; gap:.35rem;}
.zst-chathead .sub .live {width:7px; height:7px; border-radius:50%; background:var(--new);
  box-shadow:0 0 0 3px var(--new-soft);}
.zst-chathead .model {margin-left:auto; font-size:.7rem; font-weight:650; color:var(--accent-ink);
  background:var(--accent-soft); border:1px solid var(--accent-border); padding:.2rem .6rem; border-radius:999px;}
.zst-ctxchips {display:flex; flex-wrap:wrap; gap:.35rem; margin-top:.55rem;}
.zst-ctxchips span {display:inline-flex; align-items:center; gap:.3rem; font-size:.74rem; color:var(--ink2);
  background:var(--sunken); border:1px solid var(--line); border-radius:999px; padding:.12rem .55rem;}
.zst-ctxchips .zi {color:var(--accent);}
.st-key-zchat [data-testid="stChatMessage"] {background:transparent; padding:.35rem 0; gap:.7rem;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessage"] {flex-direction:row-reverse; justify-content:flex-start;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessageContent"] {
  background:var(--accent); color:#fff; border-radius:14px 14px 4px 14px; padding:.6rem 1rem; flex:0 1 auto; height:auto; min-height:0;
  max-width:78%; margin:0;}
[class*="st-key-zmsg_user"] p {color:#fff; margin:0 !important; line-height:1.55;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"] {margin:0; padding:0;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessageContent"] * {overflow:visible;}
[class*="st-key-zmsg_user"] [data-testid="stIconMaterial"] {color:#fff;}
[class*="st-key-zmsg_assistant"] [data-testid="stChatMessageContent"] {
  background:var(--sunken); border:1px solid var(--line); border-radius:14px 14px 14px 4px; padding:.6rem .95rem;
  max-width:88%;}
[class*="st-key-zmsg_user"] [data-testid="stChatMessageAvatarCustom"] {background:var(--ink); color:#fff;}
[class*="st-key-zmsg_assistant"] [data-testid="stChatMessageAvatarCustom"] {background:var(--accent-soft);
  color:var(--accent); border:1px solid var(--accent-border);}
.st-key-zchat_form [data-testid="stTextInputRootElement"] {border:none !important; background:transparent !important;}
.st-key-zchat_sugg {flex-direction:row; flex-wrap:wrap; gap:.4rem;}
.st-key-zchat_sugg .stButton button {border-radius:999px; min-height:32px; padding:.15rem .8rem; font-size:.82rem;
  border:1px solid var(--accent-border); background:var(--surface); color:var(--accent-ink); font-weight:600;}
.st-key-zchat_sugg .stButton button:hover {background:var(--accent-soft); border-color:var(--accent);}
.st-key-zchat_sugg [data-testid="stElementContainer"] {width:auto !important;}
.st-key-zchat_form {border:1px solid var(--line2); border-radius:14px; padding:4px 4px 4px 10px; background:var(--surface);}
.st-key-zchat_form:focus-within {border-color:var(--accent); box-shadow:0 0 0 3px var(--accent-soft);}
.st-key-zchat_form [data-testid="stForm"] {border:none; padding:0;}
.st-key-zchat_form [data-baseweb="input"], .st-key-zchat_form [data-baseweb="base-input"] {border:none !important;
  background:transparent !important;}
.st-key-zchat_form input {height:44px; font-size:.98rem;}
.st-key-zchat_form [data-testid="stBaseButton-primaryFormSubmit"] {min-height:44px; border-radius:10px;
  background:var(--accent); border-color:var(--accent); font-weight:700;}
.st-key-zchat_form [data-testid="stBaseButton-primaryFormSubmit"]:hover {background:var(--accent-ink);
  border-color:var(--accent-ink);}
</style>
"""

FACT_RE = re.compile(
    r"(\d{4}[/-]\d{1,2}[/-]\d{1,2}|\d{1,2}/\d{1,2}"
    r"|\d+(?:\.\d+)?\s?(?:kW|V|A|U|%|円|万円|台|系統|名|営業日|日間|か月|ヶ月)(?![A-Za-z]))")
BLANK_LINES = re.compile(r"\n\s*\n+")
AVATAR_COLORS = ["#b8285e", "#21745a", "#a12636", "#3f6599", "#80500b", "#0e7490", "#874f9f"]


def esc(x) -> str:
    return html.escape(str(x if x is not None else ""))


def short_id(doc_id: str) -> str:
    return doc_id.split("/", 1)[-1]


def short_date(d: str | None) -> str:
    return (d or "")[:10]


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
    color = AVATAR_COLORS[sum(map(ord, name or "")) % len(AVATAR_COLORS)]
    return (f'<span class="av {size}" style="background:linear-gradient(140deg,{color},{color}cc)">'
            f'{esc(initials(name))}</span>')


def card_head(title: str, ico: str, tone: str = "quote", count: str = "") -> str:
    right = f'<span class="count">{esc(count)}</span>' if count else ""
    return (f'<div class="zst-cardhead"><span class="tile {tone}">{icon(ico, 15)}</span>'
            f'{esc(title)}{right}</div>')


def doc_ref(doc_id: str, date: str | None, resp: AnswerResponse, lang: str) -> str:
    """'議事録 min-002 · 2026-11-10' (escaped)."""
    meta = data.doc_meta(doc_id, resp.hits)
    src = source_label(meta.get("source"), lang)
    parts = [p for p in (f"{src} {short_id(doc_id)}".strip(), short_date(date or meta.get("date"))) if p]
    return esc(" · ".join(parts))


# ---------------------------------------------------------------------------- page chrome
def brand(lang: str) -> None:
    name = esc(t("page_title", lang)).replace("AI", "<strong>AI</strong>")
    md(f'<div class="zst-brand">{logo(38)}<div><div class="name">{name}</div>'
       f'<div class="sub">{icon("lock", 11)}{esc(t("private_workspace", lang))}</div></div></div>')


def hero(lang: str) -> None:
    title = esc(t("hero_title", lang))
    if lang == "ja":   # 「探す時間を、ゼロに。」: gradient on the payoff
        title = title.replace("ゼロに。", "<em>ゼロに。</em>")
    else:
        title = title.replace("Zero", "<em>Zero</em>", 1)
    lead = esc(t("hero_sub", lang)).replace("、", "、<br>", 1)   # JA: break at the clause, not mid-word
    md(f'<div class="zst-hero zr"><span class="zst-kicker"><span class="dot"></span>{esc(t("tagline", lang))}</span>'
       f'<h1>{title}</h1><p class="lead">{lead}</p></div>')


def kb_strip(company_name: str, role: str, lang: str, stats: dict) -> None:
    if not stats.get("total"):
        return
    items = [f'<span class="item strong">{icon("database", 14)} {esc(company_name)}</span>',
             f'<span class="item">{icon("shield", 14)} {esc(t("kb_visible", lang, role=role_label(role, lang), n=stats["visible"]))}</span>']
    for src, n in sorted(stats["by_source"].items(), key=lambda kv: -kv[1]):
        items.append(f'<span class="item"><b class="num">{n}</b> {esc(source_label(src, lang) or src)}</span>')
    if stats.get("people"):
        items.append(f'<span class="item">{icon("users", 14)} {esc(t("kb_people", lang, n=stats["people"]))}</span>')
    md(f'<div class="zst-kb zr d2">{"".join(items)}</div>')


def search_support(lang: str) -> None:
    md(f'<div class="zst-searchhelp"><span>{icon("check", 13)}{esc(t("search_sources", lang))}</span>'
       f'<span>{icon("arrow", 13)}{esc(t("search_keyboard", lang))}</span>'
       f'<span>{icon("mic", 13)}{esc(t("voice_language", lang))}</span></div>')


def demo_card(item: dict, lang: str, compact: bool, active: bool) -> str:
    cap = data.capability(item)
    cls = "zst-demo" + (" compact" if compact else "") + (" active" if active else "")
    role = esc(t("as_role", lang, role=role_label(item["role"], lang)))
    if compact:
        return (f'<div class="{cls}"><div class="cap"><span class="tile {cap}" style="width:22px;height:22px;border-radius:7px">'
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
    md(f'<div class="zst-responsehead zr"><div><div class="overline">{esc(t("answer_result", lang))}</div>'
       f'<h2>{esc(resp.question)}</h2></div><div class="zst-context">'
       f'<span>{icon("database", 13)}{esc(company)}</span>'
       f'<span>{icon("shield", 13)}{esc(t("context_role", lang, role=role_label(resp.role, lang)))}</span>'
       f'</div></div>')


def timing(resp: AnswerResponse, lang: str) -> None:
    s = f"{resp.elapsed_s:.1f}"
    headline = esc(t("elapsed", lang, s=resp.elapsed_s)).replace(s, f'<b class="num">{s}</b>', 1)
    cache = f' <span class="zst-badge cache">{esc(t("cached", lang))}</span>' if resp.cached else ""
    n_src, n_conf = len(source_ids(resp)), len(resp.card.conflicts)
    n_search = sum(st_.n_results or 0 for st_ in resp.trail if st_.action == "search") or len(resp.hits)
    n_steps = sum(1 for st_ in resp.trail if st_.action == "search")
    unit = esc(t("kpi_unit", lang)) if lang == "ja" else ""
    conf_hint = t("kpi_resolved" if n_conf else "kpi_no_conflict", lang)
    conf_color = ' style="color:var(--old)"' if n_conf else ""
    md(f'<div class="zst-kpis zr">'
       f'<div class="zst-kpi speed"><div class="lbl">{icon("zap", 14)}{esc(t("kpi_time", lang))}{cache}</div>'
       f'<div class="headline">{headline}</div>'
       f'<div class="zst-bars">'
       f'<span class="who">{esc(t("bar_ai", lang))}</span><span class="track"><span class="fill ai"></span></span>'
       f'<span class="t num">{s}s</span>'
       f'<span class="who">{esc(t("bar_manual", lang))}</span><span class="track"><span class="fill manual"></span></span>'
       f'<span class="t muted">{esc(t("manual_time", lang))}</span></div></div>'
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
    md(f'<div class="zst-card zst-answercard zr d1"><div class="zst-cardhead" style="margin-bottom:0">'
       f'{icon("sparkle", 16)}{esc(t("answer", lang))}<span style="margin-left:auto">{status}</span></div>'
       f'<div class="{cls}">{emphasize(card.answer)}</div></div>')


def conflicts(resp: AnswerResponse, lang: str) -> None:
    if not resp.card.conflicts:
        return
    rows = []
    for c in resp.card.conflicts:
        rows.append(
            f'<div class="zst-conflict"><div class="topic">{esc(c.topic)}</div><div class="zst-tl">'
            f'<div class="node old"><span class="tag">{esc(t("older", lang))} · {esc(t("superseded", lang))}</span>'
            f'<div class="val num"><del>{esc(c.older.value)}</del></div>'
            f'<div class="zst-meta">{doc_ref(c.older.doc_id, c.older.date, resp, lang)}</div></div>'
            f'<div class="node new"><span class="tag">{esc(t("newer", lang))}</span>'
            f'<div class="val num"><strong>{esc(c.newer.value)}</strong></div>'
            f'<div class="zst-meta">{doc_ref(c.newer.doc_id, c.newer.date, resp, lang)}</div></div>'
            f'</div></div>')
    md(f'<div class="zst-card zr d2">{card_head(t("conflicts", lang), "history", "conflict")}{"".join(rows)}</div>')


def decisions(resp: AnswerResponse, lang: str) -> None:
    if not resp.card.decisions:
        return
    items = "".join(f'<li>{icon("check", 18)}<div>{emphasize(d.text)}'
                    f'<span class="zst-meta ref">{doc_ref(d.doc_id, d.date, resp, lang)}</span></div></li>'
                    for d in resp.card.decisions)
    md(f'<div class="zst-card zr d3">{card_head(t("decisions", lang), "check", "actions", str(len(resp.card.decisions)))}'
       f'<ul class="zst-list">{items}</ul></div>')


def cautions(resp: AnswerResponse, lang: str) -> None:
    if not resp.card.cautions:
        return
    items = "".join(f'<div class="zst-caution">{icon("alert", 17)}<div>{emphasize(c)}</div></div>'
                    for c in resp.card.cautions)
    md(f'<div class="zst-card zr d5">{card_head(t("cautions", lang), "alert", "conflict")}{items}</div>')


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
                cols[0].markdown(f'<div class="zst-task"><span class="ring"></span><div>'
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
    md(f'<div class="zst-card zst-ask{primary} zr d2">{card_head(t("ask_who", lang), "users", "who")}'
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
    return f"{ico} " + " · ".join(b for b in bits if b)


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
    md(f'<div class="zst-card zr d4">{card_head(t("trail", lang), "compass", "quote")}'
       f'<ul class="zst-trail">{"".join(rows)}</ul></div>')


# ---------------------------------------------------------------------------- whole response
def response(resp: AnswerResponse, lang: str, nonce: int, draft_fn) -> None:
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
    return box.chat_message(role, avatar=":material/auto_awesome:" if role == "assistant" else ":material/person:")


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
        md(f'<div class="zst-chathead"><div class="orb">{icon("sparkle", 20)}</div><div>'
           f'<div class="ttl">{esc(t("chat_title", lang))}</div>'
           f'<div class="sub"><span class="live"></span>{esc(t("chat_sub", lang, n=len(ids)))}</div></div>'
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
