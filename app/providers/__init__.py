"""רישום ספקים: FLIGHT_PROVIDERS=auto → כל ספק שהוגדר לו מפתח; אם אין אף אחד → Mock."""
from __future__ import annotations

from ..config import Settings
from .base import FlightProvider


def build_providers(s: Settings) -> list[FlightProvider]:
    from .amadeus import AmadeusProvider
    from .duffel import DuffelProvider
    from .kiwi import KiwiProvider
    from .mock import MockProvider
    from .serpapi import SerpApiProvider

    cap = s.max_api_calls_per_run
    available: dict[str, FlightProvider] = {}
    if s.serpapi_key:
        available["serpapi"] = SerpApiProvider(s.serpapi_key, cap)
    if s.amadeus_client_id and s.amadeus_client_secret:
        available["amadeus"] = AmadeusProvider(s.amadeus_client_id, s.amadeus_client_secret, s.amadeus_base_url, cap)
    if s.kiwi_api_key:
        available["kiwi"] = KiwiProvider(s.kiwi_api_key, cap)
    if s.duffel_token:
        available["duffel"] = DuffelProvider(s.duffel_token, cap)

    wanted = s.flight_providers or ["auto"]
    if "auto" in wanted:
        chosen = list(available.values())
        if "mock" in wanted or not chosen:
            chosen.append(MockProvider())
        return chosen
    chosen = []
    for name in wanted:
        if name == "mock":
            chosen.append(MockProvider())
        elif name in available:
            chosen.append(available[name])
    return chosen or [MockProvider()]


def provider_status(s: Settings) -> list[dict]:
    return [
        {"name": "serpapi", "label": "Google Flights (SerpApi)", "configured": bool(s.serpapi_key)},
        {"name": "duffel", "label": "Duffel", "configured": bool(s.duffel_token)},
        {"name": "amadeus", "label": "Amadeus (Enterprise)", "configured": bool(s.amadeus_client_id and s.amadeus_client_secret)},
        {"name": "kiwi", "label": "Kiwi Tequila (B2B)", "configured": bool(s.kiwi_api_key)},
        {"name": "mock", "label": "Demo (Mock)", "configured": True},
    ]
