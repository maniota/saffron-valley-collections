"""Turn raw input files (CSV / PDF bytes) into clean tables, recording every data problem found.

Files are recognised by name, so the team can drop a new statement into the folder without code edits.
"""
from __future__ import annotations

import functools
import io
import re
from dataclasses import dataclass, field

import pandas as pd

from .text import amt, gstin_problem, norm_invoice_no, to_date

ROLE_PATTERNS = [
    ("sales_register", r"sales_register|sales register|tally_export"),
    ("customers", r"customer_master|customer master"),
    ("credit_notes", r"credit_note"),
    ("vendors", r"vendor_master|vendor master"),
    ("bills", r"open_bills|ap_open|vendor_bills"),
    ("northstar", r"northstar"),
    ("coastal", r"coastal"),
    ("branch_invoice", r"^ngp[-_ ]?\d+|branch_invoice"),
]


def role_for(filename: str, folder: str = "") -> str | None:
    n = filename.lower()
    if "nagpur" in folder.lower() and n.endswith(".pdf"):
        return "branch_invoice"
    for role, pat in ROLE_PATTERNS:
        if re.search(pat, n):
            return role
    return None


@dataclass
class RawFile:
    name: str
    data: bytes
    folder: str = ""
    origin: str = ""  # 'Google Drive', 'bundled', 'upload', 'email'


@dataclass
class Inputs:
    invoices: pd.DataFrame
    customers: pd.DataFrame
    credit_notes: pd.DataFrame
    bank: pd.DataFrame
    vendors: pd.DataFrame
    bills: pd.DataFrame
    issues: list = field(default_factory=list)
    files: list = field(default_factory=list)


def _csv(b: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(b), dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    return df.apply(lambda col: col.str.strip())


def _pdf_text(b: bytes) -> tuple[str, str]:
    """Return (text, method) for a text PDF; for a scan, the first OCR pass (see _pdf_ocr_passes)."""
    passes = _pdf_passes(b)
    return passes[0] if passes else ("", "unreadable")


@functools.lru_cache(maxsize=64)
def _pdf_passes(b: bytes) -> tuple[tuple[str, str], ...]:
    """Text layer if there is one; otherwise several OCR passes (different resolutions / modes).
    Callers keep the first pass whose content validates itself (e.g. invoice arithmetic).
    Cached by the file's bytes: OCR takes ~2 s, and the same PDF gives the same text, so only a new or
    changed file is read again."""
    return tuple(_pdf_passes_uncached(b))


def _pdf_passes_uncached(b: bytes) -> list[tuple[str, str]]:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(b)) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        if text.strip():
            return [(text, "pdf text")]
        try:
            import pytesseract
        except Exception as e:
            return [("", f"OCR unavailable ({type(e).__name__})")]
        out = []
        for res in (200, 300, 150, 250):
            for cfg in ("--psm 6", ""):
                try:
                    imgs = [p.to_image(resolution=res).original.convert("L") for p in pdf.pages]
                    out.append(("\n".join(pytesseract.image_to_string(i, config=cfg) for i in imgs),
                                f"OCR (scanned, {res} dpi{', ' + cfg if cfg else ''})"))
                except Exception as e:  # tesseract binary missing on host
                    return out or [("", f"OCR unavailable ({type(e).__name__})")]
        return out


# --- sales -------------------------------------------------------------------
def load_sales_register(f: RawFile, issues: list) -> pd.DataFrame:
    df = _csv(f.data)
    rows = []
    for _, r in df.iterrows():
        taxable, cgst, sgst, igst = (amt(r.get(k)) for k in ("Taxable Value", "CGST", "SGST", "IGST"))
        stated = amt(r.get("Invoice Total"))
        rows.append(dict(
            invoice_no=norm_invoice_no(r["Voucher No"]), date=to_date(r["Date"]), party_name=r["Party Name"],
            gstin=r.get("Party GSTIN", ""), taxable=taxable, tax=cgst + sgst + igst, cgst=cgst, sgst=sgst, igst=igst,
            total_stated=stated,
            total=round(taxable + cgst + sgst + igst, 2), source="Tally sales register", file=f.name, extraction="csv",
        ))
    out = pd.DataFrame(rows)
    # exact duplicate export rows
    dup_mask = out.duplicated(subset=["invoice_no", "date", "party_name", "total_stated"], keep="first")
    for _, r in out[dup_mask].iterrows():
        issues.append(dict(area="Receivables", item=r.invoice_no, severity="High",
                           issue=f"{r.invoice_no} appears twice in the Tally export (identical rows).",
                           impact=f"Counted once. Counting both would overstate receivables by Rs {r.total:,.0f}.",
                           action="Check Tally for a duplicate voucher; fix the export."))
    out = out[~dup_mask].copy()
    clash = out[out.duplicated("invoice_no", keep=False)]
    for inv in clash.invoice_no.unique():
        issues.append(dict(area="Receivables", item=inv, severity="High",
                           issue=f"{inv} has two different rows in the register.", impact="Both kept; needs review.",
                           action="Confirm which is correct in Tally."))
    for _, r in out[(out.total - out.total_stated).abs() > 0.5].iterrows():
        issues.append(dict(area="Receivables", item=r.invoice_no, severity="High",
                           issue=f"{r.invoice_no} total {r.total_stated:,.2f} doesn't equal taxable + tax {r.total:,.2f}.",
                           impact="Using taxable + tax.", action="Correct the invoice."))
    return out


