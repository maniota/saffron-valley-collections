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


DRIVE_ID = re.compile(r"[A-Za-z0-9_-]{10,100}")


def folder_id(url_or_id: str) -> str:
    """The folder id from a Drive link or a bare id. Anything that isn't a plain Drive id is refused, so a
    typed-in value can never change the host, scheme or query of the URLs below."""
    m = re.search(r"folders/([A-Za-z0-9_-]{10,})", url_or_id or "")
    fid = m.group(1) if m else (url_or_id or "").strip()
    if not DRIVE_ID.fullmatch(fid):
        raise ValueError("That doesn't look like a Google Drive folder link or id.")
    return fid


def _get(url: str, timeout: int = 20) -> bytes:
    if not url.startswith("https://drive.google.com/"):  # the only host this app ever reads from
        raise ValueError("Only Google Drive is read.")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:  # nosec B310: https Drive only, checked above
        return r.read()


def list_folder(fid: str) -> list[tuple[str, str]]:
    html = _get(f"https://drive.google.com/embeddedfolderview?id={fid}").decode("utf-8", "replace")
    import html as h
    return [(i, h.unescape(n)) for i, n in ENTRY.findall(html)]


def drive_files(url_or_id: str, folder_name: str = "", depth: int = 0) -> list[RawFile]:
    """Every CSV and PDF in the folder (and up to two levels of sub-folders), downloaded side by side so a refresh
    takes about one round trip instead of one per file. Results keep the folder's own order."""
    from concurrent.futures import ThreadPoolExecutor
    fid = folder_id(url_or_id)
    entries = [(i, n) for i, n in list_folder(fid) if DRIVE_ID.fullmatch(i)]
    subs = [(i, n) for i, n in entries if "." not in n and depth < 2]           # Drive folders have no extension
    docs = [(i, n) for i, n in entries if "." in n and n.lower().endswith((".csv", ".pdf"))]
    with ThreadPoolExecutor(max_workers=8) as ex:
        data = dict(zip(docs, ex.map(lambda e: _get(f"https://drive.google.com/uc?export=download&id={e[0]}"), docs), strict=True))
        inner = dict(zip(subs, ex.map(lambda e: drive_files(e[0], e[1], depth + 1), subs), strict=True))
    out = []
    for e in entries:
        if e in inner:
            out += inner[e]
        elif e in data:
            out.append(RawFile(e[1], data[e], folder_name, "Google Drive"))
    return out
