import uuid
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

RegionType = Literal["burgundy", "bordeaux", "champagne", "other"]
InputType = Literal["text", "image", "excel", "pdf"]
PriceStatus = Literal[
    "ok",
    "stale",
    "insufficient_sources",
    "no_public_price",
    "provider_unconfigured",
    "provider_error",
]
PricingBasis = Literal["global_benchmark", "local_market", "single_quote", "none"]


class ParsedWineItem(BaseModel):
    item_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    raw_text: str
    official_name_fr: str
    display_name_cn: str = ""
    producer: str = ""
    region: RegionType = "burgundy"
    sub_region: str | None = None
    color_type: str | None = None
    vintage: str = "NV"
    bottle_size_ml: int = 750
    is_second_wine: bool = False
    champagne_edition: str | None = None
    disgorgement_info: str | None = None
    dosage_style: str | None = None
    tier: int = Field(default=2, ge=1, le=3)
    menu_price: float | None = None
    menu_currency: str | None = None
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    needs_review: bool = False
    candidate_matches: list[str] = Field(default_factory=list)
    wine_vintage_id: UUID | None = None


class ParsedWineListLLM(BaseModel):
    items: list[ParsedWineItem] = Field(default_factory=list)


class TierBreakdown(BaseModel):
    tier1_count: int = 0
    tier2_count: int = 0
    tier3_count: int = 0
    out_of_scope_count: int = 0


class PageExtractionReport(BaseModel):
    total_pages: int = 0
    processed_pages: list[int] = Field(default_factory=list)
    failed_pages: list[int] = Field(default_factory=list)
    skipped_pages: list[int] = Field(default_factory=list)


class IngestParseResponse(BaseModel):
    scan_session_id: UUID
    input_type: InputType
    country_code: str
    total_count: int
    requires_selection: bool
    tier_breakdown: TierBreakdown
    items: list[ParsedWineItem]
    provider_used: str
    latency_ms: int
    page_report: PageExtractionReport | None = None


class PriceQuoteOut(BaseModel):
    source_type: Literal["ws_ref", "local_retail", "auction"]
    source_name: str
    source_url: str
    price_amount: float
    price_min_amount: float | None = None
    price_max_amount: float | None = None
    currency: str
    converted_price: float
    display_currency: str
    lot_note: str | None = None
    checked_at: str


class SommelierEvaluation(BaseModel):
    item_id: str | None = None
    wine_vintage_id: UUID | None = None
    official_name_fr: str
    vintage: str
    vintage_score: int | None = None
    drink_status: str | None = None
    concise_insights: str
    pairing_and_decant: str
    biodynamic_note: str
    composite_score: float


class WinePricingResult(BaseModel):
    item_id: str | None = None
    wine_vintage_id: UUID | None = None
    official_name_fr: str
    display_name_cn: str
    region: RegionType
    vintage: str
    bottle_size_ml: int
    tier: int
    menu_price: float | None = None
    menu_currency: str | None = None
    display_currency: str
    market_avg_price: float | None = None
    market_min_price: float | None = None
    market_max_price: float | None = None
    markup_multiple: float | None = None
    value_verdict: Literal["bargain", "fair", "high_markup", "unknown"] = "unknown"
    price_status: PriceStatus = "no_public_price"
    pricing_basis: PricingBasis = "none"
    source_count: int = 0
    cache_hit: bool = False
    cache_age_days: int | None = None
    anomaly_triggered: bool = False
    error_detail: str | None = None
    quotes: list[PriceQuoteOut] = Field(default_factory=list)
    sommelier: SommelierEvaluation | None = None


class AnalyzeStreamRequest(BaseModel):
    scan_session_id: UUID | None = None
    country_code: str = "CN"
    display_currency: str | None = None
    items: list[ParsedWineItem]


class SingleWineSearchResponse(BaseModel):
    query: str
    country_code: str
    parsed: ParsedWineItem
    pricing: WinePricingResult
    sommelier: SommelierEvaluation