_INV_FIELDS = {
    "invoice_no": r"Invoice No[:\s]+([A-Z]+[-\s]?\d+)",
    "date": r"Date[:\s]+(\d{2}[-/]\d{2}[-/]\d{4})",
    "party_name": r"Bill To[:\s]+(.+)",
    "gstin": r"Buyer GSTIN[:\s]+([0-9A-Z ]+)",
    "taxable": r"Taxable value\s+([\d,]+\.\d{2})",
    "total_stated": r"Invoice Total\s+([\d,]+\.\d{2})",
}
_TAX_RE = re.compile(r"\b(CGST|SGST|IGST)\s*[\d.]+%\s+([\d,]+\.\d{2})")


def _parse_invoice_text(text: str) -> dict:
    got = {}
    for k, pat in _INV_FIELDS.items():
        m = re.search(pat, text)
        got[k] = m.group(1).strip() if m else None
    if got["gstin"]:
        got["gstin"] = got["gstin"].replace(" ", "")[:15]
    got["tax"] = sum(amt(v) for _, v in _TAX_RE.findall(text))
    return got


def load_branch_invoice(f: RawFile, issues: list) -> dict | None:
    passes = _pdf_passes(f.data)
    chosen, method, verified = None, passes[0][1] if passes else "unreadable", False
    for text, how in passes:
        g = _parse_invoice_text(text)
        if not (g["invoice_no"] and g["taxable"] and g["date"]):
            continue
        try:
            ok = abs(amt(g["taxable"]) + g["tax"] - amt(g["total_stated"])) <= 0.5
        except ValueError:
            ok = False
        if chosen is None:
            chosen, method = g, how
        if ok:
            chosen, method, verified = g, how, True
            break
    if chosen is None:
        issues.append(dict(area="Receivables", item=f.name, severity="High",
                           issue=f"Could not read branch invoice {f.name} ({method}).",
                           impact="Not included in receivables.", action="Key it in manually."))
        return None
    got = chosen
    try:
        stated = amt(got["total_stated"])
    except (TypeError, ValueError):
        stated = None
    taxable, tax = amt(got["taxable"]), got["tax"]
    rec = dict(
        invoice_no=norm_invoice_no(got["invoice_no"]), date=to_date(got["date"]), party_name=got["party_name"],
        gstin=(got["gstin"] or ""), taxable=taxable, tax=tax, total_stated=stated if stated is not None else taxable + tax,
        total=round(taxable + tax, 2), source="Nagpur branch invoice (not in Tally)", file=f.name, extraction=method,
    )
    if "OCR" in method:
        issues.append(dict(area="Receivables", item=rec["invoice_no"], severity="Low",
                           issue=f"{rec['invoice_no']} is a scan; read by OCR ({method}).",
                           impact=("Accepted because its own arithmetic checks out (taxable + tax = total)." if verified else
                                   "OCR result does NOT check out arithmetically; total taken as taxable + tax."),
                           action="Get the branch to send a digital copy." if verified else "Key it in manually from the scan."))
    if verified or "OCR" not in method:
        if abs(rec["total"] - rec["total_stated"]) > 0.5:
            issues.append(dict(area="Receivables", item=rec["invoice_no"], severity="High",
                               issue=(f"{rec['invoice_no']} says total Rs {rec['total_stated']:,.2f}, but taxable "
                                      f"{taxable:,.2f} + tax {tax:,.2f} = {rec['total']:,.2f}."),
                               impact=f"Using {rec['total']:,.2f}; the extra Rs {rec['total_stated'] - rec['total']:,.0f} is a casting error, not money owed.",
                               action="Branch to issue a corrected invoice before it goes into Tally."))
    else:
        rec["total_stated"] = rec["total"]
    return rec


