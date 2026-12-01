"""Friday payment-run PROPOSAL. It never pays anyone: it lists what to release, what to hold and why.

Rules, in order:
  1. Only approved bills. 2. Never pay the same invoice twice (duplicates, or already in the bank statement).
  3. Hold any vendor whose bank details changed recently, until verified by call-back.
  4. Pay only for goods received (GRN). 5. Take an early-payment discount while its window is open.
  6. Otherwise pay on the due date, never after it. MSME (micro/small) terms are capped at 45 days by law.
  7. Keep the Northstar balance above the floor; defer the lowest-priority payment if it would breach.
"""
from __future__ import annotations

import re
from datetime import timedelta

import pandas as pd

from .text import amt, name_tokens, norm_text, to_date, tokens_cover


def _domain(s: str) -> str:
    m = re.search(r"@([A-Za-z0-9.\-]+)", s or "")
    return m.group(1).lower() if m else ""


def _fridays_until(run_date, due):
    """Last Friday payment run on or before the due date (runs are weekly from run_date)."""
    d = run_date
    while d + timedelta(days=7) <= due:
        d += timedelta(days=7)
    return d


def payment_run(inputs, vend_ov: pd.DataFrame, outflows: pd.DataFrame, settings: dict,
                verifs: pd.DataFrame | None = None):
    run_date, as_of, floor, msme_max = settings["run_date"], settings["as_of"], settings["cash_floor"], settings["msme_max"]
    vendors = inputs.vendors.set_index("code")
    ov = vend_ov.set_index("vendor_code") if len(vend_ov) else pd.DataFrame()
    bank = inputs.bank
    debits = bank[bank.debit > 0]
    verifs = verifs if verifs is not None and len(verifs) else pd.DataFrame(columns=["vendor_code"])
    seen: dict = {}
    rows = []

    for b in inputs.bills.sort_values("bill_no").itertuples():
        v = vendors.loc[b.vendor_code]
        msme_raw = ov.loc[b.vendor_code, "msme"] if b.vendor_code in ov.index else v.msme
        msme = str(msme_raw).lower().startswith("yes")
        msme_cat = (ov.loc[b.vendor_code, "msme_category"] if b.vendor_code in ov.index else
                    (re.search(r"\((.+)\)", v.msme).group(1) if "(" in str(v.msme) else ""))
        terms = int(float(v.terms or 0))
        eff = min(terms, msme_max) if msme else terms
        due = b.bill_date + timedelta(days=eff)
        r = dict(bill_no=b.bill_no, vendor_code=b.vendor_code, vendor=v["name"], vendor_invoice=b.vendor_invoice,
                 bill_date=b.bill_date, msme=("Yes" + (f" ({msme_cat})" if msme_cat else "")) if msme else "No",
                 terms_days=eff, due_date=due, bill_amount=b.amount, discount=0.0, pay_amount=0.0, held_amount=0.0,
                 action="", pay_by=None, priority=9, reason="", checks="", pay_to=f"a/c ending {v.bank_last4}")
        checks = []

        # 1. approval
        if not b.approved_by:
            r.update(action="Exclude", reason=f"Not approved (no name in Approved By). Due {due:%d %b}; get approval first.")
            rows.append(r)
            continue
        checks.append(f"approved by {b.approved_by}")

        # 2a. duplicate bill
        key = (b.vendor_code, norm_text(b.vendor_invoice), round(b.amount, 2))
        if key in seen:
            r.update(action="Exclude", reason=f"Duplicate of {seen[key]}: same vendor invoice {b.vendor_invoice}, same amount. Pay once.")
            rows.append(r)
            continue
        seen[key] = b.bill_no

        # 2b. already paid per bank statement
        vtoks = name_tokens(v["name"])
        refs = {norm_text(b.vendor_invoice).replace(" ", ""), re.sub(r"\D", "", b.po_no or "") or "#"}
        paid = debits[(debits.debit - b.amount).abs() <= 1]
        paid = paid[paid.narration.apply(lambda n: tokens_cover(vtoks, name_tokens(n)) >= 0.99).astype(bool)]
        hit = paid[paid.narration.apply(lambda n: any(x and x in norm_text(n).replace(" ", "") for x in refs)).astype(bool)]
        if len(hit):
            h = hit.iloc[0]
            r.update(action="Exclude", reason=f"Already paid on {h.date:%d %b} ({h.bank} {h.ref}: '{h.narration}'). "
                                              f"Close the bill in the books.")
            rows.append(r)
            continue
        if len(paid):
            checks.append(f"WARNING: a payment of the same amount went to this vendor on {paid.iloc[0].date:%d %b} without a reference")

        # 3. bank detail change: hold until someone confirms the account by calling a number already on file
        changed = to_date(v.bank_changed_on) if v.bank_changed_on else None
        hold_reason = None
        if changed and (run_date - changed).days <= 90:
            via = v.change_via or ""
            d_req, d_master = _domain(via), _domain(v.email)
            old4 = (re.search(r"ending\s*(\d{4})", via) or [None, None])[1]
            ver = verifs[verifs.vendor_code == b.vendor_code]
            complete = [vr for _, vr in ver.iterrows()
                        if re.fullmatch(r"\d{4}", re.sub(r"\D", "", str(vr.get("account_last4", ""))))
                        and all(str(vr.get(k, "")).strip() for k in ("verified_by", "verified_on", "method"))]
            if len(ver) and not complete:
                checks.append("a verification row exists but is incomplete (needs the last 4 digits, who, when and how): "
                              "ignored, the hold stays")
            if complete:
                vr = complete[-1]
                acct = re.sub(r"\D", "", str(vr.account_last4))
                r["pay_to"] = f"a/c ending {acct} (verified {vr.verified_on} by {vr.verified_by})"
                if acct == str(v.bank_last4):
                    checks.append(f"bank change verified: {vr.method}")
                else:
                    checks.append(f"call-back confirmed a/c {acct}, NOT the master's new {v.bank_last4}: pay {acct}, "
                                  f"correct the vendor master, report the change request as attempted fraud")
            elif d_req and d_master and d_req != d_master:
                r["pay_to"] = f"VERIFY FIRST: old a/c {old4 or '?'} or new {v.bank_last4}? Never the new one on the email's word"
                hold_reason = (f"Bank account changed on {changed:%d %b} at the request of an email from {d_req}. The vendor's "
                               f"real domain is {d_master}: a lookalike, which is the classic invoice-fraud pattern. Do not pay "
                               f"the new account (ending {v.bank_last4}), even if asked to. A call from the vendor about the "
                               f"debt isn't verification. Call them on a number already on file, confirm the account number, "
                               f"record it in vendor_bank_verifications, then release.")
            else:
                r["pay_to"] = f"VERIFY FIRST: a/c ending {v.bank_last4} (changed {changed:%d %b})"
                hold_reason = f"Bank account changed on {changed:%d %b}; confirm by call-back before paying."

        # 4. goods received
        amount = b.amount
        m = re.search(r"(\d+)\s*of\s*(\d+)", b.grn_note or "")
        if m:
            got, ordered = int(m.group(1)), int(m.group(2))
            if got < ordered:
                amount = round(b.amount * got / ordered, 2)
                r["held_amount"] = round(b.amount - amount, 2)
                checks.append(f"GRN: {got} of {ordered} received; paying Rs {amount:,.0f}, holding Rs {r['held_amount']:,.0f} "
                              f"until the balance arrives or a debit note is raised")

        # 5. discount
        disc_txt = v.discount or ""
        dm = re.search(r"(\d+(?:\.\d+)?)\s*%.*?(\d+)\s*days", disc_txt)
        disc_open, disc_early = False, None
        if dm:
            pct, ddays = float(dm.group(1)), int(dm.group(2))
            deadline = b.bill_date + timedelta(days=ddays)
            if as_of <= deadline < run_date:  # window closes before Friday: pay early rather than lose it
                disc_early = deadline
            if run_date <= deadline or disc_early:
                disc_open = True
                r["discount"] = round(amount * pct / 100, 2)
                checks.append(f"{pct:g}% discount if paid by {deadline:%d %b}: saves Rs {r['discount']:,.0f} "
                              f"(about {pct / (100 - pct) * 365 / max((due - run_date).days, 1) * 100:.0f}% a year)")
            else:
                checks.append(f"discount window closed on {deadline:%d %b}")
        pay_amt = round(amount - r["discount"], 2)

        # 6. timing
        if due <= as_of:
            when, pri = f"OVERDUE since {due:%d %b}. Pay now; don't wait for Friday.", 1 if msme else 2
            pay_by = run_date
        elif due < run_date:
            when, pri = f"Due {due:%d %b}, before Friday. Release by {due:%d %b} or it's late.", 1 if msme else 2
            pay_by = due
        elif disc_early:
            when, pri, pay_by = (f"Release by {disc_early:%d %b}, before Friday: the discount window closes then.", 2,
                                 disc_early)
        elif disc_open:
            when, pri, pay_by = "Pay in this run to take the discount.", 3, run_date
        elif due < run_date + timedelta(days=7):
            when, pri, pay_by = f"Due {due:%d %b}, before next week's run.", 4, run_date
        else:
            when, pri = None, 9
            pay_by = _fridays_until(run_date, due)
        if msme and terms > msme_max:
            checks.append(f"MSME: agreed {terms} days capped to {msme_max} (MSMED Act s.15)")

        if hold_reason:
            urgent = pri <= 4
            r.update(action="Pay after call-back" if urgent else "Hold", pay_amount=pay_amt, pay_by=pay_by, priority=pri,
                     reason=(f"{when} " if urgent else "") + hold_reason + ("" if urgent else f" Due {due:%d %b}."))
        elif when is None:
            r.update(action="Schedule", pay_amount=pay_amt, pay_by=pay_by, priority=pri,
                     reason=f"Not due until {due:%d %b}. Paid in the {pay_by:%d %b} run, on time. "
                            f"Stretching past the due date would be paying late.")
        else:
            r.update(action="Pay", pay_amount=pay_amt, pay_by=pay_by, priority=pri, reason=when)
        r["checks"] = "; ".join(checks)
        rows.append(r)

    df = pd.DataFrame(rows)

    # 7. cash floor on Northstar
    ns = bank[(bank.bank == "Northstar") & bank.balance.notna()]
    opening = float(ns.iloc[-1].balance) if len(ns) else 0.0
    opening_date = ns.iloc[-1].date if len(ns) else as_of
    exp = outflows.copy()
    exp_total, exp_items = 0.0, []
    if len(exp):  # debits listed in expected_outflows.csv or the Files & settings tab, each with the basis it was taken from
        exp["date"] = exp["date"].map(lambda d: to_date(d) if str(d).strip() else None)
        exp["amount"] = exp["amount"].map(lambda x: amt(x) if str(x).strip() else 0.0)  # "38,210" and "₹38,210" both work
        exp = exp[exp.date.notna() & (exp.amount > 0)]
        due = exp[(exp.date > opening_date) & (exp.date <= run_date)]
        exp_total = due.amount.sum()
        exp_items = [dict(date=r.date, description=str(getattr(r, "description", "") or "Other debit").strip(),
                          amount=float(r.amount), basis=str(getattr(r, "basis", "") or "").strip())
                     for r in due.itertuples()]
    sweep = min(float(settings.get("sweep", 0) or 0), float(bank[bank.bank == "Coastal"].iloc[-1].balance)
                if (bank.bank == "Coastal").any() else 0.0)
    bal = opening - exp_total + sweep
    df["northstar_after"] = None
    for idx in df[df.action == "Pay"].sort_values(["priority", "due_date"]).index:
        amt_ = df.at[idx, "pay_amount"]
        if bal - amt_ >= floor:
            bal -= amt_
            df.at[idx, "northstar_after"] = round(bal, 2)
        else:
            df.at[idx, "action"] = "Defer (cash floor)"
            df.at[idx, "reason"] += f" Deferred: paying would take Northstar below Rs {floor:,.0f}."
    hold_due_now = df[df.action == "Pay after call-back"].pay_amount.sum()
    coastal = bank[bank.bank == "Coastal"]
    cash = dict(
        opening=opening, opening_date=opening_date, expected_outflows=exp_total, expected_items=exp_items, sweep=sweep,
        pay_total=df[df.action == "Pay"].pay_amount.sum(),
        discount_total=df[df.action == "Pay"].discount.sum(), closing=bal, floor=floor, headroom=bal - floor,
        holds_due_now=hold_due_now, closing_if_holds_released=bal - hold_due_now,
        coastal_balance=(float(coastal.iloc[-1].balance) if len(coastal) else 0.0) - sweep,
    )
    deferred = df[df.action == "Defer (cash floor)"].pay_amount.sum()
    cash["deferred_total"] = deferred
    # short of the floor if the call-back bills are paid, or by what the deferred bills need beyond the headroom
    shortfall = max(floor - cash["closing_if_holds_released"], (deferred - (bal - floor)) if deferred else 0.0)
    cash["sweep_needed"] = max(0.0, shortfall)
    # suggestion: cover the shortfall plus a Rs 1 L buffer, rounded up to the next lakh
    cash["sweep_suggested"] = (-(-(cash["sweep_needed"] + 100000) // 100000) * 100000) if shortfall > 0 else 0.0
    order = {"Pay": 0, "Pay after call-back": 1, "Defer (cash floor)": 2, "Hold": 3, "Schedule": 4, "Exclude": 5}
    df = df.sort_values(by=["action", "priority", "due_date"], key=lambda s: s.map(order) if s.name == "action" else s)
    return df.reset_index(drop=True), cash
