import json
from datetime import timedelta

from jobwatch.core.clock import now
from jobwatch.db.models import Classification, Company, JobPosting, JobPostingSource, Source
from jobwatch.live_site import export_site

ALLOWED_KEYS = {"id", "title", "company", "domain", "sector", "city", "workplace", "date", "posted", "first_seen",
                "last_seen", "deadline", "new", "category", "seniority", "stack", "tech", "ai", "fullstack", "confidence",
                "method", "portal", "url"}


def add_posting(session, company, source, title, url, ring="core", status="active", confidence=0.9):
    seen = now() - timedelta(days=2)
    posting = JobPosting(
        company_id=company.id, primary_source_id=source.id, cross_key=title, title=title, title_norm=title.lower(),
        city="İstanbul", city_norm="istanbul", workplace_type="hybrid", url=url, first_seen_at=seen, last_seen_at=seen,
        status=status, description="Gizli açıklama metni", ai_summary="Gizli yapay zeka özeti", user_mark="applied",
        tech_tags_json=json.dumps([".NET", "React"]),
    )
    session.add(posting)
    session.flush()
    session.add(JobPostingSource(job_posting_id=posting.id, source_id=source.id, external_id=title, url=url,
                                 first_seen_at=seen, last_seen_at=seen))
    session.add(Classification(job_posting_id=posting.id, is_software=ring == "core", ring=ring, category="fullstack",
                               seniority="senior", method="rule", confidence=confidence,
                               review_status="pending", created_at=seen))
    session.flush()
    return posting


def setup_data(session):
    company = Company(name="Örnek Bank", canonical_name="ornek-bank", category="ozel_banka")
    session.add(company)
    session.flush()
    career = Source(company_id=company.id, key="hrpeak:ornek", kind="ServerHtml", connector_type="hrpeak")
    board = Source(key="linkedin_guest:tr", kind="Aggregator", connector_type="linkedin_guest")
    session.add_all([career, board])
    session.flush()
    both = add_posting(session, company, board, "Full Stack Developer", "https://www.linkedin.com/jobs/view/1")
    session.add(JobPostingSource(job_posting_id=both.id, source_id=career.id, external_id="fs-1",
                                 url="https://kariyer.ornek.test/fs-1", first_seen_at=both.first_seen_at,
                                 last_seen_at=both.first_seen_at))
    add_posting(session, company, board, "Backend Developer", "https://www.linkedin.com/jobs/view/2", confidence=0.6)
    unsure = add_posting(session, company, board, "Platform Engineer", "https://www.linkedin.com/jobs/view/3", confidence=0.6)
    session.add(JobPostingSource(job_posting_id=unsure.id, source_id=career.id, external_id="pe-1",
                                 url="https://kariyer.ornek.test/pe-1", first_seen_at=unsure.first_seen_at,
                                 last_seen_at=unsure.first_seen_at))
    add_posting(session, company, career, "Kapanmış ilan", "https://kariyer.ornek.test/old", status="closed")
    add_posting(session, company, career, "Çağrı merkezi", "https://kariyer.ornek.test/cc", ring="none")
    session.flush()


def test_export_only_company_sources(session, tmp_path):
    setup_data(session)
    assert export_site(session, tmp_path, include_boards=False) == 2
    data = json.loads((tmp_path / "listings.json").read_text(encoding="utf-8"))
    job = next(item for item in data["listings"] if item["title"] == "Full Stack Developer")
    assert job["title"] == "Full Stack Developer"
    assert job["url"] == "https://kariyer.ornek.test/fs-1"
    assert job["company"] == "Örnek Bank"
    assert job["sector"] == "Banka"
    assert job["city"] == "İstanbul"
    assert job["workplace"] == "Hibrit"
    assert job["category"] == "Full stack"
    assert job["seniority"] == "Senior"
    assert job["fullstack"] is True
    assert job["portal"] == "kariyer.ornek.test"
    assert (tmp_path / "index.html").exists()
    panel = json.loads((tmp_path / "panel.json").read_text(encoding="utf-8"))
    assert [(item["title"], item["url"]) for item in panel["review"]] == [("Platform Engineer", "https://kariyer.ornek.test/pe-1")]
    assert [row["Şirket"] for row in panel["reports"]["companies"]] == ["Örnek Bank"]
    assert panel["companies"]["table"][0]["active"] == 4
    assert panel["exams"]["cards"]


def test_export_leaves_out_personal_and_description(session, tmp_path):
    setup_data(session)
    export_site(session, tmp_path, include_boards=True)
    text = (tmp_path / "listings.json").read_text(encoding="utf-8") + (tmp_path / "panel.json").read_text(encoding="utf-8")
    data = json.loads((tmp_path / "listings.json").read_text(encoding="utf-8"))
    assert {job["title"] for job in data["listings"]} == {"Full Stack Developer", "Backend Developer", "Platform Engineer"}
    assert all(set(job) == ALLOWED_KEYS for job in data["listings"])
    for secret in ["Gizli açıklama", "Gizli yapay zeka", "applied", "Başvurdum"]:
        assert secret not in text
