"""Saffron Valley Foods: November collections, receivables and the Friday payment proposal.

Read-only by design: this app never moves money and never posts to Tally.
"""
from __future__ import annotations

import io
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from recon import dso_plan, exports, moneymap, outreach, tally, viz
from recon.loaders import RawFile, role_for
from recon.pipeline import ROOT, compute, local_files, read_config, read_settings
from recon.sources import drive_files
from recon.text import inr
import advisor
import auth
import mailer
import ui

DEFAULT_FOLDER = "https://drive.google.com/drive/folders/14PJncIOVyD0EqY2-jYVCexX4v53pYKIV"
SINGLE_ROLES = {"sales_register", "customers", "credit_notes", "vendors", "bills"}

st.set_page_config(page_title="Saffron Valley: collections & receivables", layout="wide",
                   initial_sidebar_state="collapsed", page_icon="₹")
ui.inject()
user = auth.gate(st, ui)  # sign-in screen; nothing below runs (and no data is read) until someone signs in


def short_name(name: str) -> str:
    """'Metro FreshMart Retail Pvt Ltd' -> 'Metro FreshMart Retail'."""
    import re
    return re.sub(r"\s+(Pvt|Private)?\s*(Ltd|Limited|LLP)\.?$", "", str(name).strip(), flags=re.I)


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


@st.cache_data(ttl=300, show_spinner=False)
def fetch_drive(url: str, nonce: int):
    files = drive_files(url)
    return [(f.name, f.data, f.folder, f.origin) for f in files], datetime.now().strftime("%d %b %Y, %H:%M")


# ---------------------------------------------------------------- sidebar: inputs
with st.sidebar:
    st.header("Inputs")
    mode = st.radio("Source", ["Google Drive folder (live)", "Bundled copy (as received 1 Dec)"], index=0,
                    help="Live mode re-reads the shared folder when you press Refresh, or on your next click once 5 minutes have "
                         "passed. Nothing refreshes on a timer.")
    folder = st.text_input("Drive folder link", DEFAULT_FOLDER, disabled=mode.startswith("Bundled"))
    if "nonce" not in st.session_state:
        st.session_state.nonce = 0
    if st.button("Refresh now", width="stretch"):
        st.session_state.nonce += 1
    uploads = st.file_uploader("Add or replace files (CSV / PDF)", accept_multiple_files=True, type=["csv", "pdf"],
                               help="Recognised by file name. A new sales register, master or bills file replaces the "
                                    "folder's. Bank statements and branch invoices are added alongside.")
    st.caption("Northstar 28 to 30 Nov arrived by email, so it lives here. Edit or add rows; results update immediately.")
    extra_default = pd.read_csv(ROOT / "data/supplementary/northstar_bank_28-30nov2026_from_email.csv", dtype=str)
    extra = st.data_editor(extra_default, num_rows="dynamic", width="stretch", key="extra_lines",
                           hide_index=True)
    st.subheader("Approvals & verifications")
    st.caption("Decisions that arrive by email or phone, recorded as data with evidence. Each row changes the result.")
    cn_appr = st.data_editor(pd.read_csv(ROOT / "data/config/credit_note_approvals.csv", dtype=str),
                             num_rows="dynamic", width="stretch", hide_index=True, key="cn_appr")
    st.caption("Vendor bank details confirmed by calling a number already on file (never one from the email asking "
               "for the change).")
    verifs = st.data_editor(pd.read_csv(ROOT / "data/config/vendor_bank_verifications.csv", dtype=str),
                            num_rows="dynamic", width="stretch", hide_index=True, key="verifs")
    st.caption("Other debits due from Northstar before the run. One is assumed: electricity, ₹38,210, the same as "
               "November's MSEDCL debit (Northstar current account statement, row 5). Edit or delete it, or add others.")
    outflows = st.data_editor(pd.read_csv(ROOT / "data/config/expected_outflows.csv", dtype=str),
                              num_rows="dynamic", width="stretch", hide_index=True, key="outflows",
                              column_config={"date": st.column_config.TextColumn("Date (YYYY-MM-DD)"),
                                             "amount": st.column_config.TextColumn("Amount (₹)")})
    with st.expander("Settings"):
        s = read_settings()
        s["as_of"] = st.date_input("Receivables as of", s["as_of"])
        s["run_date"] = st.date_input("Payment run date", s["run_date"])
        s["cash_floor"] = float(st.number_input("Northstar minimum (Rs)", value=int(s["cash_floor"]), step=50000))
        s["stop_days"] = int(st.number_input("Stop supply when undisputed invoice is past due by (days)",
                                             value=s["stop_days"], step=5))
        s["sweep"] = float(st.number_input("Planned sweep Coastal → Northstar before the run (Rs)",
                                           value=int(s["sweep"]), step=50000))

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

