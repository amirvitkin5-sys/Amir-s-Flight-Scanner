"""ספק דמו עשיר — מחירים ריאליסטיים ודטרמיניסטיים (משתנים בין ריצות בוקר/ערב), ללא מפתחות API."""
from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, timedelta

from ..airports import AIRPORTS, haversine_km
from ..models import BaggageInfo, Layover, Leg, Offer
from ..pricing import heuristic_price_per_person
from .base import (CallBudget, FlightProvider, MultiCityRequest, OneWayRequest, ProviderResult,
                   RoundTripRequest, SearchOptions)

# חברות לואו-קוסט: פריט אישי בלבד כברירת מחדל
LOW_COST = {"FR", "W6", "U2", "PC", "VY", "HV"}
CARRIER_NAMES = {
    "LY": "אל על", "IZ": "ארקיע", "6H": "ישראייר", "AZ": "ITA Airways", "FR": "Ryanair",
    "W6": "Wizz Air", "U2": "easyJet", "A3": "Aegean", "TK": "Turkish Airlines", "PC": "Pegasus",
    "LH": "Lufthansa", "OS": "Austrian", "LX": "SWISS", "AF": "Air France", "KL": "KLM",
    "EK": "Emirates", "FZ": "flydubai", "UA": "United", "DL": "Delta", "TG": "Thai Airways",
    "VY": "Vueling", "BA": "British Airways",
}
# מי טס ישיר מתל אביב לאן (בקירוב, לצורכי דמו)
DIRECT_CARRIERS = {
    "FCO": ["LY", "AZ", "W6", "6H", "IZ"], "CIA": ["FR", "W6"], "MXP": ["LY", "U2", "6H", "W6"],
    "LIN": ["AZ"], "BGY": ["FR", "W6"], "VCE": ["LY", "U2", "IZ"], "TSF": ["FR"],
    "VRN": ["6H", "IZ"], "BLQ": ["FR", "6H"], "NAP": ["LY", "U2", "W6", "6H"], "BRI": ["FR", "W6"],
    "CTA": ["W6", "6H"], "PMO": ["FR"], "FLR": [], "PSA": ["FR"],
    "ATH": ["LY", "A3", "IZ", "6H", "W6"], "LCA": ["LY", "IZ", "6H", "CY"], "VIE": ["LY", "OS", "W6"],
    "MUC": ["LY", "LH"], "FRA": ["LY", "LH"], "BER": ["LY", "U2"], "ZRH": ["LY", "LX"],
    "CDG": ["LY", "AF"], "ORY": ["U2"], "AMS": ["LY", "KL"], "LHR": ["LY", "BA"], "LTN": ["U2", "W6"],
    "MAD": ["LY", "IZ"], "BCN": ["LY", "VY"], "LIS": ["LY"], "PRG": ["LY", "6H"], "BUD": ["LY", "W6"],
    "IST": ["TK"], "SAW": ["PC"], "DXB": ["LY", "FZ"], "JFK": ["LY", "DL"], "EWR": ["LY", "UA"],
    "BKK": ["LY"], "LAX": ["LY"], "MIA": ["LY"], "DEL": ["LY"], "NRT": ["LY"],
}
HUBS = [("ATH", "A3"), ("IST", "TK"), ("VIE", "OS"), ("MUC", "LH"), ("ZRH", "LX"), ("FRA", "LH"), ("DXB", "EK")]


def _rng(*parts) -> random.Random:
    # זרע משתנה בין בוקר לערב כדי לדמות שינויי מחיר בין הריצות המתוזמנות
    now = datetime.now()
    slot = f"{now.date().isoformat()}-{'am' if now.hour < 13 else 'pm'}"
    h = hashlib.sha256("|".join(map(str, parts + (slot,))).encode()).hexdigest()
    return random.Random(int(h[:12], 16))


def _flight_minutes(a: str, b: str) -> int:
    km = haversine_km(a, b) or 2500
    return int(km / 780 * 60 + 35)


