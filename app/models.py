"""מודלים (Pydantic) — חיפוש, הצעת טיסה מנורמלת, תוצאות ריצה."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

StopsPolicy = Literal["auto", "direct_only", "allow_connections"]
BudgetUnit = Literal["per_person", "total"]
Baggage = Literal["personal_only", "cabin", "checked"]
OfferKind = Literal["round_trip", "open_jaw", "one_way_mix", "one_way"]


class SearchIn(BaseModel):
    """שדות הניתנים לעריכה מהממשק."""

    name: str = Field(min_length=1, max_length=120)
    origin: str = "TLV"
    destinations: list[str] = Field(min_length=1)
    trip_type: Literal["round_trip", "one_way"] = "round_trip"
    depart_date: date
    return_date: Optional[date] = None
    flex_days: int = Field(default=0, ge=0, le=3)
    adults: int = Field(default=1, ge=1, le=9)
    children: int = Field(default=0, ge=0, le=8)
    baggage: Baggage = "cabin"
    stops_policy: StopsPolicy = "auto"
    min_layover_hours: float = Field(default=1.5, ge=0.5, le=12)
    max_layover_hours: float = Field(default=4.0, ge=1, le=24)
    budget_amount: Optional[float] = Field(default=None, gt=0)
    budget_unit: BudgetUnit = "per_person"
    use_nearby_airports: bool = True
    use_open_jaw: bool = False
    use_one_way_mix: bool = False
    good_days: Optional[list[str]] = None  # None = ברירת המחדל המערכתית
    notify_email: Optional[str] = None
    notes: Optional[str] = None
    active: bool = True

    @field_validator("origin")
    @classmethod
    def _origin(cls, v: str) -> str:
        v = (v or "TLV").strip().upper()
        return v or "TLV"

    @field_validator("destinations")
    @classmethod
    def _dests(cls, v: list[str]) -> list[str]:
        out = [d.strip().upper() for d in v if d and d.strip()]
        if not out:
            raise ValueError("יש להזין לפחות יעד אחד")
        return list(dict.fromkeys(out))

    @field_validator("good_days")
    @classmethod
    def _days(cls, v):
        if v is None:
            return None
        valid = {"sun", "mon", "tue", "wed", "thu", "fri", "sat"}
        return [d.lower() for d in v if d.lower() in valid]

    @model_validator(mode="after")
    def _dates(self):
        if self.trip_type == "round_trip":
            if not self.return_date:
                raise ValueError("בטיסה הלוך-חזור יש להזין תאריך חזרה")
            if self.return_date < self.depart_date:
                raise ValueError("תאריך החזרה מוקדם מתאריך היציאה")
        else:
            self.return_date = None
            self.use_open_jaw = False
            self.use_one_way_mix = False
        if self.max_layover_hours < self.min_layover_hours:
            self.max_layover_hours = self.min_layover_hours
        return self

    @property
    def passengers(self) -> int:
        return self.adults + self.children


class Search(SearchIn):
    id: int
    created_at: datetime
    updated_at: datetime
    last_run_at: Optional[datetime] = None
    last_status: Optional[str] = None
    last_error: Optional[str] = None


class Layover(BaseModel):
    airport: str
    minutes: int


class Leg(BaseModel):
    """כיוון טיסה אחד (הלוך או חזור), יכול לכלול מספר מקטעים."""

    origin: str
    destination: str
    depart_at: Optional[datetime] = None
    arrive_at: Optional[datetime] = None
    date: date
    airlines: list[str] = []
    airline_codes: list[str] = []
    flight_numbers: list[str] = []
    stops: int = 0
    layovers: list[Layover] = []
    duration_minutes: Optional[int] = None
    details_known: bool = True  # False כשהספק לא החזיר פרטי מקטע (למשל חזור ב-Google Flights)


class BaggageInfo(BaseModel):
    personal_item: bool = True
    cabin_bag: Optional[bool] = None  # None = לא ידוע
    checked_bags: Optional[int] = None
    note: str = ""


class Offer(BaseModel):
    provider: str
    kind: OfferKind
    legs: list[Leg]
    price_total: float  # לכלל הנוסעים, כולל הערכת כבודה (אם נוספה)
    base_price_total: float  # המחיר כפי שהספק החזיר
    currency: str
    passengers: int
    tickets: int = 1
    baggage: BaggageInfo = BaggageInfo()
    bag_fee_estimate: float = 0.0
    booking_url: Optional[str] = None
    tags: list[str] = []
    layover_ok: bool = True
    signature: str = ""
    # מולאו ע"י מנוע ההערכה
    is_deal: bool = False
    compare_basis: str = ""  # "budget" / "seasonal_avg"
    compare_label: str = ""
    reference_amount: Optional[float] = None
    diff_pct: Optional[float] = None
    links: dict[str, str] = {}

    @property
    def price_per_person(self) -> float:
        return self.price_total / max(self.passengers, 1)


class SeasonalReference(BaseModel):
    amount_per_person: float
    currency: str
    method: str
    sources: list[str] = []
    confidence: Literal["low", "medium", "high"] = "low"


class RunSummary(BaseModel):
    run_id: int
    search_id: int
    trigger: str
    status: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    error: Optional[str] = None
    provider_notes: list[str] = []
    reference: Optional[SeasonalReference] = None
    budget_label: Optional[str] = None
    offers: list[Offer] = []
    deals_count: int = 0
    new_deals_count: int = 0
    emailed: bool = False
    date_matrix: dict = {}
    skipped_reason: Optional[str] = None