if first_load:
    ui.loading(loader, 1, "Matching bank credits to invoices",
               f"{len(files)} files · scanned invoices are read once, then remembered", first=not shown)
overrides = {"credit_note_approvals.csv": cn_appr.dropna(how="all").fillna(""),
             "vendor_bank_verifications.csv": verifs.dropna(how="all").fillna(""),
             "expected_outflows.csv": outflows.dropna(how="all").fillna("")}
try:
    o = compute(files, settings=s, overrides=overrides)
except Exception as e:  # one bad file shouldn't take the page down: fall back to the bundled copy, loudly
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
_, c_who, c_out = st.columns([6, 1.6, 0.9], vertical_alignment="center")
c_who.markdown(f"<div style='text-align:right;font-size:13px;color:#6E6E73'>Signed in as <b>{user}</b></div>",
               unsafe_allow_html=True)
if c_out.button("Sign out", type="tertiary", icon=":material/logout:"):
    for k in ("auth_user", "auth_fails", "auth_locked_until"):
        st.session_state.pop(k, None)
    st.rerun()
ui.hero("Saffron Valley Foods · Finance", "November collections & receivables",
        f"Data: {source_note} · Receivables as of {as_of:%d %b %Y} · Inputs, uploads and settings are in the sidebar")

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
             sub=f"{len(stops)} customers to stop or escalate"),
    ])


VIZ_PAGE = (ROOT / "recon" / "viz_view.html").read_text()


def show_viz(data: dict, height: int) -> None:
    """One of the tab visuals (recon/viz_view.html), fed with data from recon/viz.py."""
    js = ui.to_js(data)
    components.html(VIZ_PAGE.replace("__DATA__", js), height=height, scrolling=False)



