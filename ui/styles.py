"""Colours and custom CSS: a minimalist beige and brown palette.
To re-theme the app change the values below (and the matching colours in .streamlit/config.toml)."""
import streamlit as st

BG = "#F5EFE6"        # page background (warm beige)
CARD = "#FFFCF7"      # cards (off-white)
LINE = "#E1D6C5"      # thin borders
INK = "#2B211A"       # main text (dark brown-black)
MUTED = "#7A6A5A"     # secondary text
BROWN = "#5C4033"     # primary brown
DARK = "#3A2B22"      # header
CHART = "#8B6B4A"     # chart bars

STATUS_COLORS = {     # (text, background) - muted earth tones that are still easy to tell apart
    "Submitted": ("#6B5B4B", "#EBE2D3"),
    "Assigned": ("#3F5A73", "#DCE6EE"),
    "Accepted": ("#2F5D62", "#D8E8E6"),
    "In Progress": ("#8A5A12", "#F6E7C6"),
    "Needs Inspection": ("#9A4A1C", "#F7DDC9"),
    "Completed": ("#3F6B3A", "#DDEAD5"),
    "Rejected": ("#8E2F2F", "#F4DAD6"),
}
PRIORITY_COLORS = {
    "Critical": ("#FFFFFF", "#A63A2B"),
    "High": ("#FFFFFF", "#C26A2E"),
    "Medium": ("#5C4A1E", "#E8D08E"),
    "Low": ("#3F5B3A", "#D3DFC8"),
}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Fraunces:opsz,wght@9..144,500;9..144,600&display=swap');
html, body, [class*="css"], .stApp {{ font-family: 'Inter', system-ui, sans-serif; color: {INK}; }}
h1, h2, h3, h4 {{ font-family: 'Fraunces', Georgia, serif !important; font-weight: 600 !important; letter-spacing: -.01em; color: {INK}; }}
h4 {{ font-size: 1.05rem !important; margin-top: 1.1rem !important; }}
.stApp {{ background: {BG}; }}
#MainMenu, footer, .stDeployButton, [data-testid="stToolbar"], [data-testid="stDecoration"] {{ display: none !important; }}
header[data-testid="stHeader"] {{ background: transparent; height: 0; }}
.block-container {{ padding-top: 1.2rem !important; padding-bottom: 4rem; max-width: 720px; }}
hr {{ border-color: {LINE} !important; }}

/* ---------- header ---------- */
.app-header {{
    display:flex; align-items:center; justify-content:space-between;
    background: {DARK}; color:#F5EFE6; padding: 16px 20px; border-radius: 14px; margin-bottom: 10px;
}}
.app-header .brand {{ font-family:'Fraunces', Georgia, serif; font-weight:600; font-size:1.45rem; letter-spacing:-.01em; }}
.app-header .who {{ font-size:.78rem; opacity:.85; text-align:right; line-height:1.35; }}
.login-hero {{ text-align:center; padding: 2.2rem 0 1.2rem 0; }}
.login-hero .brand {{ font-family:'Fraunces', Georgia, serif; font-size:2.6rem; font-weight:600; color:{INK}; letter-spacing:-.02em; }}
.login-hero .tag {{ color:{MUTED}; font-size:.95rem; margin-top:.2rem; }}

/* ---------- cards ---------- */
.card {{ background:{CARD}; border:1px solid {LINE}; border-radius:14px; padding:15px 17px; margin: 10px 0 4px 0; }}
.card .top {{ display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; }}
.card .code {{ font-weight:600; color:{INK}; font-size:.9rem; letter-spacing:.02em; }}
.card .desc {{ color:{INK}; margin:9px 0; font-size:.93rem; line-height:1.45; }}
.card .meta {{ color:{MUTED}; font-size:.76rem; line-height:1.5; }}
.badge {{ display:inline-block; padding:3px 10px; border-radius:999px; font-size:.68rem; font-weight:600; margin-left:4px; letter-spacing:.02em; }}
.overdue {{ background:#F4DAD6; color:#8E2F2F; }}

/* ---------- stat boxes (a row that always stays on one line) ---------- */
.stat-row {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(80px, 1fr)); gap:.5rem; margin: 0 0 .6rem 0; }}
.stat {{ background:{CARD}; border:1px solid {LINE}; border-radius:12px; padding:.75rem .3rem; text-align:center; }}
.stat .n {{ font-family:'Fraunces', Georgia, serif; font-size:1.55rem; font-weight:600; color:{INK}; line-height:1.15; }}
.stat .l {{ font-size:.62rem; text-transform:uppercase; letter-spacing:.06em; color:{MUTED}; margin-top:.15rem; }}

/* ---------- notifications ---------- */
.notif {{ background:{CARD}; border:1px solid {LINE}; border-left:3px solid {BROWN}; border-radius:10px; padding:10px 14px; margin:8px 0; font-size:.9rem; }}
.notif.read {{ border-left-color:{LINE}; opacity:.7; }}
.notif .t {{ color:{MUTED}; font-size:.72rem; margin-top:2px; }}

/* ---------- widgets ---------- */
/* keep columns side by side on phones (2 per row) instead of one tall stack */
[data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; gap: .5rem; }}
[data-testid="stColumn"] {{ min-width: calc(50% - .5rem) !important; flex: 1 1 calc(50% - .5rem) !important; }}
.stButton > button, .stFormSubmitButton > button {{
    border-radius:10px; font-weight:500; min-height:2.6rem; width:100%;
    border:1px solid #CDBFA9; background:{CARD}; color:{INK};
}}
.stButton > button:hover {{ border-color:{BROWN}; color:{BROWN}; }}
.stButton > button[kind="primary"], .stFormSubmitButton > button {{ background:{BROWN}; color:#F5EFE6; border:1px solid {BROWN}; }}
.stButton > button[kind="primary"]:hover, .stFormSubmitButton > button:hover {{ background:{DARK}; color:#F5EFE6; border-color:{DARK}; }}
[data-testid="stPopover"] {{ display:flex; justify-content:flex-end; margin-bottom:.4rem; }}
[data-testid="stPopover"] button {{ width:auto !important; min-height:2.1rem; padding:0 1rem; font-size:.85rem; }}
.stTabs [data-baseweb="tab"] {{ font-weight:500; }}
[data-testid="stExpander"] {{ border:1px solid {LINE} !important; border-radius:12px !important; background:{CARD}; }}
[data-testid="stForm"] {{ border:1px solid {LINE} !important; border-radius:14px !important; background:{CARD}; }}
[data-testid="stAlert"] {{ border-radius:12px; }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
