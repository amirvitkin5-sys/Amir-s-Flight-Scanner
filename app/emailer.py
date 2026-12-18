"""שליחת מיילים — SMTP (כולל Gmail App Password) או Resend API. HTML רספונסיבי + גרסת טקסט."""
from __future__ import annotations

import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Optional

import httpx
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .airports import label
from .config import get_settings
from .models import Offer, RunSummary, Search

_env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                   autoescape=select_autoescape(["html"]))

KIND_HE = {"round_trip": "הלוך-חזור", "open_jaw": "Open-Jaw (כרטיס אחד)",
           "one_way_mix": "שילוב 2 כרטיסים", "one_way": "כיוון אחד"}


def fmt_money(v: Optional[float], cur: str) -> str:
    if v is None:
        return "—"
    sym = {"USD": "$", "ILS": "₪", "EUR": "€", "GBP": "£"}.get(cur, cur + " ")
    return f"{sym}{v:,.0f}"


def fmt_minutes(m: Optional[int]) -> str:
    if not m:
        return ""
    return f"{m // 60}:{m % 60:02d} ש'"


def stops_text(leg) -> str:
    if not leg.details_known:
        return "פרטים באתר ההזמנה"
    if leg.stops == 0:
        return "ישירה"
    return " + ".join(f"עצירה ב-{l.airport} ({fmt_minutes(l.minutes)})" for l in leg.layovers) or f"{leg.stops} עצירות"


def leg_summary(leg) -> str:
    stops = stops_text(leg)
    t = leg.depart_at.strftime("%H:%M") if leg.depart_at else ""
    return f"{leg.origin}→{leg.destination} · {leg.date.strftime('%d/%m/%Y')} {t} · {stops}"


_env.globals.update(fmt_money=fmt_money, fmt_minutes=fmt_minutes, leg_summary=leg_summary, stops_text=stops_text, KIND_HE=KIND_HE,
                    airport_label=label)


def render_deals_email(search: Search, summary: RunSummary, offers: list[Offer]) -> tuple[str, str, str]:
    s = get_settings()
    best = offers[0] if offers else None
    if best:
        if best.diff_pct is not None and best.diff_pct < 0:
            gap = f"{abs(best.diff_pct):.0f}% מתחת ל{'תקציב' if best.compare_basis == 'budget' else 'ממוצע העונתי'}"
        else:
            gap = best.compare_label
        subject = f"✈️ {search.name}: {fmt_money(best.price_total, best.currency)} ({gap})"
    else:
        subject = f"✈️ {search.name}: לא נמצאו אפשרויות"
    ctx = dict(search=search, summary=summary, offers=offers, best=best, currency=s.currency,
               base_url=s.app_base_url, subject=subject)
    html = _env.get_template("email.html").render(**ctx)
    text = _env.get_template("email.txt").render(**ctx)
    return subject, html, text


async def send_email(to: str, subject: str, html: str, text: str) -> None:
    s = get_settings()
    if not s.email_delivery_enabled:
        raise RuntimeError("שליחת מיילים כבויה בהגדרות")
    recipients = [x.strip() for x in to.split(",") if x.strip()]
    if not recipients:
        raise RuntimeError("לא הוגדר נמען (ALERT_EMAIL_TO)")
    sender = s.email_from or s.smtp_user
    if s.email_provider == "resend":
        if not s.resend_api_key:
            raise RuntimeError("חסר RESEND_API_KEY")
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post("https://api.resend.com/emails",
                             headers={"Authorization": f"Bearer {s.resend_api_key}"},
                             json={"from": sender, "to": recipients, "subject": subject, "html": html, "text": text})
        if r.status_code >= 400:
            raise RuntimeError(f"Resend: HTTP {r.status_code} — {r.text[:200]}")
        return

    if not (s.smtp_user and s.smtp_password):
        raise RuntimeError("חסרים SMTP_USER / SMTP_PASSWORD")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender if "<" in sender else formataddr(("מעקב טיסות", sender))
    msg["To"] = ", ".join(recipients)
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")

    def _send():
        ctx = ssl.create_default_context()
        if s.smtp_use_ssl or s.smtp_port == 465:
            with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, context=ctx, timeout=30) as srv:
                srv.login(s.smtp_user, s.smtp_password)
                srv.send_message(msg)
        else:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as srv:
                srv.starttls(context=ctx)
                srv.login(s.smtp_user, s.smtp_password)
                srv.send_message(msg)

    await asyncio.to_thread(_send)


async def send_deals_email(search: Search, summary: RunSummary, offers: list[Offer]) -> None:
    subject, html, text = render_deals_email(search, summary, offers)
    to = search.notify_email or get_settings().alert_email_to
    await send_email(to, subject, html, text)


async def send_test_email(to: Optional[str] = None) -> str:
    s = get_settings()
    to = to or s.alert_email_to
    html = _env.get_template("test_email.html").render(provider=s.email_provider, base_url=s.app_base_url)
    await send_email(to, "✈️ מייל בדיקה — מערכת מעקב הטיסות", html,
                     "זהו מייל בדיקה ממערכת מעקב הטיסות. אם קיבלת אותו — הגדרות המייל תקינות.")
    return to
