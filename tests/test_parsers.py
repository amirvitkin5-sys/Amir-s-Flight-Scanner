"""בדיקות נרמול של מתאמי ה-API מול מבני תגובה לדוגמה (לפי התיעוד)."""
from datetime import date

from app.providers.base import SearchOptions
from app.providers.duffel import DuffelProvider
from app.providers.kiwi import KiwiProvider
from app.providers.serpapi import SerpApiProvider

OPTS = SearchOptions(adults=2, currency="USD")


def test_serpapi_parse():
    data = {
        "best_flights": [{
            "flights": [
                {"departure_airport": {"id": "TLV", "time": "2027-06-14 06:10"},
                 "arrival_airport": {"id": "ATH", "time": "2027-06-14 08:15"},
                 "airline": "Aegean", "flight_number": "A3 929", "extensions": ["Carry-on bag included"]},
                {"departure_airport": {"id": "ATH", "time": "2027-06-14 10:00"},
                 "arrival_airport": {"id": "FCO", "time": "2027-06-14 11:20"},
                 "airline": "Aegean", "flight_number": "A3 650"}],
            "layovers": [{"duration": 105, "id": "ATH"}], "total_duration": 370, "price": 640}],
        "price_insights": {"typical_price_range": [600, 900]},
        "search_metadata": {"google_flights_url": "https://www.google.com/travel/flights?x"},
    }
    res = SerpApiProvider("k")._parse(data, OPTS, "round_trip", date(2027, 6, 14), date(2027, 6, 21))
    o = res.offers[0]
    assert o.price_total == 640 and o.legs[0].stops == 1 and o.legs[0].layovers[0].minutes == 105
    assert o.legs[0].flight_numbers == ["A3929", "A3650"] and o.legs[1].details_known is False
    assert res.market_reference == [("Google Flights", 375.0)]


def test_duffel_parse():
    seg = {"origin": {"iata_code": "TLV"}, "destination": {"iata_code": "VCE"},
           "departing_at": "2027-06-14T07:00:00", "arriving_at": "2027-06-14T10:05:00",
           "marketing_carrier": {"iata_code": "U2", "name": "easyJet"}, "marketing_carrier_flight_number": "2084",
           "passengers": [{"baggages": [{"type": "checked", "quantity": 0}, {"type": "carry_on", "quantity": 1}]}]}
    data = {"offers": [{"total_amount": "410.00", "total_currency": "USD",
                        "slices": [{"segments": [seg], "duration": "PT4H5M"}]}]}
    o = DuffelProvider("t")._parse(data, OPTS, "one_way")[0]
    assert o.price_total == 410 and o.legs[0].duration_minutes == 245
    assert o.baggage.checked_bags == 0 and o.baggage.cabin_bag is True


def test_kiwi_parse_open_jaw():
    data = {"data": [{"price": 700, "deep_link": "https://kiwi.com/x", "route": [
        {"flyFrom": "TLV", "flyTo": "FCO", "local_departure": "2027-06-14T06:00:00.000Z",
         "local_arrival": "2027-06-14T09:00:00.000Z", "airline": "W6", "flight_no": 1, "return": 0},
        {"flyFrom": "VCE", "flyTo": "TLV", "local_departure": "2027-06-21T12:00:00.000Z",
         "local_arrival": "2027-06-21T16:30:00.000Z", "airline": "U2", "flight_no": 2, "return": 1}]}]}
    o = KiwiProvider("k")._parse(data, OPTS, "round_trip")[0]
    assert o.kind == "open_jaw" and o.legs[1].origin == "VCE" and o.booking_url
