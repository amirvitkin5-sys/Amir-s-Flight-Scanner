"""נתוני שדות תעופה, קודי ערים/אזורים, שדות סמוכים וסיווג יעד (קרוב/רחוק)."""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Airport:
    code: str
    city: str
    city_he: str
    country: str
    region: str  # europe / middle_east / asia / north_america / ...
    lat: float
    lon: float


_A = [
    # ישראל
    ("TLV", "Tel Aviv", "תל אביב (נתב\"ג)", "IL", "middle_east", 32.011, 34.886),
    ("ETM", "Eilat", "אילת (רמון)", "IL", "middle_east", 29.723, 35.011),
    # איטליה
    ("FCO", "Rome", "רומא פיומיצ'ינו", "IT", "europe", 41.800, 12.239),
    ("CIA", "Rome", "רומא צ'מפינו", "IT", "europe", 41.799, 12.595),
    ("MXP", "Milan", "מילאנו מלפנסה", "IT", "europe", 45.630, 8.723),
    ("LIN", "Milan", "מילאנו לינאטה", "IT", "europe", 45.445, 9.277),
    ("BGY", "Bergamo", "ברגמו (מילאנו)", "IT", "europe", 45.674, 9.704),
    ("VCE", "Venice", "ונציה מרקו פולו", "IT", "europe", 45.505, 12.352),
    ("TSF", "Treviso", "טרוויזו (ונציה)", "IT", "europe", 45.648, 12.194),
    ("VRN", "Verona", "ורונה", "IT", "europe", 45.396, 10.889),
    ("BLQ", "Bologna", "בולוניה", "IT", "europe", 44.535, 11.289),
    ("NAP", "Naples", "נאפולי", "IT", "europe", 40.886, 14.291),
    ("BRI", "Bari", "בארי", "IT", "europe", 41.139, 16.761),
    ("CTA", "Catania", "קטניה", "IT", "europe", 37.467, 15.066),
    ("PMO", "Palermo", "פלרמו", "IT", "europe", 38.176, 13.091),
    ("FLR", "Florence", "פירנצה", "IT", "europe", 43.810, 11.205),
    ("PSA", "Pisa", "פיזה", "IT", "europe", 43.684, 10.393),
    ("TRN", "Turin", "טורינו", "IT", "europe", 45.200, 7.650),
    ("OLB", "Olbia", "אולביה (סרדיניה)", "IT", "europe", 40.899, 9.518),
    ("CAG", "Cagliari", "קליארי (סרדיניה)", "IT", "europe", 39.251, 9.054),
    # אירופה
    ("ATH", "Athens", "אתונה", "GR", "europe", 37.936, 23.947),
    ("LCA", "Larnaca", "לרנקה", "CY", "europe", 34.875, 33.625),
    ("PFO", "Paphos", "פאפוס", "CY", "europe", 34.718, 32.486),
    ("IST", "Istanbul", "איסטנבול", "TR", "europe", 41.262, 28.742),
    ("SAW", "Istanbul", "איסטנבול סביחה", "TR", "europe", 40.899, 29.309),
    ("VIE", "Vienna", "וינה", "AT", "europe", 48.110, 16.570),
    ("MUC", "Munich", "מינכן", "DE", "europe", 48.354, 11.786),
    ("FRA", "Frankfurt", "פרנקפורט", "DE", "europe", 50.033, 8.570),
    ("BER", "Berlin", "ברלין", "DE", "europe", 52.366, 13.503),
    ("ZRH", "Zurich", "ציריך", "CH", "europe", 47.465, 8.549),
    ("GVA", "Geneva", "ז'נבה", "CH", "europe", 46.238, 6.109),
    ("CDG", "Paris", "פריז שארל דה גול", "FR", "europe", 49.010, 2.548),
    ("ORY", "Paris", "פריז אורלי", "FR", "europe", 48.723, 2.379),
    ("NCE", "Nice", "ניס", "FR", "europe", 43.658, 7.216),
    ("AMS", "Amsterdam", "אמסטרדם", "NL", "europe", 52.310, 4.768),
    ("LHR", "London", "לונדון הית'רו", "GB", "europe", 51.470, -0.454),
    ("LGW", "London", "לונדון גטוויק", "GB", "europe", 51.148, -0.190),
    ("STN", "London", "לונדון סטנסטד", "GB", "europe", 51.885, 0.235),
    ("LTN", "London", "לונדון לוטון", "GB", "europe", 51.875, -0.368),
    ("MAD", "Madrid", "מדריד", "ES", "europe", 40.472, -3.561),
    ("BCN", "Barcelona", "ברצלונה", "ES", "europe", 41.297, 2.078),
    ("LIS", "Lisbon", "ליסבון", "PT", "europe", 38.774, -9.134),
    ("PRG", "Prague", "פראג", "CZ", "europe", 50.101, 14.260),
    ("BUD", "Budapest", "בודפשט", "HU", "europe", 47.439, 19.262),
    ("WAW", "Warsaw", "ורשה", "PL", "europe", 52.166, 20.967),
    ("OTP", "Bucharest", "בוקרשט", "RO", "europe", 44.572, 26.102),
    ("SOF", "Sofia", "סופיה", "BG", "europe", 42.695, 23.406),
    ("BEG", "Belgrade", "בלגרד", "RS", "europe", 44.818, 20.309),
    ("TBS", "Tbilisi", "טביליסי", "GE", "europe", 41.669, 44.955),
    ("DXB", "Dubai", "דובאי", "AE", "middle_east", 25.253, 55.364),
    ("AUH", "Abu Dhabi", "אבו דאבי", "AE", "middle_east", 24.433, 54.651),
    # רחוקים
    ("JFK", "New York", "ניו יורק JFK", "US", "north_america", 40.641, -73.778),
    ("EWR", "New York", "ניו יורק ניוארק", "US", "north_america", 40.690, -74.175),
    ("LAX", "Los Angeles", "לוס אנג'לס", "US", "north_america", 33.942, -118.408),
    ("MIA", "Miami", "מיאמי", "US", "north_america", 25.795, -80.287),
    ("YYZ", "Toronto", "טורונטו", "CA", "north_america", 43.678, -79.625),
    ("BKK", "Bangkok", "בנגקוק", "TH", "asia", 13.690, 100.750),
    ("HKT", "Phuket", "פוקט", "TH", "asia", 8.113, 98.317),
    ("DEL", "Delhi", "דלהי", "IN", "asia", 28.556, 77.100),
    ("BOM", "Mumbai", "מומבאי", "IN", "asia", 19.090, 72.866),
    ("NRT", "Tokyo", "טוקיו נריטה", "JP", "asia", 35.772, 140.393),
    ("HND", "Tokyo", "טוקיו הנדה", "JP", "asia", 35.549, 139.780),
    ("SIN", "Singapore", "סינגפור", "SG", "asia", 1.364, 103.991),
    ("GRU", "Sao Paulo", "סאו פאולו", "BR", "south_america", -23.435, -46.473),
    ("CPT", "Cape Town", "קייפטאון", "ZA", "africa", -33.965, 18.602),
    ("SYD", "Sydney", "סידני", "AU", "oceania", -33.940, 151.175),
    ("MLE", "Male", "האיים המלדיביים", "MV", "asia", 4.191, 73.529),
]

