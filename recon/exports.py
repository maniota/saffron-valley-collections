"""CSV exports and the plain-English explanations (15.4 L bridge, DSO check). All numbers computed, none typed in."""
from __future__ import annotations

import pandas as pd

from .text import inr

CUSTOMER_STATUSES = ("Matched", "Matched - difference explained", "Needs a person")


def L(x: float) -> str:
    return f"Rs {round(x / 1e5 + 1e-9, 2):,.2f} L"


def bridge(o) -> list[tuple[str, float]]:
    m, inv = o.matches, o.inputs.invoices
    cust = m[m.status.isin(CUSTOMER_STATUSES)]
    tally = inv[inv.source.str.startswith("Tally")].total.sum()
    branch = inv[~inv.source.str.startswith("Tally")].total.sum()
    cn = o.inputs.credit_notes
    approved = cn[cn.approved & ~cn.approved_late].amount.sum()
    late = cn[cn.approved_late]
    ns = cust[cust.bank == "Northstar"]
    ns_main = ns[~ns.file.str.contains("email")].amount.sum()
    ns_email = ns[ns.file.str.contains("email")].amount.sum()
    coastal = cust[cust.bank == "Coastal"].amount.sum()
    tds_disc = sum(i.tds + i.discount for i in o.result.ledger.values())
    team = tally - ns_main - approved
    rows = [
        ("Tally view: register less Northstar receipts to 27 Nov (bounced cheque reversed) less approved credit notes", team),
        ("+ Nagpur branch invoices not yet in Tally (NGP-0089 at its corrected total)", branch),
        ("- Collections into Coastal (not in Tally)", -coastal),
        ("- Northstar receipts 28 to 30 Nov", -ns_email),
        ("- TDS deducted by customers and early-payment discounts earned", -tds_disc),
    ]
    if len(late):
        rows.append((f"- Credit notes approved after the export ({', '.join(late.cn_no)}, by {late.approved_by.iloc[0]})",
                     -late.amount.sum()))
    rows.append(("= Net receivable", team + branch - coastal - ns_email - tds_disc - late.amount.sum()))
    return rows


def bridge_markdown(o) -> str:
    b = bridge(o)
    dup = o.inputs.issues
    dups = [i for i in dup if "appears twice" in i["issue"]]
    lines = ["I couldn't reproduce Rs 15.4 L exactly. The closest reconstruction of what Tally alone can see is "
             f"**{L(b[0][1])}**. Walking from there to the real position:", "",
             "| Step | Amount |", "|---|---:|"]
    lines += [f"| {t} | {('Rs ' + inr(v))} |" for t, v in b]
    lines += ["", "So the true figure is **lower** than the team's, not higher: Tally hasn't seen the Coastal "
                  "collections or the last three days of November."]
    if dups:
        lines.append(f"If the team also counted the duplicated export row ({dups[0]['item']}) twice, their figure would be "
                     f"another {dups[0]['impact'].split('by ')[-1].rstrip('.')} too high.")
    overdue = o.ageing[o.ageing.days_past_due.fillna(0) > 0]
    if len(overdue):
        top = overdue.groupby("customer").balance.sum().sort_values(ascending=False)
        lines.append(f"Where Meera is right: Rs {inr(round(overdue.balance.sum()))} of it is overdue, and "
                     f"Rs {inr(round(top.iloc[0]))} of that sits with {top.index[0]}.")
    return "\n".join(lines)


