"""Every line in both bank accounts, shaped for the money map: money in -> accounts -> money out."""
from __future__ import annotations

import re

from .text import inr

DEBIT_RULES = [  # (pattern, category) in order
    (r"CHQ RTN.*CHARGES|CHARGES INCL GST|BANK CHARGES", "Bounce & charges"),
    (r"CHQ RTN|RETURN", "Bounce & charges"),
    (r"SALARY|PAYROLL", "Salaries"),
    (r"GST PAYMENT|CHALLAN|TDS PAYMENT|INCOME TAX", "Taxes"),
    (r"RENT|ELECTRICITY|MSEDCL|POWER|WATER", "Rent & utilities"),
    (r"SWEEP|TRF TO", "Transfer"),
]
IN_ORDER = ["Matched", "Need a person", "Bounced cheque", "Interest & refunds"]
OUT_ORDER = ["Suppliers", "Salaries", "Rent & utilities", "Taxes", "Bounce & charges", "Other payments"]
TONES = {"Matched": "green", "Need a person": "red", "Bounced cheque": "orange", "Interest & refunds": "gray",
         "Bounce & charges": "orange"}
OPEN = {"Need a person", "Bounced cheque", "Suppliers", "Bounce & charges"}
BLURB = {
    "Matched": "Customer payments matched to invoices automatically",
    "Need a person": "Customer payments with a question a person must answer",
    "Bounced cheque": "Deposited, then returned unpaid",
    "Interest & refunds": "Not customer money: bank interest, GST refund",
    "Suppliers": "Payments to vendors",
    "Salaries": "Payroll",
    "Rent & utilities": "Warehouse rent, electricity",
    "Taxes": "GST paid to the government",
    "Bounce & charges": "The bounced cheque taken back, plus the bank's fee",
}


def rs(x: float) -> str:
    return f"₹{inr(round(x))}"


def lk(x: float) -> str:
    return f"₹{round(x / 1e5 + 1e-9, 2):,.2f} L"


def short(name: str, n: int = 26) -> str:
    name = re.sub(r"\s+(Pvt|Private)?\s*(Ltd|Limited|LLP)\.?$", "", name.strip(), flags=re.I)
    if len(name) <= n:
        return name
    cut = name[:n].rsplit(" ", 1)[0]
    return cut + "…"


def debit_name(narr: str, vendors: list[str]) -> str:
    u = narr.upper()
    for v in vendors:
        if v.upper().split()[0] in u:
            return short(v)
    m = re.search(r"CHQ RTN-?(\d{6})", u)
    if "CHARGES" in u and "RTN" in u:
        return "Bounce charges (incl. GST)"
    if m:
        return f"Cheque {m.group(1)} returned"
    for pat, name in ((r"SALARY", "Salary advance batch"), (r"RENT", "Warehouse rent"), (r"ELECTRICITY|MSEDCL", "Electricity (MSEDCL)"),
                      (r"GST PAYMENT", "GST payment"), (r"TDS", "TDS payment")):
        if re.search(pat, u):
            return name
    return short(re.sub(r"^(NEFT|RTGS|ACH|IMPS) (DR|CR)-", "", narr).title())


def classify_debit(narr: str, vendor_names: list[str]) -> str:
    u = narr.upper()
    for pat, cat in DEBIT_RULES:
        if re.search(pat, u):
            return cat
    if any(v.upper().split()[0] in u for v in vendor_names):
        return "Suppliers"
    return "Other payments"


