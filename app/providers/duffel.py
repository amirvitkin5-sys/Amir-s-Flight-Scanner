"""מתאם Duffel (NDC + לואו-קוסט, Multi-City מובנה).

תיעוד: https://duffel.com/docs/api/offer-requests
POST /air/offer_requests?return_offers=true  (Duffel-Version: v2)
כל slice הוא כיוון: הלוך-חזור = 2 slices, Open-Jaw = 2 slices עם ערים שונות.
"""
from __future__ import annotations

from datetime import date

from ..config import convert
from ..models import BaggageInfo, Layover, Leg, Offer
from .base import (BudgetExhausted, CallBudget, FlightProvider, MultiCityRequest, OneWayRequest, ProviderResult,
                   RoundTripRequest, SearchOptions)
from .http_util import client, iso_duration_minutes, parse_dt, raise_for

URL = "https://api.duffel.com/air/offer_requests"


class DuffelProvider(FlightProvider):
    name = "duffel"
    label = "Duffel"
    supports_multi_city = True

    def __init__(self, token: str, budget_limit: int = 12):
        super().__init__(budget_limit)
        self.token = token

    async def _search(self, slices: list[dict], opts: SearchOptions, budget: CallBudget, kind: str) -> list[Offer]:
        budget.take()
        pax = [{"type": "adult"}] * opts.adults + [{"age": 8}] * opts.children
        body = {"data": {"slices": slices, "passengers": pax, "cabin_class": "economy",
                         "max_connections": 0 if opts.max_stops == 0 else 1}}
        async with client() as c:
            r = await c.post(URL, params={"return_offers": "true", "supplier_timeout": 20000}, json=body,
                             headers={"Authorization": f"Bearer {self.token}", "Duffel-Version": "v2",
                                      "Accept": "application/json"})
        raise_for(r, "Duffel")
        return self._parse(r.json().get("data", {}), opts, kind)

    def _parse(self, data: dict, opts: SearchOptions, kind: str) -> list[Offer]:
        offers = []
        for o in (data.get("offers") or [])[:30]:
            legs, checked, cabin = [], None, None
            for sl in o.get("slices", []):
                segs = sl.get("segments", [])
                if not segs:
                    continue
                lays = []
                for a, b in zip(segs, segs[1:]):
                    arr, dep = parse_dt(a.get("arriving_at")), parse_dt(b.get("departing_at"))
                    if arr and dep:
                        lays.append(Layover(airport=a["destination"]["iata_code"], minutes=int((dep - arr).total_seconds() // 60)))
                codes = list(dict.fromkeys(s["marketing_carrier"]["iata_code"] for s in segs))
                dep0 = parse_dt(segs[0].get("departing_at"))
                legs.append(Leg(origin=segs[0]["origin"]["iata_code"], destination=segs[-1]["destination"]["iata_code"],
                                depart_at=dep0, arrive_at=parse_dt(segs[-1].get("arriving_at")),
                                date=dep0.date() if dep0 else date.today(),
                                airlines=list(dict.fromkeys(s["marketing_carrier"]["name"] for s in segs)),
                                airline_codes=codes,
                                flight_numbers=[f"{s['marketing_carrier']['iata_code']}{s['marketing_carrier_flight_number']}" for s in segs],
                                stops=len(segs) - 1, layovers=lays, duration_minutes=iso_duration_minutes(sl.get("duration"))))
                for p in (segs[0].get("passengers") or [])[:1]:
                    for b in p.get("baggages", []):
                        if b.get("type") == "checked":
                            checked = int(b.get("quantity", 0))
                        if b.get("type") == "carry_on":
                            cabin = int(b.get("quantity", 0)) > 0
            amount = float(o["total_amount"])
            price = round(convert(amount, o.get("total_currency", opts.currency), opts.currency), 2)
            offers.append(Offer(provider=self.name, kind=kind, legs=legs, price_total=price, base_price_total=price,
                                currency=opts.currency, passengers=opts.passengers,
                                baggage=BaggageInfo(cabin_bag=cabin, checked_bags=checked, note="לפי Duffel")))
        return offers

    async def round_trip(self, req: RoundTripRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        try:
            for d, rt in req.date_pairs:
                for o in req.origins:
                    for dest in req.destinations:
                        res.offers += await self._search(
                            [{"origin": o, "destination": dest, "departure_date": d.isoformat()},
                             {"origin": dest, "destination": o, "departure_date": rt.isoformat()}], opts, budget, "round_trip")
        except BudgetExhausted:
            res.notes.append(f"{self.label}: נעצר לאחר {budget.used} קריאות (מכסה לריצה)")
        return res

    async def one_way(self, req: OneWayRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        try:
            for d in req.dates:
                for o in req.origins:
                    for dest in req.destinations:
                        res.offers += await self._search(
                            [{"origin": o, "destination": dest, "departure_date": d.isoformat()}], opts, budget, "one_way")
        except BudgetExhausted:
            res.notes.append(f"{self.label}: מכסת כיוון אחד הסתיימה")
        return res

    async def multi_city(self, req: MultiCityRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        try:
            for d, rt in req.date_pairs:
                for out_dest in req.out_destinations:
                    for in_orig in req.in_origins:
                        if out_dest == in_orig:
                            continue
                        res.offers += await self._search(
                            [{"origin": req.origin, "destination": out_dest, "departure_date": d.isoformat()},
                             {"origin": in_orig, "destination": req.origin, "departure_date": rt.isoformat()}],
                            opts, budget, "open_jaw")
        except BudgetExhausted:
            res.notes.append(f"{self.label}: מכסת Open-Jaw הסתיימה")
        return res
