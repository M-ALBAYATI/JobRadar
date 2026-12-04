import asyncio
from datetime import timedelta

import typer
from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.config import PROJECT_ROOT, get_settings
from jobwatch.core.clock import now

app = typer.Typer(help="JobRadar - banka/sigorta yazılım ilanı tarayıcısı", no_args_is_help=True)


@app.callback()
def main() -> None:
    s = get_settings()
    s.log_dir.mkdir(parents=True, exist_ok=True)
    logger.add(
        s.log_dir / "jobwatch.log",
        rotation="00:00",
        retention="14 days",
        encoding="utf-8",
        level="INFO",
        backtrace=False,
        diagnose=False,
    )


@app.command("init-db")
def init_db() -> None:
    """Tabloları (alembic upgrade head), job_fts'i ve data/*.json seed'ini kurar; tekrar çalıştırılabilir."""
    from alembic.config import Config

    from alembic import command
    from jobwatch.db.engine import get_engine
    from jobwatch.db.fts import ensure_fts, rebuild_fts
    from jobwatch.db.seed import seed_all

    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    command.upgrade(cfg, "head")
    engine = get_engine()
    ensure_fts(engine)
    rebuild_fts(engine)
    with Session(engine) as session:
        seed_all(session)
        from jobwatch.notify.saved_search import seed_defaults

        seed_defaults(session)
    typer.echo(f"Veritabanı hazır: {get_settings().db_path}")


@app.command()
def run(
    source: str | None = typer.Option(None, "--source", help="Yalnızca bu kaynak (Source.key)"),
    kind: str | None = typer.Option(None, "--kind", help="Yalnızca bu türdeki kaynaklar (ör. Playwright)"),
) -> None:
    """Bir tarama turu: CrawlRun aç, aktif kaynakları gez, sayılarla kapat."""
    from jobwatch.core.crawl import run_tour

    code = asyncio.run(run_tour(source_key=source, kind=kind, trigger="cli"))
    raise typer.Exit(code)


@app.command()
def probe(key: str = typer.Argument(..., help="Source.key")) -> None:
    """Tek kaynakta probe(): erişim + şema; CrawlRun açmaz."""
    from jobwatch.core.crawl import probe_source

    result = asyncio.run(probe_source(key))
    if result is None:
        raise typer.Exit(1)
    typer.echo(result.model_dump_json(indent=2))
    raise typer.Exit(0 if result.ok else 1)


@app.command()
def health(notify: bool = typer.Option(False, "--notify", help="Sağlıksızsa e-posta gönder")) -> None:
    """Son başarılı tur 26 saatten eskiyse çıkış kodu 1."""
    from jobwatch.db.engine import get_engine
    from jobwatch.db.models import CrawlRun

    s = get_settings()
    with Session(get_engine()) as session:
        last = session.scalar(
            select(CrawlRun).where(CrawlRun.status == "ok").order_by(CrawlRun.finished_at.desc()).limit(1)
        )
    max_age = timedelta(hours=s.health_max_age_hours)
    if last is not None and last.finished_at is not None and now() - last.finished_at <= max_age:
        typer.echo(f"OK: son başarılı tur #{last.id} {last.finished_at}")
        raise typer.Exit(0)
    if last is None:
        message = "Hiç başarılı tur yok"
    else:
        message = f"Son başarılı tur #{last.id} {last.finished_at} ({s.health_max_age_hours} saatten eski)"
    typer.echo(f"UNHEALTHY: {message}")
    logger.error("health: {}", message)
    if notify:
        from jobwatch.notify.email import send_summary
        from jobwatch.notify.telegram import send_message_sync

        send_summary("JobRadar: tarama gecikti", f"<p>{message}</p>")
        send_message_sync(f"⚠️ JobRadar: tarama gecikti. {message}")
    raise typer.Exit(1)


