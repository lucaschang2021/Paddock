"""Add revocable source-scoped producer_token table and scheduler_run_log producer metadata.

Revision ID: 0003_producer_tokens
Revises: 0002_sprint003_continuous_intel
Create Date: 2026-12-07 11:35:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003_producer_tokens"
down_revision: str | None = "0002_sprint003_continuous_intel"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "paddock"


def upgrade() -> None:
    op.create_table(
        "producer_token",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("token_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "label",
            sa.String(length=120),
            server_default=sa.text("'default'"),
            nullable=False,
        ),
        sa.Column(
            "scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[\"observations:write\",\"runs:write\",\"receipts:read\"]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_producer_token"),
        sa.UniqueConstraint("token_sha256", name="uq_producer_token_sha256"),
        sa.ForeignKeyConstraint(
            ["source_id"],
            [f"{SCHEMA}.source.id"],
            name="fk_producer_token_source",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            r"token_sha256 ~ '^[a-f0-9]{64}$'",
            name="ck_producer_token_sha256_hex",
        ),
        sa.CheckConstraint(
            "btrim(label) <> ''",
            name="ck_producer_token_label_nonblank",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(scopes) = 'array'",
            name="ck_producer_token_scopes_array",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_producer_token_source",
        "producer_token",
        ["source_id"],
        unique=False,
        schema=SCHEMA,
    )
    op.create_index(
        "ix_producer_token_active_sha256",
        "producer_token",
        ["token_sha256"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )

    op.add_column(
        "scheduler_run_log",
        sa.Column("request_sha256", sa.CHAR(length=64), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "scheduler_run_log",
        sa.Column("checkpoint", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("scheduler_run_log", "checkpoint", schema=SCHEMA)
    op.drop_column("scheduler_run_log", "request_sha256", schema=SCHEMA)

    op.drop_index("ix_producer_token_active_sha256", table_name="producer_token", schema=SCHEMA)
    op.drop_index("ix_producer_token_source", table_name="producer_token", schema=SCHEMA)
    op.drop_table("producer_token", schema=SCHEMA)
