"""מנוע הריצה: הרחבת חיפוש (שדות סמוכים, גמישות, Open-Jaw, One-Way Mix), איסוף מכל הספקים במקביל,
נרמול, סינון, הערכת דילים, שמירה והתראות. כל חיפוש רץ בנפרד ונכשל בנפרד."""
from __future__ import annotations

import asyncio
import logging
import traceback
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import product
from typing import Optional
from zoneinfo import ZoneInfo

from . import db
from .airports import CITY_GROUPS, allows_connections, city_key, expand_destination
from .config import WEEKDAYS, convert, get_settings
from .deeplinks import build_links
from .models import BaggageInfo, Offer, RunSummary, Search
from .pricing import budget_label, evaluate_offer, seasonal_reference
from .providers import build_providers
from .providers.base import (CallBudget, FlightProvider, MultiCityRequest, OneWayRequest, ProviderResult,
                             RoundTripRequest, SearchOptions, offer_signature)

log = logging.getLogger("runner")
_locks: dict[int, asyncio.Lock] = {}

MAX_OFFERS_STORED = 40
MIN_CONNECTION_MIN = 40
MAX_CONNECTION_HOURS_HARD = 12


# ---------------------------------------------------------------- תכנון החיפוש

@dataclass
class Plan:
    dest_airports: list[str]
    dest_groups: list[list[str]]  # לפי עיר — לצורך Open-Jaw
    connections_allowed: bool
    max_stops: int
    date_pairs: list[tuple[date, date]]
    depart_dates: list[date]
    return_dates: list[date]


def _ordered_offsets(flex: int) -> list[int]:
    out = [0]
    for i in range(1, flex + 1):
        out += [-i, i]
    return out


def build_plan(search: Search, today: Optional[date] = None) -> Plan:
    s = get_settings()
    today = today or date.today()
    groups: list[list[str]] = []
    airports: list[str] = []
    for dest in search.destinations:
        grp = expand_destination(dest, search.use_nearby_airports)
        # אזורים גדולים (IT_NORTH וכו') מפוצלים לערים לצורך Open-Jaw
        by_city: dict[str, list[str]] = {}
        for a in grp:
            by_city.setdefault(city_key(a), []).append(a)
        if dest in CITY_GROUPS and len(by_city) > 1 and dest.startswith("IT_"):
            groups += list(by_city.values())
        else:
            groups.append(grp)
        airports += [a for a in grp if a not in airports]
    conn = allows_connections(search.stops_policy, search.origin, airports, s.near_distance_km)
    max_stops = 0 if not conn else (1 if all(
        not allows_connections("auto", search.origin, [a], s.near_distance_km) for a in airports) else 2)

    offs = _ordered_offsets(search.flex_days)
    depart_dates = [search.depart_date + timedelta(days=o) for o in offs]
    depart_dates = [d for d in depart_dates if d > today]
    return_dates: list[date] = []
    pairs: list[tuple[date, date]] = []
    if search.return_date:
        return_dates = [search.return_date + timedelta(days=o) for o in offs]
        cand = [(search.depart_date + timedelta(days=a), search.return_date + timedelta(days=b), abs(a) + abs(b))
                for a, b in product(offs, offs)]
        cand = [c for c in cand if c[0] > today and c[1] > c[0]]
        # עדיפות: תאריכי הבסיס, ואז מרחק קטן, ואז יציאה באמצע שבוע (שלישי/רביעי זולים יותר)
        cand.sort(key=lambda c: (c[2], 0 if c[0].weekday() in (1, 2) else 1, c[0]))
        pairs = [(a, b) for a, b, _ in cand]
    return Plan(airports, groups, conn, max_stops, pairs, depart_dates, return_dates)


# ---------------------------------------------------------------- איסוף

def _split_budget(total: int, parts: dict[str, bool]) -> dict[str, CallBudget]:
    weights = {"rt": 5, "ow": 3, "mc": 2}
    active = {k: weights[k] for k, on in parts.items() if on}
    if total <= 0:
        return {k: CallBudget(0) for k in active}
    wsum = sum(active.values())
    out, used = {}, 0
    for i, (k, w) in enumerate(active.items()):
        n = total - used if i == len(active) - 1 else max(1, round(total * w / wsum))
        out[k] = CallBudget(max(n, 1))
        used += n
    return out


