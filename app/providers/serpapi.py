"""מתאם SerpApi — Google Flights (engine=google_flights).

תיעוד: https://serpapi.com/google-flights-api
- departure_id / arrival_id מקבלים כמה שדות מופרדים בפסיק → שאילתה אחת לכל שדות היעד (שדות סמוכים בחינם).
- type: 1=הלוך-חזור, 2=כיוון אחד, 3=Multi-City (multi_city_json).
- stops: 1=ישיר בלבד, 2=עד עצירה אחת.
- price_insights.typical_price_range → מחיר ייחוס שוק.
הערה: בהלוך-חזור Google מחזיר פרטי הלוך בלבד (פרטי החזור דורשים קריאה נוספת עם departure_token);
המחיר הוא מחיר הלוך-חזור מלא.
"""
from __future__ import annotations

import json
from datetime import date

from ..models import BaggageInfo, Layover, Leg, Offer
from .base import (BudgetExhausted, CallBudget, FlightProvider, MultiCityRequest, OneWayRequest, ProviderResult,
                   RoundTripRequest, SearchOptions)
from .http_util import client, parse_dt, raise_for

URL = "https://serpapi.com/search.json"


class SerpApiProvider(FlightProvider):
    name = "serpapi"
    label = "Google Flights (SerpApi)"
    supports_multi_airport = True
    supports_multi_city = True

    def __init__(self, api_key: str, budget_limit: int = 12):
        super().__init__(budget_limit)
        self.api_key = api_key

    def _params(self, opts: SearchOptions, **extra) -> dict:
        p = dict(engine="google_flights", api_key=self.api_key, currency=opts.currency, hl="en", gl="il",
                 adults=opts.adults, children=opts.children, stops=1 if opts.max_stops == 0 else 2)
        if opts.baggage in ("cabin", "checked"):
            p["bags"] = 1  # מספר טרולים — Google מוסיף את עלות הטרולי למחיר
        p.update(extra)
        return p

    async def _call(self, params: dict, budget: CallBudget) -> dict:
        budget.take()
        async with client() as c:
            r = await c.get(URL, params=params)
        raise_for(r, "SerpApi")
        data = r.json()
        if data.get("error"):
            raise RuntimeError("SerpApi: provider rejected the search; check the provider dashboard")
        return data

    def _parse(self, data: dict, opts: SearchOptions, kind: str, d: date, ret: date | None,
               ret_origin: str | None = None) -> ProviderResult:
        res = ProviderResult()
        for f in (data.get("best_flights") or []) + (data.get("other_flights") or []):
            segs = f.get("flights") or []
            if not segs or f.get("price") is None:
                continue
            first, last = segs[0], segs[-1]
            lays = [Layover(airport=l.get("id", "?"), minutes=int(l.get("duration", 0))) for l in f.get("layovers") or []]
            ext = " ".join(" ".join(s.get("extensions") or []) for s in segs).lower()
            out = Leg(
                origin=first["departure_airport"]["id"], destination=last["arrival_airport"]["id"],
                depart_at=parse_dt(first["departure_airport"].get("time")),
                arrive_at=parse_dt(last["arrival_airport"].get("time")), date=d,
                airlines=list(dict.fromkeys(s.get("airline", "") for s in segs)),
                airline_codes=list(dict.fromkeys((s.get("flight_number") or "  ")[:2].strip() for s in segs)),
                flight_numbers=[(s.get("flight_number") or "").replace(" ", "") for s in segs],
                stops=len(segs) - 1, layovers=lays, duration_minutes=f.get("total_duration"),
            )
            legs = [out]
            if ret:
                legs.append(Leg(origin=ret_origin or out.destination, destination=out.origin, date=ret,
                                details_known=False))
            cabin = None if "carry-on" not in ext else ("not included" not in ext)
            bag = BaggageInfo(cabin_bag=cabin, note="לפי Google Flights" + (" — טרולי לא כלול" if cabin is False else ""))
            price = float(f["price"])
            res.offers.append(Offer(provider=self.name, kind=kind, legs=legs, price_total=price, base_price_total=price,
                                    currency=opts.currency, passengers=opts.passengers, baggage=bag,
                                    booking_url=data.get("search_metadata", {}).get("google_flights_url")))
        rng = (data.get("price_insights") or {}).get("typical_price_range")
        if rng and len(rng) == 2:
            res.market_reference.append(("Google Flights", (rng[0] + rng[1]) / 2 / max(opts.passengers, 1)))
        return res

    async def round_trip(self, req: RoundTripRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        total = ProviderResult()
        for d, rt in req.date_pairs:
            try:
                data = await self._call(self._params(opts, type=1, departure_id=",".join(req.origins),
                                                     arrival_id=",".join(req.destinations),
                                                     outbound_date=d.isoformat(), return_date=rt.isoformat()), budget)
            except BudgetExhausted:
                total.notes.append(f"{self.label}: נעצר לאחר {budget.used} קריאות (מכסה לריצה)")
                break
            part = self._parse(data, opts, "round_trip", d, rt)
            total.offers += part.offers
            total.market_reference += part.market_reference
        return total

    async def one_way(self, req: OneWayRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        total = ProviderResult()
        for d in req.dates:
            try:
                data = await self._call(self._params(opts, type=2, departure_id=",".join(req.origins),
                                                     arrival_id=",".join(req.destinations),
                                                     outbound_date=d.isoformat()), budget)
            except BudgetExhausted:
                total.notes.append(f"{self.label}: מכסת קריאות לכיוון אחד הסתיימה")
                break
            part = self._parse(data, opts, "one_way", d, None)
            total.offers += part.offers
        return total

    async def multi_city(self, req: MultiCityRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        total = ProviderResult()
        for d, rt in req.date_pairs:
            for out_dest in req.out_destinations:
                for in_orig in req.in_origins:
                    if out_dest == in_orig:
                        continue
                    mc = [{"departure_id": req.origin, "arrival_id": out_dest, "date": d.isoformat()},
                          {"departure_id": in_orig, "arrival_id": req.origin, "date": rt.isoformat()}]
                    try:
                        data = await self._call(self._params(opts, type=3, multi_city_json=json.dumps(mc)), budget)
                    except BudgetExhausted:
                        total.notes.append(f"{self.label}: מכסת Open-Jaw הסתיימה")
                        return total
                    total.offers += self._parse(data, opts, "open_jaw", d, rt, ret_origin=in_orig).offers
        return total