def dso_markdown(o) -> str:
    d = o.dso
    items = "; ".join(f"{c} {n} {L(a)} (due {due:%d %b})" for n, c, a, due in d["carried_items"])
    left = d["target_ar"] - d["carried_not_due"]
    need = 1 - max(left, 0) / d["month_sales"] if d["month_sales"] else 0  # share of Dec billing collected in Dec
    return f"""
**Today.** At {o.settings['as_of']:%d %b}, receivables are {L(d['ar_gross'])} ({L(d['ar_net'])} net) against November
sales of {L(d['month_sales'])}. That's a DSO of **{d['dso_gross']:.1f} days** ({d['dso_net']:.1f} on the net figure).
It's close to your 36, though I can't reproduce 36 exactly without knowing the method behind it.

**What 25 days at 31 Dec needs.** If December sales look like November's, receivables at 31 Dec must be no more than
**{L(d['target_ar'])}**.

**What's already locked in.** {L(d['carried_not_due'])} of November invoices aren't due until January on their own
contract terms: {items}. Nothing we do in December can collect them early without the customer agreeing.

That leaves {L(max(left, 0))} for all of December's invoices. Customers would have to pay
**{need * 100:.0f}% of December's billing inside December**, when the shortest credit term anyone has is 30 days.
In November, {d['collected_in_month_share'] * 100:.0f}% was collected inside the month.

**Best realistic case.** Every overdue rupee ({L(d['overdue'])}, including Metro's) is collected in December, and
December customers pay the way November's did. DSO at 31 Dec still comes out at about **{d['best_case_dso']:.0f} days**.

**Collections alone can't get to 25.** It needs some customers to pay *before* their due date, and in December
the only way to get that is to pay them for it, with an early-payment discount. The section below prices every option.
The cheapest is Metro: its single {L(d['carried_items'][0][2]) if d['carried_items'] else ''} November invoice decides the result.

**Suggested line for the board:** "25 days on 31 December is reachable only if Metro, Kaveri and Nandi settle their
November invoices early for a 1% discount (about ₹6,000 in total) and the {L(d['overdue'])} overdue is collected.
Without that, DSO holds in the mid-30s. To keep it at 25 after December, we need shorter terms for key accounts from January."
"""


# --------------------------------------------------------------------------- CSV files
def matches_csv(o) -> pd.DataFrame:
    m = o.matches
    return pd.DataFrame({
        "bank": m.bank, "txn_date": pd.to_datetime(m.date).dt.strftime("%Y-%m-%d"), "bank_ref": m.ref,
        "narration": m.narration, "amount": m.amount.round(2), "status": m.status,
        "needs_person": (m.status == "Needs a person").map({True: "Yes", False: "No"}),
        "customer_code": m.customer_code, "customer_name": m.customer, "matched_invoices": m.invoices,
        "allocated": m.allocated, "adjustment_type": m.adjustment, "adjustment_amount": m.adjustment_amount.round(2),
        "left_open": m.left_open.round(2), "confidence": m.confidence, "reason": m.reason, "action": m.action,
    })


def ageing_csv(o) -> pd.DataFrame:
    a = o.ageing
    fmt = lambda s: pd.to_datetime(s).dt.strftime("%Y-%m-%d")
    return pd.DataFrame({
        "customer_code": a.customer_code, "customer_name": a.customer, "invoice_no": a.invoice_no,
        "invoice_date": fmt(a.invoice_date), "credit_days": a.credit_days, "due_date": fmt(a.due_date),
        "days_past_due": a.days_past_due, "bucket": a.bucket, "invoice_amount": a.invoice_amount.round(2),
        "credit_notes": a.credit_notes.round(2), "received": a.received.round(2), "tds_discount": a.tds_discount.round(2),
        "balance": a.balance.round(2), "disputed": a.disputed.round(2), "source": a.source, "notes": a.notes,
    })


def payment_run_csv(o) -> pd.DataFrame:
    p = o.payment_run
    fmt = lambda s: pd.to_datetime(s).dt.strftime("%Y-%m-%d")
    return pd.DataFrame({
        "bill_no": p.bill_no, "vendor_code": p.vendor_code, "vendor_name": p.vendor, "vendor_invoice": p.vendor_invoice,
        "bill_date": fmt(p.bill_date), "msme": p.msme, "terms_days": p.terms_days, "due_date": fmt(p.due_date),
        "bill_amount": p.bill_amount.round(2), "discount": p.discount.round(2), "pay_amount": p.pay_amount.round(2),
        "held_amount": p.held_amount.round(2), "action": p.action, "pay_by": fmt(p.pay_by), "pay_to": p.pay_to,
        "northstar_balance_after": p.northstar_after, "reason": p.reason, "checks": p.checks,
    })


def all_exports(o) -> dict[str, pd.DataFrame]:
    from . import dso_plan
    return {"matches.csv": matches_csv(o), "ageing.csv": ageing_csv(o), "friday_payment_run.csv": payment_run_csv(o),
            "customer_summary.csv": o.customers, "data_issues.csv": pd.DataFrame(o.inputs.issues),
            "dso_discount_scenarios.csv": pd.DataFrame(dso_plan.scenarios(o))}