# ---------------------------------------------------------------- 1. bank credits
def page_bank_credits():
    st.subheader("Every November bank credit")
    show_viz(viz.credits(o), 520)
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
def page_outreach():
    st.subheader("Invoices and payment reminders")
    sched = outreach.schedule_table(read_config("outreach_schedule.csv"))
    when = lambda dd: (f"{-dd} days before due" if dd < 0 else "on the due date" if dd == 0  # noqa: E731
                       else f"{dd} day{'s' if dd > 1 else ''} after due")
    st.markdown("**The schedule:** " + "  →  ".join(f"**{r.step}** <span style='color:#6E6E73'>({when(r.days_from_due)})</span>"
                                                     for r in sched.itertuples()), unsafe_allow_html=True)
    st.caption("Change the days or wording in data/config/outreach_schedule.csv. Nothing is sent on its own: "
               "the list shows what's due, and a person sends each email.")
    today = datetime.now().date()
    with st.expander("Customer email addresses (none are guessed)"):
        contacts = st.data_editor(read_config("customer_contacts.csv") if len(read_config("customer_contacts.csv"))
                                  else pd.DataFrame(columns=["customer_code", "email"]),
                                  num_rows="dynamic", hide_index=True, width="stretch", key="contacts")
        st.caption("Customer codes are in the customer master (C01, C02...). Saved for this session; to keep them, "
                   "add them to data/config/customer_contacts.csv.")
    plan = outreach.plan(o, today, sched, contacts.dropna(how="all").fillna(""))
    due_now = plan[plan.step != ""]
    soon = plan[(plan.step == "") & plan.next_on.notna() & (pd.to_datetime(plan.next_on) <= pd.Timestamp(today + timedelta(days=7)))]
    ui.cards([
        dict(label="Emails to send now", value=due_now.customer_code.nunique(), unit="customers", dot="red" if len(due_now) else "green",
             sub=f"{len(due_now)} invoices have reached a step in the schedule"),
        dict(label="Final notices", value=int((due_now.step == "Final notice").sum()), unit="invoices", dot="red",
             sub="30 days or more past due, the stop-supply line"),
        dict(label="Coming up this week", value=len(soon), unit="invoices",
             sub="their next email falls in the next 7 days"),
    ])
    view = plan.copy()
    view["Amount (₹)"] = view.amount.map(rs)
    view["Due date"] = pd.to_datetime(view.due).dt.strftime("%d %b")
    view["Days late"] = view.days_late.map(lambda x: f"{x} days late" if x > 0 else ("due today" if x == 0 else f"due in {-x} days"))
    view["Email to send now"] = view.step.where(view.step != "", "–")
    view["Next email"] = [f"{s} on {d:%d %b}" if s else "–" for s, d in zip(view.next_step, view.next_on, strict=True)]
    view = view[["customer", "invoice", "Amount (₹)", "Due date", "Days late", "Email to send now", "Next email"]]
    view.columns = ["Customer", "Invoice", "Amount (₹)", "Due date", "How late", "Email to send now", "Next email"]
    ui.table(view, badges={"Email to send now": {"Final notice": "red", "Firm reminder": "orange", "Second reminder": "amber",
                                                 "Friendly reminder": "blue", "Invoice": "green"}}, max_height=520)

    st.markdown("### Write and send")
    if not len(due_now):
        st.caption("Nobody is due an email today.")
        return
    order = list(dict.fromkeys(due_now.customer_code))
    names = {c: due_now[due_now.customer_code == c].customer.iloc[0] for c in order}
    code = st.selectbox("Customer", order, format_func=lambda c: f"{short_name(names[c])} · "
                        f"{due_now[due_now.customer_code == c].step.iloc[0]}", key="mail_cust")
    e = outreach.compose(plan, code)
    cfg = mailer.config(st)
    ok, why = mailer.ready(cfg)
    c1, c2 = st.columns([1, 1])
    to = c1.text_input("Customer's email", e["to"], key=f"mail_to_{code}",
                       help="From the customer email addresses above. None are guessed.")
    subject = c2.text_input("Subject", e["subject"], key=f"mail_subj_{code}")
    body = st.text_area("Message", e["text"], height=320, key=f"mail_body_{code}")
    atts = outreach.attachments_for(e["invoices"], files, o)
    st.caption("Attached: " + (", ".join(n for n, _ in atts) if atts else "nothing") +
               ". An invoice with no original PDF on file gets a one-page summary from the sales register.")
    is_admin = user == "admin"
    known = [str(x) for x in contacts.fillna("").get("email", [])]
    test_to = ""
    if ok and cfg["test_mode"] and is_admin:
        test_to = st.text_input("Send the test to", cfg["test_recipient"], key="mail_test_to",
                                help="Test mode is on, so the customer never gets this. Use one of your own addresses.")
    send_to = mailer.recipient(cfg, to, test_to, known) if ok else ""
    if not ok:
        st.info(why)
    elif cfg["test_mode"] and not is_admin:
        st.info("Test mode is on: emails go to a test inbox, not to customers.")
    elif cfg["test_mode"] and not send_to:
        st.warning("That's a customer's address. While test mode is on, send the test to one of your own.")
    elif cfg["test_mode"]:
        st.info(f"Test mode is on: this email goes to {send_to}, not to the customer.")
    if not is_admin:
        st.caption("Only the admin can send emails from this app.")
    sent = st.session_state.setdefault("sent_mail", [])
    confirm = st.checkbox(f"I've read this email. Send it to {send_to or 'the address above'}.", key=f"mail_ok_{code}",
                          disabled=not (ok and is_admin))
    if st.button("Send email", type="primary", icon=":material/send:",
                 disabled=not (ok and is_admin and confirm and send_to) or len(sent) >= 25):
        subj = f"[TEST for {e['customer']}{' <' + to + '>' if to else ''}] {subject}" if cfg["test_mode"] else subject
        good, msg = mailer.send(cfg, send_to, subj, body, outreach.to_html(body), atts)
        sent.append(dict(time=datetime.now().strftime("%H:%M"), customer=e["customer"], to=send_to, subject=subj,
                         result=f"Sent ({msg})" if good else msg))
        (st.success if good else st.error)(f"Sent to {send_to}." if good else msg)
    if sent:
        st.markdown("**Sent this session**")
        ui.table(pd.DataFrame(sent).rename(columns={"time": "Time", "customer": "Customer", "to": "To",
                                                    "subject": "Subject", "result": "Result"}))


