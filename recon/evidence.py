"""The evidence behind each data problem: the rows of the original file it comes from, or the PDF itself, with the parts
that matter highlighted and circled, and a line on why that file is shown.

Nothing here is written per problem. The references in a problem's text (an invoice, bill, credit note, bank reference,
customer or vendor code, a GSTIN, an email domain) are looked up in the real files, so a new problem in a new file gets
its evidence the same way. Read-only: files are only read, and the pictures are made in memory.
"""
from __future__ import annotations

import base64
import csv
import functools
import io
import re
import string

from .loaders import role_for

PRIMARY = re.compile(r"\b(INV-\d{3,5}|NGP-\d{3,5}|NSB-D?\d{3}|CSB-\d{3}|B-\d{3}|CN-\d{4}|C\d{2}|V\d{2})\b"
                     r"|([a-z0-9-]+\.(?:in|com|co\.in))\b")
SECONDARY = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]{2,3}|[A-Z]{2,3}/\d{2,5}|NSB-D?\d{3}|CSB-\d{3})\b")
EXACT = re.compile(r"^(C\d{2}|V\d{2}|B-\d{3}|CN-\d{4}|NSB-D?\d{3}|CSB-\d{3})$")
WHY = {
    "sales_register": "The sales register is Tally's list of every invoice. Who owes what starts here.",
    "customers": "The customer master sets each customer's terms, and it's how the app knows who paid.",
    "credit_notes": "A credit note reduces what a customer owes, but only once someone has approved it.",
    "northstar": "The Northstar statement is the bank's record of every rupee in and out.",
    "coastal": "The Coastal statement is the collections account's record of what came in.",
    "vendors": "The vendor master holds the bank account each supplier gets paid into.",
    "bills": "The open-bills file is what Friday's payment run pays from.",
    "branch_invoice": "Nagpur's invoices aren't in Tally yet, so the app reads the PDF itself and checks its sums.",
}
LETTERS = list(string.ascii_uppercase)


def label(f) -> str:
    return f"{f.folder}/{f.name}" if f.folder and "nagpur" in f.folder.lower() else f.name


def _tokens(text: str, rx: re.Pattern) -> list[str]:
    out = []
    for m in rx.finditer(text or ""):
        t = next(g for g in m.groups() if g)
        if t not in out:
            out.append(t)
    return out


def _hits(cell: str, tok: str) -> bool:
    c = str(cell).strip()
    if not c:
        return False
    if EXACT.match(tok):
        return c.upper() == tok.upper()
    if re.match(r"^(INV|NGP)-\d+$", tok):  # bank narrations write INV1012, INV 1012 or INV-1012
        pre, num = tok.split("-")
        return re.search(rf"\b{pre}[\s-]?0*{int(num)}\b", c.upper()) is not None or c.upper() == tok
    return tok.lower() in c.lower()


def _key_columns(header: list[str], text: str) -> set[int]:
    """Columns to circle in the matched rows, from what the problem is about."""
    t, keys = text.lower(), set()
    rules = [("approv", ("approv",)), ("bank", ("bank", "changed", "change requested")), ("gstin", ("gstin",)),
             ("tax id", ("gstin",)), ("grn", ("grn",)), ("days", ("days", "terms"))]
    for word, cols in rules:
        if word in t:
            keys |= {i for i, h in enumerate(header) if any(c in h.lower() for c in cols)}
    return keys


def _table(f, rows: list[list[str]], primary: list[str], secondary: list[str], text: str, tone: str):
    header, body = rows[0], rows[1:]
    hit = [i for i, r in enumerate(body) if any(_hits(c, t) for c in r for t in primary)]
    if not hit:
        return None
    keys_by_col = _key_columns(header, text)
    show = sorted({j for i in hit for j in (i - 1, i, i + 1) if 0 <= j < len(body)})[:12]
    out, last = [], None
    for j in show:
        if last is not None and j > last + 1:
            out.append(dict(gap=True))
        r = body[j] + [""] * (len(header) - len(body[j]))
        keys = []
        if j in hit:
            keys = [c for c, v in enumerate(r) if any(_hits(v, t) for t in primary if not EXACT.match(t)) or
                    any(_hits(v, t) for t in secondary) or c in keys_by_col]
            if not keys:  # nothing else stands out: circle the reference itself
                keys = [c for c, v in enumerate(r) if any(_hits(v, t) for t in primary)]
        out.append(dict(n=j + 2, cells=r, tone=tone if j in hit else "", keys=keys))
        last = j
    excel = ", ".join(str(i + 2) for i in hit)
    return dict(kind="table", role=role_for(f.name, f.folder), file=label(f), why=WHY.get(role_for(f.name, f.folder), ""), where=f"row{'s' if len(hit) > 1 else ''} {excel}",
                letters=LETTERS[:len(header)], header=header, rows=out, hits=len(hit), edit=f.name)


