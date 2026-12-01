"""Who owes what as of the cut-off, who to stop supplying, and what DSO really is."""
from __future__ import annotations

from datetime import timedelta

import pandas as pd

from .matching import TOL, Result

BUCKETS = [(-10**6, 0, "Not due"), (1, 30, "1-30 days overdue"), (31, 60, "31-60 days overdue"),
           (61, 90, "61-90 days overdue"), (91, 10**6, "90+ days overdue")]


def bucket(dpd: int) -> str:
    for lo, hi, name in BUCKETS:
        if lo <= dpd <= hi:
            return name
    return "Not due"


def ageing(res: Result, as_of) -> pd.DataFrame:
    rows = []
    for inv in res.ledger.values():
        if inv.open <= TOL or inv.date > as_of:  # invoices after the cut-off aren't owed yet at the cut-off
            continue
        c = res.book.get(inv.cust)
        due = inv.date + timedelta(days=c.credit_days)
        dpd = (as_of - due).days
        notes = []
        if inv.disputed > TOL:
            notes.append(f"Rs {inv.disputed:,.0f} disputed (customer deduction against an unapproved credit note)")
        if inv.provisional > TOL:
            notes.append(f"Rs {inv.provisional:,.0f} of receipts applied provisionally, pending confirmation")
        if "branch" in inv.source.lower():
            notes.append("Branch invoice, not yet in Tally")
        if not c.in_master:
            notes.append("Customer not in master; credit days assumed")
        if c.credit_days_note:
            notes.append(c.credit_days_note.split(".")[0])
        rows.append(dict(
            customer_code=c.code, customer=c.name, invoice_no=inv.invoice_no, invoice_date=inv.date,
            credit_days=c.credit_days, due_date=due, days_outstanding=(as_of - inv.date).days,
            days_past_due=max(dpd, 0), bucket=bucket(dpd), invoice_amount=inv.total,
            credit_notes=inv.credit_notes, received=inv.receipts, tds_discount=inv.tds + inv.discount,
            balance=inv.open, disputed=inv.disputed, source=inv.source, notes="; ".join(notes),
        ))
    for oa in res.on_account:
        c = res.book.get(oa["cust"]) if oa["cust"] != "UNIDENTIFIED" else None
        rows.append(dict(
            customer_code=c.code if c else "UNIDENTIFIED", customer=c.name if c else "Unidentified receipts",
            invoice_no=f"On account ({oa['ref']})", invoice_date=oa["date"], credit_days=None, due_date=None,
            days_outstanding=None, days_past_due=None, bucket="Unapplied credit", invoice_amount=0.0, credit_notes=0.0,
            received=oa["amount"], tds_discount=0.0, balance=-oa["amount"], disputed=0.0, source="Bank receipt",
            notes=f"Receipt held on account: {oa['reason']}. Refund or apply once agreed.",
        ))
    df = pd.DataFrame(rows)
    return df.sort_values(["customer", "invoice_date"], na_position="last").reset_index(drop=True)


