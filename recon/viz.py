"""Data for the visual at the top of each tab. Read-only, built from the same outputs as the tables."""
from __future__ import annotations

import re

from .matching import TOL
from .text import inr

TONE = {"Matched": "green", "Matched - difference explained": "green", "Needs a person": "red",
        "Bounced - reversed": "orange", "Not a customer receipt": "gray"}
REC_TONE = {"Stop supply": "red", "Escalate (key account)": "orange", "Verify customer": "purple", "Watch": "amber",
            "OK": "green"}


def short(name: str, n: int = 22) -> str:
    name = re.sub(r"\s+(Pvt|Private)?\s*(Ltd|Limited|LLP)\.?$", "", (name or "").strip(), flags=re.I)
    return name if len(name) <= n else name[:n].rsplit(" ", 1)[0] + "…"


GROUPS = [("Matched", "Matched", "green"), ("Matched - difference explained", "Matched, difference explained", "mint"),
          ("Needs a person", "Needs a person", "red"), ("Bounced - reversed", "Bounced cheque", "orange"),
          ("Not a customer receipt", "Not customer money", "gray")]
GTONE = {k: t for k, _, t in GROUPS}


def _clean(s: str) -> str:
    s = re.sub(r"\bRs\.? ?", "₹", str(s or ""))
    s = re.sub(r"(\d)\.00\b", r"\1", s)
    return re.sub(r" \([^()]*'[^()]*\)", "", s)  # drop quoted bank narrations in brackets


def _sentences(s: str) -> list[str]:
    return [x.strip() for x in re.split(r"(?<=\.)\s+(?=[A-Z₹(])", s) if x.strip()]


def brief(reason: str) -> list[str]:
    """The reason, minus the boilerplate, as short sentences."""
    s = re.sub(r"^Cites [A-Z]+-\d+(?:, [A-Z]+-\d+)*; ", "", _clean(reason))
    parts = [p for p in _sentences(s) if not p.startswith(("Payer identified by name", "Supported by"))]
    return [p[0].upper() + p[1:] for p in parts] or [s]


ISSUES = [  # (pattern on the reason, a few plain words for the issue); first hit wins
    (r"Payer not identified", lambda m: "Couldn't tell who paid"),
    (r"which is (.+?)'s invoice", lambda m: f"Quoted {short(m.group(1), 26)}'s invoice"),
    (r"Narration cites .+ but the payer is", lambda m: "Quoted another customer's invoice"),
    (r"already (?:fully )?settled", lambda m: "Paid the same invoice twice"),
    (r"casting error of ₹([\d,]+)", lambda m: f"Our invoice total is wrong by ₹{m.group(1)}"),
    (r"took the ([\d.]+%) early-payment discount.*paid on day (\d+)",
     lambda m: f"Took the {m.group(1)} discount, but paid on day {m.group(2)}"),
    (r"exact amount of CN|unapproved", lambda m: "Deducted a credit note that isn't approved"),
    (r"paid ₹([\d,]+) more than", lambda m: f"Paid ₹{m.group(1)} more than was owed"),
    (r"fits no open invoice", lambda m: "No invoice quoted, and the amount fits none"),
    (r"no open invoice this could pay", lambda m: "Nothing open that this could pay"),
    (r"returned unpaid.*Made good on (\d+ \w+)", lambda m: f"Cheque bounced, paid again on {m.group(1)}"),
    (r"returned unpaid", lambda m: "Cheque bounced"),
    (r"contact person", lambda m: "Payer recognised only by a contact name"),
    (r"part payment", lambda m: "Part payment"),
]


def issue(reason: str) -> str:
    s = _clean(reason)
    for pat, say in ISSUES:
        m = re.search(pat, s)
        if m:
            return say(m)
    first = brief(reason)[0]
    return first if len(first) <= 60 else first[:57].rsplit(" ", 1)[0] + "…"


def credits(o) -> dict:
    """Bank credits tab: where the month's money stands, the few that need someone, and who paid cleanly."""
    m = o.matches.sort_values(["date", "ref"])
    groups = []
    for key, label, tone in GROUPS:
        g = m[m.status == key]
        if len(g):
            groups.append(dict(label=label, tone=tone, n=len(g), amount=round(g.amount.sum(), 2)))
    bad = m[m.status.isin(["Needs a person", "Bounced - reversed"])]
    issues = [dict(amount=r.amount, who=short(r.customer, 26) if r.customer else "Unknown payer", issue=issue(r.reason),
                   tone=GTONE[r.status], date=f"{r.date:%d %b}", bank=r.bank, ref=r.ref, invoices=r.invoices or "",
                   status=r.status, full=_clean(r.reason), todo=_clean(r.action))
              for r in bad.sort_values("amount", ascending=False).itertuples()]
    flagged = set(bad.customer_code)
    ok = m[m.status.str.startswith("Matched") & ~m.customer_code.isin(flagged)]
    clean = [dict(name=short(g.customer.iloc[0], 26), total=round(g.amount.sum(), 2), n=len(g))
             for _, g in ok.groupby("customer_code")]
    clean.sort(key=lambda c: -c["total"])
    return dict(type="credits", groups=groups, total=round(m.amount.sum(), 2), n=len(m), issues=issues, clean=clean)