# --- masters -------------------------------------------------------------------
def load_customers(f: RawFile, issues: list) -> pd.DataFrame:
    df = _csv(f.data).rename(columns={"Customer Code": "code", "Customer Name": "name", "GSTIN": "gstin",
                                      "Credit Days": "credit_days", "Contact Person": "contact", "Notes": "notes"})
    df["credit_days"] = df["credit_days"].map(lambda x: int(float(x)) if x else 30)
    for _, r in df.iterrows():
        p = gstin_problem(r.gstin)
        if p:
            issues.append(dict(area="Masters", item=r.code, severity="Medium", issue=f"{r['name']}: {p}.",
                               impact="Matching by name only.", action="Fix in customer master."))
    return df


def load_credit_notes(f: RawFile, issues: list) -> pd.DataFrame:
    df = _csv(f.data).rename(columns={"CN No": "cn_no", "Date": "date", "Customer Code": "customer_code",
                                      "Against Invoice": "invoice_no", "Amount (incl GST)": "amount",
                                      "Reason": "reason", "Approved By": "approved_by"})
    df["date"] = df["date"].map(to_date)
    df["amount"] = df["amount"].map(amt)
    df["invoice_no"] = df["invoice_no"].map(norm_invoice_no)
    df["approved"] = df["approved_by"].str.len() > 0
    df["approved_late"] = False
    for _, r in df[~df.approved].iterrows():
        issues.append(dict(area="Receivables", item=r.cn_no, severity="Medium",
                           issue=f"{r.cn_no} (Rs {r.amount:,.0f} against {r.invoice_no}, '{r.reason}') has no approver.",
                           impact="Not applied: the invoice stays fully owed.",
                           action="Finance to approve or reject."))
    return df


def load_vendors(f: RawFile, issues: list) -> pd.DataFrame:
    return _csv(f.data).rename(columns={
        "Vendor Code": "code", "Vendor Name": "name", "GSTIN": "gstin", "Payment Terms (days)": "terms",
        "Early Pay Discount": "discount", "MSME (Udyam)": "msme", "Accounts Email": "email",
        "Bank A/c (last 4)": "bank_last4", "Bank Details Changed On": "bank_changed_on",
        "Change Requested Via": "change_via"})


def load_bills(f: RawFile, issues: list) -> pd.DataFrame:
    df = _csv(f.data).rename(columns={
        "Bill No": "bill_no", "Vendor Code": "vendor_code", "Vendor Invoice No": "vendor_invoice",
        "Bill Date": "bill_date", "PO No": "po_no", "Amount (incl GST)": "amount", "GRN Note": "grn_note",
        "Approved By": "approved_by"})
    df["bill_date"] = df["bill_date"].map(to_date)
    df["amount"] = df["amount"].map(amt)
    return df


# --- bank ------------------------------------------------------------------------
def load_bank_csv(f: RawFile, bank: str, issues: list) -> pd.DataFrame:
    df = _csv(f.data)
    rows = []
    for i, r in df.iterrows():
        date, debit, credit = to_date(r["Txn Date"]), amt(r.get("Withdrawal Amt")), amt(r.get("Deposit Amt"))
        bal_txt = str(r.get("Closing Balance") or "").strip()
        if date is None or (debit > 0) == (credit > 0):  # needs a date and exactly one of debit / credit
            issues.append(dict(file=f.name, severity="High", item=f"row {i + 2}: {r.get('Ref No') or '(no ref)'}",
                               issue="Bank line skipped: it needs a date and one amount (withdrawal or deposit).",
                               impact="Not used anywhere until it's completed.", action="Complete the row."))
            continue
        rows.append(dict(bank=bank, date=date, ref=str(r["Ref No"] or "").strip(), narration=str(r["Description"] or ""),
                         debit=debit, credit=credit, balance=amt(bal_txt) if bal_txt else float("nan"),
                         file=f.name, seq=i))
    return pd.DataFrame(rows)


_COASTAL_LINE = re.compile(r"^(\d{2}/\d{2}/\d{2,4})\s+(.+?)\s+([A-Z]{2,4}-\d+)\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s*$")
_OPENING = re.compile(r"Opening balance\s+([\d,]+\.\d{2})", re.I)


def load_bank_pdf(f: RawFile, bank: str, issues: list) -> pd.DataFrame:
    text, method = _pdf_text(f.data)
    m = _OPENING.search(text)
    prev = amt(m.group(1)) if m else None
    rows = []
    for i, line in enumerate(text.splitlines()):
        mm = _COASTAL_LINE.match(line.strip())
        if not mm:
            continue
        d, narr, ref, a, bal = mm.groups()
        a, bal = amt(a), amt(bal)
        # One amount column is filled; the balance movement tells us which.
        is_credit = prev is None or bal > prev
        rows.append(dict(bank=bank, date=to_date(d), ref=ref, narration=narr, debit=0.0 if is_credit else a,
                         credit=a if is_credit else 0.0, balance=bal, file=f.name, seq=i))
        prev = bal
    if not rows:
        issues.append(dict(area="Bank", item=f.name, severity="High", issue=f"No transactions read from {f.name} ({method}).",
                           impact="Statement ignored.", action="Check the file / provide CSV."))
    return pd.DataFrame(rows)


