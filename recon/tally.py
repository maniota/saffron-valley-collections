"""Tally entries for November's bank credits, for an accountant to check and import.

This module only builds text: a preview table and a Tally XML import file. It never connects to Tally and
never posts anything. Your accountant imports the file in Tally (TallyPrime: Gateway of Tally > Import >
Transactions), after doing the "first in Tally" steps it lists.
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape  # nosec B406: used to write XML, never to parse it

import pandas as pd

from .matching import TOL
from .text import inr

# Ledger names must match the company's Tally exactly; data/config/tally_ledgers.csv overrides these.
DEFAULT_LEDGERS = {
    "company": "Saffron Valley Foods Pvt Ltd",
    "bank:Northstar": "Northstar Bank Current A/c",
    "bank:Coastal": "Coastal Bank Collections A/c",
    "tds": "TDS Receivable (194Q)",
    "discount": "Discount Allowed",
    "interest": "Bank Interest Received",
    "tax_refund": "Tax Refund Received",
}


def ledgers(cfg: pd.DataFrame | None = None) -> dict:
    out = dict(DEFAULT_LEDGERS)
    if cfg is not None and len(cfg):
        for r in cfg.itertuples():
            if str(r.key).strip() and str(r.ledger).strip():
                out[str(r.key).strip()] = str(r.ledger).strip()
    return out


def _allocs(s: str) -> list[tuple[str, float]]:
    out = []
    for part in (s or "").split(";"):
        m = re.match(r"\s*([A-Z]+-\d+):\s*([\d,]+\.?\d*)", part)
        if m:
            out.append((m.group(1), float(m.group(2).replace(",", ""))))
    return out


def entries(o, led: dict | None = None) -> list[dict]:
    """One proposed voucher per bank credit, with its lines, the steps to do first, and whether it's ready."""
    led = led or ledgers()
    inv = o.inputs.invoices.drop_duplicates("invoice_no", keep="last").set_index("invoice_no")
    branch = {n for n, src in inv.source.items() if "not in Tally" in str(src)}
    late_cn = o.inputs.credit_notes[o.inputs.credit_notes.approved_late.astype(bool)]
    late_cn = {r.invoice_no: r.cn_no for r in late_cn.itertuples()}
    out = []
    for r in o.matches.sort_values(["date", "ref"]).itertuples():
        bank = led.get(f"bank:{r.bank}", f"{r.bank} Bank A/c")
        # The team's Rs 15.4 L figure (see the bridge in DECISIONS Q2) only adds up if the Northstar statement
        # lines to 27 Nov are already posted in Tally. Coastal and the 28-30 Nov email extract are not.
        in_tally = r.bank == "Northstar" and "email" not in str(getattr(r, "file", "")).lower()
        base = dict(ref=r.ref, date=r.date, bank=r.bank, amount=float(r.amount), status=r.status,
                    customer=r.customer or "", invoices=r.invoices or "", first=[], lines=[], in_tally=in_tally)
        if r.status == "Bounced - reversed":
            continue  # the deposit and its return cancel out; nothing to post as a receipt
        if r.status == "Not a customer receipt":
            why = (r.reason or "").lower()
            if "internal transfer" in why:
                other = "Northstar" if r.bank == "Coastal" else "Coastal"
                base.update(vtype="Contra", party="Transfer from " + other, lines=[
                    (bank, "Dr", r.amount, None), (led.get(f"bank:{other}", other), "Cr", r.amount, None)],
                    note="Own-account transfer: one contra entry (the matching debit on the other bank is the same entry)")
            else:
                to = led["interest"] if "interest" in why else led["tax_refund"]
                base.update(vtype="Receipt", party=to, lines=[(bank, "Dr", r.amount, None), (to, "Cr", r.amount, None)],
                            note="Not customer money: credited to " + to)
            base["ready"] = not in_tally
            out.append(base)
            continue
        # customer receipt: credit the customer's ledger (the name the invoice carries in Tally)
        allocs = _allocs(r.allocated)
        party = next((inv.party_name.get(n) for n, _ in allocs if n in inv.index and n not in branch), None) or r.customer
        adj, a = (r.adjustment or ""), float(r.adjustment_amount or 0)
        bills = []
        for i, (n, amt) in enumerate(allocs):
            extra = a if i == 0 and adj.startswith("TDS") else 0.0  # a discount goes through its own GST credit note
            bills.append((n, "Agst Ref", round(amt + extra, 2)))
        on_acct = round(r.amount - sum(x for _, x in allocs), 2)
        if on_acct > TOL:
            bills.append(("On Account", "On Account", on_acct))
        lines = [(bank, "Dr", r.amount, None)]
        if adj.startswith("TDS"):
            lines.append((led["tds"], "Dr", a, None))
        lines.append((party, "Cr", round(sum(b[2] for b in bills), 2), bills))
        first = [f"Create branch invoice {n} in Tally" for n, _ in allocs if n in branch]
        first += [f"Enter credit note {late_cn[n]} against {n}" for n, _ in allocs if n in late_cn]
        if adj == "Early-payment discount":
            first.append(f"Raise the ₹{inr(round(a))} early-payment discount credit note against {allocs[0][0]}")
        note = {"TDS 194Q": f"₹{inr(round(a))} TDS to the TDS receivable ledger",
                "Early-payment discount": f"The ₹{inr(round(a))} discount is closed by its credit note, not this receipt",
                "Unearned discount": f"₹{inr(round(a))} stays open on the invoice until someone decides"}.get(adj, "")
        if on_acct > TOL:
            note = f"₹{inr(round(on_acct))} held on account (not against an invoice)"
        if "awaiting confirmation" in (r.reason or ""):
            note = "Settles the invoice only once the earlier part payment is confirmed"
        if in_tally:
            note = ("Probably already in Tally (Northstar statement to 27 Nov). Tick only after checking. " + note).strip()
        base.update(vtype="Receipt", party=party, lines=lines, first=first, note=note,
                    ready=r.status.startswith("Matched") and not in_tally)
        out.append(base)
    return out


