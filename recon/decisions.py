"""What a person decided about a bank credit the rules passed to them, and what that changes.

The rules never settle these credits on their own. A person (Meera, or someone she asks) picks one of a short list of
choices for each, says who decided and what the evidence is, and the app records it. Each decision is then applied
like any other input: a waived difference closes the invoice, a held overpayment applied to an invoice stops that
invoice's reminders, a refund goes into the cash plan for the payment run, and the app watches the bank statements
until the refund has actually gone out.

Decisions are a log: the latest row for a credit wins, and "reopen" puts it back to undecided. Nothing here moves
money or writes anywhere; where the log is kept (a Google Sheet, or this session) is decision_log.py's job.
"""
from __future__ import annotations

import re
from datetime import date, datetime

import pandas as pd

from .matching import MATCHED_ADJ, REVIEW, TOL
from .text import inr

COLUMNS = ["recorded_at", "ref", "decision", "label", "amount", "invoice", "decided_by", "evidence", "recorded_by"]
GENERIC = {"AND", "THE", "SONS", "CO", "LTD", "LLP", "PVT", "PRIVATE", "LIMITED", "TRADERS", "TRADING", "AGENCIES",
           "ENTERPRISES", "DISTRIBUTION", "DISTRIBUTORS", "STORES", "RETAIL", "WHOLESALE", "SUPERMARKETS", "FOODS"}


def rs(x: float) -> str:
    return f"₹{inr(round(float(x)))}"


def _held(res, ref: str) -> float:
    return round(sum(a["amount"] for a in res.on_account if a["ref"] == ref), 2)


def _open_invoices(res, cust: str) -> list:
    return sorted([i for i in res.ledger.values() if i.cust == cust and i.open > TOL], key=lambda i: i.date)


def options(res, ref: str) -> list[dict]:
    """The choices that make sense for this credit, worked out from what the rules found. Each is
    dict(code, label, amount, invoice). The amounts are the app's; a person only picks."""
    m = res.matches[res.matches.ref == ref]
    if not len(m):
        return []
    r = m.iloc[0]
    held, left = _held(res, ref), float(r.get("left_open") or 0)
    who = r.customer or "the payer"
    out = []
    if held > TOL:
        for inv in _open_invoices(res, r.customer_code)[:3]:
            use = round(min(held, inv.open), 2)
            rest = round(held - use, 2)
            if rest > TOL:
                out.append(dict(code="apply_refund", amount=rest, invoice=inv.invoice_no,
                                label=f"Apply {rs(use)} to {inv.invoice_no} and refund the other {rs(rest)}"))
                out.append(dict(code="apply_hold", amount=rest, invoice=inv.invoice_no,
                                label=f"Apply {rs(use)} to {inv.invoice_no} and keep {rs(rest)} for their next invoice"))
            else:
                out.append(dict(code="apply", amount=0.0, invoice=inv.invoice_no,
                                label=f"Apply {rs(use)} to {inv.invoice_no}"))
        out.append(dict(code="refund", amount=held, invoice="", label=f"Refund all {rs(held)} to {who}"))
        out.append(dict(code="hold", amount=0.0, invoice="", label=f"Keep the {rs(held)} for their next invoice"))
    if left > TOL:
        inv = (str(r.invoices).split(",")[0].strip() if r.invoices else "")
        out.append(dict(code="waive", amount=left, invoice=inv,
                        label=f"Waive the {rs(left)} with a credit note on {inv}"))
        out.append(dict(code="recover", amount=left, invoice=inv,
                        label=f"Ask {who} for the {rs(left)}; it stays open on {inv}"))
    if r.allocated and held <= TOL and left <= TOL:
        out.append(dict(code="confirm", amount=0.0, invoice="", label=f"Confirmed with {who}: the match shown is right"))
    out.append(dict(code="other", amount=0.0, invoice="", label="Something else (say what in the evidence)"))
    return out


def latest(log: pd.DataFrame | None) -> dict[str, dict]:
    """The decision in force for each credit: its last row, unless that row reopens it."""
    if log is None or not len(log):
        return {}
    out = {}
    for row in log.fillna("").to_dict("records"):
        ref = str(row.get("ref", "")).strip()
        if not ref:
            continue
        if str(row.get("decision", "")).strip() == "reopen":
            out.pop(ref, None)
        else:
            out[ref] = row
    return out


def _amount(x) -> float:
    try:
        return round(float(str(x).replace(",", "").replace("₹", "").strip() or 0), 2)
    except ValueError:
        return 0.0


def _when(row: dict) -> str:
    try:
        return f"{datetime.fromisoformat(str(row.get('recorded_at'))):%d %b}"
    except ValueError:
        return str(row.get("recorded_at", ""))[:10]


def _refund_paid(bank: pd.DataFrame, name: str, amount: float, since: date):
    """The bank debit that pays this refund: the customer's name in the narration and the same amount."""
    words = [w for w in re.findall(r"[A-Z0-9]+", str(name).upper()) if len(w) >= 3 and w not in GENERIC]
    if not words or bank is None or not len(bank):
        return None
    d = bank[(bank.debit - amount).abs() <= TOL]
    d = d[d.date >= since] if since else d
    hit = d[d.narration.str.upper().map(lambda n: words[0] in n)]
    return hit.iloc[0] if len(hit) else None


