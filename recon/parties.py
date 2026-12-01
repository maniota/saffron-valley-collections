"""Who is a bank narration or an invoice really about?

Resolves duplicate customer records (same GSTIN), related payers ("group company of ..."),
and individual payers who are a customer's known contact person.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from .text import gstin_close, gstin_entity, gstin_problem, name_tokens, norm_text, tokens_cover

NON_PERSON = {"ACCOUNTS", "PAYABLE", "DESK", "VENDOR", "PAYMENTS", "TEAM", "FINANCE"}


@dataclass
class Customer:
    code: str
    name: str
    gstin: str
    credit_days: int
    credit_days_note: str = ""
    contact: str = ""
    notes: str = ""
    aliases: list = field(default_factory=list)          # (name, how)
    merged_codes: list = field(default_factory=list)
    key_account: bool = False
    tds_194q: bool = False
    discount_pct: float | None = None
    discount_days: int | None = None
    in_master: bool = True


class CustomerBook:
    def __init__(self, customers: pd.DataFrame, overrides: pd.DataFrame | None, issues: list, default_days: int = 30):
        self.issues = issues
        self.default_days = default_days
        self.by_code: dict[str, Customer] = {}
        self.canonical: dict[str, str] = {}
        ov = {r.code: r for r in overrides.itertuples()} if overrides is not None and len(overrides) else {}

        # Group records that share a GSTIN: they are one legal entity.
        groups: dict[str, list] = {}
        for r in customers.itertuples():
            key = r.gstin if r.gstin and not gstin_problem(r.gstin) else f"NOGST-{r.code}"
            groups.setdefault(key, []).append(r)

        for gst, recs in groups.items():
            recs = sorted(recs, key=lambda r: r.code)
            # Canonical record: an explicit override if given, else the original (lowest code) record.
            chosen = next((r for r in recs if r.code in ov and str(ov[r.code].keep).lower() == "yes"), recs[0])
            note = ""
            days = int(chosen.credit_days)
            if len(recs) > 1:
                others = [r for r in recs if r.code != chosen.code]
                o = ov.get(chosen.code)
                if o is not None and str(o.credit_days).strip():
                    days = int(o.credit_days)
                note = (o.reason if o is not None and getattr(o, "reason", "") else
                        f"Duplicate records {', '.join(r.code for r in recs)} share GSTIN {gst}; using {chosen.code}.")
                ent = gstin_entity(gst)
                desc = "; ".join(f"{r.code} '{r.name}' {r.credit_days} days ({r.notes or 'no note'})" for r in recs)
                issues.append(dict(area="Masters", item=" / ".join(r.code for r in recs), severity="High",
                                   issue=f"Same customer entered twice (GSTIN {gst}, PAN type: {ent}): {desc}.",
                                   impact=f"Treated as one customer, {chosen.code}, on {days} credit days. {note}",
                                   action=f"Deactivate {', '.join(r.code for r in others)} in the customer master."))
            c = Customer(code=chosen.code, name=chosen.name, gstin=gst if not gst.startswith("NOGST") else "",
                         credit_days=days, credit_days_note=note, contact=chosen.contact, notes=chosen.notes,
                         merged_codes=[r.code for r in recs])
            for r in recs:
                self.canonical[r.code] = c.code
                c.aliases.append((r.name, "customer master" if r.code == c.code else f"duplicate record {r.code}"))
                if r.contact and not (set(norm_text(r.contact).split()) & NON_PERSON):
                    c.contact = r.contact
                notes = (r.notes or "")
                m = re.search(r"group company of (.+)", notes, re.I)
                if m:
                    c.aliases.append((m.group(1).strip(), "group company (per customer master note)"))
                if re.search(r"key account", notes, re.I):
                    c.key_account = True
                if re.search(r"194Q", notes, re.I):
                    c.tds_194q = True
                m = re.search(r"(\d+(?:\.\d+)?)\s*/\s*(\d+)\s*net\s*(\d+)", notes, re.I)
                if m:
                    c.discount_pct, c.discount_days = float(m.group(1)), int(m.group(2))
            self.by_code[c.code] = c

    # -- lookups ------------------------------------------------------------------
    def get(self, code: str) -> Customer:
        return self.by_code[self.canonical.get(code, code)]

    def all(self) -> list[Customer]:
        return list(self.by_code.values())

    def find_by_gstin(self, g: str) -> Customer | None:
        for c in self.by_code.values():
            if c.gstin and gstin_close(c.gstin, g):
                return c
        return None

    def find_by_name(self, name: str, threshold: float = 1.0) -> Customer | None:
        hits = self.identify(name, min_cover=threshold)
        return hits[0][0] if hits else None

    def identify(self, narration: str, min_cover: float = 1.0) -> list[tuple[Customer, float, str]]:
        """Customers whose (alias) name appears in the narration, best first."""
        toks = name_tokens(narration)
        out = []
        for c in self.by_code.values():
            best = None
            for alias, how in c.aliases:
                at = name_tokens(alias)
                cov = tokens_cover(at, toks)
                if cov >= min_cover and len(at) >= 1:
                    score = cov * len(at)
                    if best is None or score > best[1]:
                        best = (c, score, f"name '{alias}' ({how})")
            if best:
                out.append(best)
        return sorted(out, key=lambda x: -x[1])

    def identify_contact(self, narration: str) -> list[tuple[Customer, str]]:
        """Individual payer matching a customer's contact person: 'RAMESH K' or 'R KULKARNI'."""
        u = norm_text(narration)
        out = []
        for c in self.by_code.values():
            parts = norm_text(c.contact).split()
            if len(parts) < 2 or set(parts) & NON_PERSON:
                continue
            first, last = parts[0], parts[-1]
            pats = [rf"\b{first} {last}\b"]
            if len(first) >= 3 and len(last) >= 3:  # 'RAMESH K' / 'R KULKARNI', but not 'K P'
                pats += [rf"\b{first} {last[0]}\b", rf"\b{first[0]} {last}\b"]
            if any(re.search(p, u) for p in pats):
                out.append((c, f"the contact person of {c.name} ({c.contact})"))
        return out

    def resolve_invoice_party(self, party_name: str, gstin: str, extraction: str, invoice_no: str) -> Customer:
        c = self.find_by_gstin(gstin) if gstin else None
        by_name = self.find_by_name(party_name)
        if c is None and by_name is not None:
            c = by_name
            if gstin and not gstin_close(c.gstin, gstin):
                self.issues.append(dict(area="Receivables", item=invoice_no, severity="Medium",
                                        issue=f"{invoice_no}: buyer GSTIN {gstin} doesn't match {c.name}'s master GSTIN {c.gstin}"
                                              + (" (scanned copy, OCR may have misread it)." if "OCR" in extraction else "."),
                                        impact=f"Matched to {c.name} by name.", action="Check the GSTIN on the original."))
        if c is None:
            # A customer we have never set up.
            code = f"NEW-{re.sub(r'[^A-Z]', '', party_name.upper())[:8]}"
            if code not in self.by_code:
                prob = gstin_problem(gstin)
                self.by_code[code] = Customer(code=code, name=party_name, gstin=gstin, credit_days=self.default_days,
                                              credit_days_note=f"Not in customer master; assumed {self.default_days} days.",
                                              aliases=[(party_name, "invoice")], in_master=False)
                self.canonical[code] = code
                self.issues.append(dict(area="Receivables", item=invoice_no, severity="High",
                                        issue=f"{invoice_no} is billed to '{party_name}', who is not in the customer master"
                                              + (f"; {prob}." if prob else "."),
                                        impact=f"Counted as owed, on an assumed {self.default_days} days. No approved credit limit.",
                                        action="Verify the customer and GSTIN, then set them up properly before more credit."))
            c = self.by_code[code]
        return c
