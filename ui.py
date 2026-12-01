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

:root {{ --accent: {ACCENT}; --ink: {INK}; --ink2: {INK2}; --ink3: {INK3}; }}

.stApp {{
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", Inter, "Segoe UI", Roboto, sans-serif;
  color: var(--ink);
  background:
    radial-gradient(1100px 620px at 6% -12%, rgba(0,122,255,.20), transparent 62%),
    radial-gradient(900px 560px at 100% -4%, rgba(94,92,230,.15), transparent 60%),
    radial-gradient(1000px 700px at 55% 115%, rgba(90,200,250,.18), transparent 62%),
    #F5F5F7;
  background-attachment: fixed;
  -webkit-font-smoothing: antialiased;
}}
header[data-testid="stHeader"] {{ background: rgba(245,245,247,.55); backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%); }}
.block-container {{ padding-top: 5rem; max-width: 1380px; }}
h1, h2, h3, [data-testid="stHeading"] * {{ letter-spacing: -.022em; color: var(--ink); }}
h3 {{ font-weight: 650 !important; font-size: 1.35rem !important; }}

/* ---------- liquid glass ---------- */
.glass {{
  position: relative; isolation: isolate;
  background: linear-gradient(145deg, rgba(255,255,255,.78) 0%, rgba(255,255,255,.46) 100%);
  backdrop-filter: blur(26px) saturate(185%); -webkit-backdrop-filter: blur(26px) saturate(185%);
  border: 1px solid rgba(255,255,255,.75);
  border-radius: 22px;
  box-shadow: inset 0 1px 0 rgba(255,255,255,.95), inset 0 -1px 0 rgba(0,0,0,.03),
              0 10px 34px -8px rgba(16,42,94,.16), 0 2px 6px rgba(16,42,94,.05);
  overflow: hidden;
}}
.glass::before {{  /* specular sheen across the top */
  content: ""; position: absolute; inset: 0; z-index: -1; pointer-events: none; border-radius: inherit;
  background: radial-gradient(120% 70% at 20% -20%, rgba(255,255,255,.85), rgba(255,255,255,0) 55%);
}}
.glass::after {{  /* faint edge refraction */
  content: ""; position: absolute; inset: 0; pointer-events: none; border-radius: inherit;
  box-shadow: inset 0 0 0 .5px rgba(255,255,255,.6), inset 0 18px 30px -24px rgba(255,255,255,.9);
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
.kpi.alert .v {{ color: #C4000F; }}

/* ---------- tabs as a segmented control (Streamlit 1.6x uses React Aria tabs) ---------- */
.stTabs [role="tablist"] {{ gap: 2px; padding: 4px; border-radius: 13px; width: fit-content; max-width: 100%;
  height: auto; background: rgba(118,118,128,.13); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px);
  overflow-x: auto; }}
.stTabs [role="tablist"]::after, .stTabs .react-aria-SelectionIndicator {{ display: none !important; }}
.stTabs [role="tab"] {{ height: 34px; padding: 0 15px; margin: 0; border-radius: 10px; background: transparent;
  white-space: nowrap; transition: background .2s ease, box-shadow .2s ease; }}
.stTabs [role="tab"] p {{ font-size: 14px; font-weight: 500; color: var(--ink) !important; }}
.stTabs [role="tab"]:hover {{ background: rgba(255,255,255,.45); }}
.stTabs [role="tab"][aria-selected="true"] {{ background: rgba(255,255,255,.96);
  box-shadow: 0 3px 8px rgba(0,0,0,.10), 0 1px 1px rgba(0,0,0,.05); }}
.stTabs [role="tab"][aria-selected="true"] p {{ font-weight: 600; }}
.stTabs [role="tabpanel"] {{ padding-top: 18px; }}

/* multiselect chips: tinted, not solid */
[data-baseweb="tag"] {{ background: rgba(0,113,227,.11) !important; border-radius: 8px !important; }}
[data-baseweb="tag"] span, [data-baseweb="tag"] svg {{ color: #0060C7 !important; fill: #0060C7 !important; }}

/* ---------- surfaces ---------- */
[data-testid="stDataFrame"], [data-testid="stTable"] {{ border-radius: 16px; overflow: hidden;
  border: 1px solid rgba(0,0,0,.06); box-shadow: 0 8px 28px -10px rgba(16,42,94,.14); background: #fff; }}
[data-testid="stExpander"] details {{ border-radius: 16px; border: 1px solid rgba(255,255,255,.75);
  background: rgba(255,255,255,.6); backdrop-filter: blur(22px); -webkit-backdrop-filter: blur(22px);
  box-shadow: 0 6px 22px -10px rgba(16,42,94,.14); }}
[data-testid="stAlert"] {{ border-radius: 16px; }}
section[data-testid="stSidebar"] {{ background: rgba(250,250,252,.62); backdrop-filter: blur(30px) saturate(180%);
  -webkit-backdrop-filter: blur(30px) saturate(180%); border-right: 1px solid rgba(0,0,0,.06); }}
section[data-testid="stSidebar"] > div {{ background: transparent; }}
.stElementContainer:has(iframe[srcdoc*="stActiveTheme"]) {{ display: none; }}
/* page menu: app-style rows, the active page in the accent colour */
[data-testid="stSidebarNav"] a {{ border-radius: 10px; padding: 6px 10px; margin: 1px 0; }}
[data-testid="stSidebarNav"] a:hover {{ background: rgba(0,113,227,.07); }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: rgba(0,113,227,.12); }}
[data-testid="stSidebarNav"] a[aria-current="page"] span {{ color: var(--accent) !important; font-weight: 650; }}
[data-testid="stSidebarNavSeparator"] {{ margin: 6px 0 2px; }}
.stButton button, .stDownloadButton button {{ border-radius: 980px; border: none; background: var(--accent); color: #fff;
  font-weight: 500; padding: .5rem 1.15rem; box-shadow: 0 4px 12px -4px rgba(0,113,227,.55); }}
.stButton button:hover, .stDownloadButton button:hover {{ background: #0077ED; color: #fff; }}
.stButton button p, .stDownloadButton button p {{ color: #fff; }}
/* tertiary buttons (Sign out) stay quiet: text only */
.stButton button[data-testid="stBaseButton-tertiary"] {{ background: transparent; color: var(--ink2); padding: 2px 4px; min-height: 0; box-shadow: none; }}
.stButton button[data-testid="stBaseButton-tertiary"]:hover {{ background: rgba(0,113,227,.08); color: var(--accent); }}
.stButton button[data-testid="stBaseButton-tertiary"] p {{ color: inherit; }}
[data-testid="stCaptionContainer"] {{ color: var(--ink2); }}
.stMarkdown table {{ border-collapse: separate; border-spacing: 0; border-radius: 14px; overflow: hidden;
  background: rgba(255,255,255,.7); border: 1px solid rgba(0,0,0,.06); }}
.stMarkdown th {{ background: rgba(118,118,128,.08); font-weight: 600; }}
.stMarkdown th, .stMarkdown td {{ border: none !important; border-bottom: 1px solid rgba(0,0,0,.05) !important; padding: 8px 14px !important; }}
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
@media (prefers-reduced-motion: reduce) {{
  .kpi, .title, .eyebrow, .meta, .stTabs [role="tabpanel"], .sv-tbl {{ animation: none !important; }}
}}
</style>
"""



# Numbers in stat cards count up from 0 the first time each comes into view (once per page load). It changes the
# digits in place and stops if Streamlit updates the number meanwhile, so a card never shows a stale or zero value.
COUNT_UP_JS = r"""(function () {
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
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


def remember_light_theme() -> None:
    """Streamlit draws its loading placeholder before this app's light theme arrives, in the theme it last saved
    for this browser, or the system's (dark on a Mac in dark mode), hence a dark flash on every refresh. Saving
    "Light" the way Streamlit's own theme menu does makes every later load start light."""
    import streamlit.components.v1 as components
    components.html("""<script type="text/plain" id="svm">""" + COUNT_UP_JS + """</script>
<script>
try { const w = window.parent, key = "stActiveTheme-" + w.location.pathname + "-v2";
      if (w.localStorage.getItem(key) !== '"Light"') w.localStorage.setItem(key, JSON.stringify("Light")); } catch (e) {}
try { const w = window.parent, code = document.getElementById("svm").textContent;   // the count-up lives in the page,
      if (!w.__svMotion && code) { const s = w.document.createElement("script");    // once, so it survives reruns
        s.textContent = code; w.document.head.appendChild(s); w.__svMotion = 1; } } catch (e) {}
</script>""", height=0)


def hero(eyebrow: str, title: str, meta: str) -> None:
    st.markdown(f"<div class='eyebrow'>{html.escape(eyebrow)}</div><div class='title'>{html.escape(title)}</div>"
                f"<div class='meta'>{html.escape(meta)}</div>", unsafe_allow_html=True)


def login_screen_css() -> None:
    """Sign-in screen: no sidebar, the form centred in a glass card."""
    st.markdown("""<style>
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] { display: none !important; }
.block-container { padding-top: 12vh !important; }
[data-testid="stForm"] { padding: 22px 26px 8px; border-radius: 24px;
  background: linear-gradient(145deg, rgba(255,255,255,.94), rgba(255,255,255,.72)); border: 1px solid rgba(255,255,255,.95);
  box-shadow: inset 0 1px 0 #fff, 0 30px 80px -34px rgba(16,42,94,.38); }
.lg-mark { width: 54px; height: 54px; border-radius: 16px; display: grid; place-items: center; margin-bottom: 14px;
  background: linear-gradient(145deg, #3D9BFF, #0071E3); color: #fff; font-size: 26px; font-weight: 700;
  box-shadow: 0 12px 28px -12px rgba(0,113,227,.7); }
.lg-foot { font-size: 12px; color: #86868B; text-align: center; margin-top: 14px; }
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
  background: rgba(242, 244, 248, .62); -webkit-backdrop-filter: blur(18px) saturate(160%); backdrop-filter: blur(18px) saturate(160%);
  animation: svIn .28s ease var(--d, .35s) both; }
@keyframes svIn { from { opacity: 0 } to { opacity: 1 } }
.sv-card { display: flex; flex-direction: column; align-items: center; gap: 14px; min-width: 360px; padding: 34px 46px 28px;
  border-radius: 28px; background: linear-gradient(145deg, rgba(255,255,255,.95), rgba(255,255,255,.74));
  border: 1px solid rgba(255,255,255,.95); box-shadow: inset 0 1px 0 #fff, 0 34px 90px -34px rgba(16,42,94,.42); }
.sv-ring { position: relative; width: 82px; height: 82px; display: grid; place-items: center; }
.sv-ring::before { content: ""; position: absolute; inset: 0; border-radius: 50%;
  background: conic-gradient(from 0deg, rgba(0,113,227,0) 0deg, rgba(0,113,227,.25) 120deg, #0071E3 300deg, #5AC8FA 360deg);
  -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 7px), #000 calc(100% - 6.5px));
  mask: radial-gradient(farthest-side, transparent calc(100% - 7px), #000 calc(100% - 6.5px));
  animation: svSpin 1s linear infinite; }
.sv-ring::after { content: ""; position: absolute; inset: 15px; border-radius: 50%;
  background: radial-gradient(circle at 32% 28%, #fff, #E6F0FF); box-shadow: inset 0 0 0 1px rgba(0,113,227,.14);
  animation: svPulse 1.6s ease-in-out infinite; }
.sv-ring span { position: relative; z-index: 1; font-size: 26px; font-weight: 700; color: #0071E3; animation: svPulse 1.6s ease-in-out infinite; }
@keyframes svSpin { to { transform: rotate(360deg) } }
@keyframes svPulse { 0%, 100% { transform: scale(.94) } 50% { transform: scale(1.05) } }
.sv-step { font-size: 18px; font-weight: 700; letter-spacing: -.015em; color: #1D1D1F; margin-top: 4px; }
.sv-sub { font-size: 13px; color: #6E6E73; margin-top: -8px; text-align: center; max-width: 320px; line-height: 1.45; }
.sv-bar { width: 250px; height: 5px; border-radius: 99px; background: rgba(0,113,227,.12); overflow: hidden; }
.sv-bar i { display: block; width: 38%; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #5AC8FA, #0071E3);
  animation: svSlide 1.25s cubic-bezier(.45,.05,.55,.95) infinite; }
@keyframes svSlide { 0% { transform: translateX(-110%) } 100% { transform: translateX(270%) } }
.sv-steps { display: flex; gap: 16px; font-size: 12px; color: #86868B; margin-top: 2px; }
.sv-steps b { color: #0071E3; font-weight: 650; } .sv-steps s { text-decoration: none; color: #1E7B34; }
</style>"""
LOAD_STEPS = ["Read the Drive folder", "Match bank credits", "Build the views"]


def updating(slot) -> None:
    """After the first load: no overlay, just a small pill in the corner that appears only if an update (a Drive
    re-read, say) takes longer than a moment. It takes no space, so the page doesn't move."""
    slot.markdown("<style>@keyframes svUp { from { opacity: 0; transform: translateY(-6px); } }"
                  ".sv-upd { position: fixed; top: 64px; right: 22px; z-index: 1000; padding: 7px 14px 7px 12px;"
                  " border-radius: 980px; font-size: 12.5px; font-weight: 600; color: #1D1D1F;"
                  " background: rgba(255,255,255,.86); box-shadow: 0 6px 20px -8px rgba(16,42,94,.35), inset 0 0 0 .5px rgba(0,0,0,.08);"
                  " -webkit-backdrop-filter: blur(20px); backdrop-filter: blur(20px);"
                  " animation: svUp .3s cubic-bezier(.32,.72,0,1) 1s backwards; }"
                  ".sv-upd i { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: #0071E3;"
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
.sv-tbl { overflow: auto; border-radius: 14px; border: 1px solid rgba(0,0,0,.08); background: rgba(255,255,255,.9);
  margin: 6px 0 16px; box-shadow: 0 8px 24px -18px rgba(16,42,94,.25); }
.sv-tbl table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 13px; line-height: 1.45; }
.sv-tbl th { position: sticky; top: 0; z-index: 1; text-align: left; font-weight: 700; color: #1D1D1F; background: #F2F3F7;
  padding: 8px 9px; border-bottom: 1px solid rgba(0,0,0,.1); vertical-align: bottom; }
.sv-tbl td { padding: 8px 9px; border-bottom: 1px solid rgba(0,0,0,.06); vertical-align: top; color: #1D1D1F;
  overflow-wrap: break-word; }
.sv-tbl tr:last-child td { border-bottom: none; }
.sv-tbl tbody tr:hover td { background: rgba(0,113,227,.045); }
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
                fg, bg = TONES[badges[c][r[c]]]
                v = f"<span class='bd{' w' if len(r[c]) > 14 else ''}' style='color:{fg};background:{bg}'>{v}</span>"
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
        dot_html = f"<span class='dot' style='background:{TONES[dot][0]}'></span>" if dot else ""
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
