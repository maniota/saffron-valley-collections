"""Visual system for the app: Apple-style type, frosted 'liquid glass' cards, system colours, blue accent."""
from __future__ import annotations

import html

import streamlit as st

ACCENT = "#0071E3"
INK, INK2, INK3 = "#1D1D1F", "#6E6E73", "#86868B"

# Apple system colours, darker text variants for contrast on light glass; (text, tint)
TONES = {
    "green": ("#1E7B34", "rgba(52,199,89,.16)"),
    "blue": ("#0060C7", "rgba(0,122,255,.12)"),
    "red": ("#C4000F", "rgba(255,59,48,.13)"),
    "orange": ("#B53D00", "rgba(255,149,0,.17)"),
    "amber": ("#8A5300", "rgba(255,204,0,.22)"),
    "purple": ("#7A3A9F", "rgba(175,82,222,.14)"),
    "gray": ("#5C5C61", "rgba(142,142,147,.16)"),
}

STATUS_TONE = {"Matched": "green", "Matched - difference explained": "blue", "Needs a person": "red",
               "Not a customer receipt": "gray", "Bounced - reversed": "orange"}
REC_TONE = {"Stop supply": "red", "Escalate (key account)": "orange", "Verify customer": "purple", "Watch": "amber",
            "OK": "green"}
ACTION_TONE = {"Pay": "green", "Pay after call-back": "orange", "Hold": "red", "Exclude": "gray", "Schedule": "blue", "Defer (cash floor)": "orange"}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

/* ---------- two themes: every colour below comes from these variables. The page script sets
   html[data-sv-theme] from Streamlit's own theme, so both always agree. ---------- */