async def _collect_provider(p: FlightProvider, search: Search, plan: Plan, opts: SearchOptions) -> ProviderResult:
    res = ProviderResult()
    rt = bool(search.return_date)
    want_mix = rt and search.use_one_way_mix
    want_mc = rt and search.use_open_jaw and len(plan.dest_groups) > 1 and p.supports_multi_city
    budgets = _split_budget(p.budget_limit, {"rt": True, "ow": want_mix or not rt, "mc": want_mc})

    async def guarded(coro, label: str) -> ProviderResult:
        try:
            return await coro
        except Exception as e:  # כשל של ספק/שלב אחד לא מפיל את החיפוש
            log.warning("%s %s failed: %s", p.name, label, e)
            return ProviderResult(notes=[f"{p.label} ({label}): {e}"])

    tasks = []
    if rt:
        tasks.append(guarded(p.round_trip(RoundTripRequest([search.origin], plan.dest_airports, plan.date_pairs),
                                          opts, budgets["rt"]), "הלוך-חזור"))
    else:
        tasks.append(guarded(p.one_way(OneWayRequest([search.origin], plan.dest_airports, plan.depart_dates),
                                       opts, budgets["ow"]), "כיוון אחד"))
    if want_mix:
        tag_out, tag_in = "mix_out", "mix_in"

        async def mix() -> ProviderResult:
            out = await p.one_way(OneWayRequest([search.origin], plan.dest_airports, plan.depart_dates), opts, budgets["ow"])
            back = await p.one_way(OneWayRequest(plan.dest_airports, [search.origin], plan.return_dates), opts, budgets["ow"])
            for o in out.offers:
                o.tags.append(tag_out)
            for o in back.offers:
                o.tags.append(tag_in)
            return ProviderResult(offers=out.offers + back.offers, notes=out.notes + back.notes)
        tasks.append(guarded(mix(), "One-Way Mix"))
    if want_mc:
        if p.supports_multi_airport:
            groups = [",".join(g) for g in plan.dest_groups]
        else:
            groups = [g[0] for g in plan.dest_groups]
        mc_pairs = plan.date_pairs if p.budget_limit <= 0 else plan.date_pairs[:1]
        tasks.append(guarded(p.multi_city(MultiCityRequest(search.origin, groups, groups, mc_pairs[:9]),
                                          opts, budgets["mc"]), "Open-Jaw"))
    for part in await asyncio.gather(*tasks):
        res.offers += part.offers
        res.notes += part.notes
        res.market_reference += part.market_reference

    # מחיר ייחוס שוק (Amadeus price metrics) — לשדה הראשי בלבד
    try:
        extra = CallBudget(1 if p.budget_limit > 0 else 0)
        mp = await p.market_price(search.origin, plan.dest_airports[0], search.depart_date, rt, opts, extra)
        if mp:
            res.market_reference.append((p.label, mp))
    except Exception as e:
        res.notes.append(f"{p.label} (מחיר שוק): {e}")
    return res


# ---------------------------------------------------------------- נרמול וסינון

def _apply_bag_fees(o: Offer, search: Search) -> None:
    s = get_settings()
    cur = s.currency
    fee, notes = 0.0, []
    n_legs = len(o.legs)
    pax = o.passengers
    if search.baggage in ("cabin", "checked") and o.baggage.cabin_bag is False:
        fee += convert(s.cabin_bag_fee, "USD", cur) * pax * n_legs
        notes.append("טרולי")
    if search.baggage == "checked" and o.baggage.checked_bags == 0:
        fee += convert(s.checked_bag_fee, "USD", cur) * pax * n_legs
        notes.append("מזוודה")
    if fee:
        o.bag_fee_estimate = round(fee, 0)
        o.price_total = round(o.base_price_total + fee, 0)
        o.baggage.note = (o.baggage.note + " · " if o.baggage.note else "") + f"נוספה הערכת עלות {' + '.join(notes)}"
    if search.baggage == "checked" and o.baggage.checked_bags is None:
        o.baggage.note = (o.baggage.note + " · " if o.baggage.note else "") + "מזוודה — לא ידוע, בדוק באתר"


def _layover_ok(o: Offer, search: Search) -> Optional[bool]:
    """None = לפסול; True/False = בטווח המועדף (1.5–4 שעות כברירת מחדל) או לא."""
    ok = True
    for leg in o.legs:
        for l in leg.layovers:
            if l.minutes < MIN_CONNECTION_MIN or l.minutes > MAX_CONNECTION_HOURS_HARD * 60:
                return None
            if not (search.min_layover_hours * 60 <= l.minutes <= search.max_layover_hours * 60):
                ok = False
    return ok


def _rank(o: Offer) -> float:
    pen = 0.0 if o.layover_ok else 0.07
    pen += 0.01 * sum(leg.stops for leg in o.legs)
    return o.price_total * (1 + pen)


