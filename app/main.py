"""FastAPI — API + הגשת ממשק הווב."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db
from .auth import PasswordMiddleware
from .airports import AIRPORTS, CITY_GROUP_LABELS, CITY_GROUPS, allows_connections, expand_destination
from .config import WEEKDAYS, get_settings
from .emailer import render_deals_email, send_deals_email, send_test_email
from .models import RunSummary, Search, SearchIn
from .providers import build_providers, provider_status
from .runner import build_plan, is_good_day, run_all, run_search
from .scheduler import next_run_time, scheduler
from .seed import seed_if_needed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# Outbound request URLs may contain provider credentials. Do not log them.
logging.getLogger("httpx").setLevel(logging.WARNING)
STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    seed_if_needed()
    if get_settings().scheduler_enabled:
        scheduler.start()
    yield
    await scheduler.stop()


app = FastAPI(title="מעקב טיסות", lifespan=lifespan)
app.add_middleware(PasswordMiddleware)


@app.get("/healthz", include_in_schema=False)
def healthz():
    """בדיקת תקינות לשירות הענן (פתוח ללא סיסמה, לא חושף מידע)."""
    return {"ok": True}
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


def _get(search_id: int) -> Search:
    s = db.get_search(search_id)
    if not s:
        raise HTTPException(404, "החיפוש לא נמצא")
    return s


def _search_view(s: Search) -> dict:
    st = get_settings()
    d = s.model_dump(mode="json")
    plan = build_plan(s)
    d["airports"] = plan.dest_airports
    d["connections_allowed"] = plan.connections_allowed
    d["effective_good_days"] = s.good_days if s.good_days is not None else st.default_good_days
    d["good_day_today"] = is_good_day(s)
    d["passengers"] = s.passengers
    return d


# ---------------- מצב מערכת ----------------

@app.get("/api/status")
def status():
    s = get_settings()
    tz = ZoneInfo(s.timezone)
    return {
        "providers": provider_status(s),
        "active_providers": [provider.name for provider in build_providers(s)],
        "email": {"enabled": s.email_delivery_enabled, "configured": s.email_configured,
                  "provider": s.email_provider, "to": s.alert_email_to if s.email_configured else None},
        "scheduler": {"enabled": s.scheduler_enabled, "times": s.schedule_times, "timezone": s.timezone,
                      "next_run": (scheduler.next_run or next_run_time()).isoformat(),
                      "last_run": db.get_meta("last_scheduled_run_at")},
        "today": WEEKDAYS[datetime.now(tz).weekday()],
        "default_good_days": s.default_good_days,
        "currency": s.currency,
        "deal_threshold_pct": s.deal_threshold_pct,
    }


@app.get("/api/airports")
def airports():
    return {
        "groups": [{"code": k, "label": CITY_GROUP_LABELS.get(k, k), "airports": v} for k, v in CITY_GROUPS.items()],
        "airports": [{"code": a.code, "label": a.city_he, "country": a.country, "region": a.region}
                     for a in AIRPORTS.values()],
    }


class PreviewIn(BaseModel):
    origin: str = "TLV"
    destinations: list[str]
    use_nearby_airports: bool = True
    stops_policy: str = "auto"


@app.post("/api/preview-airports")
def preview_airports(p: PreviewIn):
    s = get_settings()
    airports_: list[str] = []
    for d in p.destinations:
        for a in expand_destination(d.strip().upper(), p.use_nearby_airports):
            if a not in airports_:
                airports_.append(a)
    return {"airports": airports_,
            "connections_allowed": allows_connections(p.stops_policy, p.origin.upper() or "TLV", airports_, s.near_distance_km)}


# ---------------- חיפושים ----------------

@app.get("/api/searches")
def list_searches():
    out = []
    for s in db.list_searches():
        v = _search_view(s)
        last = db.latest_run(s.id)
        v["last_summary"] = None
        if last:
            best = last.offers[0] if last.offers else None
            v["last_summary"] = {"run_id": last.run_id, "deals": last.deals_count, "finished_at": last.finished_at,
                                 "best_price": best.price_total if best else None,
                                 "best_label": best.compare_label if best else None}
        out.append(v)
    return out


@app.post("/api/searches", status_code=201)
def create_search(body: SearchIn):
    return _search_view(db.create_search(body))


@app.get("/api/searches/{search_id}")
def get_search(search_id: int):
    return _search_view(_get(search_id))


@app.put("/api/searches/{search_id}")
def update_search(search_id: int, body: SearchIn):
    s = db.update_search(search_id, body)
    if not s:
        raise HTTPException(404, "החיפוש לא נמצא")
    return _search_view(s)


@app.post("/api/searches/{search_id}/toggle")
def toggle(search_id: int):
    s = _get(search_id)
    return _search_view(db.set_active(search_id, not s.active))  # type: ignore[arg-type]


@app.delete("/api/searches/{search_id}")
def delete(search_id: int):
    if not db.delete_search(search_id):
        raise HTTPException(404, "החיפוש לא נמצא")
    return {"ok": True}


# ---------------- הרצה ותוצאות ----------------

@app.post("/api/searches/{search_id}/run", response_model=RunSummary)
async def run_now(search_id: int, email: bool = False):
    """הפעלה ידנית — עוקפת "ימים טובים לחיפוש"."""
    return await run_search(_get(search_id), trigger="manual", send_email=email)


@app.post("/api/run-all")
async def run_all_now():
    results = await run_all("manual")
    return [{"search_id": r.search_id, "status": r.status, "deals": r.deals_count, "error": r.error,
             "offers": len(r.offers)} for r in results]


@app.get("/api/searches/{search_id}/results")
def results(search_id: int):
    _get(search_id)
    last = db.latest_run(search_id, with_offers_only=False)
    return last.model_dump(mode="json") if last else None


@app.get("/api/searches/{search_id}/runs")
def runs(search_id: int):
    _get(search_id)
    return db.list_runs(search_id)


@app.post("/api/searches/{search_id}/email")
async def email_results(search_id: int):
    s = _get(search_id)
    if not get_settings().email_configured:
        raise HTTPException(400, "המייל לא מוגדר — ראו .env (ALERT_EMAIL_TO + SMTP/Resend)")
    last = db.latest_run(search_id)
    if not last or not last.offers:
        raise HTTPException(400, "אין תוצאות לשליחה — הריצו קודם 'חפש אפשרויות עכשיו'")
    top = ([o for o in last.offers if o.is_deal] or last.offers)[:5]
    try:
        await send_deals_email(s, last, top)
    except Exception as e:
        raise HTTPException(502, f"שליחה נכשלה: {e}")
    db.record_alerts(search_id, [o for o in top if o.is_deal])
    return {"ok": True, "sent": len(top)}


@app.get("/api/searches/{search_id}/email-preview", response_class=HTMLResponse)
def email_preview(search_id: int):
    s = _get(search_id)
    last = db.latest_run(search_id)
    if not last:
        return HTMLResponse("<p dir=rtl>אין עדיין תוצאות. הריצו חיפוש.</p>")
    top = ([o for o in last.offers if o.is_deal] or last.offers)[:5]
    return HTMLResponse(render_deals_email(s, last, top)[1])


class TestEmailIn(BaseModel):
    to: Optional[str] = None


@app.post("/api/test-email")
async def test_email(body: TestEmailIn | None = None):
    try:
        to = await send_test_email(body.to if body else None)
    except Exception as e:
        raise HTTPException(400, f"שליחת מייל הבדיקה נכשלה: {e}")
    return {"ok": True, "to": to}
