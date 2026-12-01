"""Match every bank credit to invoices, deterministically.

Principle: AUTO only when the payer, the invoice and the amount all agree, or when the difference is
explained by a fixed rule (TDS u/s 194Q, an approved credit note, an early-payment discount earned
inside its window). Anything else goes to a person, with the reason and a suggested match.
Suggested matches are applied provisionally so the ageing is a best estimate, and are flagged.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

import pandas as pd

from .parties import Customer, CustomerBook
from .text import cheque_no, invoice_refs

MATCHED = "Matched"
MATCHED_ADJ = "Matched - difference explained"
REVIEW = "Needs a person"
NOT_AR = "Not a customer receipt"
BOUNCED = "Bounced - reversed"

TOL = 1.0  # rupee tolerance for rounding

NON_AR_RULES = [  # order matters: 'INTEREST ON SWEEP FD' is interest, not a transfer
    (r"\bINT(?:EREST)? CR\b|INTEREST ON", "Bank interest"),
    (r"GST REFUND|PAO CBIC|INCOME TAX REFUND|\bITD\b", "Tax refund from government"),
    (r"\bSWEEP\b|TRF (?:FROM|TO) (?:NORTHSTAR|COASTAL)", "Internal transfer between our own accounts"),
]


@dataclass
class InvoiceState:
    invoice_no: str
    date: object
    cust: str
    total: float
    taxable: float
    source: str
    total_stated: float = 0.0
    credit_notes: float = 0.0
    receipts: float = 0.0
    tds: float = 0.0
    discount: float = 0.0
    disputed: float = 0.0
    provisional: float = 0.0
    events: list = field(default_factory=list)

    @property
    def open(self) -> float:
        return round(self.total - self.credit_notes - self.receipts - self.tds - self.discount, 2)


@dataclass
class Result:
    matches: pd.DataFrame
    ledger: dict
    on_account: list  # unapplied receipts: dict(cust, ref, date, amount, reason)
    book: CustomerBook


def _post_action(invs) -> str:
    branch = [i.invoice_no for i in invs if "branch" in i.source.lower()]
    return (f"Enter {', '.join(branch)} in Tally first (branch invoice), then post the receipt." if branch
            else "None. Ready to post.")


def _own_account_numbers(bank: pd.DataFrame) -> set:
    """Account numbers we transfer our own money to (transfer debits only). A customer's narration often carries
    the customer's own account number, so credit lines are never used here."""
    nums = set()
    for r in bank[bank.debit > 0].itertuples():
        u = r.narration.upper()
        if re.search(r"SWEEP|\bTRF\b|TRANSFER", u):
            nums.update(re.findall(r"A/C\s*(\d{9,})", u))
    return nums


def _subset_match(cands: list[InvoiceState], amount: float, max_n: int = 4):
    """Unique combination of open invoices whose open amounts sum to the receipt."""
    found = []
    for n in range(2, min(max_n, len(cands)) + 1):
        for combo in itertools.combinations(cands, n):
            if abs(sum(i.open for i in combo) - amount) <= TOL:
                found.append(combo)
    return found[0] if len(found) == 1 else None


def _explain_short(invs: list[InvoiceState], short: float, rdate, cust: Customer | None, cns: pd.DataFrame):
    """Why is the receipt `short` rupees less than the open amount? -> (kind, amount, text)."""
    taxable = sum(i.taxable for i in invs)
    if cust and cust.tds_194q and abs(short - round(0.001 * taxable)) <= TOL:
        return "TDS", short, f"TDS u/s 194Q of Rs {short:,.0f} (0.1% of taxable Rs {taxable:,.0f}), claim it via Form 26AS"
    if cust and cust.discount_pct and len(invs) == 1:
        inv = invs[0]
        for base, label in ((inv.total, "invoice value"), (inv.taxable, "taxable value")):
            d = round(base * cust.discount_pct / 100)
            if abs(short - d) <= TOL:
                days = (rdate - inv.date).days
                if days <= cust.discount_days:
                    return "DISCOUNT", short, (f"early-payment discount {cust.discount_pct:g}% of {label} earned "
                                               f"(paid on day {days}, window {cust.discount_days} days)")
                return "UNEARNED", short, (f"customer took the {cust.discount_pct:g}% early-payment discount "
                                           f"(Rs {short:,.0f}) but paid on day {days}; the window is {cust.discount_days} days")
    for inv in invs:
        hit = cns[(cns.invoice_no == inv.invoice_no) & (~cns.approved) & ((cns.amount - short).abs() <= TOL)]
        if len(hit):
            cn = hit.iloc[0]
            return "UNAPPROVED_CN", short, (f"short-paid Rs {short:,.0f}, the exact amount of {cn.cn_no} "
                                            f"('{cn.reason}'), which nobody has approved")
    return "PARTIAL", short, f"part payment; Rs {short:,.0f} still open"