AIRPORTS: dict[str, Airport] = {a[0]: Airport(*a) for a in _A}

# קודי עיר/אזור → שדות
CITY_GROUPS: dict[str, list[str]] = {
    "ROM": ["FCO", "CIA"],
    "MIL": ["MXP", "LIN", "BGY"],
    "VCE": ["VCE", "TSF"],
    "NAP": ["NAP"],
    "LON": ["LHR", "LGW", "STN", "LTN"],
    "PAR": ["CDG", "ORY"],
    "NYC": ["JFK", "EWR"],
    "TYO": ["NRT", "HND"],
    "IST": ["IST", "SAW"],
    "IT_NORTH": ["VCE", "TSF", "VRN", "BLQ", "MXP", "LIN", "BGY"],
    "IT_SOUTH": ["NAP", "BRI", "CTA", "PMO"],
    "IT_CENTER": ["FCO", "CIA", "FLR", "PSA"],
}

CITY_GROUP_LABELS = {
    "ROM": "רומא", "MIL": "מילאנו", "VCE": "ונציה", "NAP": "נאפולי", "LON": "לונדון",
    "PAR": "פריז", "NYC": "ניו יורק", "TYO": "טוקיו", "IST": "איסטנבול",
    "IT_NORTH": "צפון איטליה", "IT_SOUTH": "דרום איטליה", "IT_CENTER": "מרכז איטליה",
}

# שדות סמוכים/משניים (מעבר לקבוצת העיר)
NEARBY: dict[str, list[str]] = {
    "FCO": ["CIA"], "CIA": ["FCO"],
    "MXP": ["LIN", "BGY"], "LIN": ["MXP", "BGY"], "BGY": ["MXP", "LIN"],
    "VCE": ["TSF", "VRN", "BLQ"], "TSF": ["VCE", "VRN"], "VRN": ["VCE", "BGY", "BLQ"],
    "BLQ": ["VRN", "VCE", "FLR"], "FLR": ["PSA", "BLQ"], "PSA": ["FLR"],
    "NAP": ["BRI"], "BRI": ["NAP"], "CTA": ["PMO"], "PMO": ["CTA"],
    "LHR": ["LGW", "STN", "LTN"], "CDG": ["ORY"], "ORY": ["CDG"],
    "JFK": ["EWR"], "EWR": ["JFK"], "NRT": ["HND"], "HND": ["NRT"],
    "IST": ["SAW"], "SAW": ["IST"], "LCA": ["PFO"], "PFO": ["LCA"],
    "DXB": ["AUH"], "AUH": ["DXB"], "TLV": [],
}


