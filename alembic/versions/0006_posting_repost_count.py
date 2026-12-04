"""Tekrar yayın sayısı: job_posting.repost_count (geriye dönük değer için: jobwatch dedup-scan)."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_posting_repost_count"
down_revision: str | None = "0005_market_scope"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("job_posting", sa.Column("repost_count", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("job_posting") as batch:
        batch.drop_column("repost_count")
