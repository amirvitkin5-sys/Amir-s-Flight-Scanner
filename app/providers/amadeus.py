"""מתאם Amadeus (Flight Offers Search + Itinerary Price Metrics).

⚠️ פורטל ה-Self-Service של Amadeus נסגר ב-2026 (מפתחות Self-Service הושבתו). המתאם נשמר
לחשבונות Enterprise / סביבות תואמות — הגדר AMADEUS_BASE_URL בהתאם לחוזה שלך.
- GET  /v2/shopping/flight-offers              — הלוך-חזור / כיוון אחד
- POST /v2/shopping/flight-offers              — Multi-City (Open-Jaw)
- GET  /v1/analytics/itinerary-price-metrics   — רבעוני מחיר היסטוריים (מחיר ייחוס עונתי)
"""
from __future__ import annotations

import time
from datetime import date

from ..models import BaggageInfo, Layover, Leg, Offer
from .base import (BudgetExhausted, CallBudget, FlightProvider, MultiCityRequest, OneWayRequest, ProviderResult,
                   RoundTripRequest, SearchOptions)
from .http_util import client, iso_duration_minutes, parse_dt, raise_for


class AmadeusProvider(FlightProvider):
    name = "amadeus"
    label = "Amadeus"
    supports_multi_city = True

    def __init__(self, client_id: str, client_secret: str, base_url: str, budget_limit: int = 12):
        super().__init__(budget_limit)
        self.client_id, self.client_secret = client_id, client_secret
        self.base = base_url.rstrip("/")
        self._token: tuple[str, float] | None = None

    async def _auth(self) -> str:
        if self._token and self._token[1] > time.time() + 30:
            return self._token[0]
        async with client() as c:
            r = await c.post(f"{self.base}/v1/security/oauth2/token",
                             data={"grant_type": "client_credentials", "client_id": self.client_id,
                                   "client_secret": self.client_secret})
        raise_for(r, "Amadeus auth")
        j = r.json()
        self._token = (j["access_token"], time.time() + int(j.get("expires_in", 1700)))
        return self._token[0]

    async def _request(self, method: str, path: str, budget: CallBudget, **kw) -> dict:
        budget.take()
        token = await self._auth()
        async with client() as c:
            r = await c.request(method, f"{self.base}{path}", headers={"Authorization": f"Bearer {token}"}, **kw)
        raise_for(r, "Amadeus")
        return r.json()

    def _parse(self, data: dict, opts: SearchOptions, kind: str) -> list[Offer]:
        carriers = (data.get("dictionaries") or {}).get("carriers", {})
        offers = []
        for o in data.get("data", []):
            legs = []
            for it in o.get("itineraries", []):
                segs = it.get("segments", [])
                if not segs:
                    continue
                lays = []
                for a, b in zip(segs, segs[1:]):
                    arr, dep = parse_dt(a["arrival"]["at"]), parse_dt(b["departure"]["at"])
                    if arr and dep:
                        lays.append(Layover(airport=a["arrival"]["iataCode"], minutes=int((dep - arr).total_seconds() // 60)))
                dep0 = parse_dt(segs[0]["departure"]["at"])
                codes = list(dict.fromkeys(s["carrierCode"] for s in segs))
                legs.append(Leg(origin=segs[0]["departure"]["iataCode"], destination=segs[-1]["arrival"]["iataCode"],
                                depart_at=dep0, arrive_at=parse_dt(segs[-1]["arrival"]["at"]),
                                date=dep0.date() if dep0 else date.today(),
                                airlines=[carriers.get(c, c) for c in codes], airline_codes=codes,
                                flight_numbers=[f"{s['carrierCode']}{s['number']}" for s in segs],
                                stops=len(segs) - 1, layovers=lays, duration_minutes=iso_duration_minutes(it.get("duration"))))
            checked = None
            try:
                fd = o["travelerPricings"][0]["fareDetailsBySegment"][0]
                checked = int((fd.get("includedCheckedBags") or {}).get("quantity", 0))
            except (KeyError, IndexError, ValueError):
                pass
            price = float(o["price"]["grandTotal"])
            offers.append(Offer(provider=self.name, kind=kind, legs=legs, price_total=price, base_price_total=price,
                                currency=o["price"].get("currency", opts.currency), passengers=opts.passengers,
                                baggage=BaggageInfo(cabin_bag=True, checked_bags=checked,
                                                    note=f"מזוודות כלולות: {checked}" if checked is not None else "")))
        return offers

    def _base_params(self, opts: SearchOptions) -> dict:
        p = dict(adults=opts.adults, currencyCode=opts.currency, max=15)
        if opts.children:
            p["children"] = opts.children
        if opts.max_stops == 0:
            p["nonStop"] = "true"
        return p

    async def round_trip(self, req: RoundTripRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        try:
            for d, rt in req.date_pairs:
                for o in req.origins:
                    for dest in req.destinations:
                        data = await self._request("GET", "/v2/shopping/flight-offers", budget, params=dict(
                            self._base_params(opts), originLocationCode=o, destinationLocationCode=dest,
                            departureDate=d.isoformat(), returnDate=rt.isoformat()))
                        res.offers += self._parse(data, opts, "round_trip")
        except BudgetExhausted:
            res.notes.append(f"{self.label}: נעצר לאחר {budget.used} קריאות (מכסה לריצה)")
        return res

    async def one_way(self, req: OneWayRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        try:
            for d in req.dates:
                for o in req.origins:
                    for dest in req.destinations:
                        data = await self._request("GET", "/v2/shopping/flight-offers", budget, params=dict(
                            self._base_params(opts), originLocationCode=o, destinationLocationCode=dest,
                            departureDate=d.isoformat()))
                        res.offers += self._parse(data, opts, "one_way")
        except BudgetExhausted:
            res.notes.append(f"{self.label}: מכסת כיוון אחד הסתיימה")
        return res

    async def multi_city(self, req: MultiCityRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        travelers = [{"id": str(i + 1), "travelerType": "ADULT"} for i in range(opts.adults)]
        travelers += [{"id": str(opts.adults + i + 1), "travelerType": "CHILD"} for i in range(opts.children)]
        try:
            for d, rt in req.date_pairs:
                for out_dest in req.out_destinations:
                    for in_orig in req.in_origins:
                        if out_dest == in_orig:
                            continue
                        body = {
                            "currencyCode": opts.currency,
                            "originDestinations": [
                                {"id": "1", "originLocationCode": req.origin, "destinationLocationCode": out_dest,
                                 "departureDateTimeRange": {"date": d.isoformat()}},
                                {"id": "2", "originLocationCode": in_orig, "destinationLocationCode": req.origin,
                                 "departureDateTimeRange": {"date": rt.isoformat()}}],
                            "travelers": travelers, "sources": ["GDS"],
                            "searchCriteria": {"maxFlightOffers": 10, **({"flightFilters": {"connectionRestriction": {"maxNumberOfConnections": 0}}} if opts.max_stops == 0 else {})},
                        }
                        data = await self._request("POST", "/v2/shopping/flight-offers", budget, json=body)
                        res.offers += self._parse(data, opts, "open_jaw")
        except BudgetExhausted:
            res.notes.append(f"{self.label}: מכסת Open-Jaw הסתיימה")
        return res

    async def market_price(self, origin, destination, depart, round_trip, opts, budget) -> float | None:
        data = await self._request("GET", "/v1/analytics/itinerary-price-metrics", budget, params=dict(
            originIataCode=origin, destinationIataCode=destination, departureDate=depart.isoformat(),
            currencyCode=opts.currency, oneWay="false" if round_trip else "true"))
        for m in (data.get("data") or [{}])[0].get("priceMetrics", []):
            if m.get("quartileRanking") == "MEDIUM":
                return float(m["amount"])
        return None
