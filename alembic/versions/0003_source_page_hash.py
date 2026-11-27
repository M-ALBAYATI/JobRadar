"""source.page_hash / page_changed_at: PageHash kaynaklarında (Bölüm 7.2) son içerik özeti ve son değişiklik zamanı.

Revision ID: 0003_source_page_hash
Revises: 0002_posting_company_name
Create Date: 2026-11-28

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_source_page_hash"
down_revision: str | None = "0002_posting_company_name"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("source", sa.Column("page_hash", sa.String(64)))
    op.add_column("source", sa.Column("page_changed_at", sa.DateTime()))


def downgrade() -> None:
    with op.batch_alter_table("source") as batch:
        batch.drop_column("page_changed_at")
        batch.drop_column("page_hash")
