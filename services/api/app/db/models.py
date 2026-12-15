import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Wine(Base):
    """1. Master entity catalog for Burgundy, Bordeaux, and Champagne."""

    __tablename__ = "wines"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    official_name_fr: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    display_name_cn: Mapped[str | None] = mapped_column(String(320))
    producer: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # burgundy | bordeaux | champagne
    sub_region: Mapped[str | None] = mapped_column(String(120))
    appellation: Mapped[str | None] = mapped_column(String(160))
    climat_vineyard: Mapped[str | None] = mapped_column(String(160))
    color_type: Mapped[str | None] = mapped_column(String(32))  # red | white | rose | sparkling
    tier: Mapped[int] = mapped_column(Integer, nullable=False, default=2, index=True)  # 1 | 2 | 3
    farming_practice: Mapped[str | None] = mapped_column(String(64))
    terroir_summary: Mapped[str | None] = mapped_column(Text)
    name_embedding: Mapped[list[float] | None] = mapped_column(Vector(1536))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    aliases: Mapped[list["WineAlias"]] = relationship(back_populates="wine", cascade="all, delete-orphan")
    vintages: Mapped[list["WineVintage"]] = relationship(back_populates="wine", cascade="all, delete-orphan")


class WineAlias(Base):
    """2. Common abbreviations, typos, and colloquial names mapped to canonical wines."""

    __tablename__ = "wine_aliases"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    alias_text: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    wine_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wines.id", ondelete="CASCADE"), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="ai")  # ai | user_correction
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.9)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    wine: Mapped["Wine"] = relationship(back_populates="aliases")