def check_running_balance(bank: pd.DataFrame, issues: list) -> None:
    for name, g in bank.groupby("bank", sort=False):
        g = g.sort_values(["date", "file", "seq"], kind="stable")
        prev = None
        for _, r in g.iterrows():
            if prev is not None and abs(prev - r.debit + r.credit - r.balance) > 0.5:
                issues.append(dict(area="Bank", item=f"{name} {r.ref}", severity="High",
                                   issue=f"Running balance breaks at {r.ref} ({r.date}).",
                                   impact="A line may be missing from the statement.", action="Get the full statement."))
            prev = r.balance


# --- orchestration -------------------------------------------------------------------
def load_all(files: list[RawFile]) -> Inputs:
    issues: list = []
    by_role: dict[str, list[RawFile]] = {}
    for f in files:
        role = role_for(f.name, f.folder)
        if role:
            by_role.setdefault(role, []).append(f)

    def one(role):
        fs = by_role.get(role, [])
        if not fs:
            raise FileNotFoundError(f"No {role.replace('_', ' ')} file found")
        return fs[-1]  # last one wins (uploads are appended after the folder files)

    invoices = load_sales_register(one("sales_register"), issues)
    branch = [r for f in by_role.get("branch_invoice", []) if (r := load_branch_invoice(f, issues))]
    if branch:
        b = pd.DataFrame(branch)
        b = b[~b.invoice_no.isin(invoices.invoice_no)]  # once it's in Tally, Tally wins
        invoices = pd.concat([invoices, b], ignore_index=True)
        nums = sorted(int(x.split("-")[1]) for x in b.invoice_no)
        gaps = [n for n in range(nums[0], nums[-1]) if n not in nums] if nums else []
        for n in gaps:
            issues.append(dict(area="Receivables", item=f"NGP-{n:04d}", severity="Medium",
                               issue=f"Nagpur invoice NGP-{n:04d} is missing from the series.",
                               impact="If it was issued, receivables are understated.",
                               action="Ask the branch: cancelled, or not sent?"))

    bank_frames = []
    for f in by_role.get("northstar", []):
        bank_frames.append(load_bank_csv(f, "Northstar", issues) if f.name.lower().endswith(".csv")
                           else load_bank_pdf(f, "Northstar", issues))
    for f in by_role.get("coastal", []):
        bank_frames.append(load_bank_pdf(f, "Coastal", issues) if f.name.lower().endswith(".pdf")
                           else load_bank_csv(f, "Coastal", issues))
    bank = pd.concat([b for b in bank_frames if len(b)], ignore_index=True)
    # Same line can arrive twice (e.g. a full statement later replaces the email extract). Lines without a bank
    # reference are matched on their content instead, and get a stand-in reference so nothing collapses.
    has_ref = bank.ref.astype(str).str.strip() != ""
    bank = pd.concat([bank[has_ref].drop_duplicates(subset=["bank", "ref"], keep="last"),
                      bank[~has_ref].drop_duplicates(subset=["bank", "date", "narration", "debit", "credit"], keep="last")],
                     ignore_index=True).sort_values(["date", "bank", "file", "seq"], kind="stable").reset_index(drop=True)
    for i in bank.index[bank.ref.astype(str).str.strip() == ""]:
        bank.at[i, "ref"] = f"{bank.at[i, 'bank'][:2].upper()}-NOREF-{i + 1}"
    # A blank closing balance is worked out from the line before it (same bank), so the cash position holds.
    for name in bank.bank.unique():
        prev = None
        for i in bank.index[bank.bank == name]:
            if pd.isna(bank.at[i, "balance"]) and prev is not None:
                bank.at[i, "balance"] = round(prev + bank.at[i, "credit"] - bank.at[i, "debit"], 2)
            prev = bank.at[i, "balance"] if not pd.isna(bank.at[i, "balance"]) else prev
    check_running_balance(bank, issues)

    return Inputs(
        invoices=invoices, customers=load_customers(one("customers"), issues),
        credit_notes=load_credit_notes(one("credit_notes"), issues), bank=bank,
        vendors=load_vendors(one("vendors"), issues), bills=load_bills(one("bills"), issues),
        issues=issues, files=[(f.name, role_for(f.name, f.folder), f.origin) for f in files],
    )
