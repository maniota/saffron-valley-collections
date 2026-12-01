"""Saffron Valley Foods: November collections, receivables and the Friday payment proposal.

Read-only by design: this app never moves money and never posts to Tally.
"""
from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from recon import dso_plan, exports, moneymap, tally, viz
from recon.loaders import RawFile, role_for
from recon.pipeline import ROOT, compute, local_files, read_config, read_settings
from recon.sources import drive_files
from recon.text import inr
import auth
import ui

DEFAULT_FOLDER = "https://drive.google.com/drive/folders/14PJncIOVyD0EqY2-jYVCexX4v53pYKIV"
SINGLE_ROLES = {"sales_register", "customers", "credit_notes", "vendors", "bills"}

st.set_page_config(page_title="Saffron Valley: collections & receivables", layout="wide",
                   initial_sidebar_state="expanded", page_icon="₹")
ui.inject()
user = auth.gate(st, ui)  # sign-in screen; nothing below runs (and no data is read) until someone signs in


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
    c_who, c_out = st.columns([1.5, 1], vertical_alignment="center")
    c_who.caption(f"Signed in as **{user}**")
    if c_out.button("Sign out", type="tertiary", icon=":material/logout:"):
        for k in ("auth_user", "auth_fails", "auth_locked_until"):
            st.session_state.pop(k, None)
        st.rerun()
    st.header("Inputs")
    mode = st.radio("Source", ["Google Drive folder (live)", "Bundled copy (as received 1 Dec)"], index=0,
                    help="Live mode re-reads the shared folder every 5 minutes or when you press Refresh.")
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
loader = st.empty()  # full-screen overlay while the folder is read and the numbers are built
shown = False
if mode.startswith("Google"):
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

ui.loading(loader, 1, "Matching bank credits to invoices",
           f"{len(files)} files · scanned invoices are read once, then remembered", first=not shown)
overrides = {"credit_note_approvals.csv": cn_appr.dropna(how="all").fillna(""),
             "vendor_bank_verifications.csv": verifs.dropna(how="all").fillna("")}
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

m, age, cs, d, pr, cash = o.matches, o.ageing, o.customers, o.dso, o.payment_run, o.cash
as_of = s["as_of"]

# ---------------------------------------------------------------- header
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
    overview_cards()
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
    # Rows taller than 64px make Streamlit wrap text in every cell, so the row height is set to fit the longest
    # text in full, and the columns are sized so the reason and the next step both fit on screen.
    widths = {"Date": 72, "Bank": 108, "Amount": 98, "Status": 130, "Customer": 134, "Invoice(s)": 96,
              "Why": 412, "What to do": 170, "Bank narration": 200}
    rh = ui.wrap_row_height(show, {c: widths[c] for c in ["Bank", "Status", "Customer", "Why", "What to do", "Bank narration"]})
    st.dataframe(show.style.apply(ui.badge_styler(ui.STATUS_TONE), subset=["Status"]), hide_index=True, width="stretch",
                 row_height=rh, height=min(40 + rh * len(show), 1500),
                 column_config={c: st.column_config.TextColumn(width=w) for c, w in widths.items()})
    st.caption("Auto-match rule: payer, invoice and amount all agree, or the difference is explained by a fixed rule "
               "(TDS u/s 194Q, an approved credit note, an early-payment discount inside its window). Everything else "
               "goes to a person. Suggested matches are applied provisionally and flagged.")

