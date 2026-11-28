"""job_posting.ai_summary: ilan detayında gösterilen, profile göre Claude ile çıkarılmış kısa özet."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_posting_ai_summary"
down_revision: str | None = "0003_source_page_hash"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("job_posting", sa.Column("ai_summary", sa.Text()))


def downgrade() -> None:
    with op.batch_alter_table("job_posting") as batch:
        batch.drop_column("ai_summary")
