from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Company(Base):
    __tablename__ = "company"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    canonical_name: Mapped[str] = mapped_column(String(200), unique=True)
    group_name: Mapped[str | None] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(40))
    parent_company_id: Mapped[int | None] = mapped_column(ForeignKey("company.id"))
    is_watch_only: Mapped[bool] = mapped_column(Boolean, default=False)
    career_url: Mapped[str | None] = mapped_column(Text)
    platform: Mapped[str | None] = mapped_column(String(100))
    linkedin_url: Mapped[str | None] = mapped_column(Text)
    kariyernet_profile_url: Mapped[str | None] = mapped_column(Text)
    last_manual_check_at: Mapped[datetime | None] = mapped_column(DateTime)
    notes: Mapped[str | None] = mapped_column(Text)

    sources: Mapped[list["Source"]] = relationship(back_populates="company")


class Source(Base):
    __tablename__ = "source"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("company.id"))
    key: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[str] = mapped_column(String(30))
    connector_type: Mapped[str] = mapped_column(String(50))
    base_url: Mapped[str | None] = mapped_column(Text)
    config_json: Mapped[str | None] = mapped_column(Text)
    schema_expectation_json: Mapped[str | None] = mapped_column(Text)
    rate_limit_per_sec: Mapped[float] = mapped_column(Float, default=1.0)
    priority: Mapped[int] = mapped_column(Integer, default=1)
    confidence: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    miss_threshold_n: Mapped[int] = mapped_column(Integer, default=2)
    circuit_state: Mapped[str] = mapped_column(String(20), default="closed")
    circuit_opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_item_count: Mapped[int | None] = mapped_column(Integer)
    baseline_item_count_median_7d: Mapped[float | None] = mapped_column(Float)
    page_hash: Mapped[str | None] = mapped_column(String(64))
    page_changed_at: Mapped[datetime | None] = mapped_column(DateTime)

    company: Mapped[Company | None] = relationship(back_populates="sources")


class JobPosting(Base):
    __tablename__ = "job_posting"
    __table_args__ = (
        Index("ix_job_posting_cross_key", "cross_key"),
        Index("ix_job_posting_status_last_seen", "status", "last_seen_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("company.id"))
    company_name: Mapped[str | None] = mapped_column(String(300))
    primary_source_id: Mapped[int | None] = mapped_column(ForeignKey("source.id"))
    cross_key: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text)
    title_norm: Mapped[str] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(100))
    city_norm: Mapped[str | None] = mapped_column(String(100))
    workplace_type: Mapped[str] = mapped_column(String(20), default="unknown")
    salary_min: Mapped[float | None] = mapped_column(Float)
    salary_max: Mapped[float | None] = mapped_column(Float)
    salary_currency: Mapped[str | None] = mapped_column(String(10))
    url: Mapped[str] = mapped_column(Text)
    apply_url: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime)
    valid_through: Mapped[datetime | None] = mapped_column(DateTime)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="new")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    close_reason: Mapped[str | None] = mapped_column(String(100))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    simhash64: Mapped[str | None] = mapped_column(String(16))
    description: Mapped[str | None] = mapped_column(Text)
    description_norm: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    ai_summary: Mapped[str | None] = mapped_column(Text)
    tech_tags_json: Mapped[str | None] = mapped_column(Text)
    miss_count: Mapped[int] = mapped_column(Integer, default=0)
    is_seen_by_user: Mapped[bool] = mapped_column(Boolean, default=False)
    user_mark: Mapped[str] = mapped_column(String(20), default="none")
    duplicate_candidate_of_id: Mapped[int | None] = mapped_column(ForeignKey("job_posting.id"))
    # Kaçıncı tekrar yayın olduğu (0: ilk yayın); her tur sonunda pipeline.dedup.repost_info ile yeniden hesaplanır.
    repost_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # "watch": takip edilen kaynaklardan; "market": Piyasa analizi taramasından (Bugün/Tüm ilanlar/özetlere girmez).
    scope: Mapped[str] = mapped_column(String(10), default="watch", server_default="watch")

    company: Mapped[Company | None] = relationship()
    sources: Mapped[list["JobPostingSource"]] = relationship(back_populates="job_posting")
    classifications: Mapped[list["Classification"]] = relationship(back_populates="job_posting")


