"""Where the input files come from.

Live mode reads the client's shared Google Drive folder on every refresh. A new or corrected statement
dropped into the folder changes the result with no code edits. No API key: it uses the public
'embedded folder view' listing and direct-download links, so it only needs "anyone with the link" sharing.
"""
from __future__ import annotations

import re
import urllib.request

from .loaders import RawFile

UA = {"User-Agent": "Mozilla/5.0 (recon-app)"}
ENTRY = re.compile(r'<div class="flip-entry" id="entry-([^"]+)".*?<div class="flip-entry-title">([^<]+)</div>', re.S)


def folder_id(url_or_id: str) -> str:
    m = re.search(r"folders/([A-Za-z0-9_-]{10,})", url_or_id or "")
    return m.group(1) if m else (url_or_id or "").strip()


def _get(url: str, timeout: int = 20) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def list_folder(fid: str) -> list[tuple[str, str]]:
    html = _get(f"https://drive.google.com/embeddedfolderview?id={fid}").decode("utf-8", "replace")
    import html as h
    return [(i, h.unescape(n)) for i, n in ENTRY.findall(html)]


def drive_files(url_or_id: str, folder_name: str = "", depth: int = 0) -> list[RawFile]:
    fid = folder_id(url_or_id)
    out = []
    for file_id, name in list_folder(fid):
        if "." not in name and depth < 2:  # sub-folder (Drive folders have no extension)
            out += drive_files(file_id, name, depth + 1)
            continue
        if not name.lower().endswith((".csv", ".pdf")):
            continue
        data = _get(f"https://drive.google.com/uc?export=download&id={file_id}")
        out.append(RawFile(name, data, folder_name, "Google Drive"))
    return out
