"""חיפוש ראשוני מוטמע: "טיסה לאיטליה אחרי החתונה"."""
from __future__ import annotations

from datetime import date, timedelta

from . import db
from .config import get_settings
from .models import SearchIn


def _next_weekday(d: date, weekday: int) -> date:
    return d + timedelta(days=(weekday - d.weekday()) % 7)


def italy_after_wedding(today: date | None = None) -> SearchIn:
    today = today or date.today()
    # ברירת מחדל: יציאה ביום שני כ-4 חודשים מהיום, 10 לילות — לעריכה מיידית מהממשק
    depart = _next_weekday(today + timedelta(days=120), 0)
    return SearchIn(
        name="טיסה לאיטליה אחרי החתונה",
        origin="TLV",
        destinations=["ROM", "MIL", "VCE", "NAP"],
        trip_type="round_trip",
        depart_date=depart,
        return_date=depart + timedelta(days=10),
        flex_days=2,
        adults=2,
        baggage="checked",
        stops_policy="auto",  # אירופה → ישיר בלבד
        budget_amount=None,  # ללא תקציב → השוואה לממוצע עונתי
        budget_unit="per_person",
        use_nearby_airports=True,
        use_open_jaw=True,
        use_one_way_mix=True,
        good_days=None,  # ברירת המחדל: ראשון, שלישי, רביעי, שישי
        notes="ירח דבש 💍 — עדכנו תאריכים ותקציב לפי מועד החתונה",
    )


def seed_if_needed() -> None:
    if not get_settings().seed_default_search:
        return
    if db.get_meta("seeded") == "1":
        return
    if not db.list_searches():
        db.create_search(italy_after_wedding())
    db.set_meta("seeded", "1")