# ---------------------------------------------------------------- 1b. Tally entries (prepared, never posted)
def page_tally():
    st.subheader("Tally entries for November's bank credits")
    st.caption("The app prepares the entries; your accountant checks them and imports the file into Tally "
               "(TallyPrime: Gateway of Tally > Import > Transactions). Nothing is sent to Tally from here.")
    led = tally.ledgers(read_config("tally_ledgers.csv"))
    ents = tally.entries(o, led)
    grid = pd.DataFrame([{
        "Include": e["ready"], "Date": f"{e['date']:%d %b}", "Bank": f"{e['bank']} · {e['ref']}", "Amount (₹)": rs(e["amount"]),
        "Credited to": e["party"], "Status": e["status"],
        "In Tally already?": "Probably" if e["in_tally"] else "No",
        "Entry": tally.summary(e), "Do first in Tally": "; ".join(e["first"]), "Note": e.get("note", "")} for e in ents])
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
    widths = {"Date": 64, "Bank": 108, "Amount (₹)": 96, "Credited to": 150, "Status": 120, "In Tally already?": 90, "Entry": 330,
              "Do first in Tally": 170, "Note": 180}
    rh = ui.wrap_row_height(grid, {c: widths[c] for c in ["Bank", "Credited to", "Status", "Entry", "Do first in Tally", "Note"]})
    edited = st.data_editor(
        grid, hide_index=True, width="stretch", key="tally_grid", row_height=rh, height=min(40 + rh * len(grid), 1300),
        disabled=[c for c in grid.columns if c != "Include"],
        column_config={"Include": st.column_config.CheckboxColumn("Include", width=84),
                       **{c: st.column_config.TextColumn(c, width=w) for c, w in widths.items()}})
    chosen = [e for e, inc in zip(ents, edited.Include, strict=True) if inc]
    st.caption("The bounced cheque isn't listed: the deposit and its return cancel out. "
               "Ledger names come from data/config/tally_ledgers.csv and must match the names in your Tally exactly.")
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
    with st.expander("See every debit and credit line"):
        st.dataframe(tally.lines_table(chosen), hide_index=True, width="stretch")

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
    st.dataframe(pd.DataFrame({"Bucket": buckets.index, "Amount": buckets.map(rs).values,
                               "Share": (buckets / max(gross, 1) * 100).round(0).astype(int).astype(str).add("%").values}),
                 hide_index=True)
    view = cs.copy()
    for col in ["total_owed", "unapplied_credit", "net_balance", "not_due", "overdue", "disputed"]:
        view[col] = view[col].map(rs)
    view = view[["customer", "credit_days", "total_owed", "unapplied_credit", "net_balance", "not_due", "overdue",
                 "disputed", "max_days_past_due"]]
    view.columns = ["Customer", "Credit days", "Owed", "Held for them", "Net", "Not due", "Overdue", "Disputed",
                    "Max days past due"]
    st.dataframe(view, hide_index=True, width="stretch")
    with st.expander("Invoice by invoice"):
        a = age.copy()
        for col in ["invoice_amount", "credit_notes", "received", "tds_discount", "balance", "disputed"]:
            a[col] = a[col].map(rs)
        st.dataframe(a[["customer", "invoice_no", "invoice_date", "due_date", "days_past_due", "bucket", "invoice_amount",
                        "credit_notes", "received", "tds_discount", "balance", "disputed", "notes"]],
                     hide_index=True, width="stretch")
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
    st.dataframe(v.style.apply(ui.badge_styler(ui.REC_TONE), subset=["What to do"]),
                 hide_index=True, width="stretch", column_config={"Why": st.column_config.TextColumn(width="large")})

