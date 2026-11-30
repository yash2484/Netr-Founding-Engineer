"""Public API contracts. Ratios and eligibility come exclusively from analytics."""

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from peakfuel.analytics import Depth

Scalar = str | int | float | bool | None
Channel = Literal["organic", "sponsored"]
QueryId = Literal["cells", "observations", "known_products", "source_attempts"]
CellState = Literal[
    "complete", "partial", "missing", "soft_fail_resolved", "genuine_empty"
]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Filters(Model):
    start: date | None = None
    end: date | None = None
    city: str | None = Field(default=None, min_length=1, max_length=100)
    stores: list[str] = Field(default_factory=list, max_length=100)
    keywords: list[str] = Field(default_factory=list, max_length=200)
    depth: Depth = "first_screen"


class EvidenceFilters(Filters):
    query_id: QueryId = "cells"
    limit: int = Field(default=100, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class ScopeInfo(Model):
    start: date
    end: date
    city: str | None
    stores: list[str]
    keywords: list[str]
    depth: Depth


class StoreOption(Model):
    store_id: str
    canonical_id: str
    name: str
    city: str


class KeywordOption(Model):
    keyword: str
    monthly_searches: int


class Catalogs(Model):
    dataset_start: date
    dataset_end: date
    cities: list[str]
    stores: list[StoreOption]
    keywords: list[KeywordOption]


class Ratio(Model):
    value: float | None
    numerator: float
    denominator: float


class QueryRef(Model):
    id: QueryId
    sql: str
    params: list[Scalar]


class QueryPage(QueryRef):
    # Exact SQLite result rows; column values are finite JSON scalars, never bodies.
    rows: list[dict[str, Scalar]]
    total_rows: int
    offset: int
    limit: int
    next_offset: int | None


class ChannelMetrics(Model):
    slot_share: Ratio
    presence: Ratio
    eligible_cells: int
    evidence: QueryRef


class Visibility(Model):
    organic: ChannelMetrics
    sponsored: ChannelMetrics


class Coverage(Model):
    expected: int
    states: dict[CellState, int]
    first_screen_cells: int
    full_search_cells: int
    first_screen_weight: Ratio
    full_search_weight: Ratio


class DayMetrics(Model):
    day: date
    visibility: Visibility
    coverage: Coverage


class Delta(Model):
    slot_share_delta: float | None
    presence_delta: float | None


class Comparison(Model):
    start: date
    end: date
    matched_cells: int
    previous: Visibility
    current: Visibility
    organic: Delta
    sponsored: Delta


class Loss(Model):
    store_id: str
    keyword: str
    channel: Channel
    previous: Ratio
    current: Ratio
    previous_count: int
    current_count: int
    count_delta: int
    previous_presence: int
    current_presence: int
    presence_delta: int
    weighted_slot_loss: float
    evidence: QueryRef


class Observation(Model):
    cell_id: int
    store_id: str
    keyword: str
    day: date
    status: CellState
    first_screen: int
    full_search: int
    monthly_searches: int
    page: int
    position: int
    product_id: str
    title: str
    brand: str
    price: float
    mrp: float
    in_stock: int
    sponsored: int
    attempt_id: int


class Stock(Model):
    store_id: str
    day: date
    product_id: str
    title: str
    state: Literal["conflict", "in_stock", "out_of_stock", "unknown"]
    observations: list[Observation]


class SlotChange(Model):
    store_id: str
    keyword: str
    position: int
    from_day: date
    to_day: date
    previous_brand: str | None
    current_brand: str | None
    previous_attempt_id: int | None
    current_attempt_id: int | None


class Competitor(Model):
    brand: str
    channel: Channel
    previous: Ratio
    current: Ratio
    weighted_slot_gain: float
    slot_changes: list[SlotChange]
    slot_share_delta: float | None
    evidence: QueryRef


class Dashboard(Model):
    scope: ScopeInfo
    catalogs: Catalogs
    coverage: Coverage
    visibility: Visibility
    daily_trend: list[DayMetrics]
    comparison: Comparison
    losses: list[Loss]
    stock: list[Stock]
    competitor_movement: list[Competitor]
    evidence: list[QueryRef]
    formulas: dict[str, str]
    warnings: list[str]


class EvidenceResponse(Model):
    scope: ScopeInfo
    query: QueryPage
    warnings: list[str]


class Intent(StrEnum):
    visibility = "visibility"
    presence = "presence"
    losses = "losses"
    stock = "stock"
    competitors = "competitors"
    coverage = "coverage"
    explain = "explain"


class QuestionIntent(Model):
    intent: Intent
    period: Literal["selected", "absolute", "today", "yesterday", "last_7_days"]
    start: date | None
    end: date | None
    city_mode: Literal["inherit", "set", "all"]
    stores_mode: Literal["inherit", "set", "all"]
    keywords_mode: Literal["inherit", "set", "all"]
    city: str | None
    stores: list[str] = Field(max_length=100)
    keywords: list[str] = Field(max_length=200)
    depth: Depth | None
    channel: Literal["both", "organic", "sponsored"]
    grouping: Literal["overall", "day", "city", "store", "keyword"]
    metric: Literal["slot_share", "presence"]
    clarification: str | None = Field(max_length=500)


class AskRequest(Model):
    question: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    filters: Filters = Field(default_factory=Filters)


class AnswerResult(Model):
    group: str
    scope: ScopeInfo
    coverage: Coverage
    visibility: Visibility | None = None
    comparison: Comparison | None = None
    losses: list[Loss] | None = None
    stock: list[Stock] | None = None
    competitor_movement: list[Competitor] | None = None
    total_rows: int | None = None
    truncated: bool = False


class AskResponse(Model):
    status: Literal["answered", "clarification"]
    answer: str
    scope: ScopeInfo
    intent: QuestionIntent | None = None
    results: list[AnswerResult] = Field(default_factory=list)
    evidence: list[QueryPage] = Field(default_factory=list)
    source_attempt_ids: list[int] = Field(default_factory=list)
    source_attempts_total: int = 0
    formulas: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class ErrorDetail(Model):
    code: str
    message: str
    fields: list[str] = Field(default_factory=list)


class ErrorResponse(Model):
    error: ErrorDetail


class Health(Model):
    status: Literal["ok"] = "ok"