def _combine_mix(out_offers: list[Offer], in_offers: list[Offer], plan: Plan, search: Search) -> list[Offer]:
    pairs = set(plan.date_pairs)
    out_offers = sorted(out_offers, key=_rank)[:12]
    in_offers = sorted(in_offers, key=_rank)[:12]
    combos = []
    for a in out_offers:
        for b in in_offers:
            if (a.legs[0].date, b.legs[0].date) not in pairs:
                continue
            tags = ["שני כרטיסים"]
            if city_key(a.legs[0].destination) != city_key(b.legs[0].origin):
                tags.append("Open-Jaw")
            elif a.legs[0].destination != b.legs[0].origin:
                tags.append("שדות שונים באותה עיר")
            if set(a.legs[0].airline_codes) != set(b.legs[0].airline_codes):
                tags.append("חברות שונות")
            note = " | ".join(x for x in [f"הלוך: {a.baggage.note}", f"חזור: {b.baggage.note}"] if x)
            combos.append(Offer(
                provider=a.provider if a.provider == b.provider else f"{a.provider}+{b.provider}",
                kind="one_way_mix", legs=[a.legs[0], b.legs[0]],
                price_total=a.price_total + b.price_total, base_price_total=a.base_price_total + b.base_price_total,
                bag_fee_estimate=a.bag_fee_estimate + b.bag_fee_estimate, currency=a.currency,
                passengers=a.passengers, tickets=2, tags=tags,
                layover_ok=a.layover_ok and b.layover_ok,
                baggage=BaggageInfo(cabin_bag=None if a.baggage.cabin_bag != b.baggage.cabin_bag else a.baggage.cabin_bag,
                                    checked_bags=min(a.baggage.checked_bags or 0, b.baggage.checked_bags or 0)
                                    if a.baggage.checked_bags is not None and b.baggage.checked_bags is not None else None,
                                    note=note)))
    combos.sort(key=_rank)
    return combos[:25]


def process_offers(raw: list[Offer], search: Search, plan: Plan) -> list[Offer]:
    s = get_settings()
    window_dep = set(plan.depart_dates)
    window_ret = set(plan.return_dates)
    clean: list[Offer] = []
    mix_out, mix_in = [], []
    for o in raw:
        if o.currency != s.currency:
            factor = convert(1.0, o.currency, s.currency)
            o.price_total = round(o.price_total * factor, 2)
            o.base_price_total = round(o.base_price_total * factor, 2)
            o.currency = s.currency
        if not plan.connections_allowed and any(l.stops > 0 for l in o.legs if l.details_known):
            continue
        if o.legs[0].date not in window_dep and "mix_in" not in o.tags:
            continue
        if search.return_date and len(o.legs) > 1 and o.legs[1].date not in window_ret:
            continue
        ok = _layover_ok(o, search)
        if ok is None:
            continue
        o.layover_ok = ok
        _apply_bag_fees(o, search)
        if "mix_out" in o.tags:
            mix_out.append(o)
        elif "mix_in" in o.tags:
            if o.legs[0].date in window_ret:
                mix_in.append(o)
        else:
            if o.kind == "open_jaw" and "Open-Jaw" not in o.tags:
                o.tags.append("Open-Jaw")
            clean.append(o)
    if mix_out and mix_in:
        clean += _combine_mix(mix_out, mix_in, plan, search)

    # ניקוי כפילויות (אותה טיסה מכמה ספקים) — נשמר הזול
    best: dict[str, Offer] = {}
    for o in clean:
        o.signature = offer_signature(o)
        if o.signature not in best or o.price_total < best[o.signature].price_total:
            best[o.signature] = o
    out = sorted(best.values(), key=_rank)
    return out


def date_matrix(offers: list[Offer]) -> dict:
    cells: dict[str, float] = {}
    for o in offers:
        if len(o.legs) < 2:
            continue
        k = f"{o.legs[0].date.isoformat()}|{o.legs[1].date.isoformat()}"
        pp = round(o.price_per_person, 0)
        if k not in cells or pp < cells[k]:
            cells[k] = pp
    deps = sorted({k.split("|")[0] for k in cells})
    rets = sorted({k.split("|")[1] for k in cells})
    return {"departs": deps, "returns": rets, "cells": cells}


# ---------------------------------------------------------------- ריצה

def is_good_day(search: Search, when: Optional[datetime] = None) -> bool:
    s = get_settings()
    when = when or datetime.now(ZoneInfo(s.timezone))
    days = search.good_days if search.good_days is not None else s.default_good_days
    return WEEKDAYS[when.weekday()] in days


