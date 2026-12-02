"""Saffron Valley Foods: November collections, receivables and the Friday payment proposal.

Read-only by design: this app never moves money and never posts to Tally.
"""
from __future__ import annotations

import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from recon import decisions as dec
from recon import dso_plan, edits, evidence, exports, moneymap, outreach, tally, viz
from recon.loaders import RawFile, role_for
from recon.pipeline import ROOT, compute, local_files, read_config, read_settings
from recon.sources import drive_files
from recon.text import inr
import advisor
import auth
import decision_log
import mailer
import ui

DEFAULT_FOLDER = "https://drive.google.com/drive/folders/14PJncIOVyD0EqY2-jYVCexX4v53pYKIV"
SINGLE_ROLES = {"sales_register", "customers", "credit_notes", "vendors", "bills"}

st.set_page_config(page_title="Saffron Valley: collections & receivables", layout="wide",
                   initial_sidebar_state="collapsed", page_icon="₹")
ui.inject()
user = auth.gate(st, ui)  # sign-in screen; nothing below runs (and no data is read) until someone signs in

# Sign-in notice: the owner is emailed once per sign-in by anyone but admin ([email] login_alert_to in Secrets).
# It runs in the background, so a slow or failed email never holds up the app.
if user != "admin" and not st.session_state.get("login_alerted"):
    st.session_state.login_alerted = True
    try:  # a notice must never stop anyone using the app
        _alert_to, _mail_cfg = mailer.login_alert_to(st), mailer.config(st)
        if _alert_to and _mail_cfg["key"] and _mail_cfg["sender"]:
            import threading
            _when = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %H:%M")
            try:
                _where = mailer.device(st.context.headers.get("User-Agent", ""))
            except Exception:
                _where = ""
            threading.Thread(target=mailer.login_alert, args=(_mail_cfg, _alert_to, user, _when, _where),
                             daemon=True).start()
    except Exception:
        pass


def short_name(name: str) -> str:
    """'Metro FreshMart Retail Pvt Ltd' -> 'Metro FreshMart Retail'."""
    import re
    return re.sub(r"\s+(Pvt|Private)?\s*(Ltd|Limited|LLP)\.?$", "", str(name).strip(), flags=re.I)


GENERIC_WORDS = {"retail", "traders", "trading", "co", "co.", "agencies", "supermarkets", "distribution", "wholesale",
                 "stores", "enterprises", "distributors"}


def tiny_name(name: str) -> str:
    """For a calendar pill: 'Vidarbha Trading Co' -> 'Vidarbha', 'Metro FreshMart Retail Pvt Ltd' -> 'Metro FreshMart'."""
    words = short_name(name).split()
    while len(words) > 1 and words[-1].lower() in GENERIC_WORDS:
        words.pop()
    return " ".join(words)


def lakh_num(x: float) -> str:
    return f"₹{round(x / 1e5 + 1e-9, 2):,.2f}"


def lakh(x: float) -> str:
    return f"{lakh_num(x)} L"


def rs(x) -> str:
    if x is None or pd.isna(x):
        return ""
    return f"−₹{inr(abs(float(x)))}" if float(x) < 0 else f"₹{inr(float(x))}"


def cur(text):
    """Show rupees as ₹ in the UI (the CSVs keep plain 'Rs')."""
    return text.replace("Rs ", "₹") if isinstance(text, str) else text


def with_edits(base: pd.DataFrame, key: str) -> pd.DataFrame:
    """A data editor's table as edited so far, readable before the editor itself is drawn further down the page."""
    return edits.apply_edits(base, st.session_state.get(key))


@st.cache_data(ttl=300, show_spinner=False)
def fetch_drive(url: str, nonce: int):
    files = drive_files(url)
    return [(f.name, f.data, f.folder, f.origin) for f in files], datetime.now().strftime("%d %b %Y, %H:%M")


# ---------------------------------------------------------------- files added on the Files & settings tab
FILE_KINDS = {  # what an added file is taken to be, from its name, and what happens to it
    "sales_register": ("Sales register", "replaces the folder's"), "customers": ("Customer master", "replaces the folder's"),
    "credit_notes": ("Credit notes", "replaces the folder's"), "vendors": ("Vendor master", "replaces the folder's"),
    "bills": ("Open vendor bills", "replaces the folder's"), "northstar": ("Northstar bank statement", "added alongside"),
    "coastal": ("Coastal bank statement", "added alongside"), "branch_invoice": ("Nagpur branch invoice", "added alongside"),
}


def added_file_html(name: str) -> str:
    import html as h
    kind = FILE_KINDS.get(role_for(name))
    if kind:
        return (f"<div class='sv-file'><span class='i t-green'>✓</span><div><b>{h.escape(name)}</b>"
                f"<span>{kind[0]} · {kind[1]}</span></div></div>")
    return (f"<div class='sv-file'><span class='i t-orange'>!</span><div><b>{h.escape(name)}</b><span>Not recognised "
            "from its name, so the numbers leave it out (see Data problems). Name it like the folder's files, e.g. "
            "northstar_bank_….csv.</span></div></div>")


# ---------------------------------------------------------------- inputs (set on the Files & settings tab)
# That tab is drawn after the numbers, so the current value of each of its inputs is read from session state here,
# before anything is worked out. Nothing here has a default of its own: each comes from the file or setting it edits.
SS = st.session_state
SS.setdefault("nonce", 0)
SOURCES = ["Google Drive folder (live)", "Bundled copy (as received 1 Dec)"]
mode = SS.get("in_source", SOURCES[0])
folder = SS.get("in_folder", DEFAULT_FOLDER)
uploads = SS.get("in_uploads") or []
EXTRA_BASE = pd.read_csv(ROOT / "data/supplementary/northstar_bank_28-30nov2026_from_email.csv", dtype=str)
CN_BASE = pd.read_csv(ROOT / "data/config/credit_note_approvals.csv", dtype=str)
VERIF_BASE = pd.read_csv(ROOT / "data/config/vendor_bank_verifications.csv", dtype=str)
OUT_BASE = pd.read_csv(ROOT / "data/config/expected_outflows.csv", dtype=str)
extra = with_edits(EXTRA_BASE, "extra_lines")
cn_appr = with_edits(CN_BASE, "cn_appr")
verifs = with_edits(VERIF_BASE, "verifs")
outflows = with_edits(OUT_BASE, "outflows")
BASE_SETTINGS = read_settings()
s = dict(BASE_SETTINGS)
for k in ("as_of", "run_date", "cash_floor", "stop_days", "sweep"):
    if f"set_{k}" in SS:
        s[k] = SS[f"set_{k}"]
s["cash_floor"], s["stop_days"], s["sweep"] = float(s["cash_floor"]), int(s["stop_days"]), float(s["sweep"])

# ---------------------------------------------------------------- gather files
source_note = ""
files: list[RawFile] = []
loader = st.empty()  # the full-screen overlay on the first load; later updates happen behind the page
first_load = not st.session_state.get("loaded_once")
if not first_load:
    ui.updating(loader)  # a small corner pill, only if an update takes more than a moment
shown = False
if mode.startswith("Google"):
    if first_load:
        ui.loading(loader, 0, "Reading the Drive folder", "Fetching the latest bank statements, invoices and masters")
        shown = True
    try:
        raw, when = fetch_drive(folder, st.session_state.nonce)
        files = [RawFile(*r) for r in raw]
        source_note = f"Google Drive folder, read {when} ({len(files)} files)"
    except Exception as e:  # network / sharing problem: fall back, loudly
        st.warning(f"Couldn't read the Drive folder ({type(e).__name__}). Showing the bundled copy instead.")
        mode = "Bundled"
if not files:
    files = local_files(ROOT / "data" / "inputs")
    source_note = f"Bundled copy of the folder as received 1 Dec ({len(files)} files)"
