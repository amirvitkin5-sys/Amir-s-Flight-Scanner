"""עזרי HTTP משותפים למתאמים."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

import httpx

from ..config import get_settings


def client(**kw) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=get_settings().http_timeout, **kw)


def parse_dt(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00")
    for fmt in (None, "%Y-%m-%d %H:%M"):
        try:
            if fmt is None:
                return datetime.fromisoformat(s).replace(tzinfo=None)
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def iso_duration_minutes(s: Optional[str]) -> Optional[int]:
    """PT2H35M → 155"""
    if not s or not s.startswith("P"):
        return None
    total, num, in_time = 0, "", False
    for ch in s[1:]:
        if ch == "T":
            in_time = True
        elif ch.isdigit():
            num += ch
        elif num:
            n = int(num)
            num = ""
            if ch == "D":
                total += n * 1440
            elif ch == "H" and in_time:
                total += n * 60
            elif ch == "M" and in_time:
                total += n
    return total


def raise_for(resp: httpx.Response, provider: str) -> None:
    if resp.status_code >= 400:
        # Provider error bodies can contain request metadata. Keep the status only.
        raise RuntimeError(f"{provider}: HTTP {resp.status_code}")