:root {{
  --accent: {ACCENT}; --accent-hover: #0077ED; --ink: {INK}; --ink2: {INK2}; --ink3: {INK3};
  --app-bg: radial-gradient(1100px 620px at 6% -12%, rgba(0,122,255,.20), transparent 62%),
            radial-gradient(900px 560px at 100% -4%, rgba(94,92,230,.15), transparent 60%),
            radial-gradient(1000px 700px at 55% 115%, rgba(90,200,250,.18), transparent 62%), #F5F5F7;
  --bar-bg: rgba(245,245,247,.55);
  --glass-bg: linear-gradient(145deg, rgba(255,255,255,.78) 0%, rgba(255,255,255,.46) 100%);
  --glass-border: rgba(255,255,255,.75);
  --glass-shadow: inset 0 1px 0 rgba(255,255,255,.95), inset 0 -1px 0 rgba(0,0,0,.03),
                  0 10px 34px -8px rgba(16,42,94,.16), 0 2px 6px rgba(16,42,94,.05);
  --sheen: rgba(255,255,255,.85); --edge: rgba(255,255,255,.6); --edge-glow: rgba(255,255,255,.9);
  --seg-bg: rgba(118,118,128,.13); --seg-hover: rgba(255,255,255,.45); --seg-on: rgba(255,255,255,.96);
  --seg-on-shadow: 0 3px 8px rgba(0,0,0,.10), 0 1px 1px rgba(0,0,0,.05);
  --surface: #fff; --surface-line: rgba(0,0,0,.06); --surface-shadow: 0 8px 28px -10px rgba(16,42,94,.14);
  --panel-bg: rgba(255,255,255,.6); --sidebar-bg: rgba(250,250,252,.62); --sidebar-line: rgba(0,0,0,.06);
  --tbl-bg: rgba(255,255,255,.9); --tbl-head: #F2F3F7; --line: rgba(0,0,0,.06); --line2: rgba(0,0,0,.1);
  --row-hover: rgba(0,113,227,.045); --md-tbl-bg: rgba(255,255,255,.7); --md-th: rgba(118,118,128,.08);
  --chip-bg: rgba(0,113,227,.11); --chip-fg: #0060C7; --quiet-hover: rgba(0,113,227,.08);
  --drop-bg: rgba(0,113,227,.05); --drop-line: rgba(0,113,227,.35);
  --card-bg: linear-gradient(145deg, rgba(255,255,255,.95), rgba(255,255,255,.74)); --veil: rgba(242,244,248,.62);
  --ring-core: radial-gradient(circle at 32% 28%, #fff, #E6F0FF); --pill-bg: rgba(255,255,255,.86);
  --green-fg: #1E7B34; --green-bg: rgba(52,199,89,.16);   --blue-fg: #0060C7;   --blue-bg: rgba(0,122,255,.12);
  --red-fg: #C4000F;   --red-bg: rgba(255,59,48,.13);     --orange-fg: #B53D00; --orange-bg: rgba(255,149,0,.17);
  --amber-fg: #8A5300; --amber-bg: rgba(255,204,0,.22);   --purple-fg: #7A3A9F; --purple-bg: rgba(175,82,222,.14);
  --gray-fg: #5C5C61;  --gray-bg: rgba(142,142,147,.16);
  color-scheme: light;
}}
html[data-sv-theme="dark"] {{
  --accent: #0A84FF; --accent-hover: #409CFF; --ink: #F5F5F7; --ink2: #A1A1A6; --ink3: #8E8E93;
  --app-bg: radial-gradient(1100px 620px at 6% -12%, rgba(10,132,255,.22), transparent 62%),
            radial-gradient(900px 560px at 100% -4%, rgba(94,92,230,.18), transparent 60%),
            radial-gradient(1000px 700px at 55% 115%, rgba(100,210,255,.09), transparent 62%), #000;
  --bar-bg: rgba(0,0,0,.5);
  --glass-bg: linear-gradient(145deg, rgba(44,44,46,.80) 0%, rgba(28,28,30,.62) 100%);
  --glass-border: rgba(255,255,255,.09);
  --glass-shadow: inset 0 1px 0 rgba(255,255,255,.06), 0 16px 44px -18px rgba(0,0,0,.65), 0 2px 6px rgba(0,0,0,.3);
  --sheen: rgba(255,255,255,.07); --edge: rgba(255,255,255,.05); --edge-glow: rgba(255,255,255,.06);
  --seg-bg: rgba(118,118,128,.24); --seg-hover: rgba(255,255,255,.07); --seg-on: #636366;
  --seg-on-shadow: 0 3px 8px rgba(0,0,0,.35);
  --surface: #1C1C1E; --surface-line: rgba(255,255,255,.08); --surface-shadow: 0 10px 30px -12px rgba(0,0,0,.6);
  --panel-bg: rgba(28,28,30,.62); --sidebar-bg: rgba(18,18,20,.72); --sidebar-line: rgba(255,255,255,.07);
  --tbl-bg: rgba(28,28,30,.92); --tbl-head: #2C2C2E; --line: rgba(255,255,255,.07); --line2: rgba(255,255,255,.12);
  --row-hover: rgba(10,132,255,.10); --md-tbl-bg: rgba(28,28,30,.7); --md-th: rgba(118,118,128,.18);
  --chip-bg: rgba(10,132,255,.22); --chip-fg: #64B5FF; --quiet-hover: rgba(10,132,255,.14);
  --drop-bg: rgba(10,132,255,.08); --drop-line: rgba(10,132,255,.45);
  --card-bg: linear-gradient(145deg, rgba(44,44,46,.96), rgba(28,28,30,.90)); --veil: rgba(0,0,0,.55);
  --ring-core: radial-gradient(circle at 32% 28%, #3A3A3C, #1C1C1E); --pill-bg: rgba(44,44,46,.9);
  --green-fg: #30D158; --green-bg: rgba(48,209,88,.18);   --blue-fg: #64B5FF;   --blue-bg: rgba(10,132,255,.20);
  --red-fg: #FF6961;   --red-bg: rgba(255,69,58,.20);     --orange-fg: #FFB340; --orange-bg: rgba(255,159,10,.20);
  --amber-fg: #FFD60A; --amber-bg: rgba(255,214,10,.18);  --purple-fg: #DA8FFF; --purple-bg: rgba(191,90,242,.20);
  --gray-fg: #AEAEB2;  --gray-bg: rgba(142,142,147,.22);
  color-scheme: dark;
}}
.t-green {{ color: var(--green-fg); background: var(--green-bg); }} .t-blue {{ color: var(--blue-fg); background: var(--blue-bg); }}
.t-red {{ color: var(--red-fg); background: var(--red-bg); }} .t-orange {{ color: var(--orange-fg); background: var(--orange-bg); }}
.t-amber {{ color: var(--amber-fg); background: var(--amber-bg); }} .t-purple {{ color: var(--purple-fg); background: var(--purple-bg); }}
.t-gray {{ color: var(--gray-fg); background: var(--gray-bg); }}
.d-green {{ background: var(--green-fg); }} .d-blue {{ background: var(--blue-fg); }} .d-red {{ background: var(--red-fg); }}
.d-orange {{ background: var(--orange-fg); }} .d-amber {{ background: var(--amber-fg); }} .d-purple {{ background: var(--purple-fg); }}
.d-gray {{ background: var(--gray-fg); }}
.c-green {{ color: var(--green-fg); }} .c-red {{ color: var(--red-fg); }} .c-orange {{ color: var(--orange-fg); }}
.c-ink2 {{ color: var(--ink2); }}

.stApp {{
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", Inter, "Segoe UI", Roboto, sans-serif;
  color: var(--ink); background: var(--app-bg); background-attachment: fixed;
  -webkit-font-smoothing: antialiased;
}}
header[data-testid="stHeader"] {{ background: var(--bar-bg); backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%); }}
.block-container {{ padding-top: 5rem; max-width: 1380px; }}
h1, h2, h3, [data-testid="stHeading"] * {{ letter-spacing: -.022em; color: var(--ink); }}
h3 {{ font-weight: 650 !important; font-size: 1.35rem !important; }}

/* ---------- liquid glass ---------- */
.glass {{
  position: relative; isolation: isolate;
  background: var(--glass-bg);
  backdrop-filter: blur(26px) saturate(185%); -webkit-backdrop-filter: blur(26px) saturate(185%);
  border: 1px solid var(--glass-border);
  border-radius: 22px;
  box-shadow: var(--glass-shadow);
  overflow: hidden;
}}
.glass::before {{  /* specular sheen across the top */
  content: ""; position: absolute; inset: 0; z-index: -1; pointer-events: none; border-radius: inherit;
  background: radial-gradient(120% 70% at 20% -20%, var(--sheen), transparent 55%);
}}
.glass::after {{  /* faint edge refraction */
  content: ""; position: absolute; inset: 0; pointer-events: none; border-radius: inherit;
  box-shadow: inset 0 0 0 .5px var(--edge), inset 0 18px 30px -24px var(--edge-glow);
}}

/* ---------- hero ---------- */
.eyebrow {{ font-size: 13px; font-weight: 600; color: var(--accent); letter-spacing: .01em; text-transform: none; }}
.title {{ font-size: 40px; font-weight: 700; letter-spacing: -.03em; line-height: 1.08; margin: 4px 0 8px; color: var(--ink); }}
.meta {{ font-size: 13px; color: var(--ink2); margin-bottom: 20px; }}

/* ---------- KPI cards: one grid, so every card in a row is the same size ---------- */
.kpis {{ display: grid; gap: 14px; margin: 2px 0 26px; grid-auto-rows: 1fr; }}
.kpi {{ display: flex; flex-direction: column; padding: 18px 20px 16px; min-height: 150px; }}
.kpi .l {{ display: flex; align-items: center; gap: 8px; font-size: 13.5px; font-weight: 700; color: var(--ink); }}
.kpi .dot {{ width: 8px; height: 8px; border-radius: 50%; flex: none; }}
.kpi .v {{ font-size: 31px; font-weight: 650; letter-spacing: -.028em; line-height: 1.1; margin-top: 10px;
  font-variant-numeric: tabular-nums; color: var(--ink); white-space: nowrap; }}
.kpi .v small {{ font-size: 17px; font-weight: 600; color: var(--ink2); margin-left: 3px; letter-spacing: -.01em; }}
.kpi .s {{ margin-top: auto; padding-top: 12px; font-size: 12.5px; line-height: 1.4; color: var(--ink2); }}
.kpi.accent .v {{ color: var(--accent); }}
.kpi.alert .v {{ color: var(--red-fg); }}

/* ---------- tabs as a segmented control (Streamlit 1.6x uses React Aria tabs) ---------- */
.stTabs [role="tablist"] {{ gap: 1px; padding: 4px; border-radius: 13px; width: fit-content; max-width: 100%;
  height: auto; background: var(--seg-bg); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px);
  overflow-x: auto; }}
.stTabs [role="tablist"]::after, .stTabs .react-aria-SelectionIndicator {{ display: none !important; }}
.stTabs [role="tab"] {{ height: 34px; padding: 0 9px; margin: 0; border-radius: 10px; background: transparent;
  white-space: nowrap; transition: background .2s ease, box-shadow .2s ease; }}
.stTabs [role="tab"] p {{ font-size: 13px; font-weight: 500; color: var(--ink) !important; }}
.stTabs [role="tab"]:hover {{ background: var(--seg-hover); }}
.stTabs [role="tab"][aria-selected="true"] {{ background: var(--seg-on); box-shadow: var(--seg-on-shadow); }}
.stTabs [role="tab"][aria-selected="true"] p {{ font-weight: 600; }}
.stTabs [role="tabpanel"] {{ padding-top: 18px; }}
/* Files & settings and Downloads sit on the left, set apart from the working tabs by a hairline */
.stTabs [role="tablist"] > [role="tab"] {{ position: relative; }}
.stTabs [role="tablist"] > [role="tab"]:nth-of-type(3) {{ margin-left: 9px; }}
.stTabs [role="tablist"] > [role="tab"]:nth-of-type(3)::before {{ content: ""; position: absolute; left: -6px; top: 9px; bottom: 9px;
  width: 1px; background: var(--line2); pointer-events: none; }}

