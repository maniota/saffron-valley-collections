"""What would early-payment discounts do to DSO on 31 December?

Model (all from the data, one invoice at a time):
- December looks like November: each November invoice is repeated 30 days later, same customer and amount.
  Without a discount, each December copy behaves like its November original: paid within the month if the
  original was paid by 30 Nov, otherwise still open on 31 Dec.
- A customer who takes "x% if paid within W days" pays on day W. That copy is still open on 31 Dec only if
  invoice date + W falls after 31 Dec.
- Invoices open on 30 Nov: overdue ones are collected (or not, a switch); ones due by 31 Dec are paid on their due
  date; ones due after 31 Dec stay open unless the customer accepts an early-settlement discount.
- DSO on 31 Dec = receivables on 31 Dec / December sales x 31.
Read-only arithmetic: nothing here changes any record.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from .matching import TOL

LONG_TERM_DAYS = 45  # customers on 45 or 60 days


@dataclass
class Offer:
    pct: float = 2.0                 # discount on December invoices
    window: int = 10                 # days to pay to earn it
    who: str = "none"                # none | all | long | metro
    uptake: float = 1.0              # share of offered value that takes it
    settle: dict = field(default_factory=dict)  # customer code -> pct, to settle Nov invoices due in January early
    settle_by: date = date(2026, 12, 15)
    settle_uptake: float = 1.0       # share of those November invoices actually paid early
    collect_overdue: bool = True


def annualised(pct: float, days_early: int) -> float:
    if days_early <= 0:
        return float("inf")
    return pct / (100 - pct) * 365 / days_early


def evaluate(o, offer: Offer, as_of: date = date(2026, 11, 30), target: date = date(2026, 12, 31)) -> dict:
    book, ledger = o.result.book, o.result.ledger
    month_start = as_of.replace(day=1)
    nov = [i for i in ledger.values() if month_start <= i.date <= as_of]
    dec_sales = sum(i.total for i in nov)
    days = (target - target.replace(day=1)).days + 1

    def offered(code):
        c = book.get(code)
        if offer.who == "all":
            return True
        if offer.who == "long":
            return c.credit_days >= LONG_TERM_DAYS
        if offer.who == "metro":
            return "metro" in c.name.lower()
        return False

    # December's invoices
    dec_open, dec_cost, dec_rows = 0.0, 0.0, []
    for i in nov:
        c = book.get(i.cust)
        d = i.date + timedelta(days=30)
        open_no_offer = i.open > TOL                       # behaves like its November original
        u = offer.uptake if offered(i.cust) else 0.0
        open_taker = d + timedelta(days=offer.window) > target
        exp_open = i.total * (u * open_taker + (1 - u) * open_no_offer)
        cost = i.total * u * offer.pct / 100
        dec_open += exp_open
        dec_cost += cost
        dec_rows.append(dict(code=c.code, customer=c.name, invoice_date=d, amount=i.total, credit_days=c.credit_days,
                             offered=bool(u), open_31dec=round(exp_open, 2), discount_cost=round(cost, 2)))

    # Invoices already open on 30 November
    overdue = carried = due_in_dec = 0.0
    settle_cost, settle_rows = 0.0, []
    for i in ledger.values():
        if i.open <= TOL:
            continue
        c = book.get(i.cust)
        due = i.date + timedelta(days=c.credit_days)
        if due <= as_of:
            overdue += i.open
        elif due <= target:
            due_in_dec += i.open
        else:
            pct = offer.settle.get(c.code)
            if pct is not None and offer.settle_by <= target:
                u = offer.settle_uptake
                cost = i.open * u * pct / 100
                settle_cost += cost
                carried += i.open * (1 - u)
                settle_rows.append(dict(code=c.code, customer=c.name, invoice=i.invoice_no, amount=i.open * u, due=due,
                                        pct=pct, cost=round(cost, 2), days_early=(due - offer.settle_by).days,
                                        annualised=annualised(pct, (due - offer.settle_by).days)))
            else:
                carried += i.open
    overdue_left = 0.0 if offer.collect_overdue else overdue
    ar = carried + overdue_left + dec_open
    dso = ar / dec_sales * days if dec_sales else None
    ceiling = 25 / days * dec_sales
    # annualised cost of the December discount, against the contract terms of the customers offered it
    offered_rows = [r for r in dec_rows if r["offered"]]
    if offered_rows:
        w_days = sum(r["amount"] * max(r["credit_days"] - offer.window, 1) for r in offered_rows) / sum(r["amount"] for r in offered_rows)
        dec_annual = annualised(offer.pct, int(round(w_days)))
    else:
        dec_annual = None
    return dict(
        dso=dso, ar=ar, dec_sales=dec_sales, ceiling_25=ceiling, gap_to_25=ar - ceiling,
        parts=dict(carried=carried, overdue=overdue_left, december=dec_open),
        overdue_total=overdue, due_in_december=due_in_dec,
        cost=dict(december=dec_cost, settlement=settle_cost, total=dec_cost + settle_cost),
        dec_annualised=dec_annual, settle_rows=settle_rows, dec_rows=dec_rows,
    )


def metro_code(o) -> str:
    return next(c.code for c in o.result.book.all() if "metro" in c.name.lower())


def long_term_carried_codes(o, as_of=date(2026, 11, 30), target=date(2026, 12, 31)) -> list[str]:
    book = o.result.book
    out = []
    for i in o.result.ledger.values():
        c = book.get(i.cust)
        if i.open > TOL and i.date + timedelta(days=c.credit_days) > target and c.code not in out:
            out.append(c.code)
    return out


def scenarios(o) -> list[dict]:
    m = metro_code(o)
    carried = long_term_carried_codes(o)
    S = [
        ("No discounts, overdue not collected", Offer(who="none", collect_overdue=False)),
        ("No discounts, overdue collected", Offer(who="none")),
        ("2% off to anyone paying in 10 days: half take it", Offer(who="all", uptake=0.5)),
        ("2% off to anyone paying in 10 days: all take it", Offer(who="all", uptake=1.0)),
        ("Metro takes 2% off its December invoice", Offer(who="metro", uptake=1.0)),
        ("Metro pays its November invoice early, 1% off", Offer(who="none", settle={m: 1.0})),
        ("Recommended: Metro, Kaveri, Nandi pay November early, 1% off",
         Offer(who="none", settle={c: 1.0 for c in carried})),
        ("2% off for 10-day payment, 45/60-day customers only", Offer(who="long", uptake=1.0)),
    ]
    rows = []
    for name, off in S:
        r = evaluate(o, off)
        rows.append(dict(scenario=name, dso_31dec=round(r["dso"], 1), receivables_31dec=round(r["ar"]),
                         meets_25=r["dso"] <= 25, discount_cost=round(r["cost"]["total"]),
                         carried=round(r["parts"]["carried"]), overdue_left=round(r["parts"]["overdue"]),
                         december_open=round(r["parts"]["december"])))
    return rows


def breakeven_uptake(o, who="all") -> float | None:
    """Uptake needed (0-1) for DSO <= 25, everything else at the 'collect overdue' baseline."""
    lo, hi = 0.0, 1.0
    if evaluate(o, Offer(who=who, uptake=1.0))["dso"] > 25:
        return None
    for _ in range(40):
        mid = (lo + hi) / 2
        if evaluate(o, Offer(who=who, uptake=mid))["dso"] <= 25:
            hi = mid
        else:
            lo = mid
    return hi


def early_cash(o, offer: Offer) -> dict:
    """Extra money in by 31 Dec because of the offer, net of the discount, by bank: each customer's money is counted
    in the account they paid into in November. Customers with no November receipt are shown as 'account unknown'."""
    base = evaluate(o, Offer(who="none", collect_overdue=offer.collect_overdue))
    new = evaluate(o, offer)
    per = {}
    for b, n in zip(base["dec_rows"], new["dec_rows"], strict=True):   # same invoices, same order
        per[n["code"]] = per.get(n["code"], 0.0) + (b["open_31dec"] - n["open_31dec"]) - n["discount_cost"]
    for r in new["settle_rows"]:
        per[r["code"]] = per.get(r["code"], 0.0) + r["amount"] - r["cost"]
    m = o.matches[o.matches.status != "Not a customer receipt"]
    bank_of = m.groupby("customer_code").bank.agg(lambda b: b.value_counts().index[0]).to_dict()
    out = {}
    for code, v in per.items():
        if abs(v) > 0.5:
            k = bank_of.get(code, "account unknown")
            out[k] = out.get(k, 0.0) + v
    return {k: round(v, 2) for k, v in out.items()}
