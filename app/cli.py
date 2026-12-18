"""שורת פקודה — להרצה מ-cron / Task Scheduler / GitHub Actions.

  python -m app.cli run-scheduled        # ריצה מתוזמנת: ימים טובים בלבד, מייל רק על דיל חדש
  python -m app.cli run-scheduled --force
  python -m app.cli run-all              # הפעלה ידנית לכל החיפושים (עוקף ימים טובים)
  python -m app.cli run 1 [--email]      # חיפוש בודד
  python -m app.cli list
  python -m app.cli test-email [to@example.com]
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from . import db
from .emailer import send_test_email
from .runner import run_all, run_search
from .scheduler import run_scheduled_once
from .seed import seed_if_needed


def _print(results) -> None:
    for r in results:
        best = r.offers[0] if r.offers else None
        line = f"#{r.search_id} [{r.status}] הצעות={len(r.offers)} דילים={r.deals_count} חדשים={r.new_deals_count}"
        if best:
            line += f" | הכי טוב: {best.price_total:,.0f} {best.currency} — {best.compare_label}"
        if r.emailed:
            line += " | נשלח מייל"
        if r.error:
            line += f" | שגיאה: {r.error}"
        print(line)
        for n in r.provider_notes:
            print("   ·", n)


async def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="flight-tracker")
    sub = p.add_subparsers(dest="cmd", required=True)
    rs = sub.add_parser("run-scheduled")
    rs.add_argument("--force", action="store_true", help="הרץ גם אם החלון הנוכחי כבר רץ")
    sub.add_parser("run-all")
    r1 = sub.add_parser("run")
    r1.add_argument("search_id", type=int)
    r1.add_argument("--email", action="store_true")
    sub.add_parser("list")
    te = sub.add_parser("test-email")
    te.add_argument("to", nargs="?")
    a = p.parse_args(argv)

    db.init_db()
    seed_if_needed()
    if a.cmd == "run-scheduled":
        _print(await run_scheduled_once(force=a.force))
    elif a.cmd == "run-all":
        _print(await run_all("manual"))
    elif a.cmd == "run":
        s = db.get_search(a.search_id)
        if not s:
            print("החיפוש לא נמצא")
            return 1
        _print([await run_search(s, "manual", send_email=a.email)])
    elif a.cmd == "list":
        for s in db.list_searches():
            print(f"#{s.id} {'✓' if s.active else '⏸'} {s.name}: {s.origin}→{','.join(s.destinations)} "
                  f"{s.depart_date}{' – ' + str(s.return_date) if s.return_date else ''}")
    elif a.cmd == "test-email":
        print("נשלח אל:", await send_test_email(a.to))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
