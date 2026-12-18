"""מחיר ממוצע עונתי, השוואה לתקציב והגדרת "דיל"."""
from __future__ import annotations

import statistics
from datetime import date
from typing import Optional

from .airports import haversine_km
from .config import convert, get_settings
from .models import Offer, Search, SeasonalReference

# מקדמי עונתיות לטיסות מישראל (חגים, קיץ, חופשות)
MONTH_FACTOR = {1: 0.82, 2: 0.80, 3: 0.92, 4: 1.12, 5: 1.0, 6: 1.12, 7: 1.35,
                8: 1.40, 9: 1.12, 10: 1.05, 11: 0.85, 12: 1.0}


def _special_period_factor(d: date) -> float:
    # סוף דצמבר (חג המולד/השנה האזרחית) וסוף אוגוסט — עמוס במיוחד
    if d.month == 12 and d.day >= 20:
        return 1.15
    if d.month == 1 and d.day <= 4:
        return 1.10
    return 1.0


def _lead_time_factor(days_ahead: int) -> float:
    if days_ahead < 7:
        return 1.45
    if days_ahead < 21:
        return 1.25
    if days_ahead < 45:
        return 1.10
    if days_ahead <= 150:
        return 1.0
    if days_ahead <= 270:
        return 1.04
    return 1.08


def heuristic_price_per_person(origin: str, dest: str, depart: date, ret: Optional[date],
                               direct_only: bool, currency: str, today: Optional[date] = None) -> float:
    """מודל מחיר טיפוסי (USD → מטבע היעד) לפי מרחק, עונה, זמן עד הטיסה ויום בשבוע."""
    today = today or date.today()
    km = haversine_km(origin, dest) or 3000
    if km < 1500:
        one_way = 55 + 0.075 * km
    elif km < 5000:
        one_way = 60 + 0.065 * km
    else:
        one_way = 120 + 0.05 * km
    price = one_way * (1.85 if ret else 1.0)
    price *= MONTH_FACTOR.get(depart.month, 1.0) * _special_period_factor(depart)
    price *= _lead_time_factor((depart - today).days)
    if depart.weekday() in (3, 4, 6):  # חמישי/שישי/ראשון — ימי ביקוש
        price *= 1.05
    if direct_only and km > 1500:
        price *= 1.08
    return round(convert(price, "USD", currency), 2)


def seasonal_reference(search: Search, dest_airports: list[str], market_refs: list[tuple[str, float]],
                       history: list[float], connections_allowed: bool) -> SeasonalReference:
    """מחיר ממוצע עונתי לנוסע — שקלול: נתוני שוק מהספקים + היסטוריה שנאספה + מודל עונתי."""
    s = get_settings()
    cur = s.currency
    model_prices = [heuristic_price_per_person(search.origin, d, search.depart_date, search.return_date,
                                               not connections_allowed, cur) for d in dest_airports[:12]]
    model = statistics.median(model_prices) if model_prices else 300.0
    weighted: list[tuple[float, float]] = [(model, 1.0)]
    sources = [f"מודל עונתי (מרחק, חודש {search.depart_date.month}, זמן עד הטיסה)"]
    confidence = "low"

    if market_refs:
        mval = statistics.median([v for _, v in market_refs])
        weighted.append((mval, 2.0))
        names = sorted({n for n, _ in market_refs})
        sources.append("נתוני שוק: " + ", ".join(names))
        confidence = "high"

    if len(history) >= 8:
        # היסטוריה של כל ההצעות שנצפו — החציון מייצג "מחיר טיפוסי"
        hval = statistics.median(history)
        weighted.append((hval, 1.5 if len(history) >= 30 else 1.0))
        sources.append(f"היסטוריית מחירים שנאספה ({len(history)} תצפיות)")
        if confidence == "low":
            confidence = "medium"

    total_w = sum(w for _, w in weighted)
    amount = sum(v * w for v, w in weighted) / total_w
    return SeasonalReference(
        amount_per_person=round(amount, 2), currency=cur,
        method="ממוצע עונתי משוקלל" if len(weighted) > 1 else "הערכת מחיר עונתית (מודל)",
        sources=sources, confidence=confidence,  # type: ignore[arg-type]
    )


def budget_label(search: Search) -> Optional[str]:
    if not search.budget_amount:
        return None
    unit = "לנוסע" if search.budget_unit == "per_person" else f"לכל {search.passengers} הנוסעים"
    return f"תקציב יעד: {search.budget_amount:,.0f} {get_settings().currency} {unit}"


def evaluate_offer(offer: Offer, search: Search, ref: SeasonalReference) -> Offer:
    """מסמן דיל ומציין במפורש מול מה בוצעה ההשוואה."""
    s = get_settings()
    cur = s.currency
    if search.budget_amount:
        if search.budget_unit == "per_person":
            price, ref_amount, unit = offer.price_per_person, search.budget_amount, "לנוסע"
        else:
            price, ref_amount, unit = offer.price_total, search.budget_amount, "סה\"כ"
        diff = (price - ref_amount) / ref_amount * 100
        offer.is_deal = price <= ref_amount
        offer.compare_basis = "budget"
        offer.reference_amount = ref_amount
        offer.diff_pct = round(diff, 1)
        rel = "מתחת" if diff <= 0 else "מעל"
        offer.compare_label = (f"{abs(diff):.0f}% {rel} לתקציב ({ref_amount:,.0f} {cur} {unit})")
    else:
        ref_amount = ref.amount_per_person
        price = offer.price_per_person
        diff = (price - ref_amount) / ref_amount * 100
        offer.is_deal = diff <= -s.deal_threshold_pct
        offer.compare_basis = "seasonal_avg"
        offer.reference_amount = round(ref_amount, 2)
        offer.diff_pct = round(diff, 1)
        rel = "מתחת" if diff <= 0 else "מעל"
        offer.compare_label = f"{abs(diff):.0f}% {rel} לממוצע העונתי ({ref_amount:,.0f} {cur} לנוסע)"
    return offer
