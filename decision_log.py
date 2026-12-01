"""Where decisions are kept: a Google Sheet the finance team owns, written through a Google service account.

The sheet is a log. The app only reads it and adds rows to the end, written as plain text (RAW, so a formula typed
into the evidence is never run). It never edits or deletes a row: a changed mind is a new row, and "reopen" undoes
a decision. The key may only use Google Sheets (no Drive access), and only the sheet named in Secrets:

    [google]
    decisions_sheet = "https://docs.google.com/spreadsheets/d/..."   # shared with the service account as Editor

    [google.service_account]          # the JSON key file's fields, pasted as they are
    type = "service_account"
    project_id = "..."
    private_key_id = "..."
    private_key = "-----BEGIN PRIVATE KEY-----\\n...\\n-----END PRIVATE KEY-----\\n"
    client_email = "...@....iam.gserviceaccount.com"
    client_id = "..."
    token_uri = "https://oauth2.googleapis.com/token"

Without these, decisions are kept for the browser session only and the app says so. Nothing here moves money or
posts to Tally.
"""
from __future__ import annotations

import re

from recon.decisions import COLUMNS

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]  # Sheets only: the key can't see the rest of Drive
TAB = "decisions"


def config(st) -> dict:
    try:
        g = st.secrets.get("google", {})
        sa = dict(g.get("service_account", {}))
        sheet = str(g.get("decisions_sheet", "")).strip()
    except Exception:
        sa, sheet = {}, ""
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", sheet)
    return dict(sheet_id=m.group(1) if m else sheet, account=sa)


def ready(cfg: dict) -> bool:
    a = cfg.get("account") or {}
    return bool(cfg.get("sheet_id") and a.get("client_email") and a.get("private_key"))


def account_email(cfg: dict) -> str:
    return str((cfg.get("account") or {}).get("client_email", ""))


def _tab(cfg: dict):
    import gspread
    gc = gspread.service_account_from_dict(cfg["account"], scopes=SCOPES)
    sh = gc.open_by_key(cfg["sheet_id"])
    try:
        ws = sh.worksheet(TAB)
    except gspread.exceptions.WorksheetNotFound:
        ws = sh.add_worksheet(TAB, rows=1000, cols=len(COLUMNS))
    first = ws.row_values(1)
    if first != COLUMNS:
        if any(first):
            raise ValueError(f"The '{TAB}' tab's first row isn't the expected header ({', '.join(COLUMNS)}).")
        ws.append_row(COLUMNS, value_input_option="RAW")
    return ws


def _why(e: Exception) -> str:
    import gspread
    if isinstance(e, gspread.exceptions.SpreadsheetNotFound):
        return "The decisions sheet wasn't found. Check [google] decisions_sheet, and share the sheet with the service account."
    if isinstance(e, gspread.exceptions.APIError):
        code = getattr(getattr(e, "response", None), "status_code", "")
        if code == 403:
            return "The service account can't open the decisions sheet. Share it with the account's email as Editor."
        return f"Google Sheets returned an error ({code}). Try again shortly."
    if isinstance(e, ValueError):
        return str(e)
    return f"The decisions sheet couldn't be reached ({type(e).__name__})."


def read(cfg: dict) -> tuple[list[dict], str]:
    """Every decision row, oldest first, and an error message ('' when fine)."""
    try:
        rows = _tab(cfg).get_all_values()
    except Exception as e:
        return [], _why(e)
    head, body = rows[0] if rows else COLUMNS, rows[1:]
    return [dict(zip(head, r + [""] * (len(head) - len(r)), strict=False)) for r in body if any(r)], ""


def append(cfg: dict, row: dict) -> tuple[bool, str]:
    """Add one decision to the end of the log. Returns (ok, error message)."""
    try:
        _tab(cfg).append_row([str(row.get(c, "")) for c in COLUMNS], value_input_option="RAW")
    except Exception as e:
        return False, _why(e)
    return True, ""
