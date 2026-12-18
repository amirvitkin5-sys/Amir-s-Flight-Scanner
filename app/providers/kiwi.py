"""מתאם Kiwi.com Tequila — טווחי תאריכים מובנים, שילובי לואו-קוסט ו"קונקשן וירטואלי".

⚠️ מאז 2024 הגישה ל-Tequila ניתנת לשותפי B2B בלבד (אין הרשמה עצמית). המתאם פעיל אם יש לך מפתח.
GET https://api.tequila.kiwi.com/v2/search  (header: apikey)
- fly_to מקבל כמה שדות בפסיק; date_from/date_to + return_from/return_to = כל מטריצת הגמישות בקריאה אחת.
"""
from __future__ import annotations

from datetime import date

from ..models import BaggageInfo, Layover, Leg, Offer
from .base import (BudgetExhausted, CallBudget, FlightProvider, OneWayRequest, ProviderResult, RoundTripRequest,
                   SearchOptions)
from .http_util import client, parse_dt, raise_for

URL = "https://api.tequila.kiwi.com/v2/search"


def _d(x: date) -> str:
    return x.strftime("%d/%m/%Y")


class KiwiProvider(FlightProvider):
    name = "kiwi"
    label = "Kiwi.com Tequila"
    supports_multi_airport = True
    supports_date_range = True

    def __init__(self, api_key: str, budget_limit: int = 12):
        super().__init__(budget_limit)
        self.api_key = api_key

    async def _call(self, params: dict, opts: SearchOptions, budget: CallBudget) -> dict:
        budget.take()
        p = dict(adults=opts.adults, children=opts.children, curr=opts.currency, limit=60, sort="price",
                 max_stopovers=opts.max_stops, **params)
        if opts.baggage == "checked":
            p["adult_hold_bag"] = ",".join(["1"] * opts.adults)
        if opts.baggage in ("cabin", "checked"):
            p["adult_hand_bag"] = ",".join(["1"] * opts.adults)
        async with client() as c:
            r = await c.get(URL, params=p, headers={"apikey": self.api_key})
        raise_for(r, "Kiwi")
        return r.json()

    def _legs(self, route: list[dict]) -> list[Leg]:
        legs = []
        for direction in (0, 1):
            segs = [s for s in route if int(s.get("return", 0)) == direction]
            if not segs:
                continue
            lays = []
            for a, b in zip(segs, segs[1:]):
                arr, dep = parse_dt(a.get("local_arrival")), parse_dt(b.get("local_departure"))
                if arr and dep:
                    lays.append(Layover(airport=a["flyTo"], minutes=int((dep - arr).total_seconds() // 60)))
            dep0 = parse_dt(segs[0].get("local_departure"))
            codes = list(dict.fromkeys(s.get("airline", "") for s in segs))
            legs.append(Leg(origin=segs[0]["flyFrom"], destination=segs[-1]["flyTo"], depart_at=dep0,
                            arrive_at=parse_dt(segs[-1].get("local_arrival")), date=dep0.date() if dep0 else date.today(),
                            airlines=codes, airline_codes=codes,
                            flight_numbers=[f"{s.get('airline', '')}{s.get('flight_no', '')}" for s in segs],
                            stops=len(segs) - 1, layovers=lays))
        return legs

    def _parse(self, data: dict, opts: SearchOptions, kind: str) -> list[Offer]:
        out = []
        for it in data.get("data", []):
            legs = self._legs(it.get("route", []))
            if not legs:
                continue
            price = float(it["price"])
            k = kind
            if kind == "round_trip" and len(legs) == 2 and legs[0].destination != legs[1].origin:
                k = "open_jaw"
            out.append(Offer(provider=self.name, kind=k, legs=legs, price_total=price, base_price_total=price,
                             currency=opts.currency, passengers=opts.passengers, booking_url=it.get("deep_link"),
                             tickets=1 if not it.get("virtual_interlining") else 2,
                             baggage=BaggageInfo(cabin_bag=opts.baggage in ("cabin", "checked"),
                                                 checked_bags=1 if opts.baggage == "checked" else 0,
                                                 note="המחיר כולל את הכבודה שנבחרה (Kiwi)")))
        return out

    async def round_trip(self, req: RoundTripRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        if not req.date_pairs:
            return res
        deps = [p[0] for p in req.date_pairs]
        rets = [p[1] for p in req.date_pairs]
        try:
            data = await self._call(dict(fly_from=",".join(req.origins), fly_to=",".join(req.destinations),
                                         date_from=_d(min(deps)), date_to=_d(max(deps)),
                                         return_from=_d(min(rets)), return_to=_d(max(rets))), opts, budget)
            res.offers = self._parse(data, opts, "round_trip")
        except BudgetExhausted:
            res.notes.append(f"{self.label}: מכסה הסתיימה")
        return res

    async def one_way(self, req: OneWayRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        if not req.dates:
            return res
        try:
            data = await self._call(dict(fly_from=",".join(req.origins), fly_to=",".join(req.destinations),
                                         date_from=_d(min(req.dates)), date_to=_d(max(req.dates))), opts, budget)
            res.offers = self._parse(data, opts, "one_way")
        except BudgetExhausted:
            res.notes.append(f"{self.label}: מכסה הסתיימה")
        return res
