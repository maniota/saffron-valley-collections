"""Customer outreach: when each open invoice is due an email, and what the email says.

The schedule lives in data/config/outreach_schedule.csv: the invoice goes 7 days before its due date, then reminders
1, 7, 14 and 30 days after it (a common accounts-receivable cadence; 30 days is also the stop-supply line).
Customer email addresses come from data/config/customer_contacts.csv; none are guessed.
This module only builds text. Sending is in mailer.py, and only the admin can send, one email at a time.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

import pandas as pd

from .matching import TOL
from .text import inr

DEFAULT_SCHEDULE = pd.DataFrame([
    dict(days_from_due=-7, step="Invoice", subject="Invoice {invoice} from Saffron Valley Foods, due {due}"),
    dict(days_from_due=1, step="Friendly reminder", subject="Reminder: invoice {invoice} was due on {due}"),
    dict(days_from_due=7, step="Second reminder", subject="Second reminder: invoice {invoice} is overdue"),
    dict(days_from_due=14, step="Firm reminder", subject="Payment overdue: invoice {invoice}"),
    dict(days_from_due=30, step="Final notice", subject="Final notice: invoice {invoice} is 30 days overdue"),
])

OPENERS = {
    "Invoice": "Please find our invoice details below. Payment is due on {due}.",
    "Friendly reminder": "A quick reminder that the invoice below was due on {due}. If it's already on its way, "
                         "thank you, and please ignore this note.",
    "Second reminder": "We haven't yet received payment for the invoice below, which was due on {due}. Could you "
                       "let us know when we can expect it?",
    "Firm reminder": "The invoice below is now {late} days overdue. Please arrange payment this week, or tell us "
                     "if there is anything holding it up.",
    "Final notice": "The invoice below is now {late} days overdue. Please pay it or call us within the next few "
                    "days so we can avoid any disruption to your supplies.",
}


def rs(x: float) -> str:
    return f"₹{inr(round(float(x)))}"


def schedule_table(cfg: pd.DataFrame | None) -> pd.DataFrame:
    s = cfg if cfg is not None and len(cfg) else DEFAULT_SCHEDULE
    s = s.copy()
    s["days_from_due"] = s.days_from_due.astype(int)
    return s.sort_values("days_from_due").reset_index(drop=True)


def plan(o, today: date, cfg: pd.DataFrame | None = None, contacts: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per open invoice: its due date, the latest step it has reached, and the next one."""
    sched = schedule_table(cfg)
    emails = {}
    if contacts is not None and len(contacts):
        emails = {str(r.customer_code).strip(): str(r.email).strip() for r in contacts.itertuples() if str(r.email).strip()}
    rows = []
    for i in o.result.ledger.values():
        if i.open <= TOL:
            continue
        c = o.result.book.get(i.cust)
        due = i.date + timedelta(days=c.credit_days)
        reached = [s for s in sched.itertuples() if today >= due + timedelta(days=s.days_from_due)]
        upcoming = [s for s in sched.itertuples() if today < due + timedelta(days=s.days_from_due)]
        cur, nxt = (reached[-1] if reached else None), (upcoming[0] if upcoming else None)
        late = (today - due).days
        if cur is not None and today == due + timedelta(days=cur.days_from_due):
            status = "Send today"
        elif cur is not None:
            status = f"Send now (due since {due + timedelta(days=cur.days_from_due):%d %b})"
        else:
            status = "Nothing yet"
        rows.append(dict(customer_code=c.code, customer=c.name, contact=c.contact or "", email=emails.get(c.code, ""),
                         invoice=i.invoice_no, amount=round(i.open, 2), invoice_date=i.date, due=due, days_late=late,
                         step=cur.step if cur is not None else "", status=status,
                         next_step=nxt.step if nxt is not None else "", subject_tpl=cur.subject if cur is not None else "",
                         next_on=(due + timedelta(days=nxt.days_from_due)) if nxt is not None else None,
                         rank=list(sched.step).index(cur.step) if cur is not None else -1))
    df = pd.DataFrame(rows)
    if len(df):
        df = df.sort_values(["rank", "days_late"], ascending=[False, False]).reset_index(drop=True)
    return df


def compose(rows: pd.DataFrame, customer_code: str) -> dict:
    """One email per customer: the most advanced step among their invoices sets the tone; every open invoice is
    listed, with how late it is."""
    mine = rows[rows.customer_code == customer_code].sort_values("due")
    lead = mine.sort_values(["rank", "days_late"], ascending=[False, False]).iloc[0]
    step = lead.step or "Invoice"
    subject = (lead.subject_tpl or DEFAULT_SCHEDULE.subject.iloc[0]).format(invoice=lead.invoice, due=f"{lead.due:%d %b %Y}")
    hello = f"Dear {lead.contact}," if lead.contact else "Dear Sir or Madam,"
    opener = OPENERS.get(step, OPENERS["Invoice"]).format(due=f"{lead.due:%d %b %Y}", late=max(lead.days_late, 0))
    lines, html_rows = [], []
    for r in mine.itertuples():
        state = f"{r.days_late} days overdue" if r.days_late > 0 else ("due today" if r.days_late == 0 else f"due {r.due:%d %b %Y}")
        lines.append(f"  {r.invoice}  dated {r.invoice_date:%d %b %Y}  {rs(r.amount)}  ({state})")
        html_rows.append(f"<tr><td>{r.invoice}</td><td>{r.invoice_date:%d %b %Y}</td><td style='text-align:right'>"
                         f"{rs(r.amount)}</td><td>{state}</td></tr>")
    total = mine.amount.sum()
    sign = "Accounts team\nSaffron Valley Foods"
    text = (f"{hello}\n\n{opener}\n\n" + "\n".join(lines) + f"\n\n  Total open: {rs(total)}\n\n"
            "If you have already paid, please reply with the payment reference so we can match it.\n\n"
            f"Thank you,\n{sign}\n")
    return dict(customer=lead.customer, customer_code=customer_code, to=lead.email, step=step, subject=subject,
                text=text, invoices=list(mine.invoice), total=total)


def to_html(text: str) -> str:
    """The plain-text body as simple HTML (escaped), keeping the line breaks."""
    import html
    return "<div style='font-family:-apple-system,Segoe UI,sans-serif;font-size:14px;line-height:1.5'>" + \
        html.escape(text).replace("\n", "<br>") + "</div>"


def attachments_for(invoices: list[str], files, o=None) -> list[tuple[str, bytes]]:
    """One PDF per invoice in the email: the original if it's on file (branch invoices), otherwise a one-page
    summary built from the sales register (recon/invoice_pdf.py)."""
    from . import invoice_pdf
    out, have = [], set()
    for f in files:
        m = re.search(r"([A-Z]{2,4}-\d{3,5})", f.name.upper())
        if m and m.group(1) in invoices and f.name.lower().endswith(".pdf") and m.group(1) not in have:
            out.append((f.name, f.data))
            have.add(m.group(1))
    if o is not None:
        for inv in invoices:
            if inv not in have and (pdf := invoice_pdf.summary(o, inv)):
                out.append((f"{inv}_summary.pdf", pdf))
    return out