def build(o) -> dict:
    bank, m = o.inputs.bank, o.matches.set_index("ref")
    vendors = list(o.inputs.vendors["name"])
    paid_bill = {}
    for r in o.payment_run.itertuples():
        mm = re.search(r"\(\w+ ([A-Z]+-D?\d+):", r.reason or "")
        if r.action == "Exclude" and mm and "Already paid" in r.reason:
            paid_bill[mm.group(1)] = r.bill_no

    accounts, transfers = [], []
    cats_in: dict[str, list] = {}
    cats_out: dict[str, list] = {}
    for bname, role in (("Northstar", "main current account"), ("Coastal", "collections account")):
        g = bank[bank.bank == bname].sort_values(["date", "seq"])
        if not len(g):
            continue
        first = g.iloc[0]
        acc = dict(name=bname, role=role, opening=first.balance + first.debit - first.credit, closing=g.iloc[-1].balance,
                   money_in=0.0, money_out=0.0, transfer_in=0.0, transfer_out=0.0, lines=len(g))
        for r in g.itertuples():
            if r.credit > 0:
                mr = m.loc[r.ref] if r.ref in m.index else None
                status = mr.status if mr is not None else ""
                if mr is not None and "Internal transfer" in mr.reason:
                    acc["transfer_in"] += r.credit
                    continue
                cat = ("Matched" if status.startswith("Matched") else "Need a person" if status == "Needs a person"
                       else "Bounced cheque" if status.startswith("Bounced") else "Interest & refunds")
                who = mr.customer if mr is not None and mr.customer else (mr.reason if mr is not None else r.narration)
                invs = [x for x in (mr.invoices.split(", ") if mr is not None and mr.invoices else []) if x]
                inv = f" → {invs[0]}" if len(invs) == 1 else (f" → {len(invs)} invoices" if invs else "")
                acc["money_in"] += r.credit
                cats_in.setdefault(cat, []).append(dict(
                    label=f"{rs(r.credit)} · {short(who)}", sub=f"{r.date:%d %b} · {bname}{inv}", value=r.credit,
                    account=bname, tone=TONES.get(cat, "gray"),
                    detail=dict(ref=r.ref, narration=r.narration, status=status,
                                why=mr.reason if mr is not None else "", todo=mr.action if mr is not None else "")))
            if r.debit > 0:
                cat = classify_debit(r.narration, vendors)
                if cat == "Transfer":
                    acc["transfer_out"] += r.debit
                    to = "Coastal" if "COASTAL" in r.narration.upper() else "Northstar"
                    transfers.append(dict(source=bname, target=to, value=r.debit, date=f"{r.date:%d %b}", ref=r.ref))
                    continue
                acc["money_out"] += r.debit
                bill = paid_bill.get(r.ref)
                cats_out.setdefault(cat, []).append(dict(
                    label=f"{rs(r.debit)} · {debit_name(r.narration, vendors)}", sub=f"{r.date:%d %b} · " + (f"bill {bill}, already paid" if bill else bname),
                    value=r.debit, account=bname, tone=TONES.get(cat, "gray"),
                    detail=dict(ref=r.ref, narration=r.narration, status="",
                                why=(f"This is open bill {bill}: it was already paid, so it's kept out of Friday's run."
                                     if bill else ""), todo="")))
        accounts.append(acc)

    def cats(d, order):
        out = []
        for name in order:
            items = d.get(name)
            if not items:
                continue
            by = {}
            for i in items:
                by[i["account"]] = by.get(i["account"], 0) + i["value"]
            tot = sum(i["value"] for i in items)
            n = len(items)
            out.append(dict(name=name, tone=TONES.get(name, "gray"), total=tot, n=n, by_account=by,
                            sub=f"{n} line{'s' if n > 1 else ''} · {lk(tot)}", blurb=BLURB.get(name, ""),
                            open=name in OPEN, items=sorted(items, key=lambda i: -i["value"])))
        return out

    inflows, outflows = cats(cats_in, IN_ORDER), cats(cats_out, OUT_ORDER)
    need = next((c for c in inflows if c["name"] == "Need a person"), None)
    summary = dict(
        money_in=sum(c["total"] for c in inflows), lines_in=sum(c["n"] for c in inflows),
        money_out=sum(c["total"] for c in outflows), lines_out=sum(c["n"] for c in outflows),
        need=need["total"] if need else 0.0, need_n=need["n"] if need else 0,
        opening=sum(a["opening"] for a in accounts), closing=sum(a["closing"] for a in accounts),
    )
    for a in accounts:
        for k in ("opening", "closing", "money_in", "money_out", "transfer_in", "transfer_out"):
            a[k + "_l"] = lk(a[k])
    summary.update({k + "_l": lk(v) for k, v in list(summary.items()) if isinstance(v, float)})
    return dict(accounts=accounts, transfers=transfers, inflows=inflows, outflows=outflows, summary=summary)
