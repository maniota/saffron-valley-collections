"""One call from raw files to every output. Read-only: nothing here moves money or posts to a ledger."""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from . import ageing as ag
from . import decisions as dec
from . import payments as pay
from .loaders import Inputs, RawFile, load_all
from .matching import Result, run
from .parties import CustomerBook
from .text import to_date

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "data" / "config"


@dataclass
class Outputs:
    inputs: Inputs
    result: Result
    matches: pd.DataFrame
    ageing: pd.DataFrame
    customers: pd.DataFrame
    dso: dict
    payment_run: pd.DataFrame
    cash: dict
    settings: dict
    decisions: list = None  # one follow-up per decision in force (recon/decisions.py)
    choices: dict = None    # for each credit the rules left to a person, the choices offered (before any decision)


def read_settings(config_dir: Path = CONFIG) -> dict:
    s = pd.read_csv(config_dir / "settings.csv", dtype=str).set_index("key")["value"].to_dict()
    return dict(
        as_of=to_date(s["as_of"]), run_date=to_date(s["payment_run_date"]), cash_floor=float(s["cash_floor"]),
        default_days=int(s["default_credit_days"]), stop_days=int(s["stop_supply_days_past_due"]),
        msme_max=int(s["msme_max_days"]), sweep=float(s.get("sweep_from_coastal", 0) or 0),
    )


def read_config(name: str, config_dir: Path = CONFIG) -> pd.DataFrame:
    p = config_dir / name
    return pd.read_csv(p, dtype=str, keep_default_na=False) if p.exists() else pd.DataFrame()


def local_files(*folders: Path, origin: str = "bundled") -> list[RawFile]:
    out = []
    for folder in folders:
        for p in sorted(Path(folder).rglob("*")):
            if p.is_file() and p.suffix.lower() in (".csv", ".pdf"):
                out.append(RawFile(p.name, p.read_bytes(), p.parent.name, origin))
    return out


def compute(files: list[RawFile], settings: dict | None = None, overrides: dict | None = None,
            dso_target=(None, 25.0)) -> Outputs:
    settings = settings or read_settings()
    overrides = overrides or {}
    inputs = load_all(files)
    apply_cn_approvals(inputs, overrides.get("credit_note_approvals.csv", read_config("credit_note_approvals.csv")))
    cust_ov = overrides.get("customer_overrides.csv", read_config("customer_overrides.csv"))
    book = CustomerBook(inputs.customers, cust_ov, inputs.issues, settings["default_days"])
    res = run(inputs, book, settings["as_of"])
    choices = {r: dec.options(res, r) for r in res.matches.ref[res.matches.status == "Needs a person"]}
    followups = dec.apply(res, inputs, overrides.get("decisions"))  # what a person decided about the credits left to them
    age = ag.ageing(res, settings["as_of"])
    summ = ag.customer_summary(age, res, settings["stop_days"])
    target_date = dso_target[0] or to_date("2026-12-31")
    d = ag.dso(res, age, settings["as_of"], target_date, dso_target[1])
    vend_ov = overrides.get("vendor_overrides.csv", read_config("vendor_overrides.csv"))
    outflows = overrides.get("expected_outflows.csv", read_config("expected_outflows.csv"))
    refunds = dec.refund_outflows(followups, settings["run_date"])
    if len(refunds):
        outflows = pd.concat([outflows, refunds], ignore_index=True)
    verifs = overrides.get("vendor_bank_verifications.csv", read_config("vendor_bank_verifications.csv"))
    run_df, cash = pay.payment_run(inputs, vend_ov, outflows, settings, verifs)
    return Outputs(inputs, res, res.matches, age, summ, d, run_df, cash, settings, followups, choices)


def apply_cn_approvals(inputs: Inputs, appr: pd.DataFrame) -> None:
    """Approvals that arrive outside the credit-note file (e.g. by email) are recorded as data, with evidence."""
    if appr is None or not len(appr):
        return
    cn = inputs.credit_notes
    for r in appr.itertuples():
        no = str(r.cn_no).strip()
        if not no:
            continue
        mask = cn.cn_no == no
        if not mask.any():
            inputs.issues.append(dict(area="Receivables", item=no, severity="Medium",
                                      issue=f"Approval recorded for {no}, which isn't in the credit notes file.",
                                      impact="Ignored.", action="Check the CN number."))
            continue
        if cn.loc[mask, "approved"].all() and not cn.loc[mask, "approved_late"].any():
            continue
        cn.loc[mask, "approved"] = True
        cn.loc[mask, "approved_late"] = True
        cn.loc[mask, "approved_by"] = f"{r.approved_by}, {r.approved_on}"
        inputs.issues[:] = [i for i in inputs.issues if not (i["item"] == no and "no approver" in i["issue"])]
        amt_ = cn.loc[mask, "amount"].iloc[0]
        inputs.issues.append(dict(area="Receivables", item=no, severity="Low",
                                  issue=f"{no} (Rs {amt_:,.0f}) approved by {r.approved_by} on {r.approved_on}, outside the "
                                        f"credit notes file. Evidence: {r.evidence}",
                                  impact="Applied: the invoice is reduced by the credit note.",
                                  action="Record the approver in the CN register; issue the GST credit note in Tally."))


def default_files() -> list[RawFile]:
    return local_files(ROOT / "data" / "inputs") + local_files(ROOT / "data" / "supplementary", origin="email")


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode()
