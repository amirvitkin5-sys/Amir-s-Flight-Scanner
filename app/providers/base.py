"""ממשק FlightProvider — כל ספק (API) ממומש כמתאם (Adapter) שמחזיר Offer מנורמל."""
from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date

from ..models import Offer


class ProviderError(Exception):
    pass


class BudgetExhausted(ProviderError):
    pass


@dataclass
class CallBudget:
    """מגבלת קריאות API לריצה אחת (חוסך מכסות בתוכניות חינמיות). limit<=0 = ללא הגבלה."""

    limit: int
    used: int = 0

    def take(self) -> None:
        if self.limit > 0 and self.used >= self.limit:
            raise BudgetExhausted("הגיע למכסת הקריאות לריצה")
        self.used += 1

    @property
    def remaining(self) -> int:
        return 10**9 if self.limit <= 0 else max(self.limit - self.used, 0)


@dataclass
class SearchOptions:
    adults: int = 1
    children: int = 0
    currency: str = "USD"
    max_stops: int = 0  # 0 = ישיר בלבד
    baggage: str = "cabin"

    @property
    def passengers(self) -> int:
        return self.adults + self.children


@dataclass
class RoundTripRequest:
    origins: list[str]
    destinations: list[str]
    date_pairs: list[tuple[date, date]]  # לפי סדר עדיפות


@dataclass
class OneWayRequest:
    origins: list[str]
    destinations: list[str]
    dates: list[date]


@dataclass
class MultiCityRequest:
    """Open-Jaw בכרטיס אחד: הלוך origin→out_dests, חזור in_origins→origin."""

    origin: str
    out_destinations: list[str]
    in_origins: list[str]
    date_pairs: list[tuple[date, date]]


@dataclass
class ProviderResult:
    offers: list[Offer] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # מידע שוק (למשל טווח מחירים טיפוסי מ-Google) — מחיר לנוסע במטבע הבקשה
    market_reference: list[tuple[str, float]] = field(default_factory=list)


class FlightProvider(ABC):
    name: str = "base"
    label: str = "Base"
    supports_multi_airport: bool = False  # שאילתה אחת לכמה שדות
    supports_multi_city: bool = False
    supports_date_range: bool = False

    def __init__(self, budget_limit: int = 12):
        self.budget_limit = budget_limit

    def new_budget(self) -> CallBudget:
        return CallBudget(self.budget_limit)

    @abstractmethod
    async def round_trip(self, req: RoundTripRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult: ...

    @abstractmethod
    async def one_way(self, req: OneWayRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult: ...

    async def multi_city(self, req: MultiCityRequest, opts: SearchOptions, budget: CallBudget) -> ProviderResult:
        return ProviderResult(notes=[f"{self.label}: Open-Jaw בכרטיס אחד לא נתמך"])

    async def market_price(self, origin: str, destination: str, depart: date, round_trip: bool,
                           opts: SearchOptions, budget: CallBudget) -> float | None:
        """מחיר ייחוס שוק (לנוסע) — אופציונלי."""
        return None

    async def aclose(self) -> None:
        pass


def offer_signature(offer: Offer) -> str:
    """חתימה יציבה לזיהוי "אותה טיסה" בין ריצות (לצורך מניעת התראות כפולות)."""
    parts = [offer.kind]
    for leg in offer.legs:
        parts.append(f"{leg.origin}-{leg.destination}-{leg.date.isoformat()}-{'/'.join(leg.flight_numbers) or '/'.join(leg.airline_codes)}")
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]