def run(inputs, book: CustomerBook, as_of) -> Result:
    inv_df = inputs.invoices.copy()
    ledger: dict[str, InvoiceState] = {}
    for r in inv_df.itertuples():
        c = book.resolve_invoice_party(r.party_name, r.gstin, r.extraction, r.invoice_no)
        ledger[r.invoice_no] = InvoiceState(r.invoice_no, r.date, c.code, r.total, r.taxable, r.source, r.total_stated)

    cns = inputs.credit_notes
    bank = inputs.bank[inputs.bank.date <= as_of].copy()
    own = _own_account_numbers(bank)

    # Bounced cheques: a cheque credit later reversed by a CHQ RTN debit for the same cheque and amount.
    bounced = {}
    for r in bank[bank.debit > 0].itertuples():
        if "RTN" in r.narration.upper() or "RETURN" in r.narration.upper():
            cq = cheque_no(r.narration)
            orig = bank[(bank.credit > 0) & (bank.date <= r.date) & ((bank.credit - r.debit).abs() <= TOL)
                        & bank.narration.map(lambda n: cheque_no(n) == cq and "REPAY" not in n.upper())]
            if cq and len(orig):
                bounced[orig.iloc[-1].ref] = r

    events = [("CN", cn.date, cn) for cn in cns[cns.approved].itertuples() if pd.isna(cn.date) or cn.date <= as_of]
    events += [("BANK", b.date, b) for b in bank[bank.credit > 0].itertuples()]
    events.sort(key=lambda e: (e[1], 0 if e[0] == "CN" else 1))

    rows, on_account = [], []

    def open_for(cust, upto):
        return sorted([i for i in ledger.values() if i.cust == cust and i.open > TOL and i.date <= upto],
                      key=lambda i: i.date)

    def apply(invs, amount, ref, provisional=False):
        """Allocate `amount` oldest-first across invoices; returns allocations and leftover."""
        allocs, left = [], amount
        for i in sorted(invs, key=lambda i: i.date):
            take = min(left, i.open)
            if take > 0:
                i.receipts += take
                if provisional:
                    i.provisional += take
                i.events.append((ref, take))
                allocs.append((i.invoice_no, take))
                left = round(left - take, 2)
        return allocs, left

    for kind, _, ev in events:
        if kind == "CN":
            inv = ledger.get(ev.invoice_no)
            if inv is not None:
                inv.credit_notes += ev.amount
                inv.events.append((ev.cn_no, ev.amount))
            continue

        b = ev
        narr = b.narration
        base = dict(bank=b.bank, date=b.date, ref=b.ref, narration=narr, amount=b.credit, file=b.file, customer_code="",
                    customer="", invoices="", allocated="", adjustment="", adjustment_amount=0.0,
                    left_open=0.0, status="", confidence="", reason="", action="")

        # 1. Not money from a customer
        u = narr.upper()
        rule = next((txt for pat, txt in NON_AR_RULES if re.search(pat, u)), None)
        if rule is None and any(n in u for n in own):
            rule = "Internal transfer between our own accounts"
        if rule:
            mirror = ""
            if rule.startswith("Internal"):
                m = inputs.bank[(inputs.bank.debit > 0) & ((inputs.bank.debit - b.credit).abs() <= TOL)
                                & (inputs.bank.date == b.date) & (inputs.bank.bank != b.bank)]
                mirror = f"; mirrors {m.iloc[0].bank} {m.iloc[0].ref}" if len(m) else ""
            rows.append({**base, "status": NOT_AR, "confidence": "High", "reason": rule + mirror,
                         "action": "Post to the right ledger (not receivables)."})
            continue

        # 2. Bounced cheque
        if b.ref in bounced:
            rt = bounced[b.ref]
            later = bank[(bank.credit > 0) & (bank.date >= rt.date) & bank.narration.str.contains(cheque_no(narr) or "#none#")
                         & bank.narration.str.upper().str.contains("REPAY")]
            fix = f" Made good on {later.iloc[0].date:%d %b} by {later.iloc[0].ref}." if len(later) else " Not yet made good."
            hits = book.identify(narr)
            rows.append({**base, "customer_code": hits[0][0].code if hits else "", "customer": hits[0][0].name if hits else "",
                         "status": BOUNCED, "confidence": "High",
                         "reason": f"Cheque {cheque_no(narr)} returned unpaid on {rt.date:%d %b} ({rt.ref}: '{rt.narration}').{fix}",
                         "action": "Not a collection. Recover bounce charges if policy allows; no more cheques from this customer."})
            continue

        # 3. Who paid, and for what?
        refs = invoice_refs(narr)
        known = [ledger[r] for r in refs if r in ledger]
        unknown_refs = [r for r in refs if r not in ledger]
        name_hits = book.identify(narr)
        contact_hits = book.identify_contact(narr) if not name_hits else []
        party, how, weak = None, "", False
        if name_hits:
            party, how = name_hits[0][0], name_hits[0][2]
        elif known and len({i.cust for i in known}) == 1:
            party, how = book.get(known[0].cust), "invoice reference"
        elif len(contact_hits) == 1:
            party, how, weak = contact_hits[0][0], contact_hits[0][1], True

        if party is None:
            rows.append({**base, "status": REVIEW, "confidence": "Low",
                         "reason": "Payer not identified from the narration and no usable invoice reference.",
                         "action": "Ask the bank or sales who paid; held as unidentified receipt."})
            on_account.append(dict(cust="UNIDENTIFIED", ref=b.ref, date=b.date, amount=b.credit, reason="unidentified"))
            continue

        base.update(customer_code=party.code, customer=party.name)
        note_how = f"Payer identified by {how}."

        def done(status, conf, reason, action, allocs, adj="", adj_amt=0.0, left=0.0, inv_override=None):
            rows.append({**base, "status": status, "confidence": conf, "reason": reason, "action": action,
                         "invoices": ", ".join(inv_override or [a[0] for a in allocs]),
                         "allocated": "; ".join(f"{n}: {a:,.2f}" for n, a in allocs),
                         "adjustment": adj, "adjustment_amount": adj_amt, "left_open": left})

        conflict = [i for i in known if i.cust != party.code]
        if conflict:
            # Narration cites someone else's invoice. Look for this payer's own invoice for the amount.
            other = book.get(conflict[0].cust).name
            cands = open_for(party.code, b.date)
            exact = [i for i in cands if abs(i.open - b.credit) <= TOL]
            if len(exact) == 1:
                allocs, _ = apply(exact, b.credit, b.ref, provisional=True)
                done(REVIEW, "Medium",
                     f"Narration cites {conflict[0].invoice_no}, which is {other}'s invoice (Rs {conflict[0].total:,.0f}). "
                     f"The payer is {party.name}, and the amount equals their {exact[0].invoice_no} exactly. "
                     f"Applied to {exact[0].invoice_no} provisionally.",
                     f"Confirm with {party.name}; do NOT apply to {other}.", allocs)
            else:
                on_account.append(dict(cust=party.code, ref=b.ref, date=b.date, amount=b.credit, reason="reference conflict"))
                done(REVIEW, "Low", f"Narration cites {conflict[0].invoice_no} ({other}) but the payer is {party.name}.",
                     "Confirm which invoice this pays.", [])
            continue

        if known:
            open_total = round(sum(i.open for i in known), 2)
            names = ", ".join(i.invoice_no for i in known)
            if open_total <= TOL:
                on_account.append(dict(cust=party.code, ref=b.ref, date=b.date, amount=b.credit,
                                       reason=f"{names} already settled"))
                paid_by = [r for i in known for r, _ in i.events]
                done(REVIEW, "High",
                     f"{names} was already fully settled (by {', '.join(paid_by)}). This looks like a duplicate payment "
                     f"of Rs {b.credit:,.0f}.",
                     f"Refund {party.name} or apply to their next invoice; held as a credit on their account.", [],
                     inv_override=[i.invoice_no for i in known])
                continue
            if abs(b.credit - open_total) <= TOL:
                allocs, _ = apply(known, b.credit, b.ref, provisional=weak)
                extra = ""
                cn_used = [e for i in known for e in i.events if str(e[0]).startswith("CN")]
                if cn_used:
                    extra = " After approved " + ", ".join(f"{c} (Rs {a:,.0f})" for c, a in cn_used) + "."
                part = [i for i in known if i.provisional]
                if part:
                    extra += " Includes earlier part-payment(s) still awaiting confirmation."
                status = MATCHED_ADJ if cn_used else MATCHED
                miscast = [i for i in known if abs(i.total_stated - i.total) > TOL]
                if miscast:
                    m = miscast[0]
                    done(REVIEW, "High",
                         f"Cites {names}; pays Rs {b.credit:,.2f}, which is the correct total (taxable + tax). The invoice "
                         f"document says Rs {m.total_stated:,.2f}, a casting error of Rs {m.total_stated - m.total:,.0f}. {note_how}",
                         f"Branch to issue a corrected {m.invoice_no}; once corrected, this receipt settles it in full.", allocs)
                    continue
                done(REVIEW if weak else status, "Medium" if weak else "High",
                     f"Cites {names}; amount equals the open balance.{extra} {note_how}",
                     "Confirm payer." if weak else _post_action(known), allocs,
                     adj="Approved credit note" if cn_used else "", adj_amt=sum(a for _, a in cn_used))
                continue
            if b.credit < open_total:
                kind, short, why = _explain_short(known, round(open_total - b.credit, 2), b.date, party, cns)
                allocs, _ = apply(known, b.credit, b.ref)
                if kind in ("TDS", "DISCOUNT"):
                    tgt = known[0]
                    if kind == "TDS":
                        tgt.tds += short
                    else:
                        tgt.discount += short
                    done(MATCHED_ADJ, "High", f"Cites {names}; short by Rs {short:,.0f}: {why}. {note_how}",
                         "Raise the discount credit note in Tally (listed on the Post to Tally tab)." if kind == "DISCOUNT" else "Track the TDS certificate.",
                         allocs, adj="TDS 194Q" if kind == "TDS" else "Early-payment discount", adj_amt=short)
                elif kind == "UNEARNED":
                    done(REVIEW, "High", f"Cites {names}; {why}. Rs {short:,.0f} left open. {note_how}",
                         f"Decide: waive (credit note) or recover Rs {short:,.0f} from {party.name}.", allocs,
                         adj="Unearned discount", adj_amt=short, left=short)
                elif kind == "UNAPPROVED_CN":
                    for i in known:
                        i.disputed += short
                    done(REVIEW, "High", f"Cites {names}; {why}. Treated as disputed and still owed. {note_how}",
                         "Check the GRN; then approve the credit note or chase the customer.", allocs,
                         adj="Deduction against unapproved credit note", adj_amt=short, left=short)
                else:  # nothing explains the difference, so a person decides (never auto-matched)
                    done(REVIEW, "Medium", f"Cites {names}; {why}. Nothing explains the difference (no TDS, "
                         f"discount or approved credit note). {note_how}",
                         f"Ask {party.name} why it paid Rs {short:,.0f} less; the balance stays open.", allocs, left=short)
                continue
            # paid more than open
            allocs, left = apply(known, b.credit, b.ref)
            on_account.append(dict(cust=party.code, ref=b.ref, date=b.date, amount=left, reason="overpayment"))
            done(REVIEW, "High", f"Cites {names}; paid Rs {left:,.0f} more than the open balance. {note_how}",
                 "Refund or hold against the next invoice.", allocs)
            continue

        # 4. No usable reference: match on amount within the payer's open invoices.
        cands = open_for(party.code, b.date)
        ref_note = f" Narration cites {', '.join(unknown_refs)}, which isn't in the books." if unknown_refs else ""
        exact = [i for i in cands if abs(i.open - b.credit) <= TOL]
        combo = None if exact else _subset_match(cands, b.credit)
        if len(exact) == 1 or combo:
            target = exact if len(exact) == 1 else list(combo)
            allocs, _ = apply(target, b.credit, b.ref, provisional=weak or bool(unknown_refs))
            what = (f"amount equals {target[0].invoice_no}, the only open invoice of that value" if len(target) == 1
                    else f"amount equals {' + '.join(i.invoice_no for i in target)} together, the only combination that fits")
            if weak or unknown_refs:
                done(REVIEW, "Medium", f"No invoice reference; {what}. {note_how}{ref_note}", "Confirm payer.", allocs)
            else:
                done(MATCHED, "High", f"No invoice reference; {what}. {note_how}", _post_action(target), allocs)
            continue
        if cands:
            allocs, excess = apply(cands[:1], b.credit, b.ref, provisional=True)
            left = round(cands[0].open, 2)
            if excess > TOL:
                on_account.append(dict(cust=party.code, ref=b.ref, date=b.date, amount=excess, reason="excess over oldest invoice"))
                ref_note += f" Rs {excess:,.0f} more than that invoice; held on account."
            done(REVIEW, "Medium" if weak else "Low",
                 f"No invoice reference and the amount fits no open invoice. Applied to the oldest, "
                 f"{cands[0].invoice_no} (Rs {cands[0].total:,.0f}), as a part payment. Rs {left:,.0f} left open. {note_how}{ref_note}",
                 f"Confirm with {party.name} which invoice this pays.", allocs, left=left)
            continue
        on_account.append(dict(cust=party.code, ref=b.ref, date=b.date, amount=b.credit, reason="no open invoice"))
        done(REVIEW, "Low", f"{party.name} has no open invoice this could pay.{ref_note} {note_how}",
             "Find the invoice (not yet in the books?) or refund.", [])

    matches = pd.DataFrame(rows)
    # A later receipt that closes an invoice confirms the earlier provisional part-payment.
    for idx, r in matches.iterrows():
        if r.status == REVIEW and r.invoices and "part payment" in r.reason:
            inv = ledger.get(r.invoices.split(",")[0].strip())
            if inv is not None and inv.open <= TOL:
                closers = [ref for ref, _ in inv.events if ref != r.ref]
                matches.at[idx, "reason"] += f" Supported by {', '.join(closers)}, which settles the balance."
                matches.at[idx, "left_open"] = 0.0
    return Result(matches=matches, ledger=ledger, on_account=on_account, book=book)