def owed(o) -> dict:
    a, cs = o.ageing, o.customers
    rows = []
    for c in cs.itertuples():
        g = a[a.customer_code == c.customer_code]
        inv = g[g.bucket != "Unapplied credit"]
        segs = {}
        for b in ("Not due", "1-30 days overdue", "31-60 days overdue", "61-90 days overdue", "90+ days overdue"):
            v = inv[inv.bucket == b].balance.sum()
            if v > TOL:
                segs[b] = round(v, 2)
        rows.append(dict(name=short(c.customer, 26), owed=round(c.total_owed, 2), held=round(c.unapplied_credit, 2),
                         net=round(c.net_balance, 2), segs=segs, disputed=round(c.disputed, 2),
                         rec=c.recommendation, tone=REC_TONE.get(c.recommendation, "gray"),
                         invoices=[dict(no=r.invoice_no, bal=r.balance, bucket=r.bucket, dpd=r.days_past_due)
                                   for r in inv.itertuples()]))
    rows.sort(key=lambda r: -r["owed"])
    return dict(type="owed", rows=rows)


def risk(o, stop_days: int) -> dict:
    pts, calm = [], []
    a = o.ageing
    for c in o.customers.itertuples():
        late = a[(a.customer_code == c.customer_code) & (a.days_past_due.fillna(0) > 0) & (a.bucket != "Unapplied credit")]
        late = late.sort_values("days_past_due", ascending=False)
        if c.unapplied_credit > TOL:
            sub = f"we hold ₹{inr(round(c.unapplied_credit))} for them"
        elif len(late):
            sub = f"oldest {late.iloc[0].invoice_no}" + (f" + {len(late) - 1} more" if len(late) > 1 else "") + \
                  f" · owes ₹{inr(round(c.total_owed))} in all"
        else:
            sub = ""
        d = dict(name=short(c.customer, 28), overdue=round(c.overdue, 2), dpd=int(c.max_days_past_due or 0),
                 owed=round(c.total_owed, 2), net=round(c.net_balance, 2), rec=c.recommendation, sub=sub,
                 held=bool(c.unapplied_credit > TOL),
                 tone=REC_TONE.get(c.recommendation, "gray"), why=_clean(c.why))
        (pts if c.overdue > TOL else calm).append(d)
    return dict(type="risk", points=pts, calm=calm, stop_days=stop_days)


def payrun(o) -> dict:
    p, cash = o.payment_run, o.cash
    steps = [dict(label=f"Northstar on {cash['opening_date']:%d %b}", kind="total", value=cash["opening"])]
    if cash.get("sweep"):
        steps.append(dict(label="Sweep from Coastal", kind="up", value=cash["sweep"], note="planned"))
    if cash["expected_outflows"]:
        steps.append(dict(label="Electricity (estimate)", kind="down", value=cash["expected_outflows"], note="expected debit"))
    for r in p[p.action == "Pay"].sort_values("priority").itertuples():
        note = "MSME" if r.msme.startswith("Yes") else ""
        if r.discount:
            note = (note + " · " if note else "") + f"saves ₹{r.discount:,.0f}"
        steps.append(dict(label=f"{short(r.vendor, 18)} ({r.bill_no})", kind="down", value=r.pay_amount, note=note))
    steps.append(dict(label="After this run", kind="total", value=cash["closing"]))
    for r in p[p.action == "Pay after call-back"].itertuples():
        steps.append(dict(label=f"{short(r.vendor, 18)} ({r.bill_no})", kind="what-if", value=r.pay_amount,
                          note="after call-back"))
    if len(p[p.action == "Pay after call-back"]):
        steps.append(dict(label="If that's paid too", kind="total-if", value=cash["closing_if_holds_released"]))
        if cash["sweep_needed"] > 0 and not cash.get("sweep"):
            steps.append(dict(label="Sweep from Coastal", kind="up-if", value=cash["sweep_suggested"], note="suggested"))
            steps.append(dict(label="Then Northstar", kind="total-if",
                              value=cash["closing_if_holds_released"] + cash["sweep_suggested"]))
    out = []
    for r in p[p.action.isin(["Exclude", "Hold", "Schedule", "Defer (cash floor)"])].itertuples():
        why = r.reason.split(".")[0]
        if r.action == "Hold":
            why = f"hold until the call-back, due {r.due_date:%d %b}"
        elif r.action == "Schedule":
            why = f"paid in the {r.pay_by:%d %b} run"
        out.append(dict(label=f"{r.bill_no} · {short(r.vendor, 18)} · ₹{r.bill_amount / 1e5:.2f} L", why=why,
                        tone={"Exclude": "gray", "Hold": "red", "Schedule": "accent"}.get(r.action, "orange")))
    return dict(type="payrun", steps=steps, floor=cash["floor"], others=out)


def dsobars(o) -> dict:
    from . import dso_plan
    rows = dso_plan.scenarios(o)
    return dict(type="dsobars", target=25, rows=[dict(label=r["scenario"], dso=r["dso_31dec"], cost=r["discount_cost"],
                                                      meets=r["meets_25"]) for r in rows])