async def run_search(search: Search, trigger: str = "manual", send_email: Optional[bool] = None,
                     providers: Optional[list[FlightProvider]] = None) -> RunSummary:
    """מריץ חיפוש בודד. trigger: manual / scheduled. ריצה מתוזמנת שולחת מייל רק על דיל חדש."""
    from .emailer import send_deals_email

    lock = _locks.setdefault(search.id, asyncio.Lock())
    if lock.locked():
        return RunSummary(run_id=0, search_id=search.id, trigger=trigger, status="skipped",
                          started_at=db.now(), skipped_reason="החיפוש כבר רץ כעת")
    async with lock:
        s = get_settings()
        run_id = db.start_run(search.id, trigger)
        summary = RunSummary(run_id=run_id, search_id=search.id, trigger=trigger, status="running",
                             started_at=db.now(), budget_label=budget_label(search))
        try:
            plan = build_plan(search)
            if not plan.depart_dates or (search.return_date and not plan.date_pairs):
                raise ValueError("כל תאריכי החיפוש כבר עברו — עדכן את התאריכים")
            providers = providers or build_providers(s)
            opts = SearchOptions(adults=search.adults, children=search.children, currency=s.currency,
                                 max_stops=plan.max_stops, baggage=search.baggage)
            results = await asyncio.gather(*[_collect_provider(p, search, plan, opts) for p in providers])
            raw, market = [], []
            for r in results:
                raw += r.offers
                summary.provider_notes += r.notes
                market += r.market_reference
            offers = process_offers(raw, search, plan)
            history = db.price_history(search.id)
            ref = seasonal_reference(search, plan.dest_airports, market, history, plan.connections_allowed)
            summary.reference = ref
            for o in offers:
                evaluate_offer(o, search, ref)
                o.links = build_links(o, search.adults, search.children, s.currency, not plan.connections_allowed)
            if offers:
                db.add_price_history(search.id, [o.price_per_person for o in offers[:60]], s.currency)
            # דילים קודם, אח"כ לפי דירוג
            offers.sort(key=lambda o: (not o.is_deal, _rank(o)))
            summary.offers = offers[:MAX_OFFERS_STORED]
            summary.date_matrix = date_matrix(offers)
            deals = [o for o in offers if o.is_deal]
            summary.deals_count = len(deals)
            new_deals = []
            for o in deals:
                prev = db.last_alert(search.id, o.signature)
                if prev is None or o.price_total <= prev * (1 - s.realert_drop_pct / 100):
                    new_deals.append(o)
            summary.new_deals_count = len(new_deals)
            summary.status = "partial" if (summary.provider_notes and not offers) else "ok"
            if not offers:
                summary.provider_notes.append("לא נמצאו טיסות שעומדות בתנאי החיפוש")

            should_email = (trigger == "scheduled" and bool(new_deals)) if send_email is None else send_email
            if should_email and s.email_configured:
                top = (new_deals or deals or offers)[:5]
                try:
                    await send_deals_email(search, summary, top)
                    summary.emailed = True
                    db.record_alerts(search.id, [o for o in top if o.is_deal])
                except Exception as e:
                    summary.provider_notes.append(f"שליחת מייל נכשלה: {e}")
            elif should_email:
                summary.provider_notes.append("נמצא דיל אך המייל לא מוגדר (.env)")
        except Exception as e:
            log.error("search %s failed: %s\n%s", search.id, e, traceback.format_exc())
            summary.status = "error"
            summary.error = str(e)
        summary.finished_at = db.now()
        db.finish_run(summary)
        db.mark_search_run(search.id, summary.status, summary.error)
        return summary


async def run_all(trigger: str = "manual") -> list[RunSummary]:
    """מריץ את כל החיפושים הפעילים במקביל; כל חיפוש עצמאי (כשל אחד לא עוצר אחרים)."""
    searches = db.list_searches(active_only=True)
    if trigger == "scheduled":
        skipped = [x for x in searches if not is_good_day(x)]
        for x in skipped:
            log.info("search %s skipped: not a good search day", x.id)
        searches = [x for x in searches if is_good_day(x)]
    results = await asyncio.gather(*[run_search(x, trigger) for x in searches], return_exceptions=True)
    out = []
    for x, r in zip(searches, results):
        if isinstance(r, BaseException):
            out.append(RunSummary(run_id=0, search_id=x.id, trigger=trigger, status="error",
                                  started_at=db.now(), error=str(r)))
        else:
            out.append(r)
    return out
