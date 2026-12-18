"""קישורי עומק ("איפה עוד לבדוק") — Google Flights, Skyscanner, Kayak, Momondo ואתר חברת התעופה."""
from __future__ import annotations

from datetime import date
from typing import Optional
from urllib.parse import quote, urlencode

from .airports import airline_site
from .models import Offer


def _gf(origin: str, dest: str, d: date, ret: Optional[date], adults: int, cur: str) -> str:
    q = f"Flights from {origin} to {dest} on {d.isoformat()}"
    q += f" through {ret.isoformat()}" if ret else " one way"
    if adults > 1:
        q += f" {adults} adults"
    return f"https://www.google.com/travel/flights?q={quote(q)}&curr={cur}&hl=he"


def _sky_date(d: date) -> str:
    return d.strftime("%y%m%d")


def build_links(offer: Offer, adults: int, children: int, currency: str, direct_only: bool) -> dict[str, str]:
    legs = offer.legs
    out = legs[0]
    back = legs[1] if len(legs) > 1 else None
    o, d1, dd = out.origin, out.destination, out.date
    pax_kayak = f"{adults}adults" + (f"/children-{'-'.join(['11'] * children)}" if children else "")
    stops = "&fs=stops=0" if direct_only else ""
    links: dict[str, str] = {}

    same_city_return = back is not None and back.origin == d1 and back.destination == o
    if back is None:
        links["Google Flights"] = _gf(o, d1, dd, None, adults, currency)
        links["Skyscanner"] = (f"https://www.skyscanner.co.il/transport/flights/{o.lower()}/{d1.lower()}/"
                               f"{_sky_date(dd)}/?adultsv2={adults}&childrenv2={'|'.join(['8'] * children)}&rtn=0")
        links["Kayak"] = f"https://www.kayak.com/flights/{o}-{d1}/{dd.isoformat()}/{pax_kayak}?sort=price_a{stops}"
        links["Momondo"] = f"https://www.momondo.com/flight-search/{o}-{d1}/{dd.isoformat()}/{pax_kayak}?sort=price_a{stops}"
    elif same_city_return:
        rd = back.date
        links["Google Flights"] = _gf(o, d1, dd, rd, adults, currency)
        links["Skyscanner"] = (f"https://www.skyscanner.co.il/transport/flights/{o.lower()}/{d1.lower()}/"
                               f"{_sky_date(dd)}/{_sky_date(rd)}/?adultsv2={adults}&rtn=1"
                               + ("&preferdirects=true" if direct_only else ""))
        links["Kayak"] = f"https://www.kayak.com/flights/{o}-{d1}/{dd.isoformat()}/{rd.isoformat()}/{pax_kayak}?sort=price_a{stops}"
        links["Momondo"] = f"https://www.momondo.com/flight-search/{o}-{d1}/{dd.isoformat()}/{rd.isoformat()}/{pax_kayak}?sort=price_a{stops}"
    else:
        # Open-Jaw / שני כרטיסים: קישורי Multi-City
        bo, bd, rd = back.origin, back.destination, back.date
        q = (f"Multi-city flights {o} to {d1} on {dd.isoformat()}, {bo} to {bd} on {rd.isoformat()}")
        links["Google Flights"] = f"https://www.google.com/travel/flights?q={quote(q)}&curr={currency}&hl=he"
        links["Skyscanner"] = (f"https://www.skyscanner.co.il/transport/d/{o.lower()}/{dd.isoformat()}/{d1.lower()}/"
                               f"{bo.lower()}/{rd.isoformat()}/{bd.lower()}/?adults={adults}")
        links["Kayak"] = f"https://www.kayak.com/flights/{o}-{d1}/{dd.isoformat()}/{bo}-{bd}/{rd.isoformat()}/{pax_kayak}?sort=price_a{stops}"
        links["Momondo"] = f"https://www.momondo.com/flight-search/{o}-{d1}/{dd.isoformat()}/{bo}-{bd}/{rd.isoformat()}/{pax_kayak}?sort=price_a{stops}"

    # אתר חברת התעופה (הזמנה ישירה — ללא עמלת מתווך, מבצעי מועדון)
    codes = list(dict.fromkeys(c for leg in legs for c in leg.airline_codes if c))
    for code in codes[:2]:
        url = airline_deeplink(code, offer, adults) or airline_site(code)
        if url:
            name = next((leg.airlines[i] for leg in legs for i, c in enumerate(leg.airline_codes)
                         if c == code and i < len(leg.airlines)), code)
            links[f"אתר {name}"] = url
    if offer.booking_url:
        links[f"הזמנה דרך {offer.provider}"] = offer.booking_url
    return links


def airline_deeplink(code: str, offer: Offer, adults: int) -> Optional[str]:
    """קישורי חיפוש ישירים באתרי לואו-קוסט שתומכים בפרמטרים ב-URL."""
    out = offer.legs[0]
    back = offer.legs[1] if len(offer.legs) > 1 and offer.kind != "one_way_mix" else None
    if code == "FR":
        p = dict(adults=adults, dateOut=out.date.isoformat(), originIata=out.origin, destinationIata=out.destination,
                 isReturn="true" if back else "false")
        if back:
            p["dateIn"] = back.date.isoformat()
        return "https://www.ryanair.com/gb/en/trip/flights/select?" + urlencode(p)
    if code in ("W6", "W4"):
        ret = back.date.isoformat() if back else "null"
        return f"https://wizzair.com/en-gb/booking/select-flight/{out.origin}/{out.destination}/{out.date.isoformat()}/{ret}/{adults}/0/0/null"
    if code in ("U2", "EC"):
        p = dict(dep=out.origin, dest=out.destination, dd=out.date.isoformat(), apax=adults,
                 isOneWay="off" if back else "on")
        if back:
            p["rd"] = back.date.isoformat()
        return "https://www.easyjet.com/en/buy/flights?" + urlencode(p)
    return None
