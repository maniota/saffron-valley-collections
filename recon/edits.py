"""Edits a person makes to a file in the app ("Open or edit a file" on Data problems), applied before anything is
worked out, so every tab follows the corrected file. Nothing is written back: the edited copy lives in the session and
can be downloaded to replace the one in the Drive folder.
"""
from __future__ import annotations

import io

import pandas as pd

from .loaders import RawFile

CHANGES = ("edited_rows", "added_rows", "deleted_rows")


def changed(state) -> bool:
    return isinstance(state, dict) and any(state.get(x) for x in CHANGES)


def apply_edits(base: pd.DataFrame, state) -> pd.DataFrame:
    """The table as edited so far. `state` is a Streamlit data editor's record of changes: row positions (from 0) to
    {column: new value}, the positions deleted, and the rows added."""
    if not isinstance(state, dict):
        return base
    df = base.copy().reset_index(drop=True)
    for i, change in (state.get("edited_rows") or {}).items():
        for col, v in change.items():
            if col in df.columns and int(i) < len(df):
                df.loc[int(i), col] = v
    df = df.drop(index=[int(i) for i in state.get("deleted_rows") or [] if int(i) < len(df)])
    added = [{c: v for c, v in r.items() if c in df.columns} for r in state.get("added_rows") or []]
    if added:
        df = pd.concat([df, pd.DataFrame(added, columns=df.columns)], ignore_index=True)
    return df.reset_index(drop=True)


def read_table(f: RawFile) -> pd.DataFrame | None:
    """A CSV exactly as written (every cell as text), or None if it isn't one the app can open for editing."""
    if not f.name.lower().endswith(".csv") or f.origin == "email":  # the emailed lines have their own table
        return None
    try:
        return pd.read_csv(io.BytesIO(f.data), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except Exception:
        return None


def apply_to_files(files: list[RawFile], states: dict) -> tuple[list[RawFile], dict[str, pd.DataFrame], list[str]]:
    """Swap in the edited copy of each file that has changes. Returns the files, each editable file's original table
    (what the editor starts from) and the names of the files that were edited."""
    out, bases, edited = list(files), {}, []
    for k, f in enumerate(out):
        base = read_table(f)
        if base is None:
            continue
        bases[f.name] = base
        state = states.get(f.name)
        if changed(state):
            new = apply_edits(base, state).fillna("")
            out[k] = RawFile(f.name, new.to_csv(index=False).encode(), f.folder, f"{f.origin} · edited")
            edited.append(f.name)
    return out, bases, edited