def apply(res, inputs, log: pd.DataFrame | None) -> list[dict]:
    """Apply each decision in force to the match result, in place. Returns the follow-ups, one per decision:
    dict(ref, customer, label, decided_by, when, evidence, effect, refund, refund_paid)."""
    done = []
    m = res.matches
    for ref, d in latest(log).items():
        hit = m.index[m.ref == ref]
        if not len(hit):
            inputs.issues.append(dict(area="Receivables", item=ref, severity="Medium",
                                      issue=f"A decision is recorded for {ref}, which isn't in the bank statements.",
                                      impact="Ignored.", action="Check the reference in the decisions log."))
            continue
        i = hit[0]
        r = m.loc[i]
        if r.status != REVIEW:
            continue  # the rules already settle it (e.g. new files explain it): the decision isn't needed
        code, amount, inv_no = str(d.get("decision", "")), _amount(d.get("amount")), str(d.get("invoice", "")).strip()
        who, when, why = str(d.get("decided_by", "")).strip(), _when(d), str(d.get("evidence", "")).strip()
        label = str(d.get("label", "")).strip() or code
        held = _held(res, ref)
        effect, refund = "", 0.0
        if code in ("apply", "apply_refund", "apply_hold"):
            inv = res.ledger.get(inv_no)
            if inv is None or inv.cust != r.customer_code or held <= TOL:
                inputs.issues.append(dict(area="Receivables", item=ref, severity="Medium",
                                          issue=f"The decision on {ref} applies it to {inv_no or 'an invoice'}, which "
                                                f"isn't open for {r.customer}.", impact="Not applied.",
                                          action="Record the decision again with an open invoice."))
                continue
            use = round(min(held, inv.open), 2)
            inv.receipts += use
            inv.events.append((ref, use))
            _take(res, ref, use)
            m.at[i, "allocated"] = "; ".join(x for x in (r.allocated, f"{inv_no}: {use:,.2f}") if x)
            m.at[i, "invoices"] = inv_no
            effect = f"{inv_no} is settled by {rs(use)} of it, so its reminders stop."
            if code == "apply_refund":
                refund = round(held - use, 2)
            elif code == "apply_hold":
                effect += f" {rs(held - use)} stays on their account."
        elif code == "refund":
            refund = min(amount or held, held)
        elif code == "hold":
            effect = f"{rs(held)} stays on their account for the next invoice."
        elif code == "waive":
            inv = res.ledger.get(inv_no)
            left = float(r.left_open or 0)
            if inv is not None and left > TOL:
                inv.credit_notes += left
                m.at[i, "adjustment"], m.at[i, "adjustment_amount"], m.at[i, "left_open"] = "Waived (credit note)", left, 0.0
                effect = f"{inv_no} is closed; raise a {rs(left)} credit note for it in Tally."
        elif code == "recover":
            effect = f"{rs(float(r.left_open or 0))} stays open on {inv_no or 'the invoice'}, and its reminders continue."
        elif code == "confirm":
            for n in [x.split(":")[0].strip() for x in str(r.allocated).split(";") if x.strip()]:
                if n in res.ledger:
                    res.ledger[n].provisional = 0.0
            effect = "The match stands."
        else:
            effect = "Recorded; nothing in the numbers changes."
        paid = None
        if refund > TOL:
            paid = _refund_paid(inputs.bank, r.customer or "", refund, r.date)
            if paid is not None:
                _take(res, ref, refund)
                effect = (effect + " " if effect else "") + f"Refund of {rs(refund)} paid ({paid.ref}, {paid.date:%d %b})."
            else:
                effect = (effect + " " if effect else "") + (f"Refund of {rs(refund)} is in the payment run's cash plan, "
                                                            "to the account the money came from; waiting for the bank.")
        m.at[i, "status"] = MATCHED_ADJ
        m.at[i, "reason"] = f"Decided by {who or 'a person'} on {when}: {label}. {r.reason}"
        m.at[i, "action"] = effect or r.action
        done.append(dict(ref=ref, customer=r.customer, label=label, decided_by=who, when=when, evidence=why,
                         effect=effect, refund=refund, refund_paid=paid is not None,
                         refund_ref=(paid.ref if paid is not None else "")))
    return done


def _take(res, ref: str, amount: float) -> None:
    """Reduce what's held on account for this credit by `amount` (applied to an invoice, or refunded)."""
    for a in res.on_account:
        if a["ref"] == ref and amount > TOL:
            use = min(a["amount"], amount)
            a["amount"] = round(a["amount"] - use, 2)
            amount = round(amount - use, 2)
    res.on_account[:] = [a for a in res.on_account if a["amount"] > TOL]


def refund_outflows(followups: list[dict], run_date) -> pd.DataFrame:
    """Refunds decided but not yet seen leaving the bank, as debits expected before the payment run."""
    rows = [dict(date=f"{run_date:%Y-%m-%d}", description=f"Refund to {f['customer']} ({f['ref']})",
                 amount=f"{f['refund']:.2f}",
                 basis=f"Decided by {f['decided_by'] or 'a person'} on {f['when']}"
                       + (f"; evidence: {f['evidence']}" if f["evidence"] else ""))
            for f in followups if f["refund"] > TOL and not f["refund_paid"]]
    return pd.DataFrame(rows, columns=["date", "description", "amount", "basis"])


def new_row(ref: str, option: dict, decided_by: str, evidence: str, recorded_by: str) -> dict:
    return dict(recorded_at=datetime.now().isoformat(timespec="seconds"), ref=ref, decision=option["code"],
                label=option["label"], amount=f"{option['amount']:.2f}", invoice=option["invoice"],
                decided_by=decided_by.strip(), evidence=evidence.strip(), recorded_by=recorded_by)
