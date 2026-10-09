"""
Router: Geocoding
Prefix: /api/geocode

Proxies address lookups to Nominatim so the frontend doesn't have to
deal with its usage policy (User-Agent, rate limit) or CORS.
"""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from services.external_apis import geocode, suggest

router = APIRouter(prefix="/api/geocode", tags=["geocode"])


class GeocodeResponse(BaseModel):
    lat: float
    lng: float
    display_name: str


class SuggestionItem(BaseModel):
    label: str
    detail: str
    lat: float
    lng: float
    kind: str


class SuggestResponse(BaseModel):
    suggestions: list[SuggestionItem]


@router.get("/suggest", response_model=SuggestResponse)
def suggestions(q: str = Query(..., min_length=1, max_length=200)):
    """Address suggestions while typing (empty list if the service is down)."""
    return SuggestResponse(suggestions=[SuggestionItem(**vars(s)) for s in suggest(q)])


@router.get("", response_model=GeocodeResponse)
def lookup(q: str = Query(..., min_length=3, max_length=300)):
    """Resolve an address in Germany to coordinates."""
    result = geocode(q)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Address not found: {q}")
    return GeocodeResponse(lat=result.lat, lng=result.lng, display_name=result.display_name)
