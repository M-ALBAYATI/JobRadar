"""Piyasa özeti: mevcut ilanlardan sayım ve dağılımlar. Ağ isteği yapmaz."""

import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from jobwatch.core.clock import now
from jobwatch.core.text import fold
from jobwatch.db.models import Classification, JobPosting

WORKPLACE_TYPES = ("remote", "hybrid", "onsite", "unknown")


@dataclass
class TagStat:
    tag: str
    count: int
    pct: float
    prev_count: int
    prev_pct: float


@dataclass
class MarketSummary:
    query: str
    start: datetime
    end: datetime
    count: int
    prev_count: int
    tags: list[TagStat] = field(default_factory=list)
    titles: list[tuple[str, int]] = field(default_factory=list)
    seniority: list[tuple[str, int]] = field(default_factory=list)
    cities: list[tuple[str, int]] = field(default_factory=list)
    workplace: dict[str, int] = field(default_factory=dict)
    salary_count: int = 0
    oldest: datetime | None = None
    data_short: bool = False


def _match_ids(session: Session, query: str) -> list[int] | None:
    """None = filtre yok (tüm ilanlar)."""
    match = " ".join(f'"{t}"' for t in fold(query).split())
    if not match:
        return None
    sql = text("SELECT rowid FROM job_fts WHERE job_fts MATCH :q")
    return [row[0] for row in session.execute(sql, {"q": match})]


def _tags(raw: str | None) -> list[str]:
    try:
        tags = json.loads(raw or "[]")
    except ValueError:
        return []
    return [t for t in tags if isinstance(t, str) and t]


def market_summary(session: Session, query: str, window: timedelta, at: datetime | None = None,
                   top: int = 15) -> MarketSummary:
    end = at or now()
    start = end - window
    prev_start = start - window
    date_expr = func.coalesce(JobPosting.posted_at, JobPosting.first_seen_at)

    ids = _match_ids(session, query)
    base = []
    if ids is not None:
        base.append(JobPosting.id.in_(ids or [-1]))
    cur_cond = and_(*base, date_expr > start, date_expr <= end)
    prev_cond = and_(*base, date_expr > prev_start, date_expr <= start)

    rows = session.execute(
        select(JobPosting.tech_tags_json, JobPosting.title, JobPosting.title_norm, JobPosting.city_norm,
               JobPosting.workplace_type, JobPosting.salary_min, JobPosting.salary_max).where(cur_cond)
    ).all()
    prev_rows = session.execute(select(JobPosting.tech_tags_json).where(prev_cond)).all()
    count, prev_count = len(rows), len(prev_rows)

    qf = fold(query).strip()
    cur_tags: Counter = Counter()
    for r in rows:
        cur_tags.update({t for t in _tags(r.tech_tags_json) if fold(t) != qf})
    prev_tags: Counter = Counter()
    for r in prev_rows:
        prev_tags.update({t for t in _tags(r.tech_tags_json) if fold(t) != qf})

    def pct(n: int, total: int) -> float:
        return round(100 * n / total, 1) if total else 0.0

    tags = [TagStat(t, n, pct(n, count), prev_tags[t], pct(prev_tags[t], prev_count))
            for t, n in cur_tags.most_common(top)]

    # Gruplama title_norm ile; gösterimde grubun en sık orijinal başlığı kullanılır.
    title_groups: dict[str, Counter] = {}
    for r in rows:
        if r.title_norm:
            title_groups.setdefault(r.title_norm, Counter())[(r.title or r.title_norm).strip()] += 1
    ranked = sorted(title_groups.values(), key=lambda c: -c.total())[:top]
    titles = [(c.most_common(1)[0][0], c.total()) for c in ranked]
    cities = Counter(r.city_norm for r in rows if r.city_norm).most_common(top)
    wp = Counter((r.workplace_type or "unknown") for r in rows)
    workplace = {k: wp.get(k, 0) for k in WORKPLACE_TYPES}
    salary_count = sum(1 for r in rows if r.salary_min is not None or r.salary_max is not None)

    sen_rows = session.execute(
        select(Classification.seniority, func.count())
        .join(JobPosting, and_(Classification.job_posting_id == JobPosting.id,
                               Classification.is_current.is_(True)))
        .where(cur_cond)
        .group_by(Classification.seniority)
        .order_by(func.count().desc())
    ).all()
    seniority = [(s or "unknown", n) for s, n in sen_rows]

    oldest_q = select(func.min(date_expr))
    if base:
        oldest_q = oldest_q.where(*base)
    oldest = session.scalar(oldest_q)
    data_short = oldest is None or oldest > start

    return MarketSummary(query=query, start=start, end=end, count=count, prev_count=prev_count,
                         tags=tags, titles=titles, seniority=seniority, cities=cities,
                         workplace=workplace, salary_count=salary_count, oldest=oldest,
                         data_short=data_short)