def city_key(code: str) -> str:
    """מפתח עיר לזיהוי Open-Jaw (שדות של אותה עיר = אותה עיר)."""
    a = AIRPORTS.get(code)
    return a.city if a else code


def label(code: str) -> str:
    if code in CITY_GROUP_LABELS:
        return CITY_GROUP_LABELS[code]
    a = AIRPORTS.get(code)
    return f"{a.city_he} ({code})" if a else code


def expand_destination(code: str, use_nearby: bool) -> list[str]:
    """הרחבת יעד (עיר/אזור/שדה) לרשימת שדות תעופה."""
    code = code.upper()
    base = list(CITY_GROUPS.get(code, [code]))
    if use_nearby:
        for c in list(base):
            for n in NEARBY.get(c, []):
                if n not in base:
                    base.append(n)
    return base


def haversine_km(a: str, b: str) -> float | None:
    pa, pb = AIRPORTS.get(a), AIRPORTS.get(b)
    if not pa or not pb:
        return None
    r = 6371.0
    p1, p2 = math.radians(pa.lat), math.radians(pb.lat)
    dp, dl = p2 - p1, math.radians(pb.lon - pa.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def is_near_destination(origin: str, dest_airport: str, near_km: float = 4500) -> bool:
    """יעד קרוב = אירופה (או מרחק קצר). לא ידוע → נחשב רחוק (קונקשן מותר)."""
    a = AIRPORTS.get(dest_airport)
    if a and a.region in ("europe", "middle_east"):
        d = haversine_km(origin, dest_airport)
        return d is None or d <= near_km
    d = haversine_km(origin, dest_airport)
    return d is not None and d <= near_km


def allows_connections(stops_policy: str, origin: str, dest_airports: list[str], near_km: float = 4500) -> bool:
    """כלל הקונקשנים: ישיר בלבד ליעדים קרובים, קונקשן מותר ליעדים רחוקים — אלא אם הוגדר אחרת."""
    if stops_policy == "direct_only":
        return False
    if stops_policy == "allow_connections":
        return True
    return not all(is_near_destination(origin, d, near_km) for d in dest_airports)


# אתרי חברות תעופה (להזמנה ישירה ללא מתווך)
AIRLINES: dict[str, tuple[str, str]] = {
    "LY": ("אל על", "https://www.elal.com"),
    "IZ": ("ארקיע", "https://www.arkia.co.il"),
    "6H": ("ישראייר", "https://www.israir.co.il"),
    "AZ": ("ITA Airways", "https://www.ita-airways.com"),
    "FR": ("Ryanair", "https://www.ryanair.com"),
    "W6": ("Wizz Air", "https://wizzair.com"),
    "W4": ("Wizz Air Malta", "https://wizzair.com"),
    "U2": ("easyJet", "https://www.easyjet.com"),
    "EC": ("easyJet Europe", "https://www.easyjet.com"),
    "A3": ("Aegean", "https://www.aegeanair.com"),
    "TK": ("Turkish Airlines", "https://www.turkishairlines.com"),
    "PC": ("Pegasus", "https://www.flypgs.com"),
    "LH": ("Lufthansa", "https://www.lufthansa.com"),
    "OS": ("Austrian", "https://www.austrian.com"),
    "LX": ("SWISS", "https://www.swiss.com"),
    "AF": ("Air France", "https://www.airfrance.com"),
    "KL": ("KLM", "https://www.klm.com"),
    "BA": ("British Airways", "https://www.britishairways.com"),
    "IB": ("Iberia", "https://www.iberia.com"),
    "VY": ("Vueling", "https://www.vueling.com"),
    "LO": ("LOT", "https://www.lot.com"),
    "UA": ("United", "https://www.united.com"),
    "DL": ("Delta", "https://www.delta.com"),
    "AA": ("American Airlines", "https://www.aa.com"),
    "EK": ("Emirates", "https://www.emirates.com"),
    "FZ": ("flydubai", "https://www.flydubai.com"),
    "EY": ("Etihad", "https://www.etihad.com"),
    "TG": ("Thai Airways", "https://www.thaiairways.com"),
    "AI": ("Air India", "https://www.airindia.com"),
    "CY": ("Cyprus Airways", "https://www.cyprusairways.com"),
    "HV": ("Transavia", "https://www.transavia.com"),
}


def airline_site(code: str) -> str | None:
    entry = AIRLINES.get(code.upper())
    return entry[1] if entry else None