/* multiselect chips: tinted, not solid */
[data-baseweb="tag"] {{ background: var(--chip-bg) !important; border-radius: 8px !important; }}
[data-baseweb="tag"] span, [data-baseweb="tag"] svg {{ color: var(--chip-fg) !important; fill: var(--chip-fg) !important; }}

/* ---------- surfaces ---------- */
[data-testid="stDataFrame"], [data-testid="stTable"] {{ border-radius: 16px; overflow: hidden;
  border: 1px solid var(--surface-line); box-shadow: var(--surface-shadow); background: var(--surface); }}
[data-testid="stExpander"] details {{ border-radius: 16px; border: 1px solid var(--glass-border);
  background: var(--panel-bg); backdrop-filter: blur(22px); -webkit-backdrop-filter: blur(22px);
  box-shadow: 0 6px 22px -10px rgba(16,42,94,.14); }}
[data-testid="stAlert"] {{ border-radius: 16px; }}
section[data-testid="stSidebar"] {{ background: var(--sidebar-bg); backdrop-filter: blur(30px) saturate(180%);
  -webkit-backdrop-filter: blur(30px) saturate(180%); border-right: 1px solid var(--sidebar-line); }}
section[data-testid="stSidebar"] > div {{ background: transparent; }}
.stElementContainer:has(iframe[srcdoc*="stActiveTheme"]) {{ display: none; }}
/* a visual that sizes its own frame (it sets the frame's height) gets a box that follows the frame. Frames that
   don't (the theme switch, the money map) keep Streamlit's own sizing. */
[data-testid="stElementContainer"]:has(> iframe[style*="height"]) {{ height: auto !important; flex: 0 0 auto !important; }}
/* page menu: app-style rows, the active page in the accent colour */
[data-testid="stSidebarNav"] a {{ border-radius: 10px; padding: 6px 10px; margin: 1px 0; }}
[data-testid="stSidebarNav"] a:hover {{ background: var(--quiet-hover); }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: var(--chip-bg); }}
[data-testid="stSidebarNav"] a[aria-current="page"] span {{ color: var(--accent) !important; font-weight: 650; }}
[data-testid="stSidebarNavSeparator"] {{ margin: 6px 0 2px; }}
.stButton button, .stDownloadButton button {{ border-radius: 980px; border: none; background: var(--accent); color: #fff;
  font-weight: 500; padding: .5rem 1.15rem; box-shadow: 0 4px 12px -4px rgba(0,113,227,.55); }}
