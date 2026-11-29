"""job_posting.company_name: toplayıcıdan gelen, şirket listesinde olmayan şirketin görünen adı."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_posting_company_name"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("job_posting", sa.Column("company_name", sa.String(300)))
    op.execute(
        "UPDATE job_posting SET company_name = (SELECT name FROM company WHERE company.id = job_posting.company_id) "
        "WHERE company_id IS NOT NULL"
    )


def downgrade() -> None:
    with op.batch_alter_table("job_posting") as batch:
        batch.drop_column("company_name")
