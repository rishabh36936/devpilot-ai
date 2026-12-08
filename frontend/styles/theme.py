"""DevPilot design system: one CSS layer + a few HTML component helpers (hero, KPI card, chips, empty state).

Design language: deep-navy canvas with a soft aurora glow, glass panels with 1px hairlines, a teal→indigo accent
gradient, 8-pt spacing, Inter-first type scale, motion limited to short fades/lifts (and disabled for
`prefers-reduced-motion`). Every colour pair used for text meets WCAG AA on its background.
"""

from __future__ import annotations

import html

import streamlit as st

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
:root {
  --dp-bg:#070b13; --dp-panel:#0f1624; --dp-panel2:#131c2e; --dp-border:rgba(148,163,184,.14); --dp-border-strong:rgba(148,163,184,.28);
  --dp-accent:#5eead4; --dp-accent2:#818cf8; --dp-pink:#f472b6; --dp-text:#e6eaf2; --dp-muted:#93a1b8;
  --dp-ok:#34d399; --dp-warn:#fbbf24; --dp-bad:#f87171; --dp-radius:14px;
  --dp-grad:linear-gradient(135deg,#2dd4bf 0%,#6366f1 100%);
  --dp-shadow:0 1px 0 rgba(255,255,255,.04) inset,0 10px 30px -12px rgba(0,0,0,.6);
}
html, body, .stApp, [class*="css"] { font-family:'Inter',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif; }
.stApp {
  color:var(--dp-text);
  background:
    radial-gradient(900px 480px at 8% -10%, rgba(45,212,191,.13), transparent 60%),
    radial-gradient(800px 460px at 100% 0%, rgba(99,102,241,.16), transparent 55%),
    var(--dp-bg);
}
.block-container { padding-top:2.2rem; max-width:1280px; }
header[data-testid="stHeader"] { background:transparent; }

/* ---------- typography ---------- */
h1 { font-weight:700; letter-spacing:-.03em; font-size:2.1rem !important;
     background:linear-gradient(90deg,#f8fafc 0%,#a5b4fc 60%,#5eead4 100%); -webkit-background-clip:text; background-clip:text; color:transparent; }
h2,h3 { font-weight:600; letter-spacing:-.02em; }
h2 { font-size:1.35rem !important; margin-top:1.6rem; }
[data-testid="stCaptionContainer"], .stCaption { color:var(--dp-muted); }
code, pre, .dp-mono { font-family:'JetBrains Mono',ui-monospace,monospace !important; }
:not(pre) > code { background:rgba(129,140,248,.12); color:#c7d2fe; border-radius:6px; padding:.1em .4em; }
a { color:var(--dp-accent); }

/* ---------- sidebar ---------- */
section[data-testid="stSidebar"] { background:linear-gradient(180deg,#0c1322 0%,#0a101c 100%); border-right:1px solid var(--dp-border); }
section[data-testid="stSidebar"] .block-container { padding-top:1rem; }
.dp-brand { display:flex; align-items:center; gap:.65rem; padding:.2rem .1rem .9rem; border-bottom:1px solid var(--dp-border); margin-bottom:.8rem; }
.dp-logo { width:34px; height:34px; border-radius:10px; background:var(--dp-grad); display:grid; place-items:center; font-size:1.05rem;
           box-shadow:0 6px 18px -6px rgba(99,102,241,.7); }
.dp-brand b { font-size:1.02rem; letter-spacing:-.02em; } .dp-brand small { display:block; color:var(--dp-muted); font-size:.7rem; margin-top:-2px; }
.dp-user { display:flex; align-items:center; gap:.6rem; padding:.55rem .7rem; border:1px solid var(--dp-border); border-radius:12px; background:rgba(255,255,255,.02); margin-bottom:.5rem; }
.dp-avatar { width:30px; height:30px; border-radius:50%; background:var(--dp-grad); color:#04121a; font-weight:700; display:grid; place-items:center; font-size:.85rem; flex:none; }
.dp-user span { font-size:.78rem; color:var(--dp-muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; display:block; max-width:150px; }
[data-testid="stSidebarNav"] a { border-radius:10px; margin:1px 0; transition:background .15s; }
[data-testid="stSidebarNav"] a:hover { background:rgba(129,140,248,.1); }
[data-testid="stSidebarNav"] a[aria-current="page"] { background:linear-gradient(90deg,rgba(45,212,191,.16),rgba(99,102,241,.14)); border:1px solid var(--dp-border-strong); }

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
  background:linear-gradient(120deg,rgba(45,212,191,.12),rgba(99,102,241,.16) 55%,rgba(244,114,182,.10)), var(--dp-panel); box-shadow:var(--dp-shadow); }
.dp-hero::after { content:""; position:absolute; right:-60px; top:-60px; width:220px; height:220px; border-radius:50%;
  background:radial-gradient(circle,rgba(129,140,248,.35),transparent 65%); pointer-events:none; }
.dp-hero h2 { margin:0 0 .25rem !important; font-size:1.55rem !important; }
.dp-hero p { margin:0; color:#b6c2d8; max-width:62ch; }
.dp-eyebrow { display:inline-block; font-size:.68rem; letter-spacing:.14em; text-transform:uppercase; color:var(--dp-accent); font-weight:600; margin-bottom:.45rem; }

/* ---------- KPI cards ---------- */
.dp-kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:.85rem; margin:.4rem 0 1.1rem; }
.dp-kpi { position:relative; padding:1rem 1.1rem; border-radius:var(--dp-radius); border:1px solid var(--dp-border); background:linear-gradient(180deg,rgba(255,255,255,.04),rgba(255,255,255,.012));
  box-shadow:var(--dp-shadow); transition:transform .18s, border-color .18s; animation:dp-rise .4s ease both; }
.dp-kpi:hover { transform:translateY(-2px); border-color:var(--dp-border-strong); }
.dp-kpi .ic { position:absolute; right:.9rem; top:.8rem; font-size:1.15rem; opacity:.85; }
.dp-kpi .lb { color:var(--dp-muted); font-size:.72rem; text-transform:uppercase; letter-spacing:.08em; font-weight:500; }
.dp-kpi .vl { font-size:1.75rem; font-weight:700; letter-spacing:-.03em; margin:.15rem 0 .1rem; }
.dp-kpi .sb { color:var(--dp-muted); font-size:.78rem; }
.dp-kpi .sb.up { color:var(--dp-ok); } .dp-kpi .sb.down { color:var(--dp-bad); }
.dp-kpi.accent { border-color:rgba(94,234,212,.35); background:linear-gradient(180deg,rgba(45,212,191,.10),rgba(99,102,241,.05)); }

/* ---------- pills / chips ---------- */
.dp-pill { display:inline-block; padding:2px 10px; border-radius:999px; font-size:.72rem; font-weight:500; border:1px solid var(--dp-border-strong); color:var(--dp-muted); margin:0 6px 4px 0; background:rgba(255,255,255,.02); }
.dp-pill.ok { color:var(--dp-ok); border-color:rgba(52,211,153,.4); background:rgba(52,211,153,.08); }
.dp-pill.bad { color:var(--dp-bad); border-color:rgba(248,113,113,.4); background:rgba(248,113,113,.08); }
.dp-pill.warn { color:var(--dp-warn); border-color:rgba(251,191,36,.4); background:rgba(251,191,36,.08); }
.dp-chips { display:flex; flex-wrap:wrap; gap:.4rem; margin:.5rem 0 .2rem; }
.dp-chip { display:inline-flex; align-items:center; gap:.35rem; padding:3px 10px; border-radius:999px; font-size:.72rem; color:#cbd5e1; background:rgba(148,163,184,.09); border:1px solid var(--dp-border); }
.dp-chip.fast { color:#5eead4; background:rgba(45,212,191,.09); border-color:rgba(45,212,191,.35); }
.dp-chip.std { color:#a5b4fc; background:rgba(129,140,248,.1); border-color:rgba(129,140,248,.35); }
.dp-cite { border-left:3px solid var(--dp-accent2); padding:.45rem .85rem; margin:.4rem 0; background:rgba(129,140,248,.06); border-radius:0 10px 10px 0; font-size:.85rem; }

/* ---------- chat ---------- */
[data-testid="stChatMessage"] { background:rgba(255,255,255,.025); border:1px solid var(--dp-border); border-radius:16px; padding:1rem 1.1rem; margin-bottom:.7rem; animation:dp-rise .3s ease both; }
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) { background:linear-gradient(120deg,rgba(45,212,191,.07),rgba(99,102,241,.08)); }
[data-testid="stChatInput"] { border-radius:16px; border:1px solid var(--dp-border-strong); box-shadow:0 8px 30px -10px rgba(99,102,241,.45); }
[data-testid="stChatInput"]:focus-within { border-color:var(--dp-accent); }
[data-testid="stStatus"] { border-radius:14px !important; border:1px solid var(--dp-border-strong) !important; background:rgba(255,255,255,.025) !important; }
.dp-empty { text-align:center; padding:2.4rem 1rem 1rem; }
.dp-empty .big { font-size:2.4rem; } .dp-empty h3 { margin:.4rem 0 .2rem; } .dp-empty p { color:var(--dp-muted); margin:0 auto 1rem; max-width:52ch; }

/* ---------- controls ---------- */
.stButton>button, .stDownloadButton>button { border-radius:10px; border:1px solid var(--dp-border-strong); background:rgba(255,255,255,.03); transition:transform .12s, border-color .15s, background .15s; font-weight:500; }
.stButton>button:hover { border-color:var(--dp-accent); background:rgba(94,234,212,.07); transform:translateY(-1px); }
.stButton>button:active { transform:translateY(0); }
.stButton>button[kind="primary"] { background:var(--dp-grad); border:0; color:#04121a; font-weight:600; box-shadow:0 8px 22px -10px rgba(99,102,241,.8); }
.stButton>button[kind="primary"]:hover { filter:brightness(1.08); }
.stButton>button:focus-visible, [data-baseweb="tab"]:focus-visible { outline:2px solid var(--dp-accent); outline-offset:2px; }
[data-baseweb="tab-list"] { gap:.3rem; border-bottom:1px solid var(--dp-border); }
[data-baseweb="tab"] { border-radius:10px 10px 0 0; padding:.55rem .9rem; color:var(--dp-muted); }
[data-baseweb="tab"][aria-selected="true"] { color:var(--dp-text); background:rgba(129,140,248,.1); }
[data-testid="stProgress"] > div > div > div { background:var(--dp-grad); }
input, textarea, [data-baseweb="select"] > div { border-radius:10px !important; }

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


def hero(title: str, subtitle: str, eyebrow: str = "") -> None:
    eb = f"<span class='dp-eyebrow'>{html.escape(eyebrow)}</span><br>" if eyebrow else ""
    st.markdown(
        f"<div class='dp-hero'>{eb}<h2>{html.escape(title)}</h2><p>{html.escape(subtitle)}</p></div>",
        unsafe_allow_html=True,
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