# ---------------------------------------------------------------- 4. payment run
def page_payrun():
    st.subheader(f"Friday {s['run_date']:%d %b} payment run: PROPOSAL, nothing is paid from here")
    below = cash["closing_if_holds_released"] < cash["floor"]
    n_pay = int((pr.action == "Pay").sum())
    ui.cards([
        dict(label=f"Northstar on {cash['opening_date']:%d %b}", value=lakh_num(cash["opening"]), unit="L",
             sub=("Less " + ", ".join(f"{rs(it['amount'])} {it['description'][:1].lower() + it['description'][1:]}" for it in cash["expected_items"])
                  + " expected before the run" if cash["expected_outflows"]
                  else "No other debits expected before the run (add any you know of in the sidebar)")),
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
        st.caption(f"**{it['description']}, {rs(it['amount'])} on {it['date']:%d %b}:** {it['basis'] or 'added in the sidebar'}")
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
    show_viz(viz.offer_cash(o, off), 400)
    st.caption("Counts only the extra money this offer brings in before 31 December, in the account each customer paid "
               "into in November. December's other money in and out isn't known yet, so it isn't guessed.")

# ---------------------------------------------------------------- 5b. Claude's second look (only with an API key)
@st.cache_resource
def second_look_store() -> dict:
    """Reviews and answers by data fingerprint, shared by everyone signed in, so the same data isn't paid for twice."""
    return {}


def _badge(text: str, tone: str) -> str:
    import html as h
    fg, bg = ui.TONES[tone]
    return (f"<span style='display:inline-block;font-size:12px;font-weight:700;padding:3px 10px;border-radius:980px;"
            f"color:{fg};background:{bg};margin-right:6px'>{h.escape(text)}</span>")


def _evidence_html(evs: list[dict]) -> str:
    import html as h
    lines = []
    for e in evs:
        mark = ("<b style='color:#1E7B34'>✓</b>" if e["ok"] else "<b style='color:#C4000F'>✗</b>")
        note = f" <span style='color:#B53D00'>({h.escape(e['note'])})</span>" if e["note"] else ""
        lines.append(f"<div style='font-size:13.5px;margin:3px 0'>{mark} <code>{h.escape(e['file'])}</code> · row {int(e['row'])}"
                     f" · “{h.escape(e['quote'])}”{note}</div>")
    return "".join(lines) or "<div style='font-size:13.5px;color:#C4000F'>✗ No evidence given</div>"


STATUS_LABEL = {"backed": ("Backed by the files", "green"), "partly": ("Partly backed", "amber"),
                "unverified": ("Couldn't verify", "red")}
SEV_TONE = {"high": "red", "medium": "orange", "low": "gray"}
CALLS = ["To check", "Not an issue", "Confirmed"]


def _finding(f: dict, fp: str) -> None:
    import html as h
    with st.container(border=True):
        label, tone = STATUS_LABEL[f["status"]]
        st.markdown(_badge(f"{f['severity'].title()} risk", SEV_TONE[f["severity"]]) + _badge(f["category"].capitalize(), "blue")
                    + _badge(label, tone) + (_badge(rs(f["amount_inr"]), "gray") if f["amount_inr"] else ""),
                    unsafe_allow_html=True)
        st.markdown(f"<div style='font-size:17px;font-weight:700;margin:2px 0 6px'>{h.escape(f['title'])}</div>"
                    f"<div style='font-size:14px;line-height:1.5'><b>What Claude saw:</b> {h.escape(f['what_we_saw'])}<br>"
                    f"<b>Why it matters:</b> {h.escape(f['why_it_matters'])}<br>"
                    f"<b>What to check:</b> {h.escape(f['what_to_check'])}</div>", unsafe_allow_html=True)
        st.markdown("<div style='font-size:12.5px;font-weight:700;color:#6E6E73;margin-top:8px'>EVIDENCE, CHECKED AGAINST THE FILES</div>"
                    + _evidence_html(f["evidence"]), unsafe_allow_html=True)
        if f["status"] != "backed":
            st.caption("Claude couldn't point to rows that show all of this. Treat it as a hunch until someone checks the file.")
        st.segmented_control("Your call", CALLS, default="To check", key=f"sl_{fp}_{f['id']}")


def page_second_look():
    from zoneinfo import ZoneInfo

    from recon import second_look as SL
    st.subheader("Claude's second look")
    st.markdown("**The rules only catch what we thought of in advance.** Claude reads every input file and what the rules "
                "concluded, then points out what else doesn't look right: a new kind of fraud, an odd pattern, a messy "
                "file. Every finding has to cite a file and a row, and the app checks each one against that file. "
                "**Claude advises; you decide.** It can't move money, post to Tally or send anything.")
    context, index, fp = SL.build(files, o, {
        "sidebar/credit_note_approvals.csv": cn_appr, "sidebar/vendor_bank_verifications.csv": verifs,
        "sidebar/expected_outflows.csv": outflows})
    store = second_look_store()
    rec = store.get(("review", fp))
    runs = st.session_state.setdefault("sl_runs", 0)
    c1, c2 = st.columns([1, 3], vertical_alignment="center")
    go = c1.button("Run it again" if rec else "Run the second look", type="primary", icon=":material/manage_search:",
                   disabled=runs >= 20, width="stretch")
    if rec:
        c2.caption(f"Last run {rec['when']} on this data · {rec['meta']['served_by']} · about "
                   f"${rec['meta']['cost_usd']:.2f}")
    else:
        older = any(k[0] == "review" for k in store)
        c2.caption(("The data has changed since the last second look. " if older else "")
                   + "It takes about a minute. The files and results go to Anthropic's API only when someone presses Run.")
    if go:
        st.session_state.sl_runs = runs + 1
        with st.spinner(f"Claude is reading the {len(index)} files and the results. This takes about a minute…"):
            res, meta, err = advisor.review(claude_cfg, context)
        if err:
            st.error(err)
        else:
            rec = dict(when=datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b, %H:%M IST"), meta=meta,
                       summary=res.summary, findings=SL.check_findings(res, index))
            store[("review", fp)] = rec
    if rec:
        new = [f for f in rec["findings"] if not f["already_flagged_by_rules"]]
        known = [f for f in rec["findings"] if f["already_flagged_by_rules"]]
        ui.cards([
            dict(label="New things to check", value=len(new), dot="orange" if new else "green",
                 sub="that the fixed rules don't already report"),
            dict(label="High risk", value=sum(f["severity"] == "high" for f in new), dot="red",
                 sub="look at these first"),
            dict(label="Backed by the files", value=sum(f["status"] == "backed" for f in new), unit=f"of {len(new)}",
                 dot="green", sub="every quote found at the row Claude cited"),
            dict(label="This review cost", value=f"${rec['meta']['cost_usd']:.2f}",
                 sub=f"{rec['meta']['tokens']:,} tokens · {rec['meta']['served_by']}"),
        ])
        st.markdown(f"**Claude's summary:** {rec['summary']}")
        for f in new:
            _finding(f, fp)
        if not new:
            st.success("Claude found nothing new beyond what the rules already report.")
        if known:
            with st.expander(f"Also caught by the rules ({len(known)})"):
                for f in known:
                    _finding(f, fp)
        rows = [dict(severity=f["severity"], category=f["category"], title=f["title"], amount_inr=f["amount_inr"],
                     backed_by_files=f["status"], what_we_saw=f["what_we_saw"], what_to_check=f["what_to_check"],
                     evidence="; ".join(f"{e['file']} row {e['row']}: {e['quote']}" + ("" if e["ok"] else " [not found]")
                                        for e in f["evidence"]),
                     already_flagged_by_rules=f["already_flagged_by_rules"],
                     your_call=st.session_state.get(f"sl_{fp}_{f['id']}") or "To check") for f in rec["findings"]]
        st.download_button("Download the second look (CSV)", pd.DataFrame(rows).to_csv(index=False).encode(),
                           file_name="claude_second_look.csv", mime="text/csv")

    st.markdown("### Ask Claude about this data")
    q = st.text_input("Your question", key="sl_q", max_chars=500,
                      placeholder="e.g. Is anything odd about Kaveri's payments? Why does Metro owe ₹7.88 L?")
    if st.button("Ask", icon=":material/chat:", disabled=not q.strip() or runs >= 20):
        st.session_state.sl_runs = runs + 1
        key = ("ask", fp, q.strip().lower())
        if key not in store:
            with st.spinner("Claude is looking…"):
                ans, meta, err = advisor.ask(claude_cfg, context, q)
            if err:
                st.error(err)
            else:
                store[key] = dict(answer=ans.answer, confidence=ans.confidence, meta=meta,
                                  evidence=[SL.check_evidence(e, index) for e in ans.evidence])
        st.session_state.sl_last_q = key
    a = store.get(st.session_state.get("sl_last_q"))
    if a:
        import html as h
        with st.container(border=True):
            st.markdown(_badge(f"{a['confidence'].title()} confidence", {"high": "green", "medium": "amber", "low": "red"}[a["confidence"]])
                        + f"<div style='font-size:14.5px;line-height:1.55;margin-top:8px'>{h.escape(a['answer'])}</div>",
                        unsafe_allow_html=True)
            st.markdown(_evidence_html(a["evidence"]), unsafe_allow_html=True)
            st.caption(f"{a['meta']['served_by']} · about ${a['meta']['cost_usd']:.2f}")
    st.caption("Claude reads; it has no tools, so it can't act on anything. Its findings are suggestions for a person "
               "to check, and nothing here changes a number elsewhere in the app.")


# ---------------------------------------------------------------- 6. issues
def page_issues():
    st.subheader("Problems found in the data")
    show_viz(viz.problem_rows(o), 760)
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

# ---------------------------------------------------------------- 7. downloads
def page_downloads():
    st.subheader("Downloads")
    for name, df in exports.all_exports(o).items():
        st.download_button(f"Download {name}", df.to_csv(index=False).encode(), file_name=name, mime="text/csv")
    led = tally.ledgers(read_config("tally_ledgers.csv"))
    ready = [e for e in tally.entries(o, led) if e["ready"]]
    st.download_button("Download tally_receipts_nov2026.xml", tally.to_xml(ready, led["company"]).encode(),
                       file_name="tally_receipts_nov2026.xml", mime="application/xml")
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
overview_cards()
TABS = [("Bank credits", page_bank_credits), ("Post to Tally", page_tally), ("Who owes what", page_owed),
        ("Stop supply?", page_stop), ("Invoices & reminders", page_outreach), ("Friday payment run", page_payrun), ("DSO target", page_dso),
        ("Data problems", page_issues), ("Downloads", page_downloads), ("Money map", page_money_map)]
claude_cfg = advisor.config(st)
if advisor.ready(claude_cfg):  # without a key in Secrets the app is exactly as before: no tab, nothing sent
    TABS.insert(TABS.index(("Data problems", page_issues)) + 1, ("Claude's second look", page_second_look))
for tab, (_, render) in zip(st.tabs([name for name, _ in TABS]), TABS, strict=True):
    with tab:
        render()
