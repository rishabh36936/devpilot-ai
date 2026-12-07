from __future__ import annotations

import streamlit as st

CSS = """
<style>
:root { --dp-bg:#0b0f17; --dp-panel:#121826; --dp-border:#1f2a3d; --dp-accent:#5eead4; --dp-accent2:#818cf8; --dp-text:#e5e9f0; --dp-muted:#8b97ad; }
.stApp { background: var(--dp-bg); color: var(--dp-text); }
section[data-testid="stSidebar"] { background: var(--dp-panel); border-right: 1px solid var(--dp-border); }
h1,h2,h3 { letter-spacing:-0.02em; }
.dp-hero { padding: 2.5rem 0 1rem 0; } .dp-hero h1 { font-size:2.6rem; background: linear-gradient(90deg,var(--dp-accent),var(--dp-accent2)); -webkit-background-clip:text; color:transparent; }
.dp-card { background: var(--dp-panel); border:1px solid var(--dp-border); border-radius:12px; padding:1rem 1.2rem; }
.dp-pill { display:inline-block; padding:2px 10px; border-radius:999px; font-size:.75rem; border:1px solid var(--dp-border); color:var(--dp-muted); margin-right:6px; }
.dp-pill.ok { color:#34d399; border-color:#065f46; } .dp-pill.bad { color:#f87171; border-color:#7f1d1d; } .dp-pill.warn { color:#fbbf24; border-color:#78350f; }
.dp-cite { border-left:3px solid var(--dp-accent2); padding:.4rem .8rem; margin:.4rem 0; background:#0f1524; border-radius:0 8px 8px 0; font-size:.85rem; }
div[data-testid="stMetric"] { background: var(--dp-panel); border:1px solid var(--dp-border); border-radius:12px; padding:.8rem 1rem; }
.stButton>button[kind="primary"] { background: linear-gradient(90deg,#14b8a6,#6366f1); border:0; }
code, pre { font-family: 'JetBrains Mono', ui-monospace, monospace !important; }
</style>
"""


def apply_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def pill(text: str, kind: str = "") -> str:
    return f"<span class='dp-pill {kind}'>{text}</span>"