.stButton button:hover, .stDownloadButton button:hover {{ background: var(--accent-hover); color: #fff; }}
.stButton button p, .stDownloadButton button p {{ color: #fff; }}
/* tertiary buttons (Sign out) stay quiet: text only */
.stButton button[data-testid="stBaseButton-tertiary"] {{ background: transparent; color: var(--ink2); padding: 2px 4px; min-height: 0; box-shadow: none; }}
.stButton button[data-testid="stBaseButton-tertiary"]:hover {{ background: var(--quiet-hover); color: var(--accent); }}
.stButton button[data-testid="stBaseButton-tertiary"] p {{ color: inherit; }}
[data-testid="stCaptionContainer"] {{ color: var(--ink2); }}
.stMarkdown table {{ border-collapse: separate; border-spacing: 0; border-radius: 14px; overflow: hidden;
  background: var(--md-tbl-bg); border: 1px solid var(--line); }}
.stMarkdown th {{ background: var(--md-th); font-weight: 600; }}
.stMarkdown th, .stMarkdown td {{ border: none !important; border-bottom: 1px solid var(--line) !important; padding: 8px 14px !important; }}

/* ---------- Files & settings: each group is a glass card, and the drop zone looks like one ---------- */
div[class*="st-key-card_"] {{ position: relative; padding: 18px 20px 16px; border-radius: 20px; background: var(--glass-bg);
  border: 1px solid var(--glass-border); box-shadow: var(--glass-shadow); backdrop-filter: blur(22px) saturate(180%);
  -webkit-backdrop-filter: blur(22px) saturate(180%); margin-bottom: 6px; }}
[data-testid="stLayoutWrapper"]:has(> div[class*="st-key-card_"]) {{ flex: 1 1 auto; }}  /* side-by-side cards match */
.sv-sec {{ font-size: 15px; font-weight: 700; letter-spacing: -.01em; color: var(--ink); }}
.sv-sec-s {{ font-size: 12.5px; color: var(--ink2); line-height: 1.45; margin-top: 2px; }}
.st-key-card_add [data-testid="stFileUploaderDropzone"] {{ border: 1.5px dashed var(--drop-line); background: var(--drop-bg);
  border-radius: 16px; padding: 26px 18px; transition: background .2s ease, border-color .2s ease; }}
.st-key-card_add [data-testid="stFileUploaderDropzone"]:hover {{ border-color: var(--accent); }}
.sv-file {{ display: flex; gap: 10px; align-items: flex-start; padding: 9px 12px; margin: 6px 0; border-radius: 12px;
  background: var(--panel-bg); border: 1px solid var(--line); font-size: 13px; line-height: 1.4; }}
.sv-file .i {{ flex: none; width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center;
  font-size: 12px; font-weight: 800; margin-top: 1px; }}
.sv-file b {{ display: block; color: var(--ink); font-weight: 650; overflow-wrap: anywhere; }}
.sv-file span {{ color: var(--ink2); }}

/* ---------- decisions: a tick list of what the rules left to a person ---------- */
.dl-head {{ display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; margin: 22px 0 2px; }}
.dl-count {{ font-size: 12.5px; color: var(--ink2); text-align: right; min-width: 150px; white-space: nowrap; }}
.dl-count b {{ color: var(--ink); font-size: 15px; }}
.dl-count i {{ display: block; height: 5px; border-radius: 99px; background: var(--seg-bg); margin-top: 6px; position: relative;
  overflow: hidden; }}
.dl-count i::after {{ content: ""; position: absolute; inset: 0; width: calc(var(--p) * 100%); background: var(--green-fg);
  border-radius: 99px; }}
.dl-row {{ display: flex; gap: 12px; align-items: flex-start; padding: 12px 14px; border-radius: 14px; background: var(--panel-bg);
  border: 1px solid var(--line); }}
.dl-row .tick {{ flex: none; width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; font-size: 12px;
  font-weight: 800; border: 1.5px solid var(--ink3); color: transparent; margin-top: 1px; transition: background .3s, border-color .3s; }}
.dl-row.done .tick {{ background: var(--green-fg); border-color: var(--green-fg); color: #fff; }}
.dl-row.wait .tick {{ border-color: var(--orange-fg); color: var(--orange-fg); }}
.dl-row .t {{ font-size: 14px; font-weight: 650; color: var(--ink); }}
.dl-row .rf {{ font-size: 12px; font-weight: 500; color: var(--ink3); margin-left: 6px; }}
.dl-row .s {{ font-size: 12.5px; color: var(--ink2); margin-top: 3px; line-height: 1.45; }}
.dl-row .s b {{ color: var(--ink); font-weight: 600; }}
.dl-row .q {{ color: var(--orange-fg); font-weight: 600; }}
.dl-row .e {{ color: var(--green-fg); }} .dl-row.wait .e {{ color: var(--orange-fg); }}

/* ---------- account: theme, who is signed in and Sign out, together at the top right ---------- */
.st-key-acct {{ padding-top: 2px; }}
.sv-acct {{ display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--ink2); white-space: nowrap; }}
.sv-acct .av {{ width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; font-size: 12.5px;
  font-weight: 700; color: #fff; background: linear-gradient(145deg, #3D9BFF, #0071E3); box-shadow: 0 3px 8px -3px rgba(0,113,227,.6); }}
.sv-acct b {{ color: var(--ink); font-weight: 650; }}
.st-key-acct [data-testid="stMarkdownContainer"] {{ margin: 0; }}

/* ---------- phones: the same app, laid out for a narrow screen ---------- */
@media (max-width: 640px) {{
  .block-container {{ padding: 3.4rem .85rem 3rem !important; }}
  .title {{ font-size: 27px; line-height: 1.12; }}
  .meta {{ font-size: 12px; margin-bottom: 12px; }}
  .kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: 10px; margin-bottom: 18px; }}
  .kpi {{ min-height: 0; padding: 14px 14px 12px; border-radius: 18px; }}
  .kpi .l {{ font-size: 12.5px; }} .kpi .v {{ font-size: 24px; margin-top: 6px; }} .kpi .s {{ font-size: 11.5px; }}
  .st-key-acct {{ justify-content: flex-start !important; margin: -6px 0 4px; }}
  .stTabs [role="tablist"] {{ border-radius: 12px; }}
  .dl-head {{ flex-direction: column; align-items: flex-start; gap: 6px; }} .dl-count {{ text-align: left; }}
  .dl-row {{ padding: 10px 12px; }} .dl-row .t {{ font-size: 13.5px; }}
  div[class*="st-key-card_"] {{ padding: 14px 14px 12px; border-radius: 18px; }}
  h3 {{ font-size: 1.15rem !important; }}
}}

/* ---------- motion: subtle, once, and never for people who ask for less ---------- */
@keyframes svRise {{ from {{ opacity: 0; transform: translateY(10px) scale(.985); }} }}
@keyframes svFade {{ from {{ opacity: 0; transform: translateY(6px); }} }}
.kpi {{ animation: svRise .65s cubic-bezier(.32,.72,0,1) backwards; }}
.kpis .kpi:nth-child(2) {{ animation-delay: .06s; }} .kpis .kpi:nth-child(3) {{ animation-delay: .12s; }}
.kpis .kpi:nth-child(4) {{ animation-delay: .18s; }} .kpis .kpi:nth-child(5) {{ animation-delay: .24s; }}
.kpis .kpi:nth-child(6) {{ animation-delay: .30s; }}
.title, .eyebrow, .meta {{ animation: svFade .7s cubic-bezier(.32,.72,0,1) backwards; }}
.stTabs [role="tabpanel"] {{ animation: svFade .45s cubic-bezier(.32,.72,0,1) backwards; }}
.sv-tbl {{ animation: svFade .55s cubic-bezier(.32,.72,0,1) .12s backwards; }}
.cnt {{ font-variant-numeric: tabular-nums; }}
/* switching theme: one soft cross-fade of the whole page */
::view-transition-old(root), ::view-transition-new(root) {{ animation-duration: .38s; animation-timing-function: cubic-bezier(.32,.72,0,1); }}
@media (prefers-reduced-motion: reduce) {{
  .kpi, .title, .eyebrow, .meta, .stTabs [role="tabpanel"], .sv-tbl {{ animation: none !important; }}
  ::view-transition-old(root), ::view-transition-new(root) {{ animation: none !important; }}
}}
</style>
"""



# Numbers in stat cards count up from 0 the first time each comes into view (once per page load). It changes the
# digits in place and stops if Streamlit updates the number meanwhile, so a card never shows a stale or zero value.
COUNT_UP_JS = r"""(function () {
  if (window.__svCountOn || (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches)) return;
  window.__svCountOn = 1;
  const ease = t => 1 - Math.pow(1 - t, 3);
  const fmt = (v, dec, grp) => grp ? v.toLocaleString("en-IN", { minimumFractionDigits: dec, maximumFractionDigits: dec }) : v.toFixed(dec);
  function start(el) {
    const node = el.firstChild, to = parseFloat(el.dataset.to);
    if (!node || node.nodeType !== 3 || !isFinite(to) || to <= 0) return false;
    el.__fin = node.nodeValue; el.__last = (el.dataset.pre || "") + fmt(0, +el.dataset.dec || 0, el.dataset.grp === "1");
    node.nodeValue = el.__last; return true;
  }
  function run(el) {
    const node = el.firstChild, to = parseFloat(el.dataset.to), dec = +el.dataset.dec || 0, grp = el.dataset.grp === "1";
    const pre = el.dataset.pre || "", t0 = performance.now(), dur = 1200;
    const step = now => {
      if (node.nodeValue !== el.__last) return;          // Streamlit changed the number: leave its value alone
      const k = Math.min(1, (now - t0) / dur);
      el.__last = k < 1 ? pre + fmt(to * ease(k), dec, grp) : el.__fin;
      node.nodeValue = el.__last;
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { io.unobserve(e.target); run(e.target); } }),
                                      { threshold: 0.3 });
  let queued = false;
  const scan = () => { queued = false;
    document.querySelectorAll(".cnt:not([data-seen])").forEach(el => { el.setAttribute("data-seen", "1"); if (start(el)) io.observe(el); }); };
  new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(scan); } })
    .observe(document.body, { childList: true, subtree: true });
  scan();
})();"""


def count_span(value) -> str:
    """A number as a span the count-up script can animate (prefix like ₹ kept, decimals and Indian commas kept)."""
    import re
    text = str(value)
    m = re.fullmatch(r"([^\d\-]*)(\d[\d,]*(?:\.\d+)?)(.*)", text)
    if not m:
        return html.escape(text)
    pre, num, suf = m.groups()
    dec = len(num.split(".")[1]) if "." in num else 0
    return (f"<span class='cnt' data-to='{num.replace(',', '')}' data-dec='{dec}' data-grp='{1 if ',' in num else 0}' "
            f"data-pre='{html.escape(pre, quote=True)}'>{html.escape(pre + num)}</span>{html.escape(suf)}")


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    remember_light_theme()


# Light and dark. Streamlit owns the theme (so its own inputs, menus and grids follow it); this script mirrors it as
# html[data-sv-theme] for the app's CSS and visuals, and lets the header switch change it without a reload.
THEME_JS = r"""(function () {
  const root = document.documentElement, KEY = "stActiveTheme-" + location.pathname + "-v2";
  const put = t => { if (root.getAttribute("data-sv-theme") !== t) root.setAttribute("data-sv-theme", t); };
  try {  // first guess from the saved choice, before Streamlit has painted its theme
    const v = JSON.parse(localStorage.getItem(KEY) || '"Light"');
    put(v === "Dark" || (v === "System" && matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light");
  } catch (e) { put("light"); }
  const lum = c => { const m = (c || "").match(/[\d.]+/g); return m && m.length >= 3 ? (0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]) / 255 : 1; };
  const sync = () => { const bg = getComputedStyle(document.body).backgroundColor;
    if (bg && !/^rgba\(0, 0, 0, 0\)$/.test(bg)) put(lum(bg) < 0.5 ? "dark" : "light"); };
  clearInterval(window.__svThemeSync); window.__svThemeSync = setInterval(sync, 300); sync();
  function themes() {  // Streamlit's theme context, found once in the React tree
    const el = document.getElementById("root"), k = el && Object.keys(el).find(x => x.startsWith("__reactContainer$"));
    const stack = k ? [el[k]] : []; let n = 0;
    while (stack.length && n++ < 20000) { const f = stack.pop(); if (!f) continue; const p = f.memoizedProps;
      if (p && p.theme && typeof p.theme.setTheme === "function" && Array.isArray(p.theme.availableThemes)) return p.theme;
      if (f.sibling) stack.push(f.sibling); if (f.child) stack.push(f.child); }
    return null;
  }
  window.__svTheme = function (name) {  // "Light" or "Dark"
    const t = themes(), want = t && (t.availableThemes.find(x => x.name === "Custom Theme " + name) ||
                                     t.availableThemes.find(x => x.name === name));
    if (!want) { const b = document.querySelector('[data-testid="stMainMenu"] button'); if (b) b.click(); return; }  // fall back to the ⋮ menu
    const go = () => { t.setTheme(want); put(name.toLowerCase()); };
    if (document.startViewTransition && !matchMedia("(prefers-reduced-motion: reduce)").matches)
      document.startViewTransition(() => new Promise(r => { go(); setTimeout(r, 90); }));
    else go();
  };
})();"""

# Streamlit reuses an element's box, and its frame, for another element after a rerun (a tab moved, a warning gone).
# A height a visual set must not outlive it: when a frame gets new content its height is forgotten (a visual that
# sizes itself sets it again once loaded), and boxes left with a fixed height by an older version are cleared.
SIZE_JS = r"""(function () {
  if (window.__svSizeOn) return; window.__svSizeOn = 1;
  const clean = () => document.querySelectorAll('[data-testid="stElementContainer"][style*="flex"]').forEach(b => {
    b.style.height = ""; b.style.flex = ""; });
  new MutationObserver(ms => { let any = false;
    for (const m of ms) {
      if (m.type === "attributes" && m.attributeName === "srcdoc" && m.target.tagName === "IFRAME") {
        m.target.style.height = ""; m.target.removeAttribute("height"); }
      else if (m.type === "childList") any = true; }
    if (any) clean();
  }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["srcdoc"] });
  clean();
})();"""


# Scroll momentum, the way premium web apps feel: the wheel sets a target and the page eases towards it. Inner
# scrollers (tables, the sidebar's editors, open menus) keep their own native scrolling, and so does anyone who
# asks their system for less motion. Visuals (same-origin iframes) hand their wheel to the page too.
SMOOTH_JS = r"""(function () {
  if (window.__svSmoothOn || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  window.__svSmoothOn = 1;
  const SEL = '[data-testid="stMain"], [data-testid="stSidebarContent"]', state = new WeakMap();
  function inner(node, stop, dy) {  // an element between the pointer and the page that can still scroll this way
    for (let n = node; n && n !== stop && n.nodeType === 1; n = n.parentElement) {
      const o = getComputedStyle(n).overflowY;
      if ((o === "auto" || o === "scroll" || o === "overlay") && n.scrollHeight > n.clientHeight + 1 &&
          ((dy < 0 && n.scrollTop > 0) || (dy > 0 && n.scrollTop + n.clientHeight < n.scrollHeight - 1))) return true;
    }
    return false;
  }
  function drive(el, e) {
    let s = state.get(el);
    if (!s) { s = { y: el.scrollTop, to: el.scrollTop, raf: 0, t: 0 }; state.set(el, s);
      el.addEventListener("scroll", () => { if (!s.raf) s.y = s.to = el.scrollTop; }, { passive: true }); }
    if (!s.raf) s.y = s.to = el.scrollTop;
    const unit = e.deltaMode === 1 ? 32 : e.deltaMode === 2 ? el.clientHeight : 1;
    s.to = Math.max(0, Math.min(el.scrollHeight - el.clientHeight, s.to + e.deltaY * unit));
    if (s.raf) return;
    s.t = performance.now();
    const step = now => {
      const k = 1 - Math.pow(1 - 0.11, Math.min(64, now - s.t) / 16.67); s.t = now;   // same feel at 60 or 120 Hz
      s.to = Math.min(s.to, el.scrollHeight - el.clientHeight);
      s.y += (s.to - s.y) * k;
      if (Math.abs(s.to - s.y) < 0.4) { s.y = s.to; el.scrollTop = s.y; s.raf = 0; return; }
      el.scrollTop = s.y; s.raf = requestAnimationFrame(step);
    };
    s.raf = requestAnimationFrame(step);
  }
  function onWheel(e, el, from, stop) {
    if (e.ctrlKey || e.metaKey || Math.abs(e.deltaX) > Math.abs(e.deltaY) || !el) return;
    if (inner(from, stop, e.deltaY)) return;
    e.preventDefault(); drive(el, e);
  }
  addEventListener("wheel", e => { const t = e.target, el = t.closest && t.closest(SEL); onWheel(e, el, t, el); },
                   { passive: false, capture: true });
  const hooked = new WeakSet();
  function hook(f) {
    const attach = () => { try { const d = f.contentDocument; if (!d || d.__svWheel) return; d.__svWheel = 1;
      d.addEventListener("wheel", e => { const el = f.closest(SEL), se = d.scrollingElement;
        if (se && se.scrollHeight > se.clientHeight + 1 && ((e.deltaY < 0 && se.scrollTop > 0) ||
            (e.deltaY > 0 && se.scrollTop + se.clientHeight < se.scrollHeight - 1))) return;   // the visual scrolls itself
        if (getComputedStyle(f).position === "fixed") return;                                  // full-screen visual
        onWheel(e, el, e.target, d.documentElement); }, { passive: false, capture: true }); } catch (x) {} };
    if (!hooked.has(f)) { hooked.add(f); f.addEventListener("load", attach); }
    attach();
  }
  const scan = () => document.querySelectorAll('[data-testid="stMain"] iframe').forEach(hook);
  new MutationObserver(scan).observe(document.body, { childList: true, subtree: true }); scan();
})();"""


def remember_light_theme() -> None:
    """Streamlit draws its loading placeholder in the theme it last saved for this browser, or the system's, hence a
    dark flash on refresh if nothing is saved. A first visit is saved as "Light" the way Streamlit's own theme menu
    does; after that, whatever the person picks (Light or Dark) is kept. Also installs the page scripts, once."""
    import streamlit.components.v1 as components
    import hashlib
    code = THEME_JS + "\n" + SIZE_JS + "\n" + SMOOTH_JS + "\n" + COUNT_UP_JS
    ver = hashlib.sha1(code.encode()).hexdigest()[:10]  # a tab left open across an update picks up the new scripts
    page = """<script type="text/plain" id="svm">__CODE__</script>
<script>
try { const w = window.parent, key = "stActiveTheme-" + w.location.pathname + "-v2";
      if (!w.localStorage.getItem(key)) w.localStorage.setItem(key, JSON.stringify("Light")); } catch (e) {}
try { const w = window.parent, code = document.getElementById("svm").textContent;   // the scripts live in the page,
      if (w.__svMotion !== "__VER__" && code) { const s = w.document.createElement("script");  // so they survive reruns
        s.textContent = code; w.document.head.appendChild(s); w.__svMotion = "__VER__"; } } catch (e) {}
</script>"""
    components.html(page.replace("__VER__", ver).replace("__CODE__", code), height=0)


# The iframe side of the theme contract: each visual mirrors the page's theme and hears when it changes.
IFRAME_THEME_JS = ("(function(){ const set=()=>{ let t='light'; try{ t=window.parent.document.documentElement"
                   ".getAttribute('data-sv-theme')||'light'; }catch(e){} if(document.documentElement.dataset.theme!==t)"
                   "{ document.documentElement.dataset.theme=t; window.dispatchEvent(new Event('svtheme')); } }; set();"
                   " try{ new MutationObserver(set).observe(window.parent.document.documentElement,{attributes:true,"
                   "attributeFilter:['data-sv-theme']}); }catch(e){} })();")


def account_chip(user: str) -> str:
    """Who is signed in: an initial in a circle, then the name."""
    u = html.escape(str(user))
    return f"<div class='sv-acct'><span class='av'>{html.escape(str(user)[:1].upper())}</span><b>{u}</b></div>"


def theme_switch() -> None:
    """The sun / moon switch in the header. It changes Streamlit's theme in place: no reload, nothing re-run."""
    import streamlit.components.v1 as components
    components.html("""<!doctype html><html><head><meta charset="utf-8"><style>
:root { --bg: rgba(118,118,128,.13); --on: #fff; --ink: #1D1D1F; --ink2: #6E6E73; --sh: 0 2px 6px rgba(0,0,0,.12); }
:root[data-theme="dark"] { --bg: rgba(118,118,128,.26); --on: #636366; --ink: #F5F5F7; --ink2: #A1A1A6; --sh: 0 2px 6px rgba(0,0,0,.4); }
html, body { margin: 0; background: transparent; font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", Inter, sans-serif; }
.sw { position: relative; display: inline-flex; padding: 3px; border-radius: 980px; background: var(--bg); }
.sw i { position: absolute; top: 3px; left: 3px; width: 34px; height: 28px; border-radius: 980px; background: var(--on);
  box-shadow: var(--sh); transition: transform .35s cubic-bezier(.32,.72,0,1), background .3s; }
:root[data-theme="dark"] .sw i { transform: translateX(34px); }
button { position: relative; z-index: 1; width: 34px; height: 28px; border: 0; padding: 0; background: none; cursor: pointer;
  color: var(--ink2); display: grid; place-items: center; border-radius: 980px; transition: color .25s; }
button svg { width: 16px; height: 16px; }
:root:not([data-theme="dark"]) #l, :root[data-theme="dark"] #d { color: var(--ink); }
button:focus-visible { outline: 2px solid #0A84FF; outline-offset: 1px; }
@media (prefers-reduced-motion: reduce) { .sw i { transition: none; } }
</style></head><body>
<div class="sw" role="group" aria-label="Theme"><i></i>
<button id="l" title="Light" aria-label="Light mode"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
 stroke-linecap="round"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.2M12 19.3v2.2M4.6 4.6l1.6 1.6M17.8 17.8l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.6 19.4l1.6-1.6M17.8 6.2l1.6-1.6"/></svg></button>
<button id="d" title="Dark" aria-label="Dark mode"><svg viewBox="0 0 24 24" fill="currentColor"><path d="M20.3 14.6A8.6 8.6 0 0 1 9.4 3.7a.6.6 0 0 0-.8-.7 9.6 9.6 0 1 0 12.4 12.4.6.6 0 0 0-.7-.8z"/></svg></button>
</div>
<script>""" + IFRAME_THEME_JS + """
function pick(n) {  // change Streamlit's own theme in place (the same thing its ⋮ menu does), no reload
  const w = window.parent, d = w.document;
  try {
    const el = d.getElementById("root"), k = el && Object.keys(el).find(x => x.startsWith("__reactContainer$"));
    const stack = k ? [el[k]] : []; let t = null, c = 0;
    while (stack.length && c++ < 20000) { const f = stack.pop(); if (!f) continue; const p = f.memoizedProps;
      if (p && p.theme && typeof p.theme.setTheme === "function" && Array.isArray(p.theme.availableThemes)) { t = p.theme; break; }
      if (f.sibling) stack.push(f.sibling); if (f.child) stack.push(f.child); }
    const want = t && (t.availableThemes.find(x => x.name === "Custom Theme " + n) || t.availableThemes.find(x => x.name === n));
    if (!want) { const b = d.querySelector('[data-testid="stMainMenu"] button'); if (b) b.click(); return; }
    const go = () => { t.setTheme(want); d.documentElement.setAttribute("data-sv-theme", n.toLowerCase()); };
    if (d.startViewTransition && !w.matchMedia("(prefers-reduced-motion: reduce)").matches)
      d.startViewTransition(() => new Promise(r => { go(); setTimeout(r, 90); }));
    else go();
  } catch (e) {}
}
document.getElementById("l").onclick = () => pick("Light");
document.getElementById("d").onclick = () => pick("Dark");
</script></body></html>""", width=76, height=34)


def hero(eyebrow: str, title: str, meta: str) -> None:
    st.markdown(f"<div class='eyebrow'>{html.escape(eyebrow)}</div><div class='title'>{html.escape(title)}</div>"
                f"<div class='meta'>{html.escape(meta)}</div>", unsafe_allow_html=True)


def login_screen_css() -> None:
    """Sign-in screen: no sidebar, the form centred in a glass card."""
    st.markdown("""<style>
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] { display: none !important; }
.block-container { padding-top: 12vh !important; }
[data-testid="stForm"] { padding: 22px 26px 8px; border-radius: 24px;
  background: var(--card-bg, linear-gradient(145deg, rgba(255,255,255,.94), rgba(255,255,255,.72)));
  border: 1px solid var(--glass-border); box-shadow: var(--glass-shadow), 0 30px 80px -34px rgba(16,42,94,.38); }
.lg-mark { width: 54px; height: 54px; border-radius: 16px; display: grid; place-items: center; margin-bottom: 14px;
  background: linear-gradient(145deg, #3D9BFF, #0071E3); color: #fff; font-size: 26px; font-weight: 700;
  box-shadow: 0 12px 28px -12px rgba(0,113,227,.7); }
.lg-foot { font-size: 12px; color: var(--ink3); text-align: center; margin-top: 14px; }
</style>""", unsafe_allow_html=True)


def login_header() -> None:
    st.markdown("<div class='lg-mark'>₹</div><div class='eyebrow'>Saffron Valley Foods · Finance</div>"
                "<div class='title' style='font-size:32px'>Sign in</div>"
                "<div class='meta'>November collections & receivables</div>", unsafe_allow_html=True)


def login_footer() -> None:
    st.markdown("<div class='lg-foot'>For Saffron Valley Finance and invited reviewers. "
                "This app only reads data; it never moves money or posts to Tally.</div>", unsafe_allow_html=True)


LOADER_CSS = """<style>
.sv-load { position: fixed; inset: 0; z-index: 1000001; display: grid; place-items: center;
  background: var(--veil); -webkit-backdrop-filter: blur(18px) saturate(160%); backdrop-filter: blur(18px) saturate(160%);
  animation: svIn .28s ease var(--d, .35s) both; }
@keyframes svIn { from { opacity: 0 } to { opacity: 1 } }
.sv-card { display: flex; flex-direction: column; align-items: center; gap: 14px; min-width: 360px; padding: 34px 46px 28px;
  border-radius: 28px; background: var(--card-bg); border: 1px solid var(--glass-border);
  box-shadow: var(--glass-shadow), 0 34px 90px -34px rgba(16,42,94,.42); }
.sv-ring { position: relative; width: 82px; height: 82px; display: grid; place-items: center; }
.sv-ring::before { content: ""; position: absolute; inset: 0; border-radius: 50%;
  background: conic-gradient(from 0deg, rgba(0,113,227,0) 0deg, rgba(0,113,227,.25) 120deg, #0071E3 300deg, #5AC8FA 360deg);
  -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 7px), #000 calc(100% - 6.5px));
  mask: radial-gradient(farthest-side, transparent calc(100% - 7px), #000 calc(100% - 6.5px));
  animation: svSpin 1s linear infinite; }
.sv-ring::after { content: ""; position: absolute; inset: 15px; border-radius: 50%;
  background: var(--ring-core); box-shadow: inset 0 0 0 1px rgba(0,113,227,.14);
  animation: svPulse 1.6s ease-in-out infinite; }
.sv-ring span { position: relative; z-index: 1; font-size: 26px; font-weight: 700; color: var(--accent); animation: svPulse 1.6s ease-in-out infinite; }
@keyframes svSpin { to { transform: rotate(360deg) } }
@keyframes svPulse { 0%, 100% { transform: scale(.94) } 50% { transform: scale(1.05) } }
.sv-step { font-size: 18px; font-weight: 700; letter-spacing: -.015em; color: var(--ink); margin-top: 4px; }
.sv-sub { font-size: 13px; color: var(--ink2); margin-top: -8px; text-align: center; max-width: 320px; line-height: 1.45; }
.sv-bar { width: 250px; height: 5px; border-radius: 99px; background: rgba(0,113,227,.12); overflow: hidden; }
.sv-bar i { display: block; width: 38%; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #5AC8FA, #0071E3);
  animation: svSlide 1.25s cubic-bezier(.45,.05,.55,.95) infinite; }
@keyframes svSlide { 0% { transform: translateX(-110%) } 100% { transform: translateX(270%) } }
.sv-steps { display: flex; gap: 16px; font-size: 12px; color: var(--ink3); margin-top: 2px; }
.sv-steps b { color: var(--accent); font-weight: 650; } .sv-steps s { text-decoration: none; color: var(--green-fg); }
</style>"""
LOAD_STEPS = ["Read the Drive folder", "Match bank credits", "Build the views"]


def updating(slot) -> None:
    """After the first load: no overlay, just a small pill in the corner that appears only if an update (a Drive
    re-read, say) takes longer than a moment. It takes no space, so the page doesn't move."""
    slot.markdown("<style>@keyframes svUp { from { opacity: 0; transform: translateY(-6px); } }"
                  ".sv-upd { position: fixed; top: 64px; right: 22px; z-index: 1000; padding: 7px 14px 7px 12px;"
                  " border-radius: 980px; font-size: 12.5px; font-weight: 600; color: var(--ink);"
                  " background: var(--pill-bg); box-shadow: 0 6px 20px -8px rgba(16,42,94,.35), inset 0 0 0 .5px rgba(0,0,0,.08);"
                  " -webkit-backdrop-filter: blur(20px); backdrop-filter: blur(20px);"
                  " animation: svUp .3s cubic-bezier(.32,.72,0,1) 1s backwards; }"
                  ".sv-upd i { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--accent);"
                  " margin-right: 8px; vertical-align: 1px; animation: svPulse 1.2s ease-in-out infinite; }"
                  "@keyframes svPulse { 0%, 100% { opacity: .35; } 50% { opacity: 1; } }"
                  "@media (prefers-reduced-motion: reduce) { .sv-upd, .sv-upd i { animation: none; } }</style>"
                  "<div class='sv-upd'><i></i>Updating…</div>", unsafe_allow_html=True)


def loading(slot, step: int, title: str, sub: str, first: bool = True) -> None:
    """Full-screen loading overlay in `slot` (an st.empty()). It fades in only after 0.35 s, so a quick
    rerun never flashes it; later steps of the same load show at once."""
    marks = []
    for i, name in enumerate(LOAD_STEPS):
        marks.append(f"<s>✓ {name}</s>" if i < step else f"<b>● {name}</b>" if i == step else f"<span>○ {name}</span>")
    slot.markdown(
        f"{LOADER_CSS}<div class='sv-load' style='--d:{'.35s' if first else '0s'}'><div class='sv-card'>"
        f"<div class='sv-ring'><span>₹</span></div><div class='sv-step'>{html.escape(title)}</div>"
        f"<div class='sv-sub'>{html.escape(sub)}</div><div class='sv-bar'><i></i></div>"
        f"<div class='sv-steps'>{''.join(marks)}</div></div></div>", unsafe_allow_html=True)


def to_js(data) -> str:
    """JSON that is safe inside a <script> block: no '<', '>' or '&' survive, so a bank narration or a customer
    name containing '</script>' can't end the block early. The strings decode back unchanged in JavaScript."""
    import json
    js = json.dumps(data, default=lambda x: x.item() if hasattr(x, "item") else str(x))
    return js.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def wrap_row_height(df, widths: dict, char_px: float = 6.9, line_px: int = 19) -> int:
    """Row height (px) at which every cell in the given columns shows its whole text when wrapped."""
    lines = 1
    for col, w in widths.items():
        per_line = max(8, int((w - 18) / char_px))
        for v in df[col].astype(str):
            n, cur_len = 1, 0  # greedy word wrap, so long words push to the next line like the grid does
            for word in v.split():
                if cur_len and cur_len + 1 + len(word) > per_line:
                    n, cur_len = n + 1, len(word)
                else:
                    cur_len += (1 if cur_len else 0) + len(word)
            lines = max(lines, n)
    return max(66, min(180, 26 + line_px * lines))  # a line of breathing room


TABLE_CSS = """<style>
.sv-tbl { overflow: auto; border-radius: 14px; border: 1px solid var(--line2); background: var(--tbl-bg);
  margin: 6px 0 16px; box-shadow: 0 8px 24px -18px rgba(16,42,94,.25); }
.sv-tbl table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 13px; line-height: 1.45; }
.sv-tbl th { position: sticky; top: 0; z-index: 1; text-align: left; font-weight: 700; color: var(--ink); background: var(--tbl-head);
  padding: 8px 9px; border-bottom: 1px solid var(--line2); vertical-align: bottom; }
.sv-tbl td { padding: 8px 9px; border-bottom: 1px solid var(--line); vertical-align: top; color: var(--ink);
  overflow-wrap: break-word; }
.sv-tbl tr:last-child td { border-bottom: none; }
.sv-tbl tbody tr:hover td { background: var(--row-hover); }
.sv-tbl td.num { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.sv-tbl th.num { text-align: right; }
.sv-tbl td.nw { white-space: nowrap; }
.sv-tbl td.lt { overflow-wrap: anywhere; }
.sv-tbl .bd.w { white-space: normal; border-radius: 8px; line-height: 1.3; padding: 3px 8px; }
.sv-tbl.cp table { font-size: 12px; } .sv-tbl.cp th, .sv-tbl.cp td { padding: 7px 5px; } .sv-tbl.cp .bd { font-size: 11px; padding: 2px 7px; }
.sv-tbl .bd { display: inline-block; padding: 2px 9px; border-radius: 980px; font-weight: 650; font-size: 12px; white-space: nowrap; }
</style>"""


def table(df, badges: dict | None = None, max_height: int = 760) -> None:
    """A read-only table where nothing is hidden: every cell wraps and each row is as tall as its own text.
    Short values stay on one line, rupee amounts are right-aligned, the header stays put while you scroll,
    and `badges` colours a column, e.g. {"Status": STATUS_TONE}. Every value is HTML-escaped."""
    badges = badges or {}
    shown = df.astype(str).replace({"nan": "", "None": "", "NaT": "", "<NA>": ""})
    cls, mins = {}, {}
    for c in df.columns:
        vals = [v for v in shown[c] if v]
        longest = max([0] + [len(v) for v in vals])
        money = vals and sum(v.lstrip("−-").startswith("₹") for v in vals) >= 0.6 * len(vals)
        cls[c] = "num" if money else ("nw" if longest <= 12 or (c in badges and longest <= 14) else "lt" if longest > 50 else "")
        mins[c] = 180 if longest > 120 else 120 if longest > 50 else 0
    if len(df.columns) >= 11:
        mins = {c: int(v * 0.7) for c, v in mins.items()}
    head = "".join(f"<th class='{'num' if cls[c] == 'num' else ''}' style='min-width:{mins[c]}px'>{html.escape(str(c))}</th>"
                   for c in df.columns)
    rows = []
    for _, r in shown.iterrows():
        cells = []
        for c in df.columns:
            v = html.escape(r[c])
            if c in badges and r[c] in badges[c]:
                v = f"<span class='bd t-{badges[c][r[c]]}{' w' if len(r[c]) > 14 else ''}'>{v}</span>"
            cells.append(f"<td class='{cls[c]}'>{v}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    compact = " cp" if len(df.columns) >= 11 else ""  # wide tables: a little smaller so every column fits
    st.markdown(f"{TABLE_CSS}<div class='sv-tbl{compact}' style='max-height:{max_height}px'><table><thead><tr>{head}</tr></thead>"
                f"<tbody>{''.join(rows)}</tbody></table></div>", unsafe_allow_html=True)


def cards(items: list[dict], columns: int | None = None) -> None:
    """items: dict(label, value, sub, tone=None|'accent'|'alert', dot=None|tone name, unit=None)."""
    n = columns or len(items)
    out = []
    for it in items:
        dot = it.get("dot")
        dot_html = f"<span class='dot d-{dot}'></span>" if dot else ""
        unit = f"<small>{html.escape(it['unit'])}</small>" if it.get("unit") else ""
        out.append(f"<div class='glass kpi {it.get('tone') or ''}'><div class='l'>{dot_html}{html.escape(it['label'])}</div>"
                   f"<div class='v'>{count_span(it['value'])}{unit}</div>"
                   f"<div class='s'>{html.escape(it.get('sub', ''))}</div></div>")
    st.markdown(f"<div class='kpis' style='grid-template-columns: repeat({n}, minmax(0, 1fr))'>{''.join(out)}</div>",
                unsafe_allow_html=True)


def badge_styler(mapping: dict):
    """Styler function: tinted pill-like cell for a status column."""
    def f(col):
        out = []
        for v in col:
            tone = TONES.get(mapping.get(v, ""), None)
            out.append(f"color: {tone[0]}; background-color: {tone[1]}; font-weight: 600" if tone else "")
        return out
    return f