@app.command()
def digest(
    send: bool = typer.Option(False, "--send", help="SMTP ayarlıysa e-posta olarak da gönder"),
    hours: int = typer.Option(24, "--hours", help="Kaç saatlik değişiklik"),
) -> None:
    """Sabah özeti: reports/ozet-YYYYMMDD.html dosyasına yazar, --send ile e-postalar."""
    from jobwatch.db.engine import get_engine
    from jobwatch.notify.digest import build_digest, save_digest
    from jobwatch.pipeline.classify import get_taxonomy

    tx = get_taxonomy()
    with Session(get_engine()) as session:
        subject, html, _ = build_digest(session, hours=hours, accept=tx.accept, review=tx.review)
    typer.echo(f"{subject}\nÖzet: {save_digest(html)}")
    if send:
        from jobwatch.notify.email import send_summary
        from jobwatch.notify.saved_search import run_due
        from jobwatch.notify.teams import configured as teams_configured
        from jobwatch.notify.teams import send_digest_card

        send_summary(subject, html)
        with Session(get_engine()) as session:
            if teams_configured():
                typer.echo(f"Teams kartı gönderildi={send_digest_card(session, subject, tx.accept)}")
            for name, count, sent in run_due(session):
                typer.echo(f"Arama '{name}': {count} ilan, gönderildi={sent}")


@app.command()
def retag() -> None:
    """Taksonomideki teknoloji etiketleri değişince tüm ilanların etiketlerini başlık ve açıklamadan yeniden çıkarır."""
    import json

    from jobwatch.db.engine import get_engine
    from jobwatch.db.models import JobPosting
    from jobwatch.pipeline.classify import get_taxonomy
    from jobwatch.pipeline.normalize import extract_tech_tags

    patterns = get_taxonomy().tech_patterns
    changed = total = 0
    with Session(get_engine()) as session:
        for posting in session.scalars(select(JobPosting)):
            total += 1
            text = f"{posting.title} {posting.description or ''}"
            tags = json.dumps(extract_tech_tags(text, patterns), ensure_ascii=False)
            if tags != (posting.tech_tags_json or "[]"):
                posting.tech_tags_json = tags
                changed += 1
        session.commit()
    typer.echo(f"{total} ilan tarandı, {changed} ilanın etiketi değişti")


@app.command()
def reclassify() -> None:
    """Taksonomi değişince tüm ilanları kural motoruyla yeniden etiketler; elle verilen etiketlere dokunmaz."""
    import json
    from types import SimpleNamespace

    from jobwatch.core.crawl import classify_and_store
    from jobwatch.core.models import RawJob
    from jobwatch.db.engine import get_engine
    from jobwatch.db.models import Classification, JobPosting, Source
    from jobwatch.pipeline.classify import get_taxonomy

    taxonomy = get_taxonomy()
    changed = total = 0
    with Session(get_engine()) as session:
        for posting in session.scalars(select(JobPosting)):
            current_cls = session.scalar(
                select(Classification).where(
                    Classification.job_posting_id == posting.id, Classification.is_current.is_(True)
                )
            )
            if current_cls is not None and current_cls.method == "manual":
                continue
            total += 1
            old_keywords = json.loads(current_cls.matched_keywords_json or "[]") if current_cls else []
            source = session.get(Source, posting.primary_source_id) if posting.primary_source_id else None
            source_hint = json.loads(source.config_json or "{}").get("category_hint") if source else None
            hint = "IT" if "hint" in old_keywords or source_hint else None
            if source is not None and taxonomy.aggregator_connector_types:
                is_aggregator = source.connector_type in taxonomy.aggregator_connector_types
            else:
                is_aggregator = source is not None and source.kind == "Aggregator"
            has_detail = (source is not None and source.connector_type in ("kariyernet_sector", "linkedin_guest")
                          and bool(posting.description))
            cap = taxonomy.aggregator_cap if is_aggregator and not has_detail else None
            raw = RawJob(external_id=str(posting.id), title=posting.title, url=posting.url, category_hint=hint)
            norm = SimpleNamespace(
                title=posting.title, description=posting.description or "", title_norm=posting.title_norm
            )
            result = classify_and_store(session, posting, raw, norm, taxonomy, cap, now())
            if current_cls is None or (current_cls.category, current_cls.is_software) != (
                result.category, result.is_software
            ):
                changed += 1
        session.commit()
    typer.echo(f"Yeniden sınıflandırıldı: {total} ilan, {changed} etiket değişti")