csv_buf = io.StringIO()
extra.dropna(how="all").to_csv(csv_buf, index=False)
if len(extra.dropna(how="all")):
    files.append(RawFile("northstar_bank_28-30nov2026_from_email.csv", csv_buf.getvalue().encode(), "", "email"))
for u in uploads or []:
    role = role_for(u.name)
    if role in SINGLE_ROLES:
        files = [f for f in files if role_for(f.name, f.folder) != role]
    files.append(RawFile(u.name, u.getvalue(), "nagpur_branch_invoices" if role == "branch_invoice" else "", "upload"))
    source_note += f" + upload {u.name}"

# Edits made on Data problems ("Open or edit a file") replace that file for this session, before anything is worked out.
files, EDIT_BASE, edited_names = edits.apply_to_files(files, {k[6:]: v for k, v in SS.items() if str(k).startswith("edit::")})
for name in edited_names:
    source_note += f" + edited {name}"

if first_load:
    ui.loading(loader, 1, "Matching bank credits to invoices",
               f"{len(files)} files · scanned invoices are read once, then remembered", first=not shown)
# Decisions on the credits the rules left to a person: the team's Google Sheet when it's set up, else this session.
dlog_cfg = decision_log.config(st)
SS.setdefault("decisions_session", [])


@st.cache_data(ttl=30, show_spinner=False)
def read_decision_sheet(sheet_id: str) -> tuple[list[dict], str]:
    return decision_log.read(decision_log.config(st))


if decision_log.ready(dlog_cfg):
    dlog_rows, dlog_error = read_decision_sheet(dlog_cfg["sheet_id"])
else:
    dlog_rows, dlog_error = SS.decisions_session, ""
decisions_log = pd.DataFrame(dlog_rows, columns=dec.COLUMNS)
overrides = {"credit_note_approvals.csv": cn_appr.dropna(how="all").fillna(""),
             "vendor_bank_verifications.csv": verifs.dropna(how="all").fillna(""),
             "expected_outflows.csv": outflows.dropna(how="all").fillna(""),
             "decisions": decisions_log}
compute_error = ""
try:
    o = compute(files, settings=s, overrides=overrides)
except Exception as e:  # one bad file shouldn't take the page down: fall back to the bundled copy, loudly
    compute_error = f"{type(e).__name__}: {e}"
    try:
        o = compute(local_files(ROOT / "data" / "inputs"), settings=s, overrides=overrides)
        st.warning(f"Couldn't process the current inputs ({type(e).__name__}: {e}). Showing the bundled copy of the "
                   f"folder instead; fix or remove the file that caused it.")
        source_note = "Bundled copy (the current inputs couldn't be processed)"
    except Exception:
        loader.empty()
        st.error(f"Couldn't process the inputs: {e}")
        st.stop()
loader.empty()
st.session_state.loaded_once = True

m, age, cs, d, pr, cash = o.matches, o.ageing, o.customers, o.dso, o.payment_run, o.cash
as_of = s["as_of"]

# ---------------------------------------------------------------- header
c_hero, c_acct = st.columns([3.3, 1], vertical_alignment="top")
with c_hero:
    ui.hero("Saffron Valley Foods · Finance", "November collections & receivables",
            f"Data: {source_note} · Receivables as of {as_of:%d %b %Y} · Files and settings have their own tab")
with c_acct, st.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center", gap="small",
                          key="acct"):
    ui.theme_switch()
    st.markdown(ui.account_chip(user), unsafe_allow_html=True, width="content")
    if st.button("Sign out", type="tertiary", icon=":material/logout:"):
        for k in ("auth_user", "auth_fails", "auth_locked_until"):
            st.session_state.pop(k, None)
        st.rerun()

cust = m[m.status != "Not a customer receipt"]
auto = m[m.status.str.startswith("Matched")]
review = m[m.status == "Needs a person"]
gross = age[age.bucket != "Unapplied credit"].balance.sum()
net = age.balance.sum()
overdue = age[age.days_past_due.fillna(0) > 0].balance.sum()
stops = cs[cs.recommendation.isin(["Stop supply", "Escalate (key account)"])]
n_bounced = int((m.status == "Bounced - reversed").sum())

def overview_cards() -> None:
    ui.cards([
        dict(label="Bank credits in November", value=len(m), sub=f"{lakh(m.amount.sum())} across Northstar and Coastal"),
        dict(label="Matched automatically", value=len(auto), unit=f"of {len(cust)}", dot="green",
             sub=f"{lakh(auto.amount.sum())}. Plus {len(m) - len(cust)} non-customer credits, {n_bounced} bounced cheque"),
        dict(label="Need a person", value=len(review), dot="red",
             sub=f"{lakh(review.amount.sum())}, each with a reason and a suggested answer"),
        dict(label=f"Owed to us at {as_of:%d %b}", value=lakh_num(net), unit="L", tone="accent",
             sub=f"{lakh(gross)} owed, less {lakh(gross - net)} we hold for customers"),
        dict(label="Overdue", value=lakh_num(overdue), unit="L", dot="orange",
             sub=f"{len(stops)} customer{'' if len(stops) == 1 else 's'} to stop or escalate"),
    ])


def page_overview():
    """The main page: the month in five numbers, then what needs doing and where."""
    import html as h
    overview_cards()
    fol = {f["ref"] for f in (o.decisions or [])}
    to_decide = [r for r in (o.choices or {}) if r not in fol]
    refunds = [f for f in (o.decisions or []) if f["refund"] > dec.TOL and not f["refund_paid"]]
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    plan = outreach.plan(o, today, outreach.schedule_table(read_config("outreach_schedule.csv")))
    emails = plan[plan.step != ""].customer_code.nunique() if len(plan) else 0
    led = tally.ledgers(read_config("tally_ledgers.csv"))
    ready = sum(1 for e in tally.entries(o, led) if e["ready"])
    serious = sum(1 for i in o.inputs.issues if i.get("severity") == "High")
    holds = int(pr.action.isin(["Hold", "Pay after call-back"]).sum())
    rows = [
        (not to_decide, f"{len(to_decide)} bank credit{'s' if len(to_decide) != 1 else ''} waiting for a decision"
         if to_decide else "Every bank credit is settled or decided",
         "Bank credits", "Record what was decided, by whom and on what evidence."),
        (not refunds, f"{len(refunds)} refund{'s' if len(refunds) != 1 else ''} decided, not yet paid" if refunds
         else "No refunds waiting", "Friday payment run", "They're in the payment run's cash plan until the bank shows them."),
        (not emails, f"{emails} reminder email{'s' if emails != 1 else ''} to send today" if emails
         else "No reminder emails due today", "Reminders", "Read each one and press Send."),
        (False, f"Friday's run: {rs(cash['pay_total'])} to pay; Northstar ends at {lakh(cash['closing'])} "
                f"(floor {lakh(cash['floor'])})" + (f"; {holds} bill{'s' if holds != 1 else ''} held for checks" if holds else ""),
         "Friday payment run", "A proposal: a person approves and pays it through the bank."),
        (not ready, f"{ready} receipt{'s' if ready != 1 else ''} ready to post to Tally" if ready
         else "Nothing new to post to Tally", "Post to Tally", "Download the import file for the accountant."),
        (not serious, f"{serious} serious problem{'s' if serious != 1 else ''} in the files" if serious
         else "No serious problems in the files", "Data problems", "Each one says what it means and what to do."),
    ]
    st.markdown("<div class='sv-sec' style='margin:6px 0 8px'>What needs doing</div>" + "".join(
        f"<div class='dl-row {'done' if ok else 'todo'}' style='margin-bottom:8px'><span class='tick'>{'✓' if ok else ''}</span>"
        f"<div><div class='t'>{h.escape(text)} <span class='rf'>{h.escape(tab)} tab</span></div>"
        f"<div class='s'>{h.escape(how)}</div></div></div>" for ok, text, tab, how in rows), unsafe_allow_html=True)