@functools.lru_cache(maxsize=64)
def _pdf_picture(data: bytes, key_rx: str, support_rx: str, ocr_words: tuple) -> tuple[str, int]:
    """The PDF's first page with key lines circled in red and supporting lines boxed in grey, as a PNG data URI."""
    import pdfplumber
    from PIL import ImageDraw
    res = 130
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pg = pdf.pages[0]
        im = pg.to_image(resolution=res).original.convert("RGB")
        k = res / 72
        lines = [(l["text"], l["x0"] * k, l["top"] * k, l["x1"] * k, l["bottom"] * k) for l in pg.extract_text_lines()]
    boxes = []
    for text, x0, y0, x1, y1 in lines:
        if key_rx and re.search(key_rx, text, re.I):
            boxes.append(("key", x0, y0, x1, y1))
        elif support_rx and re.search(support_rx, text, re.I):
            boxes.append(("support", x0, y0, x1, y1))
    if not lines and ocr_words:  # a scan: find the words with OCR
        try:
            import pytesseract
            d = pytesseract.image_to_data(im, output_type=pytesseract.Output.DICT)
            for i, w in enumerate(d["text"]):
                if any(o.lower() in w.lower() for o in ocr_words if len(o) > 5):
                    x, y, ww, hh = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
                    boxes.append(("key", x, y, x + ww, y + hh))
        except Exception:
            pass
    draw = ImageDraw.Draw(im, "RGBA")
    for kind, x0, y0, x1, y1 in boxes:  # only the key line is red; the lines that back it up get a quiet grey box
        if kind == "key":
            r = (y1 - y0) / 2 + 7  # a red pill round the line: it circles it without cutting into the words
            draw.rounded_rectangle((x0 - 14, y0 - 7, x1 + 14, y1 + 7), radius=r, outline=(226, 30, 38, 235), width=4)
        else:
            draw.rounded_rectangle((x0 - 6, y0 - 4, x1 + 6, y1 + 4), radius=6, fill=(118, 118, 128, 22),
                                   outline=(110, 110, 118, 170), width=2)
    if boxes:  # trim the blank part of the page below the last highlight
        bottom = int(min(im.height, max(b[4] for b in boxes) + 160))
        im = im.crop((0, 0, im.width, max(bottom, int(im.height * 0.45))))
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), len(boxes)


def _pdf(f, primary: list[str], secondary: list[str], text: str):
    t = text.lower()
    key, support = [], []
    for tok in primary:
        if tok.upper().startswith(("NGP-", "INV-")) and tok.upper() not in f.name.upper():
            key.append(re.escape(tok))  # this document mentions the problem's invoice (e.g. a bank line)
    if "total" in t:
        key.append(r"^invoice total")
        support.append(r"^(taxable|cgst|sgst|igst)")
    if "gstin" in t or "tax id" in t:
        key.append(r"buyer gstin")
    if "not in the customer" in t:
        key.append(r"^bill to")
    pic, n = _pdf_picture(f.data, "|".join(key), "|".join(support), tuple(secondary))
    return dict(kind="img", role=role_for(f.name, f.folder), file=label(f), why=WHY.get(role_for(f.name, f.folder), ""),
                where="page 1", src=pic, hits=n)


def for_problem(row: dict, files, extra_text: str = "") -> list[dict]:
    """Evidence blocks for one problem row of the Data problems list, most telling first (at most three)."""
    text = " ".join(str(row.get(k, "")) for k in ("what", "detail", "todo")) + " " + extra_text
    primary = _tokens(row.get("what", ""), PRIMARY) or _tokens(text, PRIMARY)
    secondary = [t for t in _tokens(text, SECONDARY) + [t for t in _tokens(text, PRIMARY) if "." not in t] if t not in primary]
    tone = row.get("tone") or "red"
    blocks = []
    if not primary:
        return blocks
    for f in files:
        name = f.name.lower()
        try:
            if name.endswith(".csv"):
                rows = list(csv.reader(io.StringIO(f.data.decode("utf-8-sig", "replace"))))
                b = _table(f, rows, primary, secondary, text, tone) if len(rows) > 1 else None
                if b is None and secondary:  # e.g. the bank line that already paid a bill
                    b = _table(f, rows, [s for s in secondary if EXACT.match(s)], [], text, tone) if len(rows) > 1 else None
            elif name.endswith(".pdf"):
                own = any(t.upper() in f.name.upper() for t in primary)
                mentions = False
                if not own and role_for(f.name, f.folder) in ("coastal", "northstar"):
                    from .loaders import _pdf_passes
                    body = next((tx for tx, _ in _pdf_passes(f.data) if tx.strip()), "")
                    mentions = any(t.upper() in body.upper() for t in primary if t.upper().startswith(("NGP-", "INV-")))
                b = _pdf(f, primary, secondary, text) if own or mentions else None
            else:
                b = None
        except Exception:
            b = None
        if b:
            blocks.append(b)
    if not blocks and any(t.upper().startswith("NGP-") for t in primary) and "missing" in text.lower():
        names = sorted(f.name for f in files if role_for(f.name, f.folder) == "branch_invoice")
        blocks.append(dict(kind="files", file="nagpur_branch_invoices/", why="The branch's invoices are numbered in order, "
                           "so a gap means one is missing or was never sent.", where="the folder", names=names,
                           missing=[t for t in primary if t.upper().startswith("NGP-")]))
    pri = ["sales_register", "northstar", "bills", "branch_invoice", "vendors", "customers", "credit_notes", "coastal"]
    rank = lambda b: pri.index(b.get("role")) if b.get("role") in pri else len(pri)  # noqa: E731
    blocks.sort(key=lambda b: (-b.get("hits", 0), rank(b)))
    return blocks[:3]


def attach(data: dict, files, extra: dict | None = None) -> dict:
    """Add `ev` (evidence blocks) to each row of viz.problem_rows(o). `extra` maps a bill number to more text to search
    (the payment run's reason, which names the bank line that already paid it)."""
    extra = extra or {}
    for r in data.get("rows", []):
        more = " ".join(v for k, v in extra.items() if k in r.get("what", ""))
        r["ev"] = for_problem(r, files, more)
    return data
