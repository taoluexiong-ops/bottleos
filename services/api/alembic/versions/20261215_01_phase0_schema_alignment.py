"""phase0_schema_alignment

Revision ID: 20261215_01
Revises: 764b89f6843d
Create Date: 2026-12-15 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261215_01"
down_revision: str | None = "764b89f6843d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. WinePriceSnapshot: mock/current isolation + price range + lot_note
    op.add_column("wine_price_snapshots", sa.Column("price_min_amount", sa.Numeric(12, 2), nullable=True))
    op.add_column("wine_price_snapshots", sa.Column("price_max_amount", sa.Numeric(12, 2), nullable=True))
    op.add_column("wine_price_snapshots", sa.Column("lot_note", sa.String(length=160), nullable=True))
    op.add_column(
        "wine_price_snapshots",
        sa.Column("is_mock", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "wine_price_snapshots",
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_index(
        "ix_price_current_lookup",
        "wine_price_snapshots",
        ["wine_vintage_id", "country_code", "is_mock", "is_current"],
        unique=False,
    )

    # 2. UserTastingArchive: 3-state (pending/owned/tasted), bottle_size_ml, nullable consumed_at/bio, bound currency
    op.add_column(
        "user_tasting_archives",
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
    )
    op.create_index("ix_user_tasting_archives_status", "user_tasting_archives", ["status"], unique=False)
    op.add_column(
        "user_tasting_archives",
        sa.Column("bottle_size_ml", sa.Integer(), nullable=False, server_default="750"),
    )
    op.add_column("user_tasting_archives", sa.Column("consumed_country", sa.String(length=8), nullable=True))
    op.add_column("user_tasting_archives", sa.Column("paid_usd", sa.Numeric(12, 2), nullable=True))
    op.add_column("user_tasting_archives", sa.Column("source_menu_usd", sa.Numeric(12, 2), nullable=True))
    op.alter_column("user_tasting_archives", "consumed_at", existing_type=sa.DateTime(timezone=True), nullable=True)
    op.alter_column("user_tasting_archives", "biodynamic_day_type", existing_type=sa.String(length=24), nullable=True)

    # 3. EditorialFeedItem: 3-language + key_points + body_paragraphs
    op.add_column("editorial_feed_items", sa.Column("title_tw", sa.String(length=320), nullable=True))
    op.add_column("editorial_feed_items", sa.Column("title_en", sa.String(length=320), nullable=True))
    op.add_column("editorial_feed_items", sa.Column("summary_tw", sa.Text(), nullable=True))
    op.add_column("editorial_feed_items", sa.Column("summary_en", sa.Text(), nullable=True))
    op.add_column(
        "editorial_feed_items",
        sa.Column("key_points_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "editorial_feed_items",
        sa.Column("body_paragraphs_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )

    # 4. UserEntitlement: preferred_lang
    op.add_column(
        "user_entitlements",
        sa.Column("preferred_lang", sa.String(length=16), nullable=False, server_default="zh-CN"),
    )

    # 5. UserWineSighting: Archive sightings dual-view normalized to 750ml
    op.create_table(
        "user_wine_sightings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("wine_id", sa.UUID(), nullable=False),
        sa.Column("vintage", sa.String(length=16), nullable=False),
        sa.Column("bottle_size_ml", sa.Integer(), nullable=False, server_default="750"),
        sa.Column("source_label", sa.String(length=200), nullable=False, server_default="Wine List"),
        sa.Column("country_code", sa.String(length=8), nullable=False, server_default="CN"),
        sa.Column("menu_price_750_usd", sa.Numeric(12, 2), nullable=False),
        sa.Column("raw_menu_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("raw_menu_currency", sa.String(length=8), nullable=True),
        sa.Column("market_ref_750_usd", sa.Numeric(12, 2), nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["wine_id"], ["wines.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_wine_sightings_user_id", "user_wine_sightings", ["user_id"], unique=False)
    op.create_index("ix_user_wine_sightings_seen_at", "user_wine_sightings", ["seen_at"], unique=False)
    op.create_index(
        "ix_sightings_user_wine_vintage",
        "user_wine_sightings",
        ["user_id", "wine_id", "vintage"],
        unique=False,
    )

    # 6. FxRateCache: live daily FX rates with audit metadata
    op.create_table(
        "fx_rate_cache",
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("rate_per_usd", sa.Numeric(16, 6), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False, server_default="frankfurter"),
        sa.Column("as_of_date", sa.String(length=16), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("currency"),
    )


def downgrade() -> None:
    op.drop_table("fx_rate_cache")
    op.drop_index("ix_sightings_user_wine_vintage", table_name="user_wine_sightings")
    op.drop_index("ix_user_wine_sightings_seen_at", table_name="user_wine_sightings")
    op.drop_index("ix_user_wine_sightings_user_id", table_name="user_wine_sightings")
    op.drop_table("user_wine_sightings")
    op.drop_column("user_entitlements", "preferred_lang")
    op.drop_column("editorial_feed_items", "body_paragraphs_json")
    op.drop_column("editorial_feed_items", "key_points_json")
    op.drop_column("editorial_feed_items", "summary_en")
    op.drop_column("editorial_feed_items", "summary_tw")
    op.drop_column("editorial_feed_items", "title_en")
    op.drop_column("editorial_feed_items", "title_tw")
    op.alter_column("user_tasting_archives", "biodynamic_day_type", existing_type=sa.String(length=24), nullable=False)
    op.alter_column("user_tasting_archives", "consumed_at", existing_type=sa.DateTime(timezone=True), nullable=False)
    op.drop_column("user_tasting_archives", "source_menu_usd")
    op.drop_column("user_tasting_archives", "paid_usd")
    op.drop_column("user_tasting_archives", "consumed_country")
    op.drop_column("user_tasting_archives", "bottle_size_ml")
    op.drop_index("ix_user_tasting_archives_status", table_name="user_tasting_archives")
    op.drop_column("user_tasting_archives", "status")
    op.drop_index("ix_price_current_lookup", table_name="wine_price_snapshots")
    op.drop_column("wine_price_snapshots", "is_current")
    op.drop_column("wine_price_snapshots", "is_mock")
    op.drop_column("wine_price_snapshots", "lot_note")
    op.drop_column("wine_price_snapshots", "price_max_amount")
    op.drop_column("wine_price_snapshots", "price_min_amount")