def customer_summary(age: pd.DataFrame, res: Result, stop_days: int) -> pd.DataFrame:
    bounced = res.matches[res.matches.status.str.startswith("Bounced")]
    out = []
    for code, g in age.groupby("customer_code", sort=False):
        c = res.book.get(code) if code != "UNIDENTIFIED" else None
        inv = g[g.bucket != "Unapplied credit"]
        overdue = inv[inv.days_past_due.fillna(0) > 0]
        undisputed_old = inv[(inv.days_past_due.fillna(0) > stop_days) & (inv.balance - inv.disputed > TOL)]
        disputed_old = inv[(inv.days_past_due.fillna(0) > stop_days) & (inv.disputed > TOL)]
        bounce = bounced[bounced.customer_code == code]
        net = g.balance.sum()
        reasons = []
        if len(undisputed_old):
            reasons.append("; ".join(f"{r.invoice_no} Rs {r.balance - r.disputed:,.0f} is {int(r.days_past_due)} days past due"
                                     for r in undisputed_old.itertuples()))
        if len(disputed_old):
            reasons.append("; ".join(f"{r.invoice_no} Rs {r.disputed:,.0f} disputed, {int(r.days_past_due)} days past due"
                                     for r in disputed_old.itertuples()))
        if len(bounce):
            reasons.append(f"bounced cheque in Nov ({', '.join(bounce.ref)})")
        if net <= TOL:
            rec, why = "OK", "Net balance is in our favour or nil" + (f" (credit Rs {-net:,.0f} held for them)" if net < -TOL else "")
        elif len(undisputed_old) or (len(bounce) and len(overdue)):
            if c and c.key_account:
                rec = "Escalate (key account)"
                why = "Meets the stop rule, but this is a key account. CFO call before Monday; stop if no payment date. " + "; ".join(reasons)
            else:
                rec, why = "Stop supply", "; ".join(reasons)
        elif len(overdue):
            rec = "Watch"
            why = "; ".join(f"{r.invoice_no} Rs {r.balance:,.0f} is {int(r.days_past_due)} days past due" for r in overdue.itertuples())
        else:
            rec, why = "OK", "Nothing overdue"
        if c and not c.in_master:
            rec = "Verify customer" if rec == "OK" else rec
            why = "Not in the customer master; no approved credit terms. " + why
        out.append(dict(
            customer_code=code, customer=g.customer.iloc[0], credit_days=c.credit_days if c else None,
            total_owed=round(inv.balance.sum(), 2), unapplied_credit=round(-g[g.bucket == "Unapplied credit"].balance.sum(), 2),
            net_balance=round(net, 2), not_due=round(inv[inv.bucket == "Not due"].balance.sum(), 2),
            overdue=round(overdue.balance.sum(), 2), disputed=round(inv.disputed.sum(), 2),
            max_days_past_due=int(inv.days_past_due.max()) if len(inv) and inv.days_past_due.notna().any() else 0,
            recommendation=rec, why=why,
        ))
    order = {"Stop supply": 0, "Escalate (key account)": 1, "Verify customer": 2, "Watch": 3, "OK": 4}
    df = pd.DataFrame(out)
    return df.sort_values(by=["recommendation", "overdue"], key=lambda s: s.map(order) if s.name == "recommendation" else -s
                          ).reset_index(drop=True)


def dso(res: Result, age: pd.DataFrame, as_of, target_date, target_dso: float) -> dict:
    """Month-end DSO, plus a reality check of the target using the contract terms actually in force."""
    month_start = as_of.replace(day=1)
    days = (as_of - month_start).days + 1
    sales = sum(i.total for i in res.ledger.values() if month_start <= i.date <= as_of)
    gross = age[age.bucket != "Unapplied credit"].balance.sum()
    net = age.balance.sum()
    # Invoices raised this month that, on their own terms, aren't due until after the target date.
    not_due_at_target = []
    for i in res.ledger.values():
        c = res.book.get(i.cust)
        if i.open > TOL and i.date + timedelta(days=c.credit_days) > target_date:
            not_due_at_target.append((i.invoice_no, c.name, i.open, i.date + timedelta(days=c.credit_days)))
    carried = sum(x[2] for x in not_due_at_target)
    # Share of this month's invoices already collected within the month (observed customer behaviour).
    month_inv = [i for i in res.ledger.values() if month_start <= i.date <= as_of]
    collected_in_month = sum(i.total - i.open for i in month_inv) / max(sales, 1)
    tdays = (target_date - target_date.replace(day=1)).days + 1
    next_sales = sales  # assume next month's sales look like this month's
    # Best realistic case: every overdue rupee collected; next month's customers pay like this month's did.
    ar_best = carried + next_sales * (1 - collected_in_month)
    ar_needed = target_dso / tdays * next_sales
    return dict(
        month_sales=sales, ar_gross=gross, ar_net=net, days=days,
        dso_gross=gross / sales * days if sales else None, dso_net=net / sales * days if sales else None,
        overdue=age[(age.days_past_due.fillna(0) > 0)].balance.sum(),
        carried_not_due=carried, carried_items=not_due_at_target, collected_in_month_share=collected_in_month,
        target_dso=target_dso, target_ar=ar_needed, best_case_ar=ar_best, best_case_dso=ar_best / next_sales * tdays if next_sales else None,
        gap=ar_best - ar_needed,
    )
