"""Piyasa analizi taraması: job_posting.scope ve market_query (6 saatlik tazelik kaydı)."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_market_scope"
down_revision: str | None = "0004_posting_ai_summary"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("job_posting", sa.Column("scope", sa.String(10), nullable=False, server_default="watch"))
    op.create_table(
        "market_query",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("query_norm", sa.String(200), nullable=False),
        sa.Column("source_name", sa.String(30), nullable=False),
        sa.Column("scanned_at", sa.DateTime(), nullable=False),
        sa.Column("scanned_count", sa.Integer(), nullable=False),
        sa.Column("result_count", sa.Integer(), nullable=False),
        sa.Column("new_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("note", sa.Text()),
        sa.UniqueConstraint("query_norm", "source_name", name="uq_market_query"),
    )


def downgrade() -> None:
    op.drop_table("market_query")
    with op.batch_alter_table("job_posting") as batch:
        batch.drop_column("scope")