def balanced(e: dict) -> bool:
    dr = sum(x[2] for x in e["lines"] if x[1] == "Dr")
    cr = sum(x[2] for x in e["lines"] if x[1] == "Cr")
    return abs(dr - cr) < 0.01


def summary(e: dict) -> str:
    """'Dr Northstar Bank ₹89,250 · Cr Shree Balaji Traders ₹89,250 (INV-1004)'"""
    parts = []
    for ledger, side, amt, bills in e["lines"]:
        refs = f" ({', '.join(b[0] for b in bills)})" if bills else ""
        parts.append(f"{side} {ledger} ₹{inr(round(amt))}{refs}")
    return " · ".join(parts)


def lines_table(chosen: list[dict]) -> pd.DataFrame:
    rows = []
    for e in chosen:
        for ledger, side, amt, bills in e["lines"]:
            rows.append({"Voucher": e["ref"], "Date": f"{e['date']:%d %b %Y}", "Type": e["vtype"], "Ledger": ledger,
                         "Dr (₹)": round(amt, 2) if side == "Dr" else None, "Cr (₹)": round(amt, 2) if side == "Cr" else None,
                         "Against": ", ".join(f"{b[0]} ₹{inr(round(b[2]))}" for b in bills) if bills else ""})
    return pd.DataFrame(rows)


def to_xml(chosen: list[dict], company: str) -> str:
    """Tally XML import envelope (works in TallyPrime and Tally.ERP 9). Debits are negative with
    ISDEEMEDPOSITIVE=Yes, credits positive with No, as Tally expects."""
    def amt(side, x):
        return f"{-x:.2f}" if side == "Dr" else f"{x:.2f}"

    msgs = []
    for e in chosen:
        ls = []
        for ledger, side, x, bills in e["lines"]:
            b = "".join(
                f"<BILLALLOCATIONS.LIST><NAME>{escape(n)}</NAME><BILLTYPE>{t}</BILLTYPE><AMOUNT>{amt(side, v)}</AMOUNT>"
                f"</BILLALLOCATIONS.LIST>" for n, t, v in (bills or []) if t != "On Account") + "".join(
                f"<BILLALLOCATIONS.LIST><BILLTYPE>On Account</BILLTYPE><AMOUNT>{amt(side, v)}</AMOUNT></BILLALLOCATIONS.LIST>"
                for n, t, v in (bills or []) if t == "On Account")
            ls.append(f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>{escape(ledger)}</LEDGERNAME>"
                      f"<ISDEEMEDPOSITIVE>{'Yes' if side == 'Dr' else 'No'}</ISDEEMEDPOSITIVE>"
                      f"<AMOUNT>{amt(side, x)}</AMOUNT>{b}</ALLLEDGERENTRIES.LIST>")
        narr = f"{e['bank']} {e['ref']}" + (f" | {e['invoices']}" if e["invoices"] else "") + (f" | {e['note']}" if e.get("note") else "")
        msgs.append(
            f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER REMOTEID="SVF-{escape(e["ref"])}-{e["date"]:%Y%m%d}" '
            f'VCHTYPE="{e["vtype"]}" ACTION="Create">'
            f"<DATE>{e['date']:%Y%m%d}</DATE><VOUCHERTYPENAME>{e['vtype']}</VOUCHERTYPENAME>"
            f"<VOUCHERNUMBER>{escape(e['ref'])}</VOUCHERNUMBER><NARRATION>{escape(narr)}</NARRATION>"
            f"{''.join(ls)}</VOUCHER></TALLYMESSAGE>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>'
            "<BODY><IMPORTDATA><REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME><STATICVARIABLES>"
            f"<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY></STATICVARIABLES></REQUESTDESC>"
            f"<REQUESTDATA>{''.join(msgs)}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>\n")