@app.command("saved-searches")
def saved_searches(
    send: bool = typer.Option(False, "--send", help="Zamanı gelenleri gönder (e-posta / Telegram)"),
    force: bool = typer.Option(False, "--force", help="Zamanı gelmemiş olanları da gönder"),
) -> None:
    """Kaydedilmiş aramaların eşleşmelerini listeler; --send ile zamanı gelenleri gönderir."""
    from jobwatch.db.engine import get_engine
    from jobwatch.db.models import SavedSearch
    from jobwatch.notify.saved_search import WINDOW, find_matches, run_due

    with Session(get_engine()) as session:
        if send:
            for name, count, sent in run_due(session, force=force):
                typer.echo(f"{name}: {count} ilan, gönderildi={sent}")
            return
        for search in session.scalars(select(SavedSearch).order_by(SavedSearch.id)):
            items = find_matches(session, search, now() - WINDOW.get(search.frequency, WINDOW["daily"]))
            typer.echo(f"{search.name} [{search.channel}/{search.frequency}]: {len(items)} ilan")
            for posting, company, _ in items[:10]:
                typer.echo(f"  - {posting.title} ({company or '?'})")


@app.command("dedup-scan")
def dedup_scan() -> None:
    """Eksik SimHash'leri doldurur, 'muhtemel kopya' adaylarını yeniden arar ve tekrar yayın sayılarını hesaplar."""
    from jobwatch.core.crawl import find_duplicate_candidate, store_repost_counts
    from jobwatch.db.engine import get_engine
    from jobwatch.db.models import JobChange, JobPosting
    from jobwatch.pipeline.dedup import simhash64

    window_start = now() - timedelta(days=get_settings().dedup_window_days)
    found = 0
    with Session(get_engine()) as session:
        split_ids = set(session.scalars(select(JobChange.job_posting_id).where(JobChange.change_type == "split")))
        postings = session.scalars(select(JobPosting).order_by(JobPosting.first_seen_at)).all()
        for posting in postings:
            if posting.simhash64 is None:
                posting.simhash64 = simhash64(posting.description_norm)
        session.flush()
        for posting in postings:
            if posting.status == "closed" or posting.id in split_ids or posting.duplicate_candidate_of_id:
                continue
            older = find_duplicate_candidate(session, posting, window_start)
            if older is not None and older < posting.id:
                posting.duplicate_candidate_of_id = older
                found += 1
        session.flush()
        reposts = store_repost_counts(session)
        session.commit()
    typer.echo(f"Muhtemel kopya: {found} yeni aday")
    typer.echo(f"Tekrar yayın: {reposts} ilan")


@app.command("llm-review")
def llm_review(limit: int = typer.Option(40, "--limit", help="En fazla kaç ilan")) -> None:
    """'Emin değilim' bandındaki ilanlara Claude Haiku ikinci görüşü (ANTHROPIC_API_KEY gerekir)."""
    from jobwatch.db.engine import get_engine
    from jobwatch.pipeline.llm import review_uncertain

    if not get_settings().anthropic_api_key:
        typer.echo("ANTHROPIC_API_KEY .env'de boş; LLM ikinci görüşü kapalı")
        raise typer.Exit(1)
    with Session(get_engine()) as session:
        typer.echo(f"Claude ikinci görüş: {review_uncertain(session, limit)} ilan")