VIZ_PAGE = (ROOT / "recon" / "viz_view.html").read_text()


def show_viz(data: dict, height: int) -> None:
    """One of the tab visuals (recon/viz_view.html), fed with data from recon/viz.py."""
    js = ui.to_js(data)
    components.html(VIZ_PAGE.replace("__DATA__", js), height=height, scrolling=False)



# ---------------------------------------------------------------- 1. bank credits
def page_bank_credits():
    st.subheader("Every November bank credit")
    show_viz(viz.credits(o), 520)
    decisions_panel()
    order = ["Needs a person", "Bounced - reversed", "Matched - difference explained", "Matched", "Not a customer receipt"]
    counts = m.status.value_counts()
    pick = st.pills("Show", order, default=order, selection_mode="multi", key="status_filter",
                    format_func=lambda x: f"{x}  {counts.get(x, 0)}") or order
    view = m[m.status.isin(pick)].copy()
    view = view.assign(_o=view.status.map({k: i for i, k in enumerate(order)})).sort_values(["_o", "date"], kind="stable")
    view["Amount"] = view.amount.map(rs)
    view["Date"] = pd.to_datetime(view.date).dt.strftime("%d %b")
    view["reason"] = view.reason.map(cur)
    view["action"] = view.action.map(cur)
    view["Bank"] = view.bank + " · " + view.ref
    show = view[["Date", "Bank", "Amount", "status", "customer", "invoices", "reason", "action", "narration"]]
    show.columns = ["Date", "Bank", "Amount", "Status", "Customer", "Invoice(s)", "Why", "What to do", "Bank narration"]
    ui.table(show, badges={"Status": ui.STATUS_TONE}, max_height=900)
    st.caption("Auto-match rule: payer, invoice and amount all agree, or the difference is explained by a fixed rule "
               "(TDS u/s 194Q, an approved credit note, an early-payment discount inside its window). Everything else "
               "goes to a person. Suggested matches are applied provisionally and flagged.")

# ---------------------------------------------------------------- 1a. decisions on what the rules left to a person
def record_decision(row: dict) -> bool:
    """Add one decision to the log: the Google Sheet when it's set up, else this session. Only the admin can."""
    if user != "admin":
        st.error("Only the admin can record decisions.")
        return False
    if decision_log.ready(dlog_cfg):
        ok, err = decision_log.append(dlog_cfg, row)
        if not ok:
            st.error(f"Not saved: {err}")
            return False
        read_decision_sheet.clear()
    else:
        SS.decisions_session.append(row)
    return True


def decisions_panel() -> None:
    """A tick list of every credit the rules left to a person: what was decided, by whom, on what evidence, and
    whether its follow-up (a refund leaving the bank) has happened."""
    import html as h
    fol = {f["ref"]: f for f in (o.decisions or [])}
    refs = [r for r in m.sort_values(["date", "ref"]).ref if r in (o.choices or {}) or r in fol]
    if not refs:
        return
    n_done = sum(1 for r in refs if r in fol)
    st.markdown(f"<div class='dl-head'><div><div class='sv-sec'>Decisions</div><div class='sv-sec-s'>The credits the "
                f"rules left to a person. Record what was decided, by whom and on what evidence; every tab follows "
                f"it.</div></div><div class='dl-count'><b>{n_done}</b> of {len(refs)} decided"
                f"<i style='--p:{n_done / len(refs):.3f}'></i></div></div>", unsafe_allow_html=True)
    if dlog_error:
        st.warning(f"The decisions sheet couldn't be read, so the numbers show these credits as undecided. {dlog_error}")
    elif decision_log.ready(dlog_cfg):
        st.caption("Saved to the team's decisions sheet in Google Sheets. Every decision is a new row; nothing is "
                   "overwritten.")
    else:
        st.caption("Kept for this session only. Add the Google key in the app's Secrets to keep them for good "
                   "(see the README).")
    is_admin = user == "admin"
    for ref in refs:
        r = m[m.ref == ref].iloc[0]
        f = fol.get(ref)
        who = r.customer or "Unknown payer"
        if f is None:
            mark, cls = "", "todo"
            sub = h.escape(cur(r.reason).split(". Payer identified")[0])
            sub = f"<span class='q'>Waiting for a decision.</span> {sub}"
        else:
            pending = f["refund"] > dec.TOL and not f["refund_paid"]
            mark, cls = ("◐", "wait") if pending else ("✓", "done")
            sub = (f"<b>{h.escape(f['label'])}</b> · {h.escape(f['decided_by'] or 'a person')}, {h.escape(f['when'])}"
                   + (f" · <i>{h.escape(f['evidence'])}</i>" if f["evidence"] else "")
                   + f"<br><span class='e'>{h.escape(f['effect'])}</span>")
        c1, c2 = st.columns([6, 1.1], vertical_alignment="center")
        c1.markdown(f"<div class='dl-row {cls}'><span class='tick'>{mark}</span><div><div class='t'>{h.escape(who)} · "
                    f"{rs(r.amount)} <span class='rf'>{h.escape(ref)} · {r.date:%d %b}</span></div>"
                    f"<div class='s'>{sub}</div></div></div>", unsafe_allow_html=True)
        with c2.popover("Change" if f else "Decide", width="stretch", type="secondary" if f else "primary"):
            if not is_admin:
                st.caption("Only the admin can record decisions.")
                continue
            opts = (o.choices or {}).get(ref) or []
            if not opts:
                st.caption("The rules settle this credit now, so there's nothing to decide.")
                continue
            pick = st.radio(f"What was decided about {ref}?", range(len(opts)), key=f"dec_pick_{ref}",
                            format_func=lambda k, opts=opts: opts[k]["label"])
            by = st.text_input("Decided by", key=f"dec_by_{ref}", placeholder="e.g. Meera Iyer (CFO)")
            ev = st.text_input("Evidence", key=f"dec_ev_{ref}", placeholder="e.g. Meera's email of 2 Dec, or a call")
            if st.button("Record decision", key=f"dec_save_{ref}", type="primary", icon=":material/check:",
                         disabled=not by.strip(), width="stretch"):
                if record_decision(dec.new_row(ref, opts[pick], by, ev, user)):
                    st.rerun()
            if f is not None and st.button("Reopen: mark it undecided", key=f"dec_reopen_{ref}", type="tertiary"):
                row = dec.new_row(ref, dict(code="reopen", label="Reopened", amount=0.0, invoice=""), by or user, ev, user)
                if record_decision(row):
                    st.rerun()