# ---------------------------------------------------------------- 4. payment run
def page_payrun():
    st.subheader(f"Friday {s['run_date']:%d %b} payment run: PROPOSAL, nothing is paid from here")
    below = cash["closing_if_holds_released"] < cash["floor"]
    n_pay = int((pr.action == "Pay").sum())
    ui.cards([
        dict(label=f"Northstar on {cash['opening_date']:%d %b}", value=lakh_num(cash["opening"]), unit="L",
             sub=f"Less {rs(cash['expected_outflows'])} expected debits before the run"),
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
        st.warning(f"Paying the call-back bill(s) would take Northstar ₹{inr(round(cash['sweep_needed']))} below the floor "
                   f"(after the expected ₹{inr(cash['expected_outflows'])} of other debits). Coastal holds "
                   f"{lakh(cash['coastal_balance'])}: sweep {lakh(cash['sweep_suggested'])} back to Northstar before Friday "
                   f"(Settings → planned sweep) and pay Sharma today once the call-back confirms the account.")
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
    v.columns = ["Bill", "Vendor", "MSME", "Due", "Bill amount", "Discount", "Pay", "Held back", "Action", "Pay by",
                 "Pay to", "Northstar after", "Why", "Checks"]
    st.dataframe(v.style.apply(ui.badge_styler(ui.ACTION_TONE), subset=["Action"]),
                 hide_index=True, width="stretch",
                 column_config={"Why": st.column_config.TextColumn(width="large"),
                                "Checks": st.column_config.TextColumn(width="large")})
    st.caption("Never late beats 'stretch to 60 days'. Paying anyone after their agreed date is paying late, and for "
               "micro/small vendors it also triggers MSMED Act interest. So each bill is paid on its due date (or "
               "earlier to take a discount), never past it.")

# ---------------------------------------------------------------- 5. DSO
def page_dso():
    st.subheader("DSO: can we reach 25 days by 31 December?")
    st.markdown(cur(exports.dso_markdown(o)))
    st.divider()
    st.subheader("What early-payment discounts would do")
    st.caption("December is modelled as a repeat of November, invoice by invoice. A customer who takes a discount pays "
               "on the last day of its window. Nothing here changes any record.")
    show_viz(viz.dsobars(o), 8 * 36 + 150)
    sc = pd.DataFrame(dso_plan.scenarios(o))
    view = sc[["scenario", "dso_31dec", "meets_25", "discount_cost", "receivables_31dec"]].copy()
    view["dso_31dec"] = view.dso_31dec.map(lambda x: f"{x:.1f} days")
    view["meets_25"] = view.meets_25.map({True: "Meets 25", False: "Misses"})
    view["discount_cost"] = view.discount_cost.map(rs)
    view["receivables_31dec"] = view.receivables_31dec.map(rs)
    view.columns = ["Scenario", "DSO on 31 Dec", "Target", "Discount cost", "Receivables on 31 Dec"]
    st.dataframe(view.style.apply(ui.badge_styler({"Meets 25": "green", "Misses": "red"}), subset=["Target"]),
                 hide_index=True, width="stretch")
    st.markdown("**Try your own offer**")
    a, b, c = st.columns(3)
    with a:
        st.caption("Discount on December invoices")
        who = st.radio("Offer it to", ["Nobody", "Everyone", "45/60-day accounts", "Metro only"], index=0, key="d_who")
        pct = st.slider("Discount %", 0.5, 3.0, 2.0, 0.5, key="d_pct")
        win = st.slider("Pay within (days)", 5, 20, 10, 1, key="d_win")
        upt = st.slider("Share that takes it", 0, 100, 100, 5, key="d_upt", format="%d%%")
    with b:
        st.caption("Settle November invoices due in January early")
        carried = dso_plan.long_term_carried_codes(o)
        names = {o.result.book.get(k).name: k for k in carried}
        chosen = st.multiselect("Customers who accept", list(names), default=[], key="d_set")
        spct = st.slider("Settlement discount %", 0.5, 2.0, 1.0, 0.25, key="d_spct")
        sby = st.date_input("Pay by", dso_plan.Offer().settle_by, key="d_sby")
    with c:
        st.caption("Assumptions")
        coll = st.toggle("Every overdue rupee is collected by 31 Dec", value=True, key="d_coll")
        cof = st.slider("Our cost of borrowing (a year)", 6, 18, 11, 1, key="d_cof", format="%d%%")
    off = dso_plan.Offer(pct=pct, window=win, uptake=upt / 100, collect_overdue=coll, cost_of_funds=cof / 100,
                         who={"Nobody": "none", "Everyone": "all", "45/60-day accounts": "long", "Metro only": "metro"}[who],
                         settle={names[n]: spct for n in chosen}, settle_by=sby)
    r = dso_plan.evaluate(o, off)
    ann = [x for x in [r["dec_annualised"]] + [s["annualised"] for s in r["settle_rows"]] if x is not None]
    worst = max(ann) if ann else None
    ui.cards([
        dict(label="DSO on 31 December", value=f"{r['dso']:.1f}", unit="days",
             tone="accent" if r["dso"] <= 25 else "alert", dot="green" if r["dso"] <= 25 else "red",
             sub="meets the 25-day target" if r["dso"] <= 25 else f"misses 25 by {r['dso'] - 25:.1f} days"),
        dict(label="Receivables on 31 Dec", value=lakh_num(r["ar"]), unit="L",
             sub=f"25 days allows {lakh(r['ceiling_25'])}"),
        dict(label="Cost of the discounts", value=rs(r["cost"]["total"]), sub="one month's offers"),
        dict(label="As yearly interest", value=f"{worst * 100:.0f}%" if worst else "–",
             tone="alert" if worst and worst > off.cost_of_funds else None,
             sub=(f"vs ~{cof}% to borrow: dearer than a loan" if worst and worst > off.cost_of_funds
                  else (f"vs ~{cof}% to borrow" if worst else "no discount offered"))),
    ])
    parts = r["parts"]
    st.caption(f"What's still owed on 31 Dec: {rs(parts['carried'])} of November invoices due in January · "
               f"{rs(parts['overdue'])} overdue not collected · {rs(parts['december'])} of December's own invoices.")

# ---------------------------------------------------------------- 6. issues
def page_issues():
    st.subheader("Problems found in the data")
    iss = pd.DataFrame(o.inputs.issues)
    if len(iss):
        iss = iss.sort_values("severity", key=lambda s: s.map({"High": 0, "Medium": 1, "Low": 2}))
        for col in ("issue", "impact", "action"):
            iss[col] = iss[col].map(cur)
        st.dataframe(iss[["severity", "area", "item", "issue", "impact", "action"]].style.apply(
                         ui.badge_styler({"High": "red", "Medium": "amber", "Low": "gray"}), subset=["severity"]),
                     hide_index=True,
                     width="stretch", column_config={"issue": st.column_config.TextColumn(width="large"),
                                                              "impact": st.column_config.TextColumn(width="large")})
    st.caption("Files read: " + ", ".join(f"{n} [{r or 'ignored'}]" for n, r, _ in o.inputs.files))

# ---------------------------------------------------------------- 7. downloads
def page_downloads():
    st.subheader("Downloads")
    for name, df in exports.all_exports(o).items():
        st.download_button(f"Download {name}", df.to_csv(index=False).encode(), file_name=name, mime="text/csv")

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


# ---------------------------------------------------------------- navigation (left sidebar, drag its edge to resize)
PAGES = [
    st.Page(page_bank_credits, title="Bank credits", icon=":material/account_balance:", url_path="bank-credits", default=True),
    st.Page(page_tally, title="Post to Tally", icon=":material/upload_file:", url_path="post-to-tally"),
    st.Page(page_owed, title="Who owes what", icon=":material/groups:", url_path="who-owes-what"),
    st.Page(page_stop, title="Stop supply?", icon=":material/block:", url_path="stop-supply"),
    st.Page(page_payrun, title="Friday payment run", icon=":material/payments:", url_path="payment-run"),
    st.Page(page_dso, title="DSO target", icon=":material/trending_down:", url_path="dso-target"),
    st.Page(page_issues, title="Data problems", icon=":material/report:", url_path="data-problems"),
    st.Page(page_downloads, title="Downloads", icon=":material/download:", url_path="downloads"),
    st.Page(page_money_map, title="Money map", icon=":material/account_tree:", url_path="money-map"),
]
st.navigation(PAGES, position="sidebar").run()
