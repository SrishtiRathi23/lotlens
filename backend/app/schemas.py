"""Pydantic models for every API request and response (PRD 9).

Nested diagnosis parts allow extra fields so the core code can add detail (for example the
features a listing already mentions) without breaking the contract.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Loose(BaseModel):
    model_config = ConfigDict(extra="allow")


# --- diagnosis object (PRD 9) -----------------------------------------------------------------

class CarFacts(Loose):
    year: int
    make: str
    model: str
    trim: Optional[str] = None
    mileage: int
    price: int
    vin: Optional[str] = None
    body: Optional[str] = None
    colour: Optional[str] = None
    drivetrain: Optional[str] = None


class Step(Loose):
    n: int
    question: str
    status: Literal["ok", "weak", "failing", "not_reached", "insufficient"]
    value: Optional[float] = None
    peer: Optional[float] = None
    unit: Optional[str] = None
    ratio: Optional[float] = None
    p_value: Optional[float] = None
    data_sufficiency: Optional[float] = None
    reason: Optional[str] = None


class SecondaryItem(Loose):
    step: int
    text: str
    status: Optional[str] = None
    extra_days: Optional[int] = None
    cost: Optional[int] = None


class Verdict(Loose):
    main_step: Optional[int] = None
    label: Optional[str] = None
    text: str
    secondary: list[SecondaryItem] = []


class Confidence(Loose):
    label: Literal["High", "Medium", "Low"]
    score: float
    parts: dict[str, float]


class ListingCompleteness(Loose):
    status: str
    score: Optional[int] = None
    words: int
    peer_words: Optional[int] = None
    missing_features: list[str] = []
    reason: str


class PhotoQuality(Loose):
    status: str
    count: int
    peer_count: Optional[int] = None
    missing_angles: list[str] = []
    blurry: int = 0
    dark: int = 0
    reason: str


class PricePosition(Loose):
    status: str
    pct_vs_peers: Optional[float] = None
    peer_n: int = 0
    note: str
    reason: str


class Timing(Loose):
    status: str
    reason: str


class Evidence(Loose):
    listing_completeness: ListingCompleteness
    photo_quality: PhotoQuality
    price_position: PricePosition
    timing: Timing


class Diagnosis(Loose):
    stock_id: str
    car: CarFacts
    status: Literal["late", "at_risk", "on_track", "sold", "unknown"]
    age_days: int
    expected_days: Optional[int] = None
    extra_days: int
    cost_of_extra_days: int
    timeline: dict[str, Any]
    steps: list[Step]
    verdict: Verdict
    confidence: Confidence
    evidence: Evidence
    peer_group: dict[str, Any]
    simulated_fields: list[str]
    pinned_fields: list[str] = []
    computed_at: str


# --- car card ------------------------------------------------------------------------------------

class Photo(Loose):
    photo_id: str
    position: int
    angle: str
    caption: Optional[str] = None
    blur: Optional[str] = None
    lighting: Optional[str] = None
    is_active: bool
    path: Optional[str] = None
    sim_flag: bool


class Listing(Loose):
    description: Optional[str] = None
    original_description: Optional[str] = None
    price: int
    original_price: int
    listed_on: Optional[str] = None
    original_listed_on: Optional[str] = None
    acquired_on: str
    options: list[str] = []
    features: list[str] = []
    feature_synonyms: dict[str, list[str]] = {}
    photos: list[Photo] = []


class Fix(Loose):
    fix_id: str
    stock_id: str
    type: str
    title: str
    team: str
    draft_text: str
    original_text: Optional[str] = None
    source: str
    status: Literal["proposed", "approved", "edited", "dismissed"]
    decided_at: Optional[str] = None
    created_at: Optional[str] = None
    details: dict[str, Any] = {}
    followup: Optional[dict[str, Any]] = None


class ListingEdit(Loose):
    field: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    created_at: str


class CarDetail(Loose):
    stock_id: str
    is_hero: bool
    listing: Listing
    diagnosis: Diagnosis
    fixes: list[Fix]
    edited: bool
    edits: list[ListingEdit] = []
    vin_decode: dict[str, Any] = {}
    provenance: dict[str, Any] = {}
    simulated_fields: list[str]


# --- lists and summary --------------------------------------------------------------------------

class CarListItem(Loose):
    stock_id: str
    year: int
    make: str
    model: str
    trim: Optional[str] = None
    body: Optional[str] = None
    colour: Optional[str] = None
    price: int
    is_hero: bool
    status: str
    age_days: int
    expected_days: Optional[int] = None
    extra_days: int
    cost_of_extra_days: int
    main_step: Optional[int] = None
    main_step_question: Optional[str] = None
    verdict_label: Optional[str] = None
    confidence_label: str
    confidence_score: float
    secondary_steps: list[int] = []
    age_band: str
    vin: Optional[str] = None
    headline: Optional[str] = None


class CarList(Loose):
    total: int
    limit: int
    offset: int
    items: list[CarListItem]
    simulated_fields: list[str]


class Summary(Loose):
    as_of: str
    cars_on_lot: int
    late_count: int
    at_risk_count: int
    total_extra_days: int
    total_cost_of_extra_days: int
    holding_cost_per_day: float
    caught_by_day_15: int
    late_cars_checked: int
    early_catch_rate: Optional[float] = None
    early_catch_rate_flat_rule: Optional[float] = None
    not_enough_evidence_count: int
    simulated_fields: list[str]


class PeerPrices(Loose):
    stock_id: str
    car_price: int
    prices: list[int]
    n: int
    median: Optional[float] = None
    level: Optional[int] = None
    pct_vs_peers: Optional[float] = None
    note: str


class LotItem(Loose):
    stock_id: str
    status: str
    body: Optional[str] = None
    colour: Optional[str] = None
    is_hero: bool
    main_step: Optional[int] = None


class Lot(Loose):
    items: list[LotItem]
    simulated_fields: list[str]


class Health(Loose):
    status: str
    version: str
    data_as_of: str
    data_source: Optional[str] = None
    built_at: Optional[str] = None
    model: Optional[str] = None
    llm_configured: bool
    llm_model: str
    cars: int


# --- requests and action responses --------------------------------------------------------------

class EditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    photos_active: Optional[list[str]] = Field(default=None, description="Photo ids that should be online")
    description: Optional[str] = None
    price: Optional[float] = Field(default=None, description="Asking price set by the manager (never by LotLens)")
    listed_on: Optional[str] = Field(default=None, description="YYYY-MM-DD")


class DiffItem(Loose):
    kind: str
    key: str
    text: str


class EditResponse(Loose):
    before: Diagnosis
    after: Diagnosis
    diff: list[DiffItem]
    changed_fields: list[str]
    simulated_fields: list[str]


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "edit", "dismiss"]
    text: Optional[str] = Field(default=None, max_length=5000)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=500)


class AskResponse(Loose):
    answer: str
    cited_fields: list[str]
    source: str
    refused_price: bool = False


class ResetResponse(Loose):
    ok: bool
    cars_reset: int = 0
    diagnosis: Optional[Diagnosis] = None


class PhotoAudit(Loose):
    stock_id: str
    audit: dict[str, Any]
    source: str


class ErrorResponse(BaseModel):
    detail: str
    fallback: bool = False
