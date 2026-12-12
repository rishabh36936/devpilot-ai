"""DevPilot design system: one CSS layer + a few HTML component helpers (hero, KPI card, chips, empty state).

Design language: deep-navy canvas with a soft aurora glow, glass panels with 1px hairlines, a teal→indigo accent
gradient, 8-pt spacing, Inter-first type scale, motion limited to short fades/lifts (and disabled for
`prefers-reduced-motion`). Every colour pair used for text meets WCAG AA on its background.
"""

from __future__ import annotations

import html
from pathlib import Path

import streamlit as st

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
:root {
  --dp-bg:#05070c; --dp-panel:#0b1020; --dp-panel2:#121a2c; --dp-border:rgba(148,163,184,.13); --dp-border-strong:rgba(148,163,184,.26);
  --dp-accent:#22d3ee; --dp-accent2:#a855f7; --dp-pink:#e879f9; --dp-text:#eef2f9; --dp-muted:#8b98ab;
  --dp-amber:#fbbf24; --dp-coral:#a855f7; --dp-rose:#e879f9; --dp-teal:#2dd4bf; --dp-indigo:#6366f1;
  --dp-ok:#34d399; --dp-warn:#fbbf24; --dp-bad:#f87171; --dp-radius:14px;
  --dp-grad:linear-gradient(120deg,#22d3ee 0%,#6366f1 55%,#a855f7 100%);   /* signature: logo, active nav, hero rule */
  --dp-grad-ui:linear-gradient(120deg,#0e7490 0%,#4338ca 100%);            /* primary buttons; white text >= 4.5:1 */
  --dp-font-ui:'Inter',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;
  --dp-font-mono:'JetBrains Mono',ui-monospace,monospace;
  --dp-space-1:.25rem; --dp-space-2:.5rem; --dp-space-3:.75rem; --dp-space-4:1rem; --dp-space-6:1.5rem; --dp-space-8:2rem;
  --dp-sidebar-w:248px;
  --dp-text-xs:.72rem; --dp-text-sm:.85rem; --dp-text-md:.95rem; --dp-text-lg:1.2rem; --dp-text-xl:1.6rem; --dp-text-2xl:2.1rem;
  --dp-space-5:1.25rem; --dp-space-10:2.5rem;
  --dp-shadow:0 1px 0 rgba(255,255,255,.04) inset,0 10px 30px -12px rgba(0,0,0,.6);
}
html, body, .stApp, [class*="css"] { font-family:'Inter',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif; }
.stApp {
  color:var(--dp-text);
  background:
    radial-gradient(900px 500px at 6% -12%, rgba(34,211,238,.12), transparent 60%),
    radial-gradient(860px 480px at 100% 0%, rgba(168,85,247,.14), transparent 55%),
    var(--dp-bg);
}
.block-container { padding-top:2.2rem; max-width:1280px; }
header[data-testid="stHeader"] { background:transparent; }

/* ---------- typography ---------- */
h1 { font-weight:700; letter-spacing:-.03em; font-size:2.1rem !important; line-height:1.2;
     background:linear-gradient(120deg,#a5f3fc 0%,#818cf8 55%,#e879f9 100%); -webkit-background-clip:text; background-clip:text; color:transparent; }
h1 + p, h1 + div[data-testid="stCaptionContainer"] { margin-top:.2rem; }
.dp-page-head { display:flex; align-items:flex-start; gap:.8rem; margin:0 0 1.2rem; }
.dp-page-head h1 { margin:0 !important; line-height:1.2; }
.dp-page-head p { margin:.25rem 0 0; color:var(--dp-muted); font-size:.95rem; }
.st-key-dp-head [data-testid="stHorizontalBlock"] { gap:.85rem; align-items:flex-start !important; flex-wrap:nowrap !important; }
.st-key-dp-head [data-testid="stColumn"]:first-child { flex:0 0 34px !important; width:34px !important; min-width:34px !important; }
.st-key-dp-head [data-testid="stColumn"]:last-child { flex:1 1 0 !important; min-width:0 !important; }
.st-key-dp-head h1 { padding:0 !important; }
.st-key-dp-head [data-testid="stCaptionContainer"] { margin-top:.2rem; }
.dp-page-icon { width:34px; height:34px; flex:none; margin-top:2px; border-radius:10px; display:grid; place-items:center; background:var(--dp-grad); box-shadow:0 6px 18px -6px rgba(99,102,241,.7); }
h2,h3 { font-weight:600; letter-spacing:-.02em; }
h2 { font-size:1.35rem !important; margin-top:1.6rem; }
[data-testid="stCaptionContainer"], .stCaption { color:var(--dp-muted); }
code, pre, .dp-mono { font-family:'JetBrains Mono',ui-monospace,monospace !important; }
:not(pre) > code { background:rgba(129,140,248,.12); color:#c7d2fe; border-radius:6px; padding:.1em .4em; }
a { color:var(--dp-accent); }

/* ---------- sidebar ---------- */
section[data-testid="stSidebar"] { background:linear-gradient(180deg,#0a0e18 0%,#06080e 100%); border-right:1px solid var(--dp-border); width:var(--dp-sidebar-w) !important; min-width:var(--dp-sidebar-w) !important; }
.dp-brand-lockup { display:flex; align-items:center; gap:.65rem; padding:.2rem .1rem .9rem; border-bottom:1px solid var(--dp-border); margin-bottom:.8rem; }
.dp-hoverable { border-radius:10px; outline:none; }
.dp-hoverable:focus-visible { outline:2px solid var(--dp-accent); outline-offset:3px; }
.dp-mark svg { width:100%; height:100%; display:block; overflow:visible; }
.dp-mark .dp-orbit { transform-origin:32px 32px; transition:transform .6s ease; }
.dp-mark .dp-core { transform-origin:32px 32px; transition:transform .35s ease; }
.dp-hoverable:hover .dp-orbit, .dp-hoverable:focus-visible .dp-orbit, .dp-hoverable:active .dp-orbit { transform:rotate(90deg); }
.dp-hoverable:hover .dp-core, .dp-hoverable:focus-visible .dp-core, .dp-hoverable:active .dp-core { transform:scale(1.12); }
.dp-brand-lockup .dp-mark { width:40px; height:40px; flex:none; }
.dp-wordmark b { display:block; font-size:1.02rem; letter-spacing:-.02em; font-weight:700; background:var(--dp-grad); -webkit-background-clip:text; background-clip:text; color:transparent; }
.dp-wordmark small { display:block; color:var(--dp-muted); font-size:.7rem; letter-spacing:.04em; }
@media (max-width: 900px) {
  section[data-testid="stSidebar"] { width:72px !important; min-width:72px !important; }
  .dp-wordmark, .dp-nav-group span, section[data-testid='stSidebar'] [data-testid='stPageLink-NavLink'] p { display:none !important; }
  section[data-testid='stSidebar'] [data-testid='stPageLink-NavLink'] { justify-content:center; }
  .dp-user { justify-content:center; padding:.45rem .2rem; }
  .dp-user > div:last-child { display:none; }
  section[data-testid='stSidebar'] .dp-pill.bad { font-size:0; padding:2px 6px; }
  section[data-testid='stSidebar'] .dp-pill.bad::before { content:"DEV"; font-size:.6rem; }
  section[data-testid='stSidebar'] .st-key-signout button { padding:.45rem 0; }
  section[data-testid='stSidebar'] .st-key-signout button p { font-size:0 !important; }
  section[data-testid='stSidebar'] .st-key-signout button p::before { content:"Exit"; font-size:.72rem; }
}
section[data-testid="stSidebar"] .block-container { padding-top:1rem; }
.dp-user { display:flex; align-items:center; gap:.6rem; padding:.55rem .7rem; border:1px solid var(--dp-border); border-radius:12px; background:rgba(255,255,255,.02); margin-bottom:.5rem; }
.dp-avatar { width:30px; height:30px; border-radius:50%; background:var(--dp-grad-ui); color:#ffffff; font-weight:700; display:grid; place-items:center; font-size:.85rem; flex:none; }
section[data-testid='stSidebar'] .dp-pill.bad { margin-top:.45rem; }
.dp-user span { font-size:.78rem; color:var(--dp-muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; display:block; max-width:150px; }
/* nav items are st.page_link (app.py); the active item sits in a container keyed nav-on-* */
section[data-testid='stSidebar'] div[data-testid='stVerticalBlock'] { gap:.1rem; }
section[data-testid='stSidebar'] [data-testid='stElementContainer'] { margin-bottom:0; }
section[data-testid='stSidebar'] [class*='st-key-nav-'] { margin:0; padding:0; }
section[data-testid='stSidebar'] [data-testid='stPageLink-NavLink'] { display:flex; align-items:center; gap:.65rem; padding:.45rem .7rem; margin:1px 0;
  border-radius:10px; border:1px solid transparent; color:#cbd5e1; text-decoration:none; font-size:.9rem; font-weight:500;
  transition:background .15s, color .15s, border-color .15s; }
section[data-testid='stSidebar'] [data-testid='stPageLink-NavLink'] [data-testid='stIconMaterial'] { font-size:1.15rem; color:var(--dp-muted); }
section[data-testid='stSidebar'] [data-testid='stPageLink-NavLink']:hover { background:rgba(129,140,248,.1); color:var(--dp-text); }
section[data-testid='stSidebar'] [data-testid='stPageLink-NavLink']:focus-visible { outline:2px solid var(--dp-accent); outline-offset:1px; }
section[data-testid='stSidebar'] [class*='st-key-nav-on-'] [data-testid='stPageLink-NavLink'] { color:var(--dp-text); font-weight:600;
  background:linear-gradient(90deg,rgba(34,211,238,.18),rgba(99,102,241,.13) 55%,rgba(168,85,247,.10)); border-color:var(--dp-border-strong); box-shadow:inset 3px 0 0 var(--dp-accent); }
section[data-testid='stSidebar'] [class*='st-key-nav-on-'] [data-testid='stIconMaterial'] { color:var(--dp-accent); }
section[data-testid='stSidebar'] [data-testid='stPageLink-NavLink'] { transition:background .15s, color .15s, border-color .15s; }

/* ---------- surfaces ---------- */
.dp-card, div[data-testid="stMetric"], [data-testid="stExpander"], div[data-testid="stForm"] {
  background:linear-gradient(180deg,rgba(255,255,255,.035),rgba(255,255,255,.015));
  border:1px solid var(--dp-border); border-radius:var(--dp-radius); box-shadow:var(--dp-shadow); backdrop-filter:blur(6px);
}
.dp-card { padding:1.05rem 1.25rem; }
div[data-testid="stMetric"] { padding:.9rem 1.1rem; position:relative; overflow:hidden; transition:transform .18s, border-color .18s; }
div[data-testid="stMetric"]::before { content:""; position:absolute; inset:0 0 auto 0; height:2px; background:var(--dp-grad); opacity:.8; }
div[data-testid="stMetric"]:hover { transform:translateY(-2px); border-color:var(--dp-border-strong); }
div[data-testid="stMetricLabel"] { color:var(--dp-muted); font-size:.78rem; text-transform:uppercase; letter-spacing:.06em; }
div[data-testid="stMetricValue"] { font-weight:700; letter-spacing:-.02em; }
[data-testid="stExpander"] summary { font-weight:500; }
[data-testid="stDataFrame"] { border:1px solid var(--dp-border); border-radius:12px; overflow:hidden; }

/* ---------- hero ---------- */
.dp-hero { position:relative; padding:1.5rem 1.6rem; border-radius:18px; border:1px solid var(--dp-border-strong); overflow:hidden; margin:.2rem 0 1.4rem;
  background:linear-gradient(120deg,rgba(34,211,238,.12),rgba(99,102,241,.12) 55%,rgba(168,85,247,.10)), var(--dp-panel); box-shadow:var(--dp-shadow); }
.dp-hero::before { content:""; position:absolute; inset:0 0 auto 0; height:2px; background:var(--dp-grad); }
.dp-hero::after { content:""; position:absolute; right:-60px; top:-60px; width:220px; height:220px; border-radius:50%;
  background:radial-gradient(circle,rgba(168,85,247,.28),transparent 65%); pointer-events:none; }
.dp-hero h2 { margin:0 0 .25rem !important; font-size:1.55rem !important; }
.dp-hero p { margin:0; color:#b6c2d8; max-width:62ch; }
.dp-hero-mark { float:left; width:44px; height:44px; margin:0 14px 0 0; }
.dp-eyebrow { display:inline-block; font-size:.68rem; letter-spacing:.14em; text-transform:uppercase; color:var(--dp-accent); font-weight:600; margin-bottom:.45rem; }

/* ---------- KPI cards ---------- */
.dp-kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:.85rem; margin:.4rem 0 1.1rem; }
.dp-kpi { position:relative; padding:1rem 1.1rem; border-radius:var(--dp-radius); border:1px solid var(--dp-border); background:linear-gradient(180deg,rgba(255,255,255,.04),rgba(255,255,255,.012));
  box-shadow:var(--dp-shadow); transition:transform .18s, border-color .18s; animation:dp-rise .4s ease both; }
.dp-kpi:hover { transform:translateY(-2px); border-color:var(--dp-border-strong); }
.dp-kpi .ic { position:absolute; right:.9rem; top:.8rem; display:flex; color:var(--dp-accent); opacity:.9; }
.dp-kpi .lb { padding-right:1.6rem; color:var(--dp-muted); font-size:.72rem; text-transform:uppercase; letter-spacing:.08em; font-weight:500; }
.dp-kpi .vl { font-size:1.75rem; font-weight:700; letter-spacing:-.03em; margin:.15rem 0 .1rem; }
.dp-kpi .sb { color:var(--dp-muted); font-size:.78rem; }
.dp-kpi .sb.up { color:var(--dp-ok); } .dp-kpi .sb.down { color:var(--dp-bad); }
.dp-kpi.accent { border-color:rgba(34,211,238,.35); background:linear-gradient(180deg,rgba(34,211,238,.10),rgba(168,85,247,.05)); }

/* ---------- pills / chips ---------- */
.dp-pill { display:inline-block; padding:2px 10px; border-radius:999px; font-size:.72rem; font-weight:500; border:1px solid var(--dp-border-strong); color:var(--dp-muted); margin:0 6px 4px 0; background:rgba(255,255,255,.02); }
.dp-pill.ok { color:var(--dp-ok); border-color:rgba(52,211,153,.4); background:rgba(52,211,153,.08); }
.dp-pill.bad { color:var(--dp-bad); border-color:rgba(248,113,113,.4); background:rgba(248,113,113,.08); }
.dp-pill.warn { color:var(--dp-warn); border-color:rgba(251,191,36,.4); background:rgba(251,191,36,.08); }
.dp-chips { display:flex; flex-wrap:wrap; gap:.4rem; margin:.5rem 0 .2rem; }
.dp-chip { display:inline-flex; align-items:center; gap:.35rem; padding:3px 10px; border-radius:999px; font-size:.72rem; color:#cbd5e1; background:rgba(148,163,184,.09); border:1px solid var(--dp-border); }
.dp-chip.fast { color:#fcd34d; background:rgba(251,191,36,.09); border-color:rgba(251,191,36,.35); }
.dp-chip.std { color:#a5b4fc; background:rgba(129,140,248,.1); border-color:rgba(129,140,248,.35); }
.dp-cite { border-left:3px solid var(--dp-accent); padding:.45rem .85rem; margin:.4rem 0; background:rgba(34,211,238,.05); border-radius:0 10px 10px 0; font-size:.85rem; }

/* ---------- chat ---------- */
[data-testid="stChatMessage"] { background:rgba(255,255,255,.025); border:1px solid var(--dp-border); border-radius:16px; padding:1rem 1.1rem; margin-bottom:.7rem; animation:dp-rise .3s ease both; }
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) { background:linear-gradient(120deg,rgba(45,212,191,.07),rgba(99,102,241,.08)); }
[data-testid="stBottom"], [data-testid="stBottom"] > div, [data-testid="stBottomBlockContainer"] { background:var(--dp-bg, #070b13) !important; }
[data-testid="stChatInput"] > div, [data-testid="stChatInput"] textarea { background:var(--dp-panel2, #111827) !important; color:var(--dp-text, #e5e7eb) !important; }
[data-testid="stChatInput"] textarea::placeholder { color:var(--dp-muted, #94a3b8) !important; opacity:1; }
[data-testid="stChatInput"] button { color:var(--dp-text, #e5e7eb); }
[data-testid="stChatInput"] { border-radius:16px; border:1px solid var(--dp-border-strong); box-shadow:0 8px 30px -10px rgba(99,102,241,.45); }
[data-testid="stChatInput"]:focus-within { border-color:var(--dp-accent); }
[data-testid="stStatus"] { border-radius:14px !important; border:1px solid var(--dp-border-strong) !important; background:rgba(255,255,255,.025) !important; }
.dp-empty { text-align:center; padding:2.4rem 1rem 1rem; }
.dp-empty .big { display:flex; justify-content:center; color:var(--dp-accent); margin-bottom:.2rem; } .dp-empty h3 { margin:.4rem 0 .2rem; } .dp-empty p { color:var(--dp-muted); margin:0 auto 1rem; max-width:52ch; }

/* ---------- controls ---------- */
.stButton>button, .stDownloadButton>button { border-radius:10px; border:1px solid var(--dp-border-strong); background:rgba(255,255,255,.03); transition:transform .12s, border-color .15s, background .15s; font-weight:500; }
.stButton>button:hover { border-color:var(--dp-accent); background:rgba(34,211,238,.08); transform:translateY(-1px); }
.stButton>button:active { transform:translateY(0); }
.stButton>button[kind="primary"] { background:var(--dp-grad-ui); border:0; color:#ffffff; font-weight:600; box-shadow:0 8px 22px -10px rgba(99,102,241,.8); }
.stButton>button[kind="primary"]:hover { filter:brightness(1.08); }
.stButton>button:focus-visible, [data-baseweb="tab"]:focus-visible { outline:2px solid var(--dp-accent); outline-offset:2px; }
[data-testid="stExpander"] summary:focus-visible { outline:2px solid var(--dp-accent); outline-offset:2px; border-radius:10px; }
[data-testid="stChatInput"]:has(textarea:focus-visible) { outline:2px solid var(--dp-accent); outline-offset:2px; }
[data-baseweb="tab-list"] { gap:.3rem; border-bottom:1px solid var(--dp-border); }
[data-baseweb="tab"] { border-radius:10px 10px 0 0; padding:.55rem .9rem; color:var(--dp-muted); }
[data-baseweb="tab"][aria-selected="true"] { color:var(--dp-text); background:rgba(129,140,248,.1); }
[data-testid="stProgress"] > div > div > div { background:var(--dp-grad); }
input, textarea, [data-baseweb="select"] > div { border-radius:10px !important; }

/* ---------- section headings ---------- */
.dp-section { display:flex; align-items:center; gap:.6rem; margin:1.6rem 0 .7rem; }
.dp-section h3 { margin:0 !important; font-size:1.05rem !important; font-weight:600; color:var(--dp-text); white-space:nowrap; }
.dp-section::after { content:''; flex:1; height:1px; background:linear-gradient(90deg,var(--dp-border-strong),transparent); }
.dp-section small { color:var(--dp-muted); font-size:.78rem; white-space:nowrap; }

/* ---------- status pill (backend health) ---------- */
.dp-status { display:inline-flex; align-items:center; gap:.45rem; padding:4px 11px 4px 9px; border-radius:999px; font-size:.74rem; font-weight:500;
  border:1px solid var(--dp-border-strong); background:rgba(255,255,255,.03); color:var(--dp-text); }
.dp-status::before { content:''; width:7px; height:7px; border-radius:50%; background:var(--dp-muted); }
.dp-status.ok::before { background:var(--dp-ok); box-shadow:0 0 0 3px rgba(52,211,153,.18); }
.dp-status.bad::before { background:var(--dp-bad); box-shadow:0 0 0 3px rgba(248,113,113,.18); }
.dp-status.warn::before { background:var(--dp-warn); box-shadow:0 0 0 3px rgba(251,191,36,.18); }

/* ---------- sidebar nav group label ---------- */
.dp-nav-group { display:flex; align-items:center; gap:.45rem; font-size:.68rem; letter-spacing:.12em; text-transform:uppercase; color:#a5b4fc; font-weight:600; margin:0 .5rem .7rem; }
section[data-testid='stSidebar'] [data-testid='stElementContainer']:has(.dp-nav-group) { margin-top:1.1rem; margin-bottom:.6rem; height:auto; min-height:2.1rem; display:flex; align-items:flex-end; }
section[data-testid='stSidebar'] [data-testid='stMarkdownContainer']:has(.dp-nav-group) { width:100%; }
.dp-nav-group svg { flex:none; opacity:.9; }

/* ---------- empty state icon ---------- */
.dp-empty-icon { width:56px; height:56px; margin:0 auto .6rem; border-radius:16px; display:grid; place-items:center; font-size:1.6rem;
  background:linear-gradient(135deg,rgba(45,212,191,.16),rgba(99,102,241,.18)); border:1px solid var(--dp-border-strong); }

/* ---------- form inputs (dark) ---------- */
[data-testid='stWidgetLabel'] p, [data-testid='stWidgetLabel'] label { color:#cbd5e1 !important; font-size:.85rem; font-weight:500; }
[data-testid='stTextInput'] div:has(> input), [data-testid='stNumberInput'] div:has(> input), [data-testid='stSelectbox'] div[role='combobox'] { background:var(--dp-panel2) !important; border-color:var(--dp-border-strong) !important; color:var(--dp-text) !important; }
[data-testid='stTextInput'] input, [data-testid='stNumberInput'] input, [data-testid='stSelectbox'] div[role='combobox'] span, [data-testid='stSelectbox'] div[role='combobox'] div { color:var(--dp-text) !important; background:transparent !important; }
[data-testid='stTextInput'] div:has(> input):focus-within, [data-testid='stSelectbox'] div[role='combobox']:focus-within { border-color:var(--dp-accent) !important; box-shadow:0 0 0 1px var(--dp-accent); }
.st-key-login-card div[data-testid='stForm'] { background:none !important; border:0 !important; box-shadow:none !important; padding:0 !important; }
.st-key-login-card [data-testid='stVerticalBlock'] { gap:.8rem; }
[data-testid='stAlert'] { background:rgba(251,191,36,.08) !important; }
button[data-testid='stBaseButton-primary'], button[data-testid='stBaseButton-primaryFormSubmit'], .stButton>button[kind='primary'] { background:var(--dp-grad-ui) !important; border:0 !important; color:#ffffff !important; font-weight:600; box-shadow:0 8px 22px -10px rgba(99,102,241,.8); }
[data-testid='stSelectbox'] > div > div, [data-testid='stSelectbox'] > div > div > div { background:var(--dp-panel2) !important; color:var(--dp-text) !important; border-color:var(--dp-border-strong) !important; }
[data-testid='stSelectbox'] svg { fill:var(--dp-muted) !important; }
[data-testid='stSelectbox'] div[role='combobox'] *, [data-testid='stSelectbox'] input { color:var(--dp-text) !important; -webkit-text-fill-color:var(--dp-text) !important; }
[data-testid='stAlertContainer'], [data-testid='stAlert'] > div { background:rgba(251,191,36,.08) !important; color:#fde68a !important; }

/* ---------- login screen ---------- */
.dp-login-hero { display:flex; flex-direction:column; align-items:center; text-align:center; padding:2.5rem 1rem 1.5rem; }
.dp-login-mark { width:104px; height:104px; display:block; margin-bottom:1.1rem; filter:drop-shadow(0 14px 30px rgba(34,211,238,.28)); }
.dp-login-mark svg { width:100%; height:100%; display:block; overflow:visible; }
.dp-login-hero h1 { margin:0 !important; font-size:2.6rem !important; }
.dp-login-hero p { margin:.6rem auto 0; color:var(--dp-muted); max-width:46ch; font-size:1rem; line-height:1.55; }
.st-key-login-card { max-width:460px; margin:1.2rem auto 0; padding:1.4rem 1.5rem 1.2rem; border-radius:18px; border:1px solid var(--dp-border-strong);
  background:linear-gradient(180deg,rgba(255,255,255,.045),rgba(255,255,255,.015)), var(--dp-panel); box-shadow:var(--dp-shadow); }
.dp-card-title { margin:0 0 .25rem !important; font-size:1.2rem !important; font-weight:600; }
.st-key-login-card [data-testid="stCaptionContainer"] { margin-bottom:.9rem; }
.st-key-login-card div[data-testid="stAlert"] { margin-bottom:.9rem; }
@media (max-width: 760px) { .dp-login-hero h1 { font-size:2rem !important; } .dp-login-mark { width:84px; height:84px; } }

/* ---------- base-theme independence: pin text colours so a missing/light Streamlit base theme cannot dim them ---------- */
section[data-testid='stSidebar'] [data-testid='stPageLink-NavLink'] p { color:#d5deec !important; }
section[data-testid='stSidebar'] [class*='st-key-nav-on-'] [data-testid='stPageLink-NavLink'] p { color:#ffffff !important; }
.stApp [data-testid='stCaptionContainer'], .stApp [data-testid='stCaptionContainer'] p { color:var(--dp-muted) !important; opacity:1 !important; }
.stApp h2, .stApp h3, .stApp [data-testid='stMarkdownContainer'] p, .stApp [data-testid='stWidgetLabel'] p { color:var(--dp-text); }

/* ---------- misc ---------- */
::-webkit-scrollbar { width:10px; height:10px; } ::-webkit-scrollbar-thumb { background:#243049; border-radius:8px; } ::-webkit-scrollbar-track { background:transparent; }
hr { border-color:var(--dp-border) !important; }
@keyframes dp-rise { from { opacity:0; transform:translateY(6px); } to { opacity:1; transform:none; } }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation:none !important; transition:none !important; } }
@media (max-width: 760px) { .block-container { padding:1rem .8rem; } .dp-hero { padding:1.1rem; } h1 { font-size:1.6rem !important; } }
</style>
"""


def apply_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def pill(text: str, kind: str = "") -> str:
    return f"<span class='dp-pill {kind}'>{html.escape(text)}</span>"


_MARK_PATH = Path(__file__).resolve().parents[1] / "assets" / "logo-mark.svg"


def _mark_svg() -> str:
    """Logo mark inline, so its hover/focus motion (see .dp-hoverable in CSS) runs. An <img> cannot animate."""
    try:
        return _MARK_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""


def hero(title: str, subtitle: str, eyebrow: str = "") -> None:
    eb = f"<span class='dp-eyebrow'>{html.escape(eyebrow)}</span><br>" if eyebrow else ""
    mark = _mark_svg()
    img = (
        f"<span class='dp-hoverable dp-mark dp-hero-mark' tabindex='0' role='img' aria-label='DevPilot'>{mark}</span>"
        if mark
        else ""
    )
    st.markdown(
        f"<div class='dp-hero'>{img}{eb}<h2>{html.escape(title)}</h2><p>{html.escape(subtitle)}</p></div>",
        unsafe_allow_html=True,
    )


_HEADER_ICON = (
    "<svg width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='#04121a' stroke-width='2.2' "
    "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
    "<path d='M12 3 3 8l9 5 9-5-9-5Z'/><path d='m3 13 9 5 9-5'/></svg>"
)


_ICON_PATHS = {
    "folder": "<path d='M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z'/>",
    "files": "<path d='M4 6h4l2 2h10v10H4Z'/><path d='M8 4h10v10'/>",
    "database": "<ellipse cx='12' cy='5' rx='8' ry='3'/><path d='M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5'/><path d='M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3'/>",
    "hash": "<path d='M4 9h16M4 15h16M10 3 8 21M16 3l-2 18'/>",
    "tool": "<path d='M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4Z'/>",
    "phone": "<path d='M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2Z'/>",
    "zap": "<path d='M13 2 4 14h7l-1 8 9-12h-7Z'/>",
    "clock": "<circle cx='12' cy='12' r='9'/><path d='M12 7v5l3 2'/>",
    "dollar": "<path d='M12 2v20M17 6H9.5a3 3 0 0 0 0 6h5a3 3 0 0 1 0 6H6'/>",
    "compass": "<circle cx='12' cy='12' r='9'/><path d='m15.5 8.5-2 5-5 2 2-5Z'/>",
}


def icon_svg(name: str, size: int = 18) -> str:
    """Feather-style line icon as inline SVG (stroke uses currentColor). Use instead of emoji."""
    return (
        f"<svg width='{size}' height='{size}' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
        "stroke-width='2' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
        f"{_ICON_PATHS[name]}</svg>"
    )


def page_header(title: str, subtitle: str | None = None) -> None:
    """Page title row: small gradient icon tile, title, and an optional one-line subtitle."""
    with st.container(key="dp-head"):
        icon_col, text_col = st.columns([1, 20])
        icon_col.markdown(f"<span class='dp-page-icon'>{_HEADER_ICON}</span>", unsafe_allow_html=True)
        with text_col:
            st.title(title)  # a real Streamlit title element (accessibility, tests, outline)
            if subtitle:
                st.caption(subtitle)


def section(title: str, caption: str = "") -> None:
    """Section heading with a hairline rule and an optional muted caption."""
    cap = f"<small>{html.escape(caption)}</small>" if caption else ""
    st.markdown(f"<div class='dp-section'><h3>{html.escape(title)}</h3>{cap}</div>", unsafe_allow_html=True)


def status_pill(label: str, state: str = "") -> str:
    """state: 'ok' | 'bad' | 'warn' | ''. Returns HTML (caller renders)."""
    return f"<span class='dp-status {state}'>{html.escape(label)}</span>"


def empty_state(icon: str, title: str, body: str) -> str:
    """Empty-state block: icon tile, title, one-line body. Returns HTML (caller renders)."""
    return (
        "<div class='dp-empty'>"
        f"<div class='dp-empty-icon'>{html.escape(icon)}</div>"
        f"<h3>{html.escape(title)}</h3><p>{html.escape(body)}</p></div>"
    )


def kpi_row(items: list[dict[str, str]]) -> None:
    """items: {label, value, icon?, sub?, trend? ('up'|'down'|''), accent? ('1')}"""
    cards = []
    for i in items:
        cls = "dp-kpi accent" if i.get("accent") else "dp-kpi"
        cards.append(
            f"<div class='{cls}'><span class='ic'>{i.get('icon', '')}</span>"
            f"<div class='lb'>{html.escape(i['label'])}</div><div class='vl'>{html.escape(str(i['value']))}</div>"
            f"<div class='sb {i.get('trend', '')}'>{html.escape(i.get('sub', ''))}&nbsp;</div></div>"
        )
    st.markdown(f"<div class='dp-kpis'>{''.join(cards)}</div>", unsafe_allow_html=True)


def chips(items: list[tuple[str, str]]) -> str:
    """items: (text, kind) where kind is '', 'fast' or 'std'. Returns HTML (caller renders)."""
    return (
        "<div class='dp-chips'>"
        + "".join(f"<span class='dp-chip {k}'>{html.escape(t)}</span>" for t, k in items)
        + "</div>"
    )


def fmt_tokens(n: int | float) -> str:
    n = int(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 10_000:
        return f"{n / 1000:.1f}k"
    return f"{n:,}"
