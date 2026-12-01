"""A one-page invoice summary PDF, built only from the sales register and the ledger. Nothing is made up.

Used when an email covers an invoice that has no original PDF on file (every Tally invoice). The page says what it
is: a summary from the sales register, not the tax invoice itself, which has the line items and stays in Tally.
Plain PDF written by hand (no extra library), in memory only: nothing is saved to disk.
"""
from __future__ import annotations

from datetime import timedelta

SELLER = "SAFFRON VALLEY FOODS PVT LTD"   # as printed on the company's own branch invoices

# Helvetica widths (1/1000 em) for the characters in amounts, used to right-align them.
_W = {**dict.fromkeys("0123456789", 556), ",": 278, ".": 278, " ": 278, "R": 722, "s": 500, "-": 333}


def _width(s: str, size: float) -> float:
    return sum(_W.get(ch, 556) for ch in s) * size / 1000


def _esc(s: str) -> str:
    s = s.replace("₹", "Rs ").encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _money(x: float) -> str:
    from .text import inr
    whole, _, frac = f"{abs(x):.2f}".partition(".")
    return ("-" if x < 0 else "") + "Rs " + inr(float(whole)) + "." + frac


class _Page:
    def __init__(self):
        self.ops = []

    def text(self, x, y, s, size=10, bold=False, grey=False):
        colour = "0.43 0.43 0.45 rg" if grey else "0.11 0.11 0.12 rg"
        self.ops.append(f"BT {colour} /{'F2' if bold else 'F1'} {size} Tf {x:.1f} {y:.1f} Td ({_esc(s)}) Tj ET")

    def right(self, x, y, s, size=10, bold=False):
        self.text(x - _width(s, size), y, s, size, bold)

    def line(self, x1, y, x2, w=0.6):
        self.ops.append(f"0.8 0.8 0.82 RG {w} w {x1} {y} m {x2} {y} l S")

    def box(self, x, y, w, h):
        self.ops.append(f"0.96 0.96 0.97 rg {x} {y} {w} {h} re f")

    def pdf(self) -> bytes:
        stream = "\n".join(self.ops).encode("latin-1")
        objs = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        ]
        out, offsets = bytearray(b"%PDF-1.4\n"), []
        for n, body in enumerate(objs, 1):
            offsets.append(len(out))
            out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
        out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
        out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(out)


def summary(o, invoice_no: str) -> bytes | None:
    """The invoice's figures as a one-page PDF, or None if the invoice isn't in the ledger."""
    i = o.result.ledger.get(invoice_no)
    if i is None:
        return None
    c = o.result.book.get(i.cust)
    rows = o.inputs.invoices[o.inputs.invoices.invoice_no == invoice_no]
    r = rows.iloc[0] if len(rows) else None
    due = i.date + timedelta(days=c.credit_days)

    p, L, R = _Page(), 56, 539
    p.text(L, 782, SELLER, 16, bold=True)
    p.text(L, 762, "Invoice summary", 12, bold=True)
    p.text(L, 746, "From our sales register. The tax invoice with the line items is in our books.", 9, grey=True)
    p.line(L, 732, R)

    facts = [("Invoice number", i.invoice_no), ("Invoice date", f"{i.date:%d %b %Y}"),
             ("Due date", f"{due:%d %b %Y} ({c.credit_days} days' credit)"), ("Bill to", c.name)]
    if c.gstin:
        facts.append(("Buyer GSTIN", c.gstin))
    y = 708
    for k, v in facts:
        p.text(L, y, k, 10, grey=True)
        p.text(L + 120, y, v, 10, bold=k == "Invoice number")
        y -= 18

    y -= 14
    p.text(L, y, "Amounts", 11, bold=True)
    y -= 22
    lines = [("Taxable value", i.taxable)]
    split = [(k, float(r.get(k.lower(), 0) or 0)) for k in ("CGST", "SGST", "IGST")] if r is not None else []
    split = [(k, v) for k, v in split if abs(v) > 0.004]
    if split:
        lines += split
    elif round(i.total - i.taxable, 2):
        lines.append(("GST", i.total - i.taxable))
    for k, v in lines:
        p.text(L, y, k, 10)
        p.right(R, y, _money(v), 10)
        y -= 18
    p.line(L, y + 10, R)
    p.text(L, y - 4, "Invoice total", 10, bold=True)
    p.right(R, y - 4, _money(i.total), 10, bold=True)
    y -= 26
    for k, v in (("Less: payments received", i.receipts), ("Less: credit notes", i.credit_notes),
                 ("Less: TDS deducted", i.tds), ("Less: discount allowed", i.discount)):
        if abs(v) > 0.004:
            p.text(L, y, k, 10)
            p.right(R, y, _money(-v), 10)
            y -= 18
    p.box(L - 8, y - 12, R - L + 16, 28)
    p.text(L, y - 2, "Balance due", 12, bold=True)
    p.right(R, y - 2, _money(i.open), 12, bold=True)

    y -= 52
    for s in (f"Please quote {i.invoice_no} with your payment.",
              "If you have already paid, reply with the payment reference so we can match it."):
        p.text(L, y, s, 10)
        y -= 16
    p.text(L, 56, "Accounts team, Saffron Valley Foods", 9, grey=True)
    return p.pdf()
