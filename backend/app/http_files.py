"""RFC 5987 / RFC 6266 Content-Disposition helpers for downloads."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def ascii_fallback_filename(name: str, default: str = "download") -> str:
    """NFKD-transliterate to ASCII and keep a conservative filename token."""
    stem = name.replace("\\", "_").replace("/", "_").replace(":", "_")
    nfkd = unicodedata.normalize("NFKD", stem)
    ascii_only = nfkd.encode("ascii", "ignore").decode("ascii")
    ascii_only = ascii_only.replace(" ", "_")
    ascii_only = _UNSAFE.sub("_", ascii_only)
    ascii_only = ascii_only.strip("._") or default
    return ascii_only


def content_disposition_attachment(filename: str, *, default: str = "download") -> str:
    """Build Content-Disposition with ASCII filename plus UTF-8 filename*."""
    raw = (filename or default).replace("\r", " ").replace("\n", " ").strip() or default
    if "/" in raw or "\\" in raw:
        raw = raw.replace("\\", "/").split("/")[-1]
    ascii_name = ascii_fallback_filename(raw, default=default)
    encoded = quote(raw, safe="")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


def attachment_headers(filename: str, *, default: str = "download") -> dict[str, str]:
    return {"Content-Disposition": content_disposition_attachment(filename, default=default)}