class MockProvider(FlightProvider):
    name = "mock"
    label = "Demo (Mock)"
    supports_multi_airport = True
    supports_multi_city = True
    supports_date_range = True

    def __init__(self, budget_limit: int = 0):
        super().__init__(0)  # ללא הגבלת קריאות

    # ---- בניית מקטע ----
    def _leg(self, r: random.Random, orig: str, dest: str, d: date, carrier: str,
             hub: tuple[str, str] | None) -> Leg:
        hour = r.choice([5, 6, 7, 9, 11, 13, 15, 17, 19, 21, 23])
        dep = datetime(d.year, d.month, d.day, hour, r.choice([0, 10, 25, 40, 55]))
        if hub:
            hub_code, hub_carrier = hub
            m1 = _flight_minutes(orig, hub_code)
            lay = r.choice([55, 80, 110, 135, 170, 220, 280, 390, 560])
            m2 = _flight_minutes(hub_code, dest)
            total = m1 + lay + m2
            leg = Leg(origin=orig, destination=dest, depart_at=dep, arrive_at=dep + timedelta(minutes=total), date=d,
                      airlines=[CARRIER_NAMES.get(hub_carrier, hub_carrier)], airline_codes=[hub_carrier],
                      flight_numbers=[f"{hub_carrier}{r.randint(100, 1999)}", f"{hub_carrier}{r.randint(100, 1999)}"],
                      stops=1, layovers=[Layover(airport=hub_code, minutes=lay)], duration_minutes=total)
        else:
            m = _flight_minutes(orig, dest)
            leg = Leg(origin=orig, destination=dest, depart_at=dep, arrive_at=dep + timedelta(minutes=m), date=d,
                      airlines=[CARRIER_NAMES.get(carrier, carrier)], airline_codes=[carrier],
                      flight_numbers=[f"{carrier}{r.randint(100, 999)}"], stops=0, duration_minutes=m)
        return leg

    def _baggage(self, carrier: str, r: random.Random) -> BaggageInfo:
        if carrier in LOW_COST:
            return BaggageInfo(personal_item=True, cabin_bag=False, checked_bags=0,
                               note="פריט אישי בלבד (לואו-קוסט) — טרולי ומזוודה בתשלום")
        if carrier in ("6H", "IZ"):
            return BaggageInfo(cabin_bag=True, checked_bags=0, note="טרולי כלול, מזוודה בתשלום")
        has_checked = r.random() < 0.55
        return BaggageInfo(cabin_bag=True, checked_bags=1 if has_checked else 0,
                           note="טרולי + מזוודה כלולים" if has_checked else "טרולי כלול (תעריף Light)")

    def _carrier_options(self, orig: str, dest: str, opts: SearchOptions, r: random.Random):
        directs = DIRECT_CARRIERS.get(dest if orig == "TLV" else orig, [])
        if orig != "TLV" and dest != "TLV":
            directs = ["FR", "W6"]
        options: list[tuple[str, tuple[str, str] | None]] = [(c, None) for c in directs]
        if opts.max_stops > 0 or not directs:
            hubs = [h for h in HUBS if h[0] not in (orig, dest)]
            for h in r.sample(hubs, k=min(3, len(hubs))):
                options.append((h[1], h))
        return options

    def _price_factor(self, carrier: str, hub, r: random.Random, d: date) -> float:
        f = r.uniform(0.80, 1.38)
        if carrier in LOW_COST:
            f *= 0.84
        elif carrier in ("LY",):
            f *= 1.12
        if hub:
            f *= 0.88
        if d.weekday() in (1, 2):  # שלישי/רביעי זולים יותר
            f *= 0.93
        return f

    async def round_trip(self, req: RoundTripRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        for (d, rt) in req.date_pairs:
            for orig in req.origins:
                for dest in req.destinations:
                    if dest not in AIRPORTS:
                        continue
                    r = _rng("rt", orig, dest, d, rt)
                    base = heuristic_price_per_person(orig, dest, d, rt, opts.max_stops == 0, opts.currency)
                    hub_seen = False
                    for i, (carrier, hub) in enumerate(self._carrier_options(orig, dest, opts, r)):
                        # לא כל חברה זמינה בכל תאריך (אבל תמיד יש לפחות אופציה ישירה אחת ואחת עם קונקשן)
                        first_of_type = i == 0 or (hub is not None and not hub_seen)
                        hub_seen = hub_seen or hub is not None
                        if r.random() < 0.25 and not first_of_type:
                            continue
                        out = self._leg(r, orig, dest, d, carrier, hub)
                        back = self._leg(r, dest, orig, rt, carrier, hub)
                        pp = base * self._price_factor(carrier, hub, r, d)
                        total = round(pp * opts.passengers, 0)
                        res.offers.append(Offer(provider=self.name, kind="round_trip", legs=[out, back],
                                                price_total=total, base_price_total=total, currency=opts.currency,
                                                passengers=opts.passengers, baggage=self._baggage(carrier, r)))
        return res

    async def one_way(self, req: OneWayRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        for d in req.dates:
            for orig in req.origins:
                for dest in req.destinations:
                    if dest not in AIRPORTS or orig not in AIRPORTS:
                        continue
                    r = _rng("ow", orig, dest, d)
                    base = heuristic_price_per_person(orig, dest, d, None, opts.max_stops == 0, opts.currency)
                    for carrier, hub in self._carrier_options(orig, dest, opts, r):
                        if r.random() < 0.3:
                            continue
                        leg = self._leg(r, orig, dest, d, carrier, hub)
                        f = self._price_factor(carrier, hub, r, d)
                        if carrier in LOW_COST:
                            f *= 0.95  # כיוון אחד בלואו-קוסט זול במיוחד
                        total = round(base * f * opts.passengers, 0)
                        res.offers.append(Offer(provider=self.name, kind="one_way", legs=[leg], price_total=total,
                                                base_price_total=total, currency=opts.currency,
                                                passengers=opts.passengers, baggage=self._baggage(carrier, r)))
        return res

    async def multi_city(self, req: MultiCityRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        res = ProviderResult()
        outs = [c for grp in req.out_destinations for c in grp.split(",")]
        ins = [c for grp in req.in_origins for c in grp.split(",")]
        for (d, rt) in req.date_pairs:
            for out_dest in outs:
                for in_orig in ins:
                    if out_dest == in_orig or out_dest not in AIRPORTS or in_orig not in AIRPORTS:
                        continue
                    r = _rng("mc", req.origin, out_dest, in_orig, d, rt)
                    base = (heuristic_price_per_person(req.origin, out_dest, d, rt, opts.max_stops == 0, opts.currency)
                            + heuristic_price_per_person(req.origin, in_orig, d, rt, opts.max_stops == 0, opts.currency)) / 2
                    shared = [c for c in DIRECT_CARRIERS.get(out_dest, []) if c in DIRECT_CARRIERS.get(in_orig, [])]
                    for carrier in shared[:3]:
                        if r.random() < 0.3:
                            continue
                        out = self._leg(r, req.origin, out_dest, d, carrier, None)
                        back = self._leg(r, in_orig, req.origin, rt, carrier, None)
                        total = round(base * self._price_factor(carrier, None, r, d) * 1.03 * opts.passengers, 0)
                        res.offers.append(Offer(provider=self.name, kind="open_jaw", legs=[out, back],
                                                price_total=total, base_price_total=total, currency=opts.currency,
                                                passengers=opts.passengers, baggage=self._baggage(carrier, r)))
        return res
