"""מתזמן פנימי (פעמיים ביום, ברירת מחדל 08:30 ו-18:30 שעון ישראל).
אפשר גם להריץ מבחוץ: `python -m app.cli run-scheduled` (cron / Task Scheduler / GitHub Actions)."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from . import db
from .config import get_settings
from .runner import run_all

log = logging.getLogger("scheduler")


def _times() -> list[time]:
    out = []
    for t in get_settings().schedule_times:
        try:
            h, m = t.split(":")
            out.append(time(int(h), int(m)))
        except ValueError:
            log.warning("ערך שגוי ב-SCHEDULE_TIMES: %s", t)
    return sorted(out) or [time(8, 30), time(18, 30)]


def next_run_time(now: Optional[datetime] = None) -> datetime:
    tz = ZoneInfo(get_settings().timezone)
    now = now or datetime.now(tz)
    for day in range(0, 3):
        d = (now + timedelta(days=day)).date()
        for t in _times():
            cand = datetime.combine(d, t, tzinfo=tz)
            if cand > now:
                return cand
    raise RuntimeError("unreachable")


def current_slot(now: Optional[datetime] = None) -> str:
    """מזהה חלון הריצה הנוכחי — מונע ריצה כפולה (מתזמן פנימי + cron חיצוני)."""
    tz = ZoneInfo(get_settings().timezone)
    now = now or datetime.now(tz)
    past = [t for t in _times() if datetime.combine(now.date(), t, tzinfo=tz) <= now]
    if not past:
        return f"{(now - timedelta(days=1)).date()}T{_times()[-1].strftime('%H:%M')}"
    return f"{now.date()}T{past[-1].strftime('%H:%M')}"


async def run_scheduled_once(force: bool = False) -> list:
    slot = current_slot()
    if not force and db.get_meta("last_scheduled_slot") == slot:
        log.info("slot %s already ran — skipping", slot)
        return []
    db.set_meta("last_scheduled_slot", slot)
    results = await run_all("scheduled")
    db.set_meta("last_scheduled_run_at", db.now().isoformat())
    log.info("scheduled run %s: %d searches", slot, len(results))
    return results


class Scheduler:
    def __init__(self):
        self._task: Optional[asyncio.Task] = None
        self.next_run: Optional[datetime] = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        tz = ZoneInfo(get_settings().timezone)
        while True:
            self.next_run = next_run_time()
            delay = (self.next_run - datetime.now(tz)).total_seconds()
            log.info("next scheduled run at %s", self.next_run.isoformat())
            await asyncio.sleep(max(delay, 1))
            try:
                await run_scheduled_once()
            except Exception:  # המתזמן ממשיך לרוץ גם אם ריצה נכשלה
                log.exception("scheduled run failed")


scheduler = Scheduler()