class JobPostingSource(Base):
    __tablename__ = "job_posting_source"
    __table_args__ = (UniqueConstraint("source_id", "external_id", name="uq_jps_source_external"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_posting_id: Mapped[int] = mapped_column(ForeignKey("job_posting.id"))
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"))
    external_id: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)

    job_posting: Mapped[JobPosting] = relationship(back_populates="sources")
    source: Mapped[Source] = relationship()


class JobChange(Base):
    __tablename__ = "job_change"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_posting_id: Mapped[int] = mapped_column(ForeignKey("job_posting.id"))
    crawl_run_id: Mapped[int | None] = mapped_column(ForeignKey("crawl_run.id"))
    change_type: Mapped[str] = mapped_column(String(20))
    field_diffs_json: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime)


class Classification(Base):
    __tablename__ = "classification"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_posting_id: Mapped[int] = mapped_column(ForeignKey("job_posting.id"))
    is_software: Mapped[bool] = mapped_column(Boolean)
    ring: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(30))
    seniority: Mapped[str] = mapped_column(String(20), default="unknown")
    method: Mapped[str] = mapped_column(String(10))
    score: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    matched_keywords_json: Mapped[str | None] = mapped_column(Text)
    llm_prompt_version: Mapped[str | None] = mapped_column(String(50))
    review_status: Mapped[str] = mapped_column(String(20), default="none")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)

    job_posting: Mapped[JobPosting] = relationship(back_populates="classifications")


class MarketQuery(Base):
    """Piyasa analizi taraması: aynı sorgu + kaynak 6 saat içinde yeniden taranmaz."""
    __tablename__ = "market_query"
    __table_args__ = (UniqueConstraint("query_norm", "source_name", name="uq_market_query"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    query_norm: Mapped[str] = mapped_column(String(200))
    source_name: Mapped[str] = mapped_column(String(30))
    scanned_at: Mapped[datetime] = mapped_column(DateTime)
    scanned_count: Mapped[int] = mapped_column(Integer, default=0)
    result_count: Mapped[int] = mapped_column(Integer, default=0)
    new_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(Text)


class TitleLabelCache(Base):
    __tablename__ = "title_label_cache"

    title_norm: Mapped[str] = mapped_column(Text, primary_key=True)
    classification_json: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(10))
    hit_count: Mapped[int] = mapped_column(Integer, default=0)
    manual_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class SavedSearch(Base):
    __tablename__ = "saved_search"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    filter_json: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(String(20), default="email")
    frequency: Mapped[str] = mapped_column(String(20), default="daily")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class Alert(Base):
    __tablename__ = "alert"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    saved_search_id: Mapped[int | None] = mapped_column(ForeignKey("saved_search.id"))
    job_posting_id: Mapped[int | None] = mapped_column(ForeignKey("job_posting.id"))
    type: Mapped[str] = mapped_column(String(30))
    channel: Mapped[str] = mapped_column(String(20))
    payload: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    delivery_status: Mapped[str | None] = mapped_column(String(20))


class CrawlRun(Base):
    __tablename__ = "crawl_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    trigger: Mapped[str] = mapped_column(String(30), default="cli")
    status: Mapped[str] = mapped_column(String(20), default="running")
    sources_total: Mapped[int] = mapped_column(Integer, default=0)
    sources_failed: Mapped[int] = mapped_column(Integer, default=0)
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    new_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_count: Mapped[int] = mapped_column(Integer, default=0)
    closed_count: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class CrawlError(Base):
    __tablename__ = "crawl_error"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    crawl_run_id: Mapped[int | None] = mapped_column(ForeignKey("crawl_run.id"))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("source.id"))
    phase: Mapped[str] = mapped_column(String(20))
    http_status: Mapped[int | None] = mapped_column(Integer)
    error_type: Mapped[str] = mapped_column(String(30))
    message: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime)


class SourceHealthDaily(Base):
    __tablename__ = "source_health_daily"
    __table_args__ = (UniqueConstraint("source_id", "date", name="uq_source_health_daily"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"))
    date: Mapped[date] = mapped_column(Date)
    runs: Mapped[int] = mapped_column(Integer, default=0)
    successes: Mapped[int] = mapped_column(Integer, default=0)
    avg_items: Mapped[float | None] = mapped_column(Float)
    p95_duration_ms: Mapped[int | None] = mapped_column(Integer)
    error_rate: Mapped[float | None] = mapped_column(Float)
    anomalies_json: Mapped[str | None] = mapped_column(Text)
