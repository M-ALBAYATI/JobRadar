"""Faz 5 raporları (Bölüm 13): şirket bazında ilan sayıları ve ömürleri, kategori/kıdem dağılımı, teknoloji trendi.
Panel "Raporlar" sayfası tabloları buradan alır; `jobwatch report` aynı tabloları HTML dosyasına yazar."""

import json
import statistics
from datetime import timedelta
from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.config import PROJECT_ROOT
from jobwatch.core.clock import now
from jobwatch.db.models import Classification, Company, JobPosting

RING_LABEL = {"core": "Yazılım", "it_adjacent": "BT-yakın"}


def load_software(session: Session) -> list[tuple]:
    """(ilan, şirket adı, sınıflandırma): yalnız yazılım/BT-yakın ilanlar."""
    stmt = (
        select(JobPosting, Company.name, Classification)
        .join(Company, JobPosting.company_id == Company.id, isouter=True)
        .join(Classification,
              (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True))
        .where(Classification.is_software.is_(True))
    )
    return list(session.execute(stmt))


def lifetime_days(posting: JobPosting) -> int | None:
    if posting.closed_at is None:
        return None
    start = posting.posted_at or posting.first_seen_at
    return max((posting.closed_at - start).days, 0)


def median(values: list[int]) -> float | None:
    return statistics.median(values) if values else None


def company_report(rows: list[tuple], days: int) -> list[dict]:
    since = now() - timedelta(days=days)
    stats: dict[str, dict] = {}
    for posting, company, cls in rows:
        name = company or posting.company_name or "?"
        s = stats.setdefault(name, {"Şirket": name, "Aktif": 0, "Dönemde yeni": 0, "Dönemde kapanan": 0,
                                    "Yazılım": 0, "BT-yakın": 0, "ömürler": []})
        if posting.status != "closed":
            s["Aktif"] += 1
        if posting.first_seen_at >= since:
            s["Dönemde yeni"] += 1
            s[RING_LABEL.get(cls.ring, "Yazılım")] += 1
        if posting.closed_at and posting.closed_at >= since:
            s["Dönemde kapanan"] += 1
        life = lifetime_days(posting)
        if life is not None:
            s["ömürler"].append(life)
    result = []
    for s in stats.values():
        lifetimes = s.pop("ömürler")
        s["Medyan ömür (gün)"] = median(lifetimes)
        if s["Aktif"] or s["Dönemde yeni"] or s["Dönemde kapanan"]:
            result.append(s)
    return sorted(result, key=lambda s: (-s["Dönemde yeni"], -s["Aktif"], s["Şirket"]))


def lifetime_report(rows: list[tuple]) -> list[dict]:
    """Kategori bazında kapanmış ilanların ömrü ve açık ilanların yaşı."""
    groups: dict[str, dict] = {}
    current = now()
    for posting, _, cls in rows:
        g = groups.setdefault(cls.category, {"closed": [], "open": []})
        life = lifetime_days(posting)
        if life is not None:
            g["closed"].append(life)
        elif posting.status != "closed":
            g["open"].append((current - (posting.posted_at or posting.first_seen_at)).days)
    result = [{
        "Kategori": category,
        "Kapanan ilan": len(g["closed"]),
        "Medyan ömür (gün)": median(g["closed"]),
        "En uzun ömür (gün)": max(g["closed"]) if g["closed"] else None,
        "Açık ilan": len(g["open"]),
        "Açık ilanların medyan yaşı (gün)": median(g["open"]),
    } for category, g in groups.items()]
    return sorted(result, key=lambda r: -(r["Kapanan ilan"] + r["Açık ilan"]))


def distribution_report(rows: list[tuple], days: int) -> list[dict]:
    since = now() - timedelta(days=days)
    counts: dict[tuple[str, str], int] = {}
    for posting, _, cls in rows:
        if posting.first_seen_at >= since:
            key = (cls.category, cls.seniority)
            counts[key] = counts.get(key, 0) + 1
    result = [{"Kategori": c, "Kıdem": s, "İlan": n} for (c, s), n in counts.items()]
    return sorted(result, key=lambda r: (-r["İlan"], r["Kategori"], r["Kıdem"]))


def tech_report(rows: list[tuple], days: int, top: int = 25) -> list[dict]:
    """Son `days` gün ile önceki aynı uzunluktaki dönemde ilk görülen ilanlardaki teknoloji etiketleri."""
    current = now()
    since = current - timedelta(days=days)
    before = since - timedelta(days=days)
    recent: dict[str, int] = {}
    previous: dict[str, int] = {}
    for posting, _, _ in rows:
        if posting.first_seen_at >= since:
            target = recent
        elif posting.first_seen_at >= before:
            target = previous
        else:
            continue
        for tag in json.loads(posting.tech_tags_json or "[]"):
            target[tag] = target.get(tag, 0) + 1
    result = [{
        "Teknoloji": tag,
        "Bu dönem": recent.get(tag, 0),
        "Önceki dönem": previous.get(tag, 0),
        "Fark": recent.get(tag, 0) - previous.get(tag, 0),
    } for tag in set(recent) | set(previous)]
    result.sort(key=lambda r: (-r["Bu dönem"], -r["Önceki dönem"], r["Teknoloji"]))
    return result[:top]


def _table(title: str, rows: list[dict]) -> str:
    if not rows:
        return f"<h3>{escape(title)}</h3><p style='color:#666'>Veri yok.</p>"
    head = "".join(f"<th style='text-align:left;padding:4px 8px'>{escape(k)}</th>" for k in rows[0])
    body = ""
    for r in rows:
        cells = ""
        for v in r.values():
            text = "" if v is None else (f"{v:.0f}" if isinstance(v, float) else str(v))
            cells += f"<td style='padding:4px 8px;border-top:1px solid #ddd'>{escape(text)}</td>"
        body += f"<tr>{cells}</tr>"
    return (f"<h3>{escape(title)} ({len(rows)})</h3>"
            f"<table style='border-collapse:collapse;font-size:13px'><tr>{head}</tr>{body}</table>")


def build_report(session: Session, days: int = 90) -> tuple[str, str]:
    """(konu, html)."""
    rows = load_software(session)
    html = (
        "<div style='font-family:Segoe UI,Arial,sans-serif;max-width:960px'>"
        f"<h2>JobWatch raporu — son {days} gün ({now():%d.%m.%Y})</h2>"
        f"<p>Yazılım/BT-yakın ilan: {len(rows)} (tümü), "
        f"aktif {sum(1 for p, _, _ in rows if p.status != 'closed')}</p>"
        + _table("Şirketler", company_report(rows, days))
        + _table("İlan ömrü (kategori)", lifetime_report(rows))
        + _table("Kategori ve kıdem (dönemde yeni)", distribution_report(rows, days))
        + _table(f"Teknoloji trendi (son {days} gün / önceki {days} gün)", tech_report(rows, days))
        + "</div>"
    )
    return f"JobWatch raporu: son {days} gün", html


def save_report(html: str) -> str:
    folder = PROJECT_ROOT / "reports"
    folder.mkdir(exist_ok=True)
    path = folder / f"rapor-{now():%Y%m%d}.html"
    path.write_text(f"<!doctype html><meta charset='utf-8'><title>JobWatch raporu</title>{html}", encoding="utf-8")
    return str(path)
