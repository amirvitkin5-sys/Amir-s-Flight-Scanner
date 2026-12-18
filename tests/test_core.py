import asyncio
from datetime import date, timedelta

import pytest

from app import db, runner
from app.airports import allows_connections, expand_destination
from app.deeplinks import build_links
from app.models import Leg, Offer, SearchIn, SeasonalReference
from app.pricing import evaluate_offer
from app.providers.base import FlightProvider, ProviderResult
from app.providers.mock import MockProvider
from app.seed import italy_after_wedding

FUTURE = date.today() + timedelta(days=90)


def mk_search(**kw) -> SearchIn:
    base = dict(name="t", destinations=["ROM"], depart_date=FUTURE, return_date=FUTURE + timedelta(days=7))
    base.update(kw)
    return SearchIn(**base)


def test_default_origin_is_tlv():
    assert mk_search().origin == "TLV"
    assert mk_search(origin="").origin == "TLV"


def test_connection_rule_by_region():
    assert allows_connections("auto", "TLV", ["FCO", "MXP"]) is False      # אירופה → ישיר בלבד
    assert allows_connections("auto", "TLV", ["BKK"]) is True              # רחוק → קונקשן מותר
    assert allows_connections("allow_connections", "TLV", ["FCO"]) is True  # עקיפה בחיפוש ספציפי
    assert allows_connections("direct_only", "TLV", ["JFK"]) is False


def test_nearby_airports():
    assert set(expand_destination("MIL", True)) >= {"MXP", "LIN", "BGY"}
    assert set(expand_destination("ROM", True)) == {"FCO", "CIA"}
    assert {"TSF", "VRN", "BLQ"} <= set(expand_destination("VCE", True))
    assert expand_destination("FCO", False) == ["FCO"]


def _offer(price, pax=2):
    leg = Leg(origin="TLV", destination="FCO", date=FUTURE)
    return Offer(provider="x", kind="round_trip", legs=[leg], price_total=price, base_price_total=price,
                 currency="USD", passengers=pax)


def test_deal_vs_budget_and_seasonal():
    ref = SeasonalReference(amount_per_person=400, currency="USD", method="m")
    s = db.create_search(mk_search(budget_amount=300, budget_unit="per_person"))
    o = evaluate_offer(_offer(580), s, ref)  # 290 לנוסע
    assert o.is_deal and o.compare_basis == "budget" and "תקציב" in o.compare_label
    s2 = db.create_search(mk_search(budget_amount=500, budget_unit="total"))
    assert not evaluate_offer(_offer(580), s2, ref).is_deal
    s3 = db.create_search(mk_search())  # ללא תקציב → ממוצע עונתי, סף 15%
    assert evaluate_offer(_offer(2 * 330), s3, ref).is_deal          # 17.5% מתחת
    o4 = evaluate_offer(_offer(2 * 360), s3, ref)                       # 10% מתחת
    assert not o4.is_deal and o4.compare_basis == "seasonal_avg" and "ממוצע העונתי" in o4.compare_label


def test_italy_seed_run_has_all_strategies():
    s = db.create_search(italy_after_wedding())
    r = asyncio.run(runner.run_search(s))
    assert r.status == "ok" and r.offers
    kinds = {o.kind for o in r.offers}
    assert "round_trip" in kinds
    assert all(leg.stops == 0 for o in r.offers for leg in o.legs)  # אירופה → ישיר בלבד
    assert all(o.compare_label for o in r.offers)
    assert all({"Google Flights", "Skyscanner", "Kayak", "Momondo"} <= set(o.links) for o in r.offers)
    plan = runner.build_plan(s)
    raw = asyncio.run(runner._collect_provider(MockProvider(), s, plan, runner.SearchOptions(adults=2, max_stops=0)))
    processed = runner.process_offers(raw.offers, s, plan)
    assert {"round_trip", "open_jaw", "one_way_mix"} <= {o.kind for o in processed}
    assert r.date_matrix["cells"]


def test_long_haul_allows_connections():
    s = db.create_search(mk_search(destinations=["BKK"]))
    r = asyncio.run(runner.run_search(s))
    assert any(leg.stops > 0 for o in r.offers for leg in o.legs)
    for o in r.offers:
        for leg in o.legs:
            for l in leg.layovers:
                assert 40 <= l.minutes <= 12 * 60