class WineVintage(Base):
    """3. Vintage + bottle format + Champagne edition entity with sommelier insights."""

    __tablename__ = "wine_vintages"
    __table_args__ = (
        UniqueConstraint("wine_id", "vintage", "bottle_size_ml", "champagne_edition", name="uq_wine_vintage_format"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    wine_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wines.id", ondelete="CASCADE"), nullable=False, index=True)
    vintage: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # e.g. "2019" or "NV"
    bottle_size_ml: Mapped[int] = mapped_column(Integer, nullable=False, default=750)
    champagne_edition: Mapped[str | None] = mapped_column(String(64), default="")
    disgorgement_info: Mapped[str | None] = mapped_column(String(120))
    vintage_rating: Mapped[str | None] = mapped_column(String(64))
    drinking_window: Mapped[str | None] = mapped_column(String(64))
    critic_scores_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    concise_insights: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    wine: Mapped["Wine"] = relationship(back_populates="vintages")
    price_snapshots: Mapped[list["WinePriceSnapshot"]] = relationship(
        back_populates="wine_vintage", cascade="all, delete-orphan"
    )


class WinePriceSnapshot(Base):
    """4. Multi-source price cache with mandatory source_url traceability & mock/history isolation."""

    __tablename__ = "wine_price_snapshots"
    __table_args__ = (
        Index("ix_price_lookup", "wine_vintage_id", "country_code", "source_type"),
        Index("ix_price_current_lookup", "wine_vintage_id", "country_code", "is_mock", "is_current"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    wine_vintage_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wine_vintages.id", ondelete="CASCADE"), nullable=False
    )
    country_code: Mapped[str] = mapped_column(String(8), nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)  # ws_ref | local_retail | auction
    price_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    price_min_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    price_max_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    usd_equivalent: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    source_name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    lot_note: Mapped[str | None] = mapped_column(String(160))
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    ttl_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)

    wine_vintage: Mapped["WineVintage"] = relationship(back_populates="price_snapshots")


class VintageChart(Base):
    """5. 30-year reference vintage knowledge base for Burgundy, Bordeaux, Champagne."""

    __tablename__ = "vintage_charts"
    __table_args__ = (
        UniqueConstraint("region", "sub_category", "vintage", name="uq_vintage_chart_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    region: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    sub_category: Mapped[str] = mapped_column(String(80), nullable=False)
    vintage: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    weather_notes: Mapped[str] = mapped_column(Text, nullable=False)
    drink_status: Mapped[str] = mapped_column(String(48), nullable=False)  # hold | early_drinking | peak | mature


class BiodynamicSchedule(Base):
    """6. Pre-generated 5-year minute-accurate Maria Thun biodynamic UTC schedule."""

    __tablename__ = "biodynamic_schedule"
    __table_args__ = (
        Index("ix_biodynamic_time_range", "start_time_utc", "end_time_utc"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    start_time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    day_type: Mapped[str] = mapped_column(String(24), nullable=False)  # fruit | flower | leaf | root | unfavorable
    zodiac_sign: Mapped[str] = mapped_column(String(32), nullable=False)


class UserTastingArchive(Base):
    """7. Personal Cellar Archive (Tab 3: 3-state pending/owned/tasted, bound original currency)."""

    __tablename__ = "user_tasting_archives"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    wine_vintage_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wine_vintages.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)  # pending | owned | tasted
    bottle_size_ml: Mapped[int] = mapped_column(Integer, nullable=False, default=750)
    photo_url: Mapped[str | None] = mapped_column(Text)
    consumed_country: Mapped[str | None] = mapped_column(String(8))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    biodynamic_day_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    paid_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    paid_currency: Mapped[str | None] = mapped_column(String(8))
    paid_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    source_menu_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    market_ref_price_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    user_rating: Mapped[float | None] = mapped_column(Float)
    user_notes: Mapped[str | None] = mapped_column(Text)
    insights_snapshot: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EditorialFeedItem(Base):
    """8. Curated Burgundy / Bordeaux / Champagne news & critic summary feed (3-language)."""

    __tablename__ = "editorial_feed_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    region_tags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    category: Mapped[str] = mapped_column(String(32), nullable=False)  # news | critic | vintage_report
    title_cn: Mapped[str] = mapped_column(String(320), nullable=False)
    title_tw: Mapped[str | None] = mapped_column(String(320))
    title_en: Mapped[str | None] = mapped_column(String(320))
    summary_cn: Mapped[str] = mapped_column(Text, nullable=False)
    summary_tw: Mapped[str | None] = mapped_column(Text)
    summary_en: Mapped[str | None] = mapped_column(Text)
    key_points_json: Mapped[list[str] | None] = mapped_column(JSONB)
    body_paragraphs_json: Mapped[list[str] | None] = mapped_column(JSONB)
    source_name: Mapped[str] = mapped_column(String(120), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ScanSession(Base):
    """9. Wine list scan history and structured snapshots."""

    __tablename__ = "scan_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    input_type: Mapped[str] = mapped_column(String(24), nullable=False)  # image | text | excel | pdf
    country_code: Mapped[str] = mapped_column(String(8), nullable=False, default="CN")
    raw_payload_ref: Mapped[str | None] = mapped_column(Text)
    parsed_items_json: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="parsed")  # parsed | analyzing | completed | failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class UserEntitlement(Base):
    """10. User tier, preferences, feature flags, and Beta/Pro quota accounting."""

    __tablename__ = "user_entitlements"

    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tier: Mapped[str] = mapped_column(String(16), nullable=False, default="beta")  # free | beta | pro
    default_country_code: Mapped[str] = mapped_column(String(8), nullable=False, default="CN")
    preferred_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="CNY")
    preferred_lang: Mapped[str] = mapped_column(String(16), nullable=False, default="zh-CN")
    monthly_scan_quota: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    monthly_scans_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    monthly_double_check_quota: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    monthly_double_checks_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    feature_flags_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AIEvalAndTrainingLog(Base):
    """11. Anonymized golden dataset flywheel for Stage 2 evaluation & Stage 3 fine-tuning."""

    __tablename__ = "ai_eval_and_training_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)  # parse | price_clean | sommelier
    provider: Mapped[str] = mapped_column(String(32), nullable=False)  # gemini | openai | ft
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    input_payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    output_payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    user_corrected_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class UserWineSighting(Base):
    """12. Scanned wine sightings normalized to 750ml baseline and grouped by (wine_id, vintage)."""

    __tablename__ = "user_wine_sightings"
    __table_args__ = (
        Index("ix_sightings_user_wine_vintage", "user_id", "wine_id", "vintage"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    wine_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wines.id", ondelete="CASCADE"), nullable=False)
    vintage: Mapped[str] = mapped_column(String(16), nullable=False)
    bottle_size_ml: Mapped[int] = mapped_column(Integer, nullable=False, default=750)
    source_label: Mapped[str] = mapped_column(String(200), nullable=False, default="Wine List")
    country_code: Mapped[str] = mapped_column(String(8), nullable=False, default="CN")
    menu_price_750_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    raw_menu_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    raw_menu_currency: Mapped[str | None] = mapped_column(String(8))
    market_ref_750_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class FxRateCache(Base):
    """13. Daily live FX rates (USD base) synced from Frankfurter API with audit metadata."""

    __tablename__ = "fx_rate_cache"

    currency: Mapped[str] = mapped_column(String(8), primary_key=True)
    rate_per_usd: Mapped[Decimal] = mapped_column(Numeric(16, 6), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="frankfurter")
    as_of_date: Mapped[str] = mapped_column(String(16), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
