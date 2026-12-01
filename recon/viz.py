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
    for it in cash.get("expected_items", []):
        steps.append(dict(label=short(it["description"], 20), kind="down", value=it["amount"],
                          note="assumed, as Nov" if "november" in it["basis"].lower() else "expected debit"))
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


# ------------------------------------------------------------------ data problems, as pictures
PROBLEM_GROUPS = [
    ("paid", "Paid twice", "Money that has been paid twice, or would be if the bill were paid again."),
    ("counted", "Counted twice", "The same invoice, customer or bill entered two times. Counting both would be wrong."),
    ("wrong", "Wrong or missing", "A number that doesn't add up, a document that's missing, or an ID that doesn't match."),
    ("late", "Not paid yet, and late", "Invoices past their due date that nobody has paid."),
    ("check", "Needs a check", "Not wrong yet, but someone should confirm it before it's trusted."),
]


def _money(x) -> str:
    return f"₹{inr(round(float(x)))}"


def _nums(s: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", s or "")]


def problems(o) -> dict:
    """Every data problem in the month as a small picture: what's wrong, whose it is, how much, what to do."""
    cards = []
    inv = o.inputs.invoices.drop_duplicates("invoice_no", keep="last").set_index("invoice_no")

    def who_of(no):
        return short(str(inv.party_name.get(no, "")), 26) if no in inv.index else ""

    for it in o.inputs.issues:
        issue, impact, action, item = (_clean(it.get(k, "")) for k in ("issue", "impact", "action", "item"))
        sev = it.get("severity", "Low")
        first = _sentences(impact)[0] if impact else ""  # one sentence on the card; the table has it all
        base = dict(severity=sev, item=item, issue=issue, impact=first, todo=action)
        if "appears twice" in issue:
            amt = _nums(impact.split("by")[-1])
            cards.append(dict(base, group="counted", kind="dup_doc", title="Same invoice listed twice",
                              who=who_of(item), doc=item, money=_money(amt[0]) if amt else "",
                              result="Counted once"))
        elif "Same customer entered twice" in issue:
            recs = re.findall(r"(C\d+) '([^']+)' (\d+) days", issue)
            keep = re.search(r"one customer, (C\d+), on (\d+)", impact)
            cards.append(dict(base, group="counted", kind="dup_customer", title="Same customer set up twice",
                              who=short(recs[0][1], 26) if recs else item,
                              records=[dict(code=c, name=n, days=d) for c, n, d in recs],
                              result=f"Treated as one: {keep.group(1)}, {keep.group(2)} days" if keep else ""))
        elif re.search(r"says total .* but taxable", issue):
            n = _nums(issue.split("says total")[-1])
            stated, taxable, tax, right = (n + [0, 0, 0, 0])[:4]
            cards.append(dict(base, group="wrong", kind="math", title="Invoice total doesn't add up",
                              who=who_of(item), doc=item, taxable=_money(taxable), tax=_money(tax), right=_money(right),
                              stated=_money(stated), diff=_money(stated - right), money=_money(stated - right)))
        elif "missing from the series" in issue:
            m = re.match(r"([A-Z]+)-(\d+)", item)
            series = []
            if m:
                pre, width = m.group(1), len(m.group(2))
                have = sorted(int(x.split("-")[1]) for x in inv.index if str(x).startswith(pre + "-"))
                lo, hi = min(have + [int(m.group(2))]), max(have + [int(m.group(2))])
                series = [dict(no=f"{pre}-{k:0{width}d}", ok=k in have) for k in range(lo, hi + 1)]
            cards.append(dict(base, group="wrong", kind="gap", title="Invoice missing from the series",
                              who="Nagpur branch" if item.startswith("NGP") else "", doc=item, series=series))
        elif "doesn't match" in issue and "GSTIN" in issue:
            g = re.findall(r"\b\d{2}[A-Z0-9]{12,13}\b", issue)
            cards.append(dict(base, group="wrong", kind="mismatch", title="Tax ID (GSTIN) doesn't match the customer list",
                              who=who_of(item), doc=item, on_doc=g[0] if g else "", on_file=g[1] if len(g) > 1 else ""))
        elif "not in the customer master" in issue:
            gl = re.search(r"GSTIN has (\d+) characters", issue)
            name = re.search(r"billed to '([^']+)'", issue)
            cards.append(dict(base, group="check", kind="unknown", title="Customer isn't in the customer list",
                              who=name.group(1) if name else who_of(item), doc=item,
                              money=_money(inv.total.get(item, 0)) if item in inv.index else "",
                              gstin_len=int(gl.group(1)) if gl else None))
        elif "approved by" in issue and "outside the credit notes file" in issue:
            cards.append(dict(base, group="check", kind="approval", title="Credit note approved by email, not in the file",
                              who="Metro FreshMart" if "Metro" in issue else "", doc=item,
                              money=_money(re.search(r"₹([\d,]+)", issue).group(1).replace(",", ""))
                              if re.search(r"₹([\d,]+)", issue) else ""))
        elif "is a scan" in issue:
            cards.append(dict(base, group="check", kind="scan", title="Invoice read from a scan",
                              who=who_of(item), doc=item))
        else:
            cards.append(dict(base, group="check", kind="generic", title=issue.split(".")[0][:70], who="", doc=item))

    # paid twice by a customer (bank matching)
    m = o.matches.set_index("ref", drop=False)
    for r in o.matches[o.matches.reason.str.contains("already fully settled|duplicate payment", case=False, na=False)].itertuples():
        first = re.search(r"\(by ([A-Z]+-[A-Z]?\d+)\)", r.reason or "")
        pays = []
        if first and first.group(1) in m.index:
            f = m.loc[first.group(1)]
            pays.append(dict(date=f"{f.date:%d %b}", amount=_money(f.amount), ref=f.ref, tone="green"))
        pays.append(dict(date=f"{r.date:%d %b}", amount=_money(r.amount), ref=r.ref, tone="red"))
        cards.append(dict(group="paid", kind="paid_twice", severity="High", title="Customer paid the same invoice twice",
                          who=short(r.customer, 26), doc=r.invoices, payments=pays, money=_money(r.amount),
                          impact=f"{_money(r.amount)} came in a second time for {r.invoices}.", todo=_clean(r.action),
                          issue=_clean(r.reason), item=r.ref))

    # vendor bills: duplicates, already paid, unapproved, the lookalike bank change
    for r in o.payment_run.itertuples():
        why = _clean(r.reason)
        if r.action != "Exclude" and not why.startswith(("OVERDUE", "Due")) and "lookalike" not in why:
            continue
        if why.startswith("Duplicate of"):
            other = re.search(r"Duplicate of (B-\d+)", why).group(1)
            cards.append(dict(group="counted", kind="bill_twice", severity="High", title="Same vendor bill entered twice",
                              who=short(r.vendor, 26), bills=[other, r.bill_no], doc=r.vendor_invoice,
                              money=_money(r.bill_amount), impact=f"Paying both would pay {_money(r.bill_amount)} twice.",
                              todo="Pay once; cancel the copy.", issue=why, item=r.bill_no))
        elif why.startswith("Already paid"):
            when = re.search(r"Already paid on (\d+ \w+)", why)
            cards.append(dict(group="paid", kind="bill_paid", severity="High", title="Bill already paid, still open",
                              who=short(r.vendor, 26), doc=r.bill_no, money=_money(r.bill_amount),
                              paid_on=when.group(1) if when else "", impact="Paying it on Friday would pay it twice.",
                              todo="Close the bill in the books.", issue=why, item=r.bill_no))
        elif why.startswith("Not approved"):
            cards.append(dict(group="check", kind="unapproved", severity="Medium", title="Bill nobody has approved",
                              who=short(r.vendor, 26), doc=r.bill_no, money=_money(r.bill_amount),
                              impact="Kept out of the payment run.", todo="Get approval first.", issue=why, item=r.bill_no))
        elif "lookalike" in why and r.action in ("Pay after call-back", "Hold") and not any(
                c.get("kind") == "fraud" for c in cards):
            doms = re.findall(r"[a-z0-9-]+\.(?:in|com)", why)
            at_stake = o.payment_run[(o.payment_run.vendor_code == r.vendor_code)
                                     & o.payment_run.action.isin(["Pay after call-back", "Hold"])].bill_amount.sum()
            cards.append(dict(group="check", kind="fraud", severity="High", title="Bank details changed by a lookalike email",
                              who=short(r.vendor, 26), doc=r.vendor_invoice, real=doms[1] if len(doms) > 1 else "",
                              fake=doms[0] if doms else "", money=_money(at_stake),
                              impact="Paying the new account could send the money to a fraudster.",
                              todo="Call the vendor on a number already on file before paying.", issue=why, item=r.bill_no))

    # not paid yet, and late (one card, a row per customer)
    a = o.ageing[(o.ageing.days_past_due.fillna(0) > 0) & (o.ageing.bucket != "Unapplied credit")]
    if len(a):
        rows = []
        for cust, g in a.groupby("customer"):
            g = g.sort_values("days_past_due", ascending=False)
            rows.append(dict(name=short(cust, 26), invoices=", ".join(g.invoice_no), days=int(g.days_past_due.max()),
                             amount=_money(g.balance.sum()), value=float(g.balance.sum())))
        rows.sort(key=lambda x: -x["days"])
        cards.append(dict(group="late", kind="late", severity="High" if rows[0]["days"] > 30 else "Medium",
                          title=f"{len(rows)} customers haven't paid on time", who="", rows=rows,
                          money=_money(a.balance.sum()), stop_days=int(o.settings.get("stop_days", 30)),
                          impact=f"{_money(a.balance.sum())} is past its due date.",
                          todo="Chase the oldest first; the Stop supply page has the rule.", issue="", item=""))

    order = {"High": 0, "Medium": 1, "Low": 2}
    cards.sort(key=lambda c: order.get(c.get("severity"), 3))
    groups = []
    for key, name, blurb in PROBLEM_GROUPS:
        g = [c for c in cards if c["group"] == key]
        if g:
            groups.append(dict(key=key, name=name, blurb=blurb, cards=g))
    counts = {g["name"]: len(g["cards"]) for g in groups}
    return dict(type="problems", groups=groups, counts=counts, total=len(cards))


PROBLEM_TAGS = {"paid": ("Paid twice", "red"), "counted": ("Counted twice", "purple"), "wrong": ("Wrong or missing", "orange"),
                "late": ("Late", "amber"), "check": ("Check", "accent")}


def _what(c) -> str:
    """A few plain words for one problem."""
    k = c["kind"]
    return {
        "dup_doc": lambda: f"{c['doc']} is in the Tally export twice",
        "dup_customer": lambda: "Set up twice: " + " and ".join(f"{r['code']} ({r['days']} days)" for r in c["records"]),
        "paid_twice": lambda: f"Paid {c['doc']} twice ({' and '.join(p['date'] for p in c['payments'])})",
        "bill_paid": lambda: f"Bill {c['doc']} was already paid on {c['paid_on']} but is still open",
        "bill_twice": lambda: f"Bill {c['bills'][1]} is a copy of {c['bills'][0]}",
        "math": lambda: f"{c['doc']} total is {c['diff']} too high (should be {c['right']})",
        "gap": lambda: f"Invoice {c['doc']} is missing from the series",
        "mismatch": lambda: f"Tax ID on {c['doc']} doesn't match our records",
        "unknown": lambda: f"Not in the customer list ({c['doc']})",
        "fraud": lambda: f"Bank details changed by a fake email ({c['fake']})",
        "unapproved": lambda: f"Bill {c['doc']} has no approval",
        "approval": lambda: f"{c['doc']} approved by email, not yet in the file",
        "scan": lambda: f"{c['doc']} was read from a scan (the numbers add up)",
    }.get(k, lambda: c["title"])()


def problem_rows(o) -> dict:
    """The Data problems list: one plain line per problem (late payers get one line each)."""
    rows = []
    for g in problems(o)["groups"]:
        for c in g["cards"]:
            tag, tone = PROBLEM_TAGS[c["group"]]
            if c["kind"] == "late":
                for r in c["rows"]:
                    rows.append(dict(group=c["group"], tag=tag, tone=tone, who=r["name"], amount=r["amount"],
                                     what=f"{r['invoices']} is {r['days']} days late"
                                          + (" (past the stop line)" if r["days"] > c["stop_days"] else ""),
                                     todo="Chase the payment; see the Stop supply tab.", detail=""))
                continue
            rows.append(dict(group=c["group"], tag=tag, tone=tone, who=c.get("who") or "", what=_what(c),
                             amount=c.get("money") or "", todo=c.get("todo") or "", detail=c.get("issue") or ""))
    counts = []
    for key, (tag, tone) in PROBLEM_TAGS.items():
        n = sum(1 for r in rows if r["group"] == key)
        if n:
            counts.append(dict(tag=tag, tone=tone, n=n))
    return dict(type="problemlist", rows=rows, counts=counts, total=len(rows))


def offer_cash(o, offer) -> dict:
    """Northstar against the Rs 10 L floor: after Friday's run (Sharma paid, if the call-back clears), plus the money
    this offer brings in early. December's other money in and out isn't in the data, so it isn't guessed."""
    from . import dso_plan
    cash = o.cash
    start = cash["closing_if_holds_released"]
    early = dso_plan.early_cash(o, offer)
    ns = early.get("Northstar", 0.0)
    steps = [dict(label="Northstar after Friday's run", kind="total", value=start,
                  note="Sharma paid" if cash["closing_if_holds_released"] != cash["closing"] else ""),
             dict(label="Paid early because of the offer", kind="up" if ns >= 0 else "down", value=abs(ns),
                  note="after the discount"),
             dict(label="Northstar with the offer", kind="total", value=start + ns)]
    others = [dict(label=f"{k}: {'+' if v >= 0 else '-'}₹{inr(round(abs(v)))}", why="paid into this account in November",
                   tone="accent") for k, v in early.items() if k != "Northstar"]
    return dict(type="payrun", steps=steps, floor=cash["floor"], others=others,
                title="What the offer does to Northstar", others_label="Also comes in:",
                sub="After Friday's run, plus the money this offer brings in before 31 Dec · red line = the ₹10 L floor",
                legend=[["#0071E3", "balance"], ["#34C759", "money in early"]])