# ---------------------------------------------------------------- 1b. post to Tally (prepared here, imported by a person)
def page_tally():
    st.subheader("Post November's collections to Tally")
    st.markdown("**The app prepares the receipt entries. Your accountant checks them and imports the file into Tally.** "
                "Nothing is sent to Tally from here: the brief says the tool must never post to a ledger, and Tally runs "
                "on the company's own PC.")
    led = tally.ledgers(read_config("tally_ledgers.csv"))
    # ready entries first, then the ones waiting for a person, then the ones Tally probably has already
    ents = sorted(tally.entries(o, led), key=lambda e: (not e["ready"], e["in_tally"], e["date"]))
    grid = pd.DataFrame([{
        "Include": e["ready"], "Date": f"{e['date']:%d %b}", "Bank": f"{e['bank']} · {e['ref']}", "Amount (₹)": rs(e["amount"]),
        "Credited to": e["party"], "Status": e["status"],
        "In Tally already?": "Probably" if e["in_tally"] else "No",
        "Entry": tally.summary(e), "Do first in Tally": "; ".join(e["first"])} for e in ents])
    ready_n = int(grid.Include.sum())
    in_tally_n = sum(1 for e in ents if e["in_tally"])
    person_n = sum(1 for e in ents if e["status"] == "Needs a person")
    ui.cards([
        dict(label="Ready to post", value=ready_n, unit=f"of {len(ents)}", dot="green",
             sub="Settled credits Tally hasn't seen: Coastal and Northstar 28-30 Nov. Ticked below"),
        dict(label="Probably already in Tally", value=in_tally_n, dot="orange",
             sub="Northstar statement to 27 Nov (that's how the team got ₹15.4 L). Unticked: check first"),
        dict(label="Waiting for a person", value=person_n, dot="red",
             sub="Unticked. Tick one only after someone has answered its question"),
        dict(label="Do first in Tally", value=len({f for e in ents if e["ready"] for f in e["first"]}), dot="orange",
             sub="Branch invoices and late credit notes to enter before importing"),
    ])
    st.markdown("**How the entries reach Tally:** 1) tick the entries to post below · 2) do the *Do first in Tally* steps · "
                "3) download the import file · 4) in TallyPrime: **Gateway of Tally > Import > Transactions**, choose the "
                "file, then check the receipts against the bank statement.")
    widths = {"Date": 64, "Bank": 120, "Amount (₹)": 96, "Credited to": 170, "Status": 150, "In Tally already?": 96,
              "Entry": 420, "Do first in Tally": 200}
    rh = ui.wrap_row_height(grid, {c: widths[c] for c in ["Bank", "Credited to", "Status", "Entry", "Do first in Tally"]})
    edited = st.data_editor(
        grid, hide_index=True, width="stretch", key="tally_grid", row_height=rh, height=min(40 + rh * len(grid), 1300),
        disabled=[c for c in grid.columns if c != "Include"],
        column_config={"Include": st.column_config.CheckboxColumn("Include", width=84),
                       **{c: st.column_config.TextColumn(c, width=w) for c, w in widths.items()}})
    chosen = [e for e, inc in zip(ents, edited.Include, strict=True) if inc]
    st.caption("The bounced cheque isn't listed: the deposit and its return cancel out.")
    firsts = sorted({f for e in chosen for f in e["first"]})
    if firsts:
        st.warning("**Before importing, do these in Tally:** " + " · ".join(firsts))
    total = sum(e["amount"] for e in chosen)
    c1, c2, c3 = st.columns([1.4, 1, 1])
    c1.markdown(f"**{len(chosen)} entries · {rs(total)}** selected")
    c2.download_button("Download Tally import file (XML)", tally.to_xml(chosen, led["company"]).encode(),
                       file_name="tally_receipts_nov2026.xml", mime="application/xml", disabled=not chosen, width="stretch")
    c3.download_button("Download the entries (CSV)", tally.lines_table(chosen).to_csv(index=False).encode(),
                       file_name="tally_entries_nov2026.csv", mime="text/csv", disabled=not chosen, width="stretch")
    st.info("**First time only:** the ledger names (bank accounts, TDS, discounts) come from data/config/tally_ledgers.csv "
            "and must match the company's Tally exactly, so have the accountant confirm them, and import the first file "
            "into a test copy of the company.")
    notes = pd.DataFrame([{"Bank": f"{e['bank']} · {e['ref']}", "Credited to": e["party"], "Note": e["note"]}
                          for e in ents if e.get("note")])
    if len(notes):
        with st.expander(f"Notes on {len(notes)} of the entries"):
            ui.table(notes)
    with st.expander("See every debit and credit line"):
        lines = tally.lines_table(chosen)
        for col in ("Dr (₹)", "Cr (₹)"):
            if col in lines:
                lines[col] = lines[col].map(lambda x: rs(x) if pd.notna(x) else "")
        ui.table(lines)

# ---------------------------------------------------------------- 2. ageing
def page_owed():
    st.subheader(f"Who owes what, as of {as_of:%d %b %Y}")
    held = age[age.bucket == "Unapplied credit"]
    ui.cards([
        dict(label="Owed by customers", value=lakh_num(gross), unit="L",
             sub=f"{int((cs.total_owed > 0).sum())} customers with open invoices"),
        dict(label="Held for customers", value=lakh_num(gross - net), unit="L",
             sub="; ".join(f"{r.customer}: {r.notes.split(':')[0].lower()}" for r in held.itertuples())[:90] or "None"),
        dict(label="Net receivable", value=lakh_num(net), unit="L", tone="accent", sub="What the business is owed today"),
        dict(label="Overdue", value=lakh_num(overdue), unit="L", dot="orange",
             sub=f"{overdue / max(gross, 1) * 100:.0f}% of what's owed"),
    ])
    show_viz(viz.owed(o), 40 * len(cs) + 150)
    buckets = (age[age.bucket != "Unapplied credit"].groupby("bucket").balance.sum()
               .reindex(["Not due", "1-30 days overdue", "31-60 days overdue", "61-90 days overdue", "90+ days overdue"])
               .fillna(0))
    ui.table(pd.DataFrame({"How late": buckets.index, "Amount (₹)": buckets.map(rs).values,
                           "Share of what's owed": (buckets / max(gross, 1) * 100).round(0).astype(int).astype(str).add("%").values}))
    view = cs.copy()
    for col in ["total_owed", "unapplied_credit", "net_balance", "not_due", "overdue", "disputed"]:
        view[col] = view[col].map(rs)
    view = view[["customer", "credit_days", "total_owed", "unapplied_credit", "net_balance", "not_due", "overdue",
                 "disputed", "max_days_past_due"]]
    view.columns = ["Customer", "Credit days", "Owed (₹)", "Held for them (₹)", "Net (₹)", "Not due (₹)", "Overdue (₹)",
                    "Disputed (₹)", "Oldest invoice, days late"]
    ui.table(view)
    with st.expander("Invoice by invoice"):
        a = age.copy()
        for col in ["invoice_amount", "credit_notes", "received", "tds_discount", "balance", "disputed"]:
            a[col] = a[col].map(rs)
        a["days_past_due"] = a.days_past_due.map(lambda x: "" if pd.isna(x) else f"{int(x)} days")
        for col in ("invoice_date", "due_date"):
            a[col] = pd.to_datetime(a[col]).dt.strftime("%d %b").fillna("")
        a = a[["customer", "invoice_no", "invoice_date", "due_date", "days_past_due", "bucket", "invoice_amount",
               "credit_notes", "received", "tds_discount", "balance", "disputed", "notes"]]
        a.columns = ["Customer", "Invoice", "Invoice date", "Due date", "Days late", "How late", "Invoice (₹)",
                     "Credit notes (₹)", "Received (₹)", "TDS / discount (₹)", "Still owed (₹)", "Disputed (₹)", "Notes"]
        ui.table(a)
    with st.expander("Why this isn't Rs 15.4 lakh"):
        st.markdown(cur(exports.bridge_markdown(o)))

# ---------------------------------------------------------------- 3. stop supply
def page_stop():
    st.subheader("Who to stop supplying from Monday")
    st.caption(f"Rule: stop when an undisputed invoice is more than {s['stop_days']} days past due, or a cheque bounced "
               f"and anything is overdue. Key accounts are escalated, not stopped automatically. Your decision, not the app's.")
    show_viz(viz.risk(o, s["stop_days"]), 540)
    v = cs[["customer", "recommendation", "overdue", "net_balance", "max_days_past_due", "why"]].copy()
    v["why"] = v.why.map(cur)
    v["overdue"] = v.overdue.map(rs)
    v["net_balance"] = v.net_balance.map(rs)
    v.columns = ["Customer", "What to do", "Overdue (₹)", "Net balance (₹)", "Oldest invoice, days late", "Why"]
    ui.table(v, badges={"What to do": ui.REC_TONE})