@app.command("apply-status")
def apply_status(
    posting_id: int,
    status: str = typer.Argument(..., help="draft | approved | filled | submitted"),
    note: str = typer.Option("", "--note", help="Panelde gösterilecek kısa not"),
) -> None:
    """Başvuru paketinin durumunu yazar (formu dolduran Claude oturumu kullanır); submitted ilanı Başvurdum yapar."""
    from jobwatch.apply import set_status
    from jobwatch.db.engine import get_engine

    with Session(get_engine()) as session:
        try:
            set_status(session, posting_id, status, note)
        except ValueError as exc:
            typer.echo(str(exc))
            raise typer.Exit(1) from exc
    typer.echo(f"#{posting_id}: {status}")


@app.command("portal-account")
def portal_account(
    url: str = typer.Argument(..., help="Portalın giriş ya da kayıt sayfasının adresi"),
    status: str = typer.Argument(..., help="var | yok"),
    email: str = typer.Option("", "--email", help="Hesabın e-postası"),
    logged_in: bool = typer.Option(False, "--giris", help="Şimdi giriş yapıldı (son giriş zamanını yazar)"),
) -> None:
    """Portal hesabı bilgisini yazar (formu dolduran Claude oturumu kullanır); şifre tutulmaz."""
    from jobwatch.apply import save_account

    try:
        account = save_account(url, status, email, logged_in)
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(1) from exc
    typer.echo(f"{url}: {account}")


@app.command()
def report(
    days: int = typer.Option(90, "--days", help="Dönem uzunluğu (gün)"),
    send: bool = typer.Option(False, "--send", help="SMTP ayarlıysa e-posta olarak da gönder"),
) -> None:
    """Şirket, ilan ömrü, kategori/kıdem ve teknoloji trendi raporu: reports/rapor-YYYYMMDD.html."""
    from jobwatch.db.engine import get_engine
    from jobwatch.report import build_report, save_report

    with Session(get_engine()) as session:
        subject, html = build_report(session, days)
    typer.echo(f"Rapor: {save_report(html)}")
    if send:
        from jobwatch.notify.email import send_summary

        send_summary(subject, html)


@app.command("export-site")
def export_site() -> None:
    """Herkese açık canlı ilan sitesini docs/ilanlar/ klasörüne yazar (index.html + listings.json)."""
    from jobwatch.db.engine import get_engine
    from jobwatch.live_site import SITE_DIR
    from jobwatch.live_site import export_site as write_site

    with Session(get_engine()) as session:
        count = write_site(session, SITE_DIR, get_settings().site_include_boards)
    typer.echo(f"{count} ilan yazıldı: {SITE_DIR}")


@app.command("publish-site")
def publish_site() -> None:
    """export-site'ı çalıştırır, yalnız docs/ilanlar/ klasörünü commit'leyip push eder."""
    import subprocess

    export_site()
    ahead = subprocess.run(["git", "rev-list", "--count", "@{u}..HEAD"], cwd=PROJECT_ROOT, check=True,
                           capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "add", "docs/ilanlar"], cwd=PROJECT_ROOT, check=True)
    diff = subprocess.run(["git", "diff", "--cached", "--quiet", "--", "docs/ilanlar"], cwd=PROJECT_ROOT, check=False)
    if diff.returncode == 0:
        typer.echo("İlanlarda değişiklik yok")
        return
    subprocess.run(["git", "commit", "-m", "Site - İlanlar güncellendi", "--", "docs/ilanlar"], cwd=PROJECT_ROOT,
                   check=True)
    # Push dalın tamamını gönderir; henüz gönderilmemiş başka commit'ler varsa onlar da istemeden yayımlanmasın.
    if ahead != "0":
        typer.echo(f"Push edilmedi: master'da gönderilmemiş {ahead} başka commit var")
        raise typer.Exit(1)
    subprocess.run(["git", "push"], cwd=PROJECT_ROOT, check=True)


@app.command()
def backup() -> None:
    """VACUUM INTO backups/jobwatch-YYYYMMDD.db (en fazla 14 kopya)."""
    from jobwatch.db.backup import backup_database

    typer.echo(f"Yedek: {backup_database()}")
