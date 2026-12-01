"""Small, deterministic text helpers: names, invoice references, GSTINs, amounts, dates."""
from __future__ import annotations

import re
from datetime import date, datetime

# Words that don't identify a party on their own.
STOPWORDS = {
    "PVT", "PRIVATE", "LTD", "LIMITED", "LLP", "CO", "COMPANY", "AND", "THE", "M/S", "MS",
    "NEFT", "RTGS", "IMPS", "UPI", "CR", "DR", "CHQ", "DEP", "TRF", "INV", "BAL", "PAYMENT",
    "REPAY", "LESS", "BILLS", "BILL",
}
# Spelling variants that refer to the same word.
SYNONYMS = {"SRI": "SHREE", "SHRI": "SHREE", "&": "AND"}


def norm_text(s: str) -> str:
    s = (s or "").upper().replace("&", " AND ")
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def name_tokens(s: str) -> list[str]:
    toks = [SYNONYMS.get(t, t) for t in norm_text(s).split()]
    return [t for t in toks if t not in STOPWORDS and not t.isdigit()]


def tokens_cover(alias_tokens: list[str], text_tokens: list[str]) -> float:
    """Share of the alias's tokens found in the text. A 3+ letter abbreviation counts (ENT -> ENTERPRISES)."""
    if not alias_tokens:
        return 0.0
    hit = 0
    for a in alias_tokens:
        if any(t == a or (len(t) >= 3 and a.startswith(t)) or (len(a) >= 3 and t.startswith(a)) for t in text_tokens):
            hit += 1
    return hit / len(alias_tokens)


INV_RE = re.compile(r"\bINV\s*[-/]?\s*(\d{3,5})\b")
NGP_RE = re.compile(r"\bNGP\s*[-/]?\s*(\d{1,4})\b")
CHQ_RE = re.compile(r"CHQ(?:\s*(?:DEP|RTN))?[\s\-A-Z]*?(\d{6})")


def invoice_refs(narration: str) -> list[str]:
    """Invoice numbers cited in a bank narration, normalised to the books' format."""
    u = (narration or "").upper()
    # glue letters to numbers like 'INV1004' / 'NGP87' so \b works
    refs = [f"INV-{int(n):04d}" for n in INV_RE.findall(re.sub(r"(INV)(\d)", r"\1 \2", u))]
    refs += [f"NGP-{int(n):04d}" for n in NGP_RE.findall(re.sub(r"(NGP)(\d)", r"\1 \2", u))]
    seen, out = set(), []
    for r in refs:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def cheque_no(narration: str) -> str | None:
    m = CHQ_RE.search((narration or "").upper())
    return m.group(1) if m else None


def norm_invoice_no(s: str) -> str:
    s = (s or "").upper().strip()
    m = re.match(r"^([A-Z]+)\s*[-/]?\s*(\d+)$", s)
    return f"{m.group(1)}-{int(m.group(2)):04d}" if m else s


# --- GSTIN -----------------------------------------------------------------
GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
PAN_ENTITY = {
    "P": "individual", "C": "company", "H": "HUF", "F": "firm / LLP", "A": "AOP",
    "T": "trust", "B": "BOI", "L": "local authority", "J": "artificial juridical person", "G": "government",
}


def gstin_problem(g: str) -> str | None:
    g = (g or "").strip().upper()
    if not g:
        return "GSTIN missing"
    if len(g) != 15:
        return f"GSTIN has {len(g)} characters (should be 15)"
    if not GSTIN_RE.match(g):
        return "GSTIN format is invalid"
    return None


def gstin_entity(g: str) -> str | None:
    g = (g or "").strip().upper()
    return PAN_ENTITY.get(g[5]) if len(g) >= 6 else None


_OCR_FIX = str.maketrans({"O": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8"})


def gstin_close(a: str, b: str) -> bool:
    """True if two GSTINs are the same allowing for typical OCR confusions (O/0, Z/2, I/1 ...)."""
    a, b = (a or "").upper().strip(), (b or "").upper().strip()
    if a == b:
        return True
    if len(a) != 15 or len(b) != 15:
        return False
    fa, fb = a.translate(_OCR_FIX), b.translate(_OCR_FIX)
    return sum(x != y for x, y in zip(fa, fb)) == 0


# --- amounts & dates ---------------------------------------------------------
def amt(s) -> float:
    if s is None:
        return 0.0
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).replace(",", "").replace("Rs", "").replace("₹", "").strip()
    if s in ("", "-", "nan", "None"):
        return 0.0
    return float(s)


DATE_FORMATS = ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%b-%Y", "%Y-%m-%d", "%d-%m-%y", "%d %b %Y")


def to_date(s) -> date | None:
    if s is None:
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    s = str(s).strip()
    if not s or s.lower() == "nan":
        return None
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date: {s!r}")


def inr(x: float) -> str:
    """Indian digit grouping: 1860750.55 -> '18,60,750.55'."""
    neg = x < 0
    x = abs(round(x, 2))
    whole, frac = f"{x:.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        whole = f"{head},{tail}"
    s = whole if frac == "00" else f"{whole}.{frac}"
    return f"-{s}" if neg else s