# ---------------------------------------------------------------- 3b. outreach (invoices and reminders by email)
CAL_PAGE = (ROOT / "recon" / "calendar_view.html").read_text()


def page_outreach():
    st.subheader("Invoices and payment reminders")
    st.caption("Every open invoice gets the same five emails, on fixed days around its due date. Nothing goes out on "
               "its own: each day, someone reads the email and presses Send.")
    sched = outreach.schedule_table(read_config("outreach_schedule.csv"))
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    base_contacts = read_config("customer_contacts.csv")
    if not len(base_contacts):
        base_contacts = pd.DataFrame(columns=["customer_code", "email"])
    contacts = with_edits(base_contacts, "contacts").dropna(how="all").fillna("")
    cal = outreach.calendar(o, today, sched, contacts)
    first = today.replace(day=1)
    last = max((e["on"] for e in cal), default=today).replace(day=1)
    weeks, mo = 0, first
    while mo <= last:  # the tallest month decides the calendar's height, so it never jumps
        nxt = (mo.replace(day=28) + timedelta(days=4)).replace(day=1)
        weeks = max(weeks, (mo.weekday() + (nxt - mo).days + 6) // 7)
        mo = nxt
    data = dict(today=today.isoformat(), row_h=100,
                steps=[dict(step=r.step, tone=outreach.STEP_TONE.get(r.step, "gray"),
                            when=outreach.when_text(r.days_from_due)) for r in sched.itertuples()],
                emails=[dict(on=e["on"].isoformat(), customer=tiny_name(e["customer"]), full=e["customer"],
                             step=e["step"], tone=outreach.STEP_TONE.get(e["step"], "gray"),
                             since=f"{e['since']:%d %b}" if e["since"] else "", total=rs(e["total"]), email=e["email"],
                             invoices=[dict(no=i["no"], amount=rs(i["amount"]), due=f"{i['due']:%d %b}")
                                       for i in e["invoices"]]) for e in cal])
    components.html(CAL_PAGE.replace("__DATA__", ui.to_js(data)), height=236 + weeks * 106, scrolling=False)

    plan = outreach.plan(o, today, sched, contacts)
    due_now = plan[plan.step != ""]
    def details() -> None:  # the fine print, below the emails
        with st.expander("Every open invoice and its next email"):
            view = plan.copy()
            view["Amount (₹)"] = view.amount.map(rs)
            view["Due"] = pd.to_datetime(view.due).dt.strftime("%d %b")
            view["How late"] = view.days_late.map(lambda x: f"{x} days late" if x > 0 else ("due today" if x == 0 else f"due in {-x} days"))
            view["Email today"] = view.step.where(view.step != "", "–")
            view["Next email"] = [f"{s} on {d:%d %b}" if s else "–" for s, d in zip(view.next_step, view.next_on, strict=True)]
            view = view[["customer", "invoice", "Amount (₹)", "Due", "How late", "Email today", "Next email"]]
            view.columns = ["Customer", "Invoice", "Amount (₹)", "Due", "How late", "Email today", "Next email"]
            ui.table(view, badges={"Email today": outreach.STEP_TONE}, max_height=520)
        with st.expander("Customer email addresses (none are guessed)"):
            st.data_editor(base_contacts, num_rows="dynamic", hide_index=True, width="stretch", key="contacts")
            st.caption("Customer codes (C01, C02…) are in the customer master. Kept for this session; to keep them for "
                       "good, add them to data/config/customer_contacts.csv.")

    st.markdown("### Today's emails")
    if not len(due_now):
        st.caption("Nobody is due an email today.")
        details()
        return
    order = list(dict.fromkeys(due_now.customer_code))
    lead = {c: due_now[due_now.customer_code == c].iloc[0] for c in order}
    code = st.radio("Email", order, horizontal=True, key="mail_cust", label_visibility="collapsed",
                    format_func=lambda c: f"{short_name(lead[c].customer)} · {lead[c].step}")
    e = outreach.compose(plan, code)
    cfg = mailer.config(st)
    ok, why = mailer.ready(cfg)
    is_admin = user == "admin"
    known = [str(x) for x in contacts.get("email", [])]
    with st.container(border=True):
        c1, c2 = st.columns([1, 1.4])
        to = c1.text_input("To", e["to"], key=f"mail_to_{code}", placeholder="customer's email address",
                           help="From Customer email addresses below. None are guessed.")
        subject = c2.text_input("Subject", e["subject"], key=f"mail_subj_{code}")
        body = st.text_area("Message", e["text"], height=300, key=f"mail_body_{code}")
        atts = outreach.attachments_for(e["invoices"], files, o)
        st.caption("Attached: " + (", ".join(n for n, _ in atts) if atts else "nothing"))
        test_to = ""
        if ok and cfg["test_mode"] and is_admin:
            test_to = st.text_input("Test mode is on: send it to", cfg["test_recipient"], key="mail_test_to",
                                    help="The customer never gets a test. Use one of your own addresses.")
        send_to = mailer.recipient(cfg, to, test_to, known) if ok else ""
        if not ok:
            st.info(why)
        elif not is_admin:
            st.caption("Only the admin can send emails from this app.")
        elif cfg["test_mode"] and not send_to:
            st.warning("That's a customer's address. While test mode is on, send the test to one of your own.")
        sent = st.session_state.setdefault("sent_mail", [])
        b1, b2 = st.columns([3, 1], vertical_alignment="center")
        confirm = b1.checkbox(f"I've read it. Send to {send_to or 'the address above'}.", key=f"mail_ok_{code}",
                              disabled=not (ok and is_admin))
        if b2.button("Send email", type="primary", icon=":material/send:", width="stretch",
                     disabled=not (ok and is_admin and confirm and send_to) or len(sent) >= 25):
            subj = f"[TEST for {e['customer']}{' <' + to + '>' if to else ''}] {subject}" if cfg["test_mode"] else subject
            good, msg = mailer.send(cfg, send_to, subj, body, outreach.to_html(body), atts)
            sent.append(dict(time=datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%H:%M"), customer=e["customer"],
                             to=send_to, subject=subj, result=f"Sent ({msg})" if good else msg))
            (st.success if good else st.error)(f"Sent to {send_to}." if good else msg)
    if sent:
        st.markdown("**Sent this session**")
        ui.table(pd.DataFrame(sent).rename(columns={"time": "Time", "customer": "Customer", "to": "To",
                                                    "subject": "Subject", "result": "Result"}))
    details()


# ---------------------------------------------------------------- 4. payment run
def page_payrun():
    st.subheader(f"Friday {s['run_date']:%d %b} payment run: PROPOSAL, nothing is paid from here")
    below = cash["closing_if_holds_released"] < cash["floor"]
    n_pay = int((pr.action == "Pay").sum())
    ui.cards([
        dict(label=f"Northstar on {cash['opening_date']:%d %b}", value=lakh_num(cash["opening"]), unit="L",
             sub=("Less " + ", ".join(f"{rs(it['amount'])} {it['description'][:1].lower() + it['description'][1:]}" for it in cash["expected_items"])
                  + " expected before the run" if cash["expected_outflows"]
                  else "No other debits expected before the run (add any you know of on the Files & settings tab)")),
        dict(label="Release in this run", value=lakh_num(cash["pay_total"]), unit="L", dot="green",
             sub=f"{n_pay} bills · saves {rs(cash['discount_total'])} in discounts"),
        dict(label="Northstar after run", value=lakh_num(cash["closing"]), unit="L", tone="accent",
             sub=f"{lakh(cash['headroom'])} above the {lakh(cash['floor'])} floor"),
        dict(label="After call-back payments", value=lakh_num(cash["closing_if_holds_released"]), unit="L",
             tone="alert" if below else None, dot="red" if below else "green",
             sub=(f"Below the floor: sweep {lakh(cash['sweep_suggested'])} from Coastal first" if below
                  else f"Above the floor{' after the ₹' + inr(cash['sweep']) + ' sweep' if cash['sweep'] else ''}")),
    ])
    if cash["sweep_needed"] > 0:
        what = ("the call-back bill(s)" if cash["holds_due_now"] else
                "every bill (" + ", ".join(pr[pr.action == "Defer (cash floor)"].bill_no) + " is deferred until then)")
        st.warning(f"Paying {what} would take Northstar ₹{inr(round(cash['sweep_needed']))} below the floor "
                   f"(after the expected ₹{inr(cash['expected_outflows'])} of "
                   f"{', '.join(it['description'][:1].lower() + it['description'][1:] for it in cash['expected_items']) or 'other debits'}). Coastal holds "
                   f"{lakh(cash['coastal_balance'])}: sweep {lakh(cash['sweep_suggested'])} back to Northstar before Friday "
                   f"(Settings → planned sweep)"
                   + (" and pay Sharma today once the call-back confirms the account." if cash["holds_due_now"]
                      else ", so every bill, Kisan's discount included, is paid on time."))
    for it in cash["expected_items"]:
        st.caption(f"**{it['description']}, {rs(it['amount'])} on {it['date']:%d %b}:** {it['basis'] or 'added on the Files & settings tab'}")
    show_viz(viz.payrun(o), 580)
    v = pr.copy()
    v["reason"] = v.reason.map(cur)
    v["checks"] = v.checks.map(cur)
    for col in ("due_date", "pay_by"):
        v[col] = pd.to_datetime(v[col]).dt.strftime("%d %b").fillna("")
    for col in ["bill_amount", "discount", "pay_amount", "held_amount", "northstar_after"]:
        v[col] = v[col].map(rs)
    v = v[["bill_no", "vendor", "msme", "due_date", "bill_amount", "discount", "pay_amount", "held_amount", "action",
           "pay_by", "pay_to", "northstar_after", "reason", "checks"]]
    v.columns = ["Bill", "Vendor", "MSME", "Due", "Bill amount (₹)", "Discount (₹)", "Pay (₹)", "Held back (₹)",
                 "Action", "Pay by", "Pay to", "Northstar after (₹)", "Why", "Checks"]
    v["Why"] = v.Why + v.Checks.map(lambda c: f" Checks: {c}." if c else "")
    # the running Northstar balance is the waterfall above; it stays in the CSV download
    v = v.drop(columns=["Checks", "Northstar after (₹)"]).rename(columns={"Why": "Why, and the checks behind it"})
    ui.table(v, badges={"Action": ui.ACTION_TONE})
    st.caption("Never late beats 'stretch to 60 days'. Paying anyone after their agreed date is paying late, and for "
               "micro/small vendors it also triggers MSMED Act interest. So each bill is paid on its due date (or "
               "earlier to take a discount), never past it.")

# ---------------------------------------------------------------- 5. DSO
def page_dso():
    sc = dso_plan.scenarios(o)
    base = next(r for r in sc if r["scenario"] == "No discounts, overdue collected")
    rec = next(r for r in sc if r["scenario"].startswith("Recommended"))
    st.subheader("Can DSO reach 25 days by 31 December?")
    ui.cards([
        dict(label="DSO today (30 Nov)", value=f"{d['dso_gross']:.1f}", unit="days",
             sub="what customers owe, compared with November's sales"),
        dict(label="Target on 31 Dec", value="25", unit="days", tone="accent",
             sub=f"customers can owe at most {lakh(d['target_ar'])} that day"),
        dict(label="With no discounts", value=f"{base['dso_31dec']:.1f}", unit="days", dot="red",
             sub="misses, even if all the overdue money comes in"),
        dict(label="Recommended offer", value=f"{rec['dso_31dec']:.1f}", unit="days", dot="green",
             sub=f"{rs(rec['discount_cost'])} of discounts, once"),
    ])
    st.markdown(f"**Yes, if Metro, Kaveri and Nandi pay their November invoices early for 1% off (about "
                f"{rs(rec['discount_cost'])} in total) and the {lakh(d['overdue'])} that's overdue is collected.**")
    show_viz(viz.dsobars(o), 8 * 36 + 150)
    with st.expander("See the numbers for each option"):
        view = pd.DataFrame(sc)[["scenario", "dso_31dec", "meets_25", "discount_cost", "receivables_31dec"]].copy()
        view["dso_31dec"] = view.dso_31dec.map(lambda x: f"{x:.1f} days")
        view["meets_25"] = view.meets_25.map({True: "Meets 25", False: "Misses"})
        view["discount_cost"] = view.discount_cost.map(rs)
        view["receivables_31dec"] = view.receivables_31dec.map(rs)
        view.columns = ["Option", "DSO on 31 Dec", "25-day target", "Discount cost (₹)", "Still owed on 31 Dec (₹)"]
        ui.table(view, badges={"25-day target": {"Meets 25": "green", "Misses": "red"}})
    with st.expander("How this is worked out"):
        st.markdown(cur(exports.dso_markdown(o)))

    st.markdown("### Try your own offer")
    st.caption("Choose an offer and see DSO on 31 December. December is taken to look like November. "
               "Nothing here changes any record.")
    long_codes = dso_plan.long_term_carried_codes(o)
    metro = dso_plan.metro_code(o)
    a, b = st.columns(2)
    with a, st.container(border=True):
        st.markdown("**A. A discount on new December invoices**")
        st.caption("Money off a December invoice if the customer pays it within a set number of days of the invoice.")
        who_a = st.radio("Offer it to", ["Nobody", "Every customer", "Customers on 45 or 60 days", "Metro only"],
                         index=0, key="d_who")
        pct_a = st.slider("Discount", 0.5, 3.0, 2.0, 0.5, key="d_pct", format="%.1f%%")
        win_a = st.slider("If they pay within (days)", 5, 30, 10, 1, key="d_win")
        upt_a = st.slider("Share of customers who take it", 0, 100, 100, 5, key="d_upt", format="%d%%")
    with b, st.container(border=True):
        st.markdown("**B. Ask for early payment of November invoices due in January**")
        st.caption("Money off a November invoice that isn't due until January, if the customer pays it within a set "
                   "number of days from today. These would otherwise still be owed on 31 December:")
        st.markdown("\n".join(f"- **{short_name(n)}** · {inv} · {rs(amt_)} · due {due:%d %b}"
                              for inv, n, amt_, due in d["carried_items"]))
        who_b = st.radio("Offer it to", ["Nobody", "All of them", "Metro only"], index=0, key="d_who_b")
        pct_b = st.slider("Discount", 0.5, 3.0, 1.0, 0.5, key="d_pct_b", format="%.1f%%")
        win_b = st.slider("If they pay within (days)", 5, 30, 15, 1, key="d_win_b")
        upt_b = st.slider("Share of customers who take it", 0, 100, 100, 5, key="d_upt_b", format="%d%%")
        pay_by = as_of + timedelta(days=win_b)
        st.caption(f"Within {win_b} days means paid by {pay_by:%d %b}.")
    settle_codes = {"Nobody": [], "All of them": long_codes, "Metro only": [c for c in long_codes if c == metro]}[who_b]
    off = dso_plan.Offer(pct=pct_a, window=win_a, uptake=upt_a / 100, collect_overdue=True,
                         who={"Nobody": "none", "Every customer": "all", "Customers on 45 or 60 days": "long",
                              "Metro only": "metro"}[who_a],
                         settle={c: pct_b for c in settle_codes}, settle_by=pay_by,
                         settle_uptake=upt_b / 100)
    r = dso_plan.evaluate(o, off)
    ui.cards([
        dict(label="DSO on 31 December", value=f"{r['dso']:.1f}", unit="days",
             tone="accent" if r["dso"] <= 25 else "alert", dot="green" if r["dso"] <= 25 else "red",
             sub="meets the 25-day target" if r["dso"] <= 25 else f"misses 25 by {r['dso'] - 25:.1f} days"),
        dict(label="Still owed on 31 Dec", value=lakh_num(r["ar"]), unit="L",
             sub=f"25 days allows {lakh(r['ceiling_25'])}"),
        dict(label="Cost of the discounts", value=rs(r["cost"]["total"]), sub="money given up, once"),
    ])
    parts = r["parts"]
    st.caption(f"Still owed on 31 Dec is made of: {rs(parts['carried'])} of November invoices due in January · "
               f"{rs(parts['december'])} of December's own invoices not yet paid"
               + (f" · {rs(parts['overdue'])} overdue not collected" if parts["overdue"] else "") + ".")

# ---------------------------------------------------------------- Claude's read on what the rules couldn't settle
# Only with an Anthropic key in Secrets, and only when the rules flag something they couldn't settle: a credit passed
# to a person, a file the app doesn't know, rows it couldn't read, or a file that broke the processing. Claude then
# looks in the background, once per version of the data, and its read shows next to the item. It advises; a person
# decides, and nothing it says changes a number.
@st.cache_resource
def claude_jobs() -> dict:
    import threading
    return {"lock": threading.Lock(), "jobs": {}}


def _claude_run(job: dict, cfg: dict, text: str, exc: list, index: dict) -> None:
    from recon import exceptions as X
    try:
        takes, meta, err = advisor.read_exceptions(cfg, text, X.task(exc))
        checked = X.check_takes(takes, exc, index) if takes else {}
    except Exception as e:  # anything unexpected ends the job with a message, never a page stuck on "looking"
        takes, meta, err, checked = None, dict(served_by=cfg.get("model", ""), cost_usd=0.0, tokens=0), \
            f"Claude's read couldn't be finished ({type(e).__name__}).", {}
    job.update(meta=meta, error=err, takes=checked, status="error" if err else "done",
               when=datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b, %H:%M IST"))


def claude_job() -> dict | None:
    """Claude's job for the current data: started in the background the first time anything is flagged."""
    if not (advisor.ready(claude_cfg) and claude_exc):
        return None
    import threading

    from recon import exceptions as X
    text, index = X.context(files, o, {"app/credit_note_approvals.csv": cn_appr,
                                       "app/vendor_bank_verifications.csv": verifs,
                                       "app/expected_outflows.csv": outflows})
    key, store = X.job_key(text, claude_exc), claude_jobs()
    with store["lock"]:
        job = store["jobs"].get(key)
        if job is None:
            job = store["jobs"][key] = dict(status="running", key=key)
            threading.Thread(target=_claude_run, args=(job, claude_cfg, text, claude_exc, index), daemon=True).start()
    return job


@st.fragment(run_every=4)
def _claude_waiting(key: str) -> None:
    job = claude_jobs()["jobs"].get(key)
    if job and job["status"] != "running":
        st.rerun()
    st.caption("Claude is looking at these now. Its read shows here in about a minute.")


def _badge(text: str, tone: str) -> str:
    import html as h
    return (f"<span class='t-{tone}' style='display:inline-block;font-size:12px;font-weight:700;padding:3px 10px;"
            f"border-radius:980px;margin-right:6px'>{h.escape(text)}</span>")


def _evidence_html(evs: list[dict]) -> str:
    import html as h
    lines = []
    for e in evs:
        mark = "<b class='c-green'>✓</b>" if e["ok"] else "<b class='c-red'>✗</b>"
        note = f" <span class='c-orange'>({h.escape(e['note'])})</span>" if e["note"] else ""
        lines.append(f"<div style='font-size:13px;margin:2px 0'>{mark} <code>{h.escape(e['file'])}</code> · row {int(e['row'])}"
                     f" · “{h.escape(e['quote'])}”{note}</div>")
    return "".join(lines) or "<div class='c-red' style='font-size:13px'>✗ No rows cited</div>"


CHECKED = {"backed": ("Backed by the files", "green"), "partly": ("Partly backed", "amber"),
           "unverified": ("Couldn't verify", "red")}
CONF = {"high": "green", "medium": "amber", "low": "red"}


def claude_panel(kinds: set, heading: str) -> None:
    """Claude's read on the flagged items of these kinds, right where they're listed. Nothing shows without a key or
    without a flagged item."""
    import html as h
    items = [e for e in claude_exc if e["kind"] in kinds]
    job = claude_job() if items else None
    if not job:
        return
    with st.container(border=True):
        st.markdown(f"**Claude's read** · {h.escape(heading)}")
        st.caption("Claude is asked only about what the rules couldn't settle. It suggests; a person decides, and "
                   "nothing here changes a number. Every row it cites is checked against the file.")
        if job["status"] == "running":
            _claude_waiting(job["key"])
            return
        if job["status"] == "error":
            st.warning(job["error"])
            if st.button("Ask Claude again", key=f"claude_retry_{'_'.join(sorted(kinds))}"):
                claude_jobs()["jobs"].pop(job["key"], None)
                st.rerun()
            return
        for e in items:
            t = job["takes"].get(e["id"])
            st.markdown(f"<div style='font-size:14.5px;font-weight:700;margin:12px 0 4px'>{h.escape(e['title'])}</div>",
                        unsafe_allow_html=True)
            if not t:
                st.caption("Claude didn't give a read on this one.")
                continue
            label, tone = CHECKED[t["status"]]
            st.markdown(_badge(f"{t['confidence'].title()} confidence", CONF[t["confidence"]]) + _badge(label, tone)
                        + f"<div style='font-size:14px;line-height:1.5;margin-top:6px'><b>Most likely:</b> "
                        f"{h.escape(t['likely_explanation'])}<br><b>Next step:</b> {h.escape(t['suggested_next_step'])}</div>"
                        + (f"<div class='c-red' style='font-size:14px;margin-top:4px'><b>Warning:</b> {h.escape(t['warning'])}</div>"
                           if t["warning"].strip() else "")
                        + _evidence_html(t["evidence"]), unsafe_allow_html=True)
            if t["status"] != "backed":
                st.caption("Not all of this is backed by the rows Claude cited. Treat it as a hunch until someone checks.")
        st.caption(f"{job['meta']['served_by']} · {job['when']} · about ${job['meta']['cost_usd']:.2f}")


# ---------------------------------------------------------------- 6. issues
def page_issues():
    st.subheader("Problems found in the data")
    claude_panel({"file", "unreadable", "processing"}, "on the files and rows the app couldn't use")
    data = viz.problem_rows(o)
    evidence.attach(data, files, {r.bill_no: f"{r.reason} {getattr(r, 'checks', '')}" for r in pr.itertuples()})
    show_viz(data, 760)
    section("Open or edit a file", "Fix a problem at its source: edit a cell, add a row or delete one, and every tab "
                                   "updates straight away. Row numbers match the file in Excel. Edits last for this "
                                   "session; download the file to put the fixed copy back in the Drive folder.")
    for name, base in EDIT_BASE.items():
        key = f"edit::{name}"
        changed = edits.changed(SS.get(key))
        with st.expander(name):  # the label stays the same, so an edit doesn't close it
            shown = base.copy()
            shown.index = range(2, len(shown) + 2)  # Excel's row numbers: the header is row 1
            st.data_editor(shown, key=key, num_rows="dynamic", width="stretch", hide_index=False,
                           column_config={"_index": st.column_config.NumberColumn("Row", disabled=True, width=56)})
            st.caption("Edited in this session: every tab is using this copy." if changed else
                       "Double-click a cell to change it. Use the + below the table to add a row, or tick rows and "
                       "press the bin to delete them.")
            st.download_button("Download this file" + (" (edited)" if changed else ""),
                               with_edits(base, key).to_csv(index=False).encode(), file_name=name, mime="text/csv",
                               key=f"dl::{name}")
    iss = pd.DataFrame(o.inputs.issues)
    if len(iss):
        st.markdown("**Every problem found in the files**")
        iss = iss.sort_values("severity", key=lambda s: s.map({"High": 0, "Medium": 1, "Low": 2}))
        for col in ("issue", "impact", "action"):
            iss[col] = iss[col].map(cur)
        iss = iss[["severity", "area", "item", "issue", "impact", "action"]]
        iss.columns = ["How serious", "Area", "Item", "What's wrong", "What it means", "What to do"]
        ui.table(iss, badges={"How serious": {"High": "red", "Medium": "amber", "Low": "gray"}})
    st.caption("Files read: " + ", ".join(f"{n} [{r or 'ignored'}]" for n, r, _ in o.inputs.files))

# ---------------------------------------------------------------- 8. files and settings
def section(title: str, sub: str = "") -> None:
    st.markdown(f"<div class='sv-sec'>{title}</div>" + (f"<div class='sv-sec-s'>{sub}</div>" if sub else ""),
                unsafe_allow_html=True)


def page_files():
    st.subheader("Files and settings")
    st.caption("Everything the numbers are built from. Change anything here and every tab updates straight away.")
    left, right = st.columns([1.25, 1], gap="medium")
    with left, st.container(key="card_add"):
        section("Add a file", "A new bank statement, branch invoice or master file, as CSV or PDF. It's recognised by "
                              "its name, like the files in the Drive folder.")
        st.file_uploader("Add a file", accept_multiple_files=True, type=["csv", "pdf"], key="in_uploads",
                         label_visibility="collapsed")
        if uploads:
            st.markdown("".join(added_file_html(u.name) for u in uploads), unsafe_allow_html=True)
            st.caption("Added files last for this session. To keep one for good, put it in the Drive folder too.")
    with right, st.container(key="card_src"):
        section("Where the data comes from")
        st.radio("Source", SOURCES, key="in_source", horizontal=True, label_visibility="collapsed",
                 help="Live re-reads the shared folder when you press Refresh, or on your next click once 5 minutes "
                      "have passed. Nothing refreshes on a timer.")
        st.text_input("Drive folder link", DEFAULT_FOLDER, key="in_folder", disabled=mode.startswith("Bundled"))
        st.button("Refresh now", icon=":material/refresh:", on_click=lambda: SS.update(nonce=SS.nonce + 1))
        st.caption(source_note)

    with st.container(key="card_set"):
        section("Settings", "The dates and limits the numbers use.")
        c = st.columns(5, gap="small")
        c[0].date_input("Receivables as of", BASE_SETTINGS["as_of"], key="set_as_of")
        c[1].date_input("Payment run date", BASE_SETTINGS["run_date"], key="set_run_date")
        c[2].number_input("Northstar minimum (₹)", value=int(BASE_SETTINGS["cash_floor"]), step=50000, key="set_cash_floor")
        c[3].number_input("Stop supply after (days late)", value=int(BASE_SETTINGS["stop_days"]), step=5, key="set_stop_days",
                          help="When an undisputed invoice is this many days past due")
        c[4].number_input("Sweep Coastal → Northstar (₹)", value=int(BASE_SETTINGS["sweep"]), step=50000, key="set_sweep",
                          help="Planned before the payment run")

    with st.container(key="card_mail"):
        section("Northstar lines that came by email", "28 to 30 Nov arrived by email, so they live here. Edit or add "
                                                     "rows and results update immediately.")
        st.data_editor(EXTRA_BASE, num_rows="dynamic", width="stretch", key="extra_lines", hide_index=True)

    a, b = st.columns(2, gap="medium")
    with a, st.container(key="card_cn"):
        section("Credit note approvals", "Decisions that arrive by email or phone, kept as data with evidence.")
        st.data_editor(CN_BASE, num_rows="dynamic", width="stretch", hide_index=True, key="cn_appr")
    with b, st.container(key="card_vb"):
        section("Vendor bank call-backs", "Confirmed by calling a number already on file, never one from the email "
                                          "asking for the change.")
        st.data_editor(VERIF_BASE, num_rows="dynamic", width="stretch", hide_index=True, key="verifs")

    with st.container(key="card_out"):
        section("Debits expected before the run", "One is assumed: electricity, ₹38,210, the same as November's MSEDCL "
                                                  "debit (Northstar current account statement, row 5). Edit or delete "
                                                  "it, or add others.")
        st.data_editor(OUT_BASE, num_rows="dynamic", width="stretch", hide_index=True, key="outflows",
                       column_config={"date": st.column_config.TextColumn("Date (YYYY-MM-DD)"),
                                      "amount": st.column_config.TextColumn("Amount (₹)")})


# ---------------------------------------------------------------- 7. downloads
def page_downloads():
    st.subheader("Downloads")
    for name, df in exports.all_exports(o).items():
        st.download_button(f"Download {name}", df.to_csv(index=False).encode(), file_name=name, mime="text/csv")
    led = tally.ledgers(read_config("tally_ledgers.csv"))
    ready = [e for e in tally.entries(o, led) if e["ready"]]
    st.download_button("Download tally_receipts_nov2026.xml", tally.to_xml(ready, led["company"]).encode(),
                       file_name="tally_receipts_nov2026.xml", mime="application/xml")
    st.download_button("Download decisions_log.csv", decisions_log.to_csv(index=False).encode(),
                       file_name="decisions_log.csv", mime="text/csv",
                       help="Every decision recorded on the credits the rules left to a person: who, when, evidence.")
    st.caption(f"The Tally file holds the {len(ready)} settled receipts Tally doesn't have yet, for an accountant to "
               "check and import. To choose entries one by one, use the Post to Tally tab. The app itself never posts anything.")

# ---------------------------------------------------------------- 7. money map
def page_money_map():
    st.subheader("The whole month on one page")
    st.caption("Every November line in both bank accounts. Built from the same data as the other tabs, so it changes "
               "when they do.")
    mm = moneymap.build(o)

    def side_h(cats):
        return sum(max(54, (len(c["items"]) if c["open"] else 0) * 40) for c in cats) + 20 * (len(cats) - 1)

    svg_h = max(side_h(mm["inflows"]), side_h(mm["outflows"]), 544) + 58
    page = (ROOT / "recon" / "moneymap_view.html").read_text().replace("__DATA__", ui.to_js(mm))
    components.html(page, height=int(svg_h * 0.95) + 260, scrolling=True)


# ---------------------------------------------------------------- tabs along the top
claude_cfg = advisor.config(st)  # no key in Secrets: nothing below involves Claude and nothing is sent
if advisor.ready(claude_cfg):
    from recon import exceptions as _X
    # files and rows the app couldn't use; Claude isn't asked about bank credits (they stay with the rules and a person)
    claude_exc = [e for e in _X.find(files, o, compute_error) if e["kind"] != "credit"]
else:
    claude_exc = []
# the two utility tabs sit on the left; the page opens on the Overview, the only one with the five headline numbers
TABS = [("Files & settings", page_files), ("Downloads", page_downloads), ("Overview", page_overview),
        ("Bank credits", page_bank_credits), ("Post to Tally", page_tally), ("Who owes what", page_owed),
        ("Data problems", page_issues), ("Reminders", page_outreach), ("Stop supply?", page_stop),
        ("Friday payment run", page_payrun), ("DSO target", page_dso), ("Money map", page_money_map)]
for tab, (_, render) in zip(st.tabs([name for name, _ in TABS], default="Overview"), TABS, strict=True):
    with tab:
        render()
