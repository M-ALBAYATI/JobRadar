import json
from datetime import datetime, timedelta

from jobwatch.core.text import fold
from jobwatch.db.models import Classification, JobPosting, Source
from jobwatch.market import market_summary

AT = datetime(2026, 11, 29, 12, 0)


def _add(session, n, title, days_ago, tags=(), city="istanbul", wp="unknown", seniority="mid",
         salary=None, posted=True):
    when = AT - timedelta(days=days_ago)
    job = JobPosting(
        primary_source_id=1, cross_key=f"k{n}", title=title, title_norm=fold(title),
        city_norm=city, workplace_type=wp, url=f"https://example.com/{n}",
        posted_at=when if posted else None, first_seen_at=when, last_seen_at=when,
        tech_tags_json=json.dumps(list(tags)), salary_min=salary,
    )
    session.add(job)
    session.flush()
    session.add(Classification(job_posting_id=job.id, is_software=True, ring="core", category="backend",
                               seniority=seniority, method="rule", created_at=when))
    session.add(Classification(job_posting_id=job.id, is_software=True, ring="core", category="backend",
                               seniority="intern", method="rule", created_at=when, is_current=False))


def _seed(session):
    session.add(Source(key="hrpeak:test", kind="ServerHtml", connector_type="hrpeak", miss_threshold_n=2))
    session.flush()
    _add(session, 1, ".NET Developer", 1, tags=[".NET", "SQL", "Azure"], wp="remote", salary=50000)
    _add(session, 2, ".NET Developer", 3, tags=[".NET", "SQL"], city="ankara", wp="hybrid", seniority="senior")
    _add(session, 3, "Python Developer", 2, tags=["Python", "SQL"], city=None, wp="onsite")
    _add(session, 4, ".NET Engineer", 10, tags=[".NET", "Azure"], seniority="junior")
    _add(session, 5, ".NET Developer", 40, tags=[".NET"], posted=False)
    session.commit()


def test_counts_and_previous_window(session):
    _seed(session)
    s = market_summary(session, ".NET", timedelta(days=7), at=AT)
    assert s.count == 2
    assert s.prev_count == 1
    assert s.salary_count == 1
    assert s.workplace == {"remote": 1, "hybrid": 1, "onsite": 0, "unknown": 0}


def test_tags_exclude_query_and_have_prev(session):
    _seed(session)
    s = market_summary(session, ".NET", timedelta(days=7), at=AT)
    by_tag = {t.tag: t for t in s.tags}
    assert ".NET" not in by_tag
    assert by_tag["SQL"].count == 2 and by_tag["SQL"].pct == 100.0
    assert by_tag["Azure"].count == 1 and by_tag["Azure"].prev_count == 1
    assert by_tag["Azure"].prev_pct == 100.0


def test_empty_query_means_all(session):
    _seed(session)
    s = market_summary(session, "", timedelta(days=7), at=AT)
    assert s.count == 3
    assert dict(s.cities) == {"istanbul": 1, "ankara": 1}
    assert dict(s.titles)[".NET Developer"] == 2


def test_seniority_uses_current_classification(session):
    _seed(session)
    s = market_summary(session, "", timedelta(days=7), at=AT)
    assert dict(s.seniority) == {"mid": 2, "senior": 1}


def test_data_short_flag(session):
    _seed(session)
    assert market_summary(session, "", timedelta(days=7), at=AT).data_short is False
    long = market_summary(session, "", timedelta(days=180), at=AT)
    assert long.data_short is True
    assert long.oldest == AT - timedelta(days=40)


def test_no_match(session):
    _seed(session)
    s = market_summary(session, "cobol", timedelta(days=7), at=AT)
    assert s.count == 0 and s.prev_count == 0 and s.tags == []


def test_titles_grouped_by_norm_show_most_common_original(session):
    session.add(Source(key="hrpeak:test", kind="ServerHtml", connector_type="hrpeak", miss_threshold_n=2))
    session.flush()
    _add(session, 1, "Kıdemli Yazılım Geliştirici", 1)
    _add(session, 2, "Kıdemli Yazılım Geliştirici", 2)
    _add(session, 3, "KIDEMLI YAZILIM GELISTIRICI", 3)
    _add(session, 4, "Test Uzmanı", 3)
    session.commit()
    s = market_summary(session, "", timedelta(days=7), at=AT)
    assert s.titles == [("Kıdemli Yazılım Geliştirici", 3), ("Test Uzmanı", 1)]