class Boom(FlightProvider):
    name = label = "boom"

    async def round_trip(self, *a):
        raise RuntimeError("provider down")

    async def one_way(self, *a):
        raise RuntimeError("provider down")


def test_provider_failure_is_isolated():
    s = db.create_search(mk_search())
    r = asyncio.run(runner.run_search(s, providers=[Boom(), MockProvider()]))
    assert r.status == "ok" and r.offers
    assert any("provider down" in n for n in r.provider_notes)


def test_searches_are_independent():
    good = db.create_search(mk_search(name="good"))
    bad = db.create_search(mk_search(name="bad", depart_date=date.today() - timedelta(days=10),
                                     return_date=date.today() - timedelta(days=3)))
    paused = db.create_search(mk_search(name="paused", active=False))
    res = {r.search_id: r for r in asyncio.run(runner.run_all("manual"))}
    assert res[good.id].status == "ok"
    assert res[bad.id].status == "error"
    assert paused.id not in res
    assert db.get_search(good.id).last_status == "ok"


def test_scheduled_emails_only_new_deals(monkeypatch):
    monkeypatch.setenv("ALERT_EMAIL_TO", "me@example.com")
    monkeypatch.setenv("SMTP_USER", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "p")
    from app.config import get_settings
    get_settings.cache_clear()
    sent = []

    async def fake_send(search, summary, offers):
        sent.append(offers)

    monkeypatch.setattr("app.emailer.send_deals_email", fake_send)
    s = db.create_search(mk_search(budget_amount=100000, good_days=["sun", "mon", "tue", "wed", "thu", "fri", "sat"]))
    r1 = asyncio.run(runner.run_search(s, "scheduled"))
    assert r1.emailed and len(sent) == 1 and 1 <= len(sent[0]) <= 5
    r2 = asyncio.run(runner.run_search(s, "scheduled"))  # אותן טיסות, אותו מחיר → אין מייל
    assert not r2.emailed and len(sent) == 1
    s_none = db.create_search(mk_search(budget_amount=1))  # אין דיל → אין מייל
    r3 = asyncio.run(runner.run_search(s_none, "scheduled"))
    assert r3.deals_count == 0 and not r3.emailed and len(sent) == 1


def test_scheduled_skips_non_good_days(monkeypatch):
    s = db.create_search(mk_search(good_days=[]))
    assert not runner.is_good_day(s)
    assert asyncio.run(runner.run_all("scheduled")) == []
    # הפעלה ידנית עוקפת
    assert len(asyncio.run(runner.run_all("manual"))) == 1


def test_open_jaw_links_are_multicity():
    out = Leg(origin="TLV", destination="FCO", date=FUTURE)
    back = Leg(origin="VCE", destination="TLV", date=FUTURE + timedelta(days=7))
    o = Offer(provider="m", kind="open_jaw", legs=[out, back], price_total=1, base_price_total=1, currency="USD", passengers=2)
    links = build_links(o, 2, 0, "USD", True)
    assert "TLV-FCO" in links["Kayak"] and "VCE-TLV" in links["Kayak"] and "stops=0" in links["Kayak"]
    assert "/transport/d/" in links["Skyscanner"]


def test_smtp_email(monkeypatch):
    monkeypatch.setenv("ALERT_EMAIL_TO", "me@example.com")
    monkeypatch.setenv("SMTP_USER", "u@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "p")
    from app.config import get_settings
    get_settings.cache_clear()
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            captured["host"] = (host, port)
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self, context=None): captured["tls"] = True
        def login(self, u, p): captured["login"] = u
        def send_message(self, m): captured["msg"] = m

    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    from app.emailer import send_deals_email
    s = db.create_search(italy_after_wedding())
    r = asyncio.run(runner.run_search(s))
    asyncio.run(send_deals_email(s, r, r.offers[:5]))
    m = captured["msg"]
    assert captured["tls"] and m["To"] == "me@example.com"
    assert s.name in m["Subject"]
    parts = [p.get_content_type() for p in m.walk()]
    assert "text/plain" in parts and "text/html" in parts
