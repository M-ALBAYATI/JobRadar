"""initial schema (Bölüm 6). job_fts ve tetikleyiciler jobwatch.db.fts.ensure_fts ile ayrıca kurulur.

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-28

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("canonical_name", sa.String(200), nullable=False, unique=True),
        sa.Column("group_name", sa.String(200)),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("parent_company_id", sa.Integer(), sa.ForeignKey("company.id")),
        sa.Column("is_watch_only", sa.Boolean(), nullable=False),
        sa.Column("career_url", sa.Text()),
        sa.Column("platform", sa.String(100)),
        sa.Column("linkedin_url", sa.Text()),
        sa.Column("kariyernet_profile_url", sa.Text()),
        sa.Column("last_manual_check_at", sa.DateTime()),
        sa.Column("notes", sa.Text()),
    )
    op.create_table(
        "source",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("company.id")),
        sa.Column("key", sa.String(100), nullable=False, unique=True),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("connector_type", sa.String(50), nullable=False),
        sa.Column("base_url", sa.Text()),
        sa.Column("config_json", sa.Text()),
        sa.Column("schema_expectation_json", sa.Text()),
        sa.Column("rate_limit_per_sec", sa.Float(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.String(20)),
        sa.Column("notes", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("miss_threshold_n", sa.Integer(), nullable=False),
        sa.Column("circuit_state", sa.String(20), nullable=False),
        sa.Column("circuit_opened_at", sa.DateTime()),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("last_success_at", sa.DateTime()),
        sa.Column("last_item_count", sa.Integer()),
        sa.Column("baseline_item_count_median_7d", sa.Float()),
    )
    op.create_table(
        "crawl_run",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("trigger", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("sources_total", sa.Integer(), nullable=False),
        sa.Column("sources_failed", sa.Integer(), nullable=False),
        sa.Column("fetched", sa.Integer(), nullable=False),
        sa.Column("new_count", sa.Integer(), nullable=False),
        sa.Column("updated_count", sa.Integer(), nullable=False),
        sa.Column("closed_count", sa.Integer(), nullable=False),
        sa.Column("error_count", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer()),
    )
    op.create_table(
        "job_posting",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("company.id")),
        sa.Column("primary_source_id", sa.Integer(), sa.ForeignKey("source.id")),
        sa.Column("cross_key", sa.String(64), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("title_norm", sa.Text(), nullable=False),
        sa.Column("city", sa.String(100)),
        sa.Column("city_norm", sa.String(100)),
        sa.Column("workplace_type", sa.String(20), nullable=False),
        sa.Column("salary_min", sa.Float()),
        sa.Column("salary_max", sa.Float()),
        sa.Column("salary_currency", sa.String(10)),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("apply_url", sa.Text()),
        sa.Column("posted_at", sa.DateTime()),
        sa.Column("valid_through", sa.DateTime()),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("closed_at", sa.DateTime()),
        sa.Column("close_reason", sa.String(100)),
        sa.Column("content_hash", sa.String(64)),
        sa.Column("simhash64", sa.String(16)),
        sa.Column("description", sa.Text()),
        sa.Column("description_norm", sa.Text()),
        sa.Column("summary", sa.Text()),
        sa.Column("tech_tags_json", sa.Text()),
        sa.Column("miss_count", sa.Integer(), nullable=False),
        sa.Column("is_seen_by_user", sa.Boolean(), nullable=False),
        sa.Column("user_mark", sa.String(20), nullable=False),
        sa.Column("duplicate_candidate_of_id", sa.Integer(), sa.ForeignKey("job_posting.id")),
    )
    op.create_index("ix_job_posting_cross_key", "job_posting", ["cross_key"])
    op.create_index("ix_job_posting_status_last_seen", "job_posting", ["status", "last_seen_at"])
    op.create_table(
        "job_posting_source",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_posting_id", sa.Integer(), sa.ForeignKey("job_posting.id"), nullable=False),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("source.id"), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("url", sa.Text()),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("source_id", "external_id", name="uq_jps_source_external"),
    )
    op.create_table(
        "job_change",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_posting_id", sa.Integer(), sa.ForeignKey("job_posting.id"), nullable=False),
        sa.Column("crawl_run_id", sa.Integer(), sa.ForeignKey("crawl_run.id")),
        sa.Column("change_type", sa.String(20), nullable=False),
        sa.Column("field_diffs_json", sa.Text()),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column("notified_at", sa.DateTime()),
    )
    op.create_table(
        "classification",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_posting_id", sa.Integer(), sa.ForeignKey("job_posting.id"), nullable=False),
        sa.Column("is_software", sa.Boolean(), nullable=False),
        sa.Column("ring", sa.String(20), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("seniority", sa.String(20), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("matched_keywords_json", sa.Text()),
        sa.Column("llm_prompt_version", sa.String(50)),
        sa.Column("review_status", sa.String(20), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "title_label_cache",
        sa.Column("title_norm", sa.Text(), primary_key=True),
        sa.Column("classification_json", sa.Text(), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False),
        sa.Column("manual_count", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "saved_search",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("filter_json", sa.Text(), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("frequency", sa.String(20), nullable=False),
        sa.Column("last_run_at", sa.DateTime()),
        sa.Column("is_default", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "alert",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("saved_search_id", sa.Integer(), sa.ForeignKey("saved_search.id")),
        sa.Column("job_posting_id", sa.Integer(), sa.ForeignKey("job_posting.id")),
        sa.Column("type", sa.String(30), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("payload", sa.Text()),
        sa.Column("sent_at", sa.DateTime()),
        sa.Column("delivery_status", sa.String(20)),
    )
    op.create_table(
        "crawl_error",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("crawl_run_id", sa.Integer(), sa.ForeignKey("crawl_run.id")),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("source.id")),
        sa.Column("phase", sa.String(20), nullable=False),
        sa.Column("http_status", sa.Integer()),
        sa.Column("error_type", sa.String(30), nullable=False),
        sa.Column("message", sa.Text()),
        sa.Column("url", sa.Text()),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "source_health_daily",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("source.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("runs", sa.Integer(), nullable=False),
        sa.Column("successes", sa.Integer(), nullable=False),
        sa.Column("avg_items", sa.Float()),
        sa.Column("p95_duration_ms", sa.Integer()),
        sa.Column("error_rate", sa.Float()),
        sa.Column("anomalies_json", sa.Text()),
        sa.UniqueConstraint("source_id", "date", name="uq_source_health_daily"),
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS job_fts")
    for table in [
        "source_health_daily",
        "crawl_error",
        "alert",
        "saved_search",
        "title_label_cache",
        "classification",
        "job_change",
        "job_posting_source",
        "job_posting",
        "crawl_run",
        "source",
        "company",
    ]:
        op.drop_table(table)
