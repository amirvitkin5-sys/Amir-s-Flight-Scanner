"""הגדרות מערכת — נטענות מקובץ .env / משתני סביבה."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]  # אינדקס = date.weekday()


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _bool(name: str, default: bool) -> bool:
    v = _env(name, "")
    if not v:
        return default
    return v.lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _list(name: str, default: str) -> list[str]:
    return [x.strip().lower() for x in _env(name, default).split(",") if x.strip()]


def parse_fx(raw: str) -> dict[str, float]:
    rates = {"USD": 1.0, "ILS": 3.7, "EUR": 0.92, "GBP": 0.79}
    for part in raw.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            try:
                rates[k.strip().upper()] = float(v)
            except ValueError:
                pass
    return rates


@dataclass
class Settings:
    app_base_url: str = field(default_factory=lambda: _env("APP_BASE_URL") or _env("RENDER_EXTERNAL_URL")
                              or (f"https://{_env('RAILWAY_PUBLIC_DOMAIN')}" if _env("RAILWAY_PUBLIC_DOMAIN") else "")
                              or "http://localhost:8000")
    # הגנת סיסמה לאתר (HTTP Basic). חובה כשהאתר חשוף לאינטרנט.
    app_username: str = field(default_factory=lambda: _env("APP_USERNAME", "admin"))
    app_password: str = field(default_factory=lambda: _env("APP_PASSWORD"))
    # בענן (Render/Railway) או כש-REQUIRE_PASSWORD=true — האתר לא ייפתח בלי APP_PASSWORD
    require_password: bool = field(default_factory=lambda: _bool(
        "REQUIRE_PASSWORD", bool(_env("RENDER") or _env("RAILWAY_ENVIRONMENT") or _env("FLY_APP_NAME"))))
    database_path: Path = field(default_factory=lambda: Path(_env("DATABASE_PATH", str(BASE_DIR / "data" / "flights.db"))))
    timezone: str = field(default_factory=lambda: _env("TIMEZONE", "Asia/Jerusalem"))
    currency: str = field(default_factory=lambda: _env("CURRENCY", "USD").upper())
    fx_rates: dict[str, float] = field(default_factory=lambda: parse_fx(_env("FX_RATES", "")))
    seed_default_search: bool = field(default_factory=lambda: _bool("SEED_DEFAULT_SEARCH", True))

    # ספקים
    flight_providers: list[str] = field(default_factory=lambda: _list("FLIGHT_PROVIDERS", "auto"))
    serpapi_key: str = field(default_factory=lambda: _env("SERPAPI_API_KEY"))
    amadeus_client_id: str = field(default_factory=lambda: _env("AMADEUS_CLIENT_ID"))
    amadeus_client_secret: str = field(default_factory=lambda: _env("AMADEUS_CLIENT_SECRET"))
    amadeus_base_url: str = field(default_factory=lambda: _env("AMADEUS_BASE_URL", "https://test.api.amadeus.com"))
    kiwi_api_key: str = field(default_factory=lambda: _env("KIWI_TEQUILA_API_KEY"))
    duffel_token: str = field(default_factory=lambda: _env("DUFFEL_ACCESS_TOKEN"))
    max_api_calls_per_run: int = field(default_factory=lambda: _int("MAX_API_CALLS_PER_PROVIDER_RUN", 12))
    http_timeout: float = field(default_factory=lambda: _float("HTTP_TIMEOUT_SECONDS", 40))

    # לוגיקת דילים
    deal_threshold_pct: float = field(default_factory=lambda: _float("DEAL_THRESHOLD_PCT", 15))
    realert_drop_pct: float = field(default_factory=lambda: _float("REALERT_PRICE_DROP_PCT", 5))
    checked_bag_fee: float = field(default_factory=lambda: _float("CHECKED_BAG_FEE_ESTIMATE", 40))
    cabin_bag_fee: float = field(default_factory=lambda: _float("CABIN_BAG_FEE_ESTIMATE", 25))
    near_distance_km: float = field(default_factory=lambda: _float("NEAR_DESTINATION_MAX_KM", 4500))

    # תזמון
    scheduler_enabled: bool = field(default_factory=lambda: _bool("ENABLE_INTERNAL_SCHEDULER", True))
    schedule_times: list[str] = field(default_factory=lambda: _list("SCHEDULE_TIMES", "08:30,18:30"))
    default_good_days: list[str] = field(default_factory=lambda: _list("DEFAULT_GOOD_DAYS", "sun,tue,wed,fri"))

    # מייל
    email_delivery_enabled: bool = field(default_factory=lambda: _bool("ENABLE_EMAIL_DELIVERY", True))
    email_provider: str = field(default_factory=lambda: _env("EMAIL_PROVIDER", "smtp").lower())
    email_from: str = field(default_factory=lambda: _env("EMAIL_FROM"))
    alert_email_to: str = field(default_factory=lambda: _env("ALERT_EMAIL_TO"))
    smtp_host: str = field(default_factory=lambda: _env("SMTP_HOST", "smtp.gmail.com"))
    smtp_port: int = field(default_factory=lambda: _int("SMTP_PORT", 587))
    smtp_user: str = field(default_factory=lambda: _env("SMTP_USER"))
    smtp_password: str = field(default_factory=lambda: _env("SMTP_PASSWORD"))
    smtp_use_ssl: bool = field(default_factory=lambda: _bool("SMTP_USE_SSL", False))
    resend_api_key: str = field(default_factory=lambda: _env("RESEND_API_KEY"))

    @property
    def email_configured(self) -> bool:
        if not self.email_delivery_enabled or not self.alert_email_to:
            return False
        if self.email_provider == "resend":
            return bool(self.resend_api_key and self.email_from)
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def convert(amount: float, from_cur: str, to_cur: str) -> float:
    """המרת מטבע לפי טבלת FX_RATES (ביחס ל-USD)."""
    rates = get_settings().fx_rates
    from_cur, to_cur = from_cur.upper(), to_cur.upper()
    if from_cur == to_cur:
        return amount
    if from_cur not in rates or to_cur not in rates:
        return amount
    return amount / rates[from_cur] * rates[to_cur]
