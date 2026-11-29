"""Streamlit paneli (Bölüm 11): Bugün, Tüm ilanlar, İlan detayı, Kaynak sağlığı.

Çalıştırma: python -m streamlit run jobwatch/ui/app.py --server.headless true --server.port 8501 --server.address localhost
Gözden geçir, Şirketler ve Kaydedilmiş aramalar Faz 3/4.
"""

import html
import json
import os
import re
import statistics
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from jobwatch.apply import (
    CV_DIR,
    PROFILE_FIELDS,
    STATUSES,
    draft_application,
    draft_with_claude_code,
    load_application,
    load_profile,
    portal_of,
    save_application,
    save_cv,
    save_profile,
    set_status,
)
from jobwatch.config import PROJECT_ROOT, get_settings
from jobwatch.core.clock import now
from jobwatch.core.text import fold
from jobwatch.db.engine import get_engine
from jobwatch.db.fts import search as fts_search
from jobwatch.db.models import (
    Classification,
    Company,
    CrawlError,
    CrawlRun,
    JobChange,
    JobPosting,
    JobPostingSource,
    Source,
    SourceHealthDaily,
    TitleLabelCache,
)
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.pipeline.dedup import repost_counts
from jobwatch.pipeline.profile import (
    PART_LABEL,
    fit_score,
    fits_fullstack,
    knows_main,
    stack_label,
    stack_parts,
    tech_hits,
)

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STALE_RUN_AFTER = timedelta(hours=3)
STATUS_LABEL = {"new": "yeni", "active": "aktif", "suspected": "şüpheli", "closed": "kaldırıldı"}
MARK_LABEL = {"none": "", "seen": "Gördüm", "applied": "Başvurdum", "not_interested": "İlgilenmiyorum"}
RING_LABEL = {"core": "Yazılım", "it_adjacent": "BT-yakın", "none": "Kapsam dışı"}
CHANGE_LABEL = {"created": "İlk görüldü", "updated": "Güncellendi", "closed": "Kaldırıldı", "reopened": "Yeniden açıldı",
                "merged": "Birleştirildi", "split": "Ayrıldı"}


def open_run(session: Session) -> CrawlRun | None:
    cutoff = now() - STALE_RUN_AFTER
    return session.scalar(
        select(CrawlRun)
        .where(CrawlRun.finished_at.is_(None), CrawlRun.started_at >= cutoff)
        .order_by(CrawlRun.id.desc())
    )


def runner_command(*args: str) -> list[str]:
    return [sys.executable, "-m", "jobwatch", *args]


def posting_rows(session: Session, where=None):
    stmt = (
        select(JobPosting, Company.name, Classification)
        .join(Company, JobPosting.company_id == Company.id, isouter=True)
        .join(
            Classification,
            (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True),
            isouter=True,
        )
        .order_by(JobPosting.first_seen_at.desc())
    )
    if where is not None:
        stmt = stmt.where(where)
    return session.execute(stmt).all()


CATEGORY_LABEL = {
    "developer_general": "Yazılım geliştirici", "backend": "Backend", "frontend": "Frontend", "fullstack": "Full stack",
    "mobile": "Mobil", "devops_sre": "DevOps / SRE", "cloud": "Bulut", "data_engineer": "Veri mühendisi",
    "data_science_ml": "Veri bilimi / AI", "qa": "Test / QA", "architect_techlead": "Mimar / Teknik lider",
    "security": "Güvenlik", "dba": "Veritabanı", "sysadmin_network": "Sistem / Ağ", "product_technical": "Ürün",
    "agile": "Agile", "ba_it": "İş analisti", "erp_bi_rpa": "ERP / BI", "management": "Yönetim",
    "young_talent": "Genç yetenek", "other": "Diğer",
}
SECTOR_OF_CATEGORY = {
    "ozel_banka": "banka", "kamu_bankasi": "banka", "katilim_bankasi": "banka", "yabanci_banka": "banka",
    "teknoloji_istiraki": "banka", "hayat_disi": "sigorta", "hayat_emeklilik": "sigorta",
    "saglik_sigortasi": "sigorta", "reasurans": "sigorta", "insurtech": "sigorta", "katilim_sigortasi": "sigorta",
    "dijital_banka_fintech": "fintech", "fintech": "fintech", "savunma": "savunma", "e_ticaret": "e_ticaret",
    "telekom_global": "telekom_global", "oyun": "oyun",
}
SECTOR_LABEL = {"banka": "Banka", "sigorta": "Sigorta", "fintech": "Fintech", "savunma": "Savunma",
                "e_ticaret": "E-ticaret", "telekom_global": "Telekom / global", "oyun": "Oyun",
                "diger": "Diğer"}
SECTOR_SENIOR_MEDIAN = {"banka": 205, "savunma": 190, "fintech": 188, "e_ticaret": 178}
SENIORITY_LABEL = {"intern": "Stajyer", "junior": "Junior", "mid": "Mid", "senior": "Senior", "lead": "Lead",
                   "management": "Yönetici", "unknown": "Belirsiz"}
WORKPLACE_LABEL = {"remote": "Uzaktan", "hybrid": "Hibrit", "onsite": "Ofis"}
CITY_LABEL = {"istanbul": "İstanbul", "izmir": "İzmir", "canakkale": "Çanakkale", "bodrum mugla": "Bodrum, Muğla",
              "mugla": "Muğla", "eskisehir": "Eskişehir", "sanliurfa": "Şanlıurfa", "diyarbakir": "Diyarbakır",
              "remote": "Uzaktan", "": "Belirtilmemiş"}
MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
SORT_LABEL = {"fit": "Bildiklerim önce", "posted": "Yayın tarihi", "seen": "İlk görülme"}
PAGE_SIZE = 20
PREFS_PATH = PROJECT_ROOT / "data" / "preferences.json"
FILTER_DEFAULTS = {
    "f_query": "", "f_cities": [], "f_sectors": [], "f_rings": ["core"], "f_fullstack": False, "f_companies": [],
    "f_categories": [],
    "f_seniority": [], "f_parts": [], "f_status": ["new", "active", "suspected"], "f_sources": [], "f_since": None,
    "f_remote": False, "f_salary": False, "f_young": False, "f_hidden": False, "f_view": "Liste",
}


def load_prefs() -> dict:
    try:
        return json.loads(PREFS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_pref(name: str) -> None:
    prefs = load_prefs()
    prefs[name] = st.session_state[f"f_{name}"]
    PREFS_PATH.write_text(json.dumps(prefs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def init_filters() -> None:
    for name, value in FILTER_DEFAULTS.items():
        st.session_state.setdefault(name, list(value) if isinstance(value, list) else value)
    prefs = load_prefs()
    st.session_state.setdefault("f_known", prefs.get("known", [".NET"]))
    st.session_state.setdefault("f_sort", prefs.get("sort", "fit"))


def clear_filters() -> None:
    for name, value in FILTER_DEFAULTS.items():
        if name != "f_view":
            st.session_state[name] = list(value) if isinstance(value, list) else value


def active_filter_count() -> int:
    return sum(1 for name, value in FILTER_DEFAULTS.items() if name != "f_view" and st.session_state.get(name) != value)


def place(posting: JobPosting) -> str:
    city = (posting.city or "").split(",")[0].split("(")[0].strip()
    return " · ".join(x for x in [city, WORKPLACE_LABEL.get(posting.workplace_type, "")] if x)


def city_label(code: str) -> str:
    return CITY_LABEL.get(code) or code.title()


def long_date(moment: datetime, with_time: bool = True) -> str:
    text = f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}"
    if with_time and (moment.hour or moment.minute):
        text += f", {moment:%H:%M}"
    return text


def ago(moment: datetime) -> str:
    days = (now().date() - moment.date()).days
    if days <= 0:
        if not (moment.hour or moment.minute):
            return "bugün"
        minutes = int((now() - moment).total_seconds() // 60)
        return f"{max(minutes, 1)} dk önce" if minutes < 60 else f"{minutes // 60} saat önce"
    if days == 1:
        return "dün"
    if days < 14:
        return f"{days} gün önce"
    if days < 60:
        return f"{days // 7} hafta önce"
    return f"{days // 30} ay önce"


def short_when(moment: datetime) -> str:
    days = (now().date() - moment.date()).days
    day = "bugün" if days == 0 else "dün" if days == 1 else f"{moment.day} {MONTHS[moment.month - 1]}"
    return f"{day} {moment:%H:%M}"


def icon(name: str) -> str:
    return f"<span class='jw-i'>{name}</span>"


def md_escape(text: str) -> str:
    return re.sub(r"([\\`*_\[\]<>#|~])", r"\\\1", text)


def list_options(session: Session) -> dict:
    open_cities = session.scalars(select(JobPosting.city_norm).where(JobPosting.status != "closed"))
    companies = {c.id: c for c in session.scalars(select(Company))}
    sectors = {}
    for company in companies.values():
        parent = companies.get(company.parent_company_id)
        category = parent.category if company.category == "teknoloji_istiraki" and parent else company.category
        sectors[company.id] = SECTOR_OF_CATEGORY.get(category, "diger")
    open_companies = session.scalars(select(JobPosting.company_id).where(JobPosting.status != "closed"))
    domains = {c["canonical_name"]: c.get("domain") for c in
               json.loads((PROJECT_ROOT / "data" / "companies.json").read_text(encoding="utf-8"))}
    core_tags = [json.loads(t or "[]") for t in session.scalars(
        select(JobPosting.tech_tags_json)
        .join(Classification, (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True))
        .where(JobPosting.status != "closed", Classification.ring == "core"))]
    return {
        "core_tags": Counter(tag for tags in core_tags for tag in set(tags)),
        "core_total": len(core_tags),
        "sectors": sectors,
        "domains": {c.id: domains.get(c.canonical_name) for c in companies.values()},
        "sector_counts": Counter(sectors.get(c, "diger") for c in open_companies),
        "companies": sorted({n for n in session.scalars(select(JobPosting.company_name).distinct()) if n}),
        "sources": {s.id: s.key for s in session.scalars(select(Source))},
        "categories": sorted(set(session.scalars(select(Classification.category).distinct())),
                             key=lambda c: CATEGORY_LABEL.get(c, c)),
        "cities": Counter(c or "" for c in open_cities),
    }


def repost_info(session: Session) -> dict[int, tuple[int, list[datetime]]]:
    rows = session.execute(select(
        JobPosting.id, JobPosting.company_id, JobPosting.company_name, JobPosting.title_norm, JobPosting.city_norm,
        JobPosting.posted_at, JobPosting.first_seen_at, JobPosting.duplicate_candidate_of_id,
    )).all()
    keys = {r.id: f"{r.company_id or fold(r.company_name or '')}|{r.title_norm}|{r.city_norm or ''}" for r in rows}
    items = [(r.id, keys.get(r.duplicate_candidate_of_id, keys[r.id]), r.posted_at or r.first_seen_at) for r in rows]
    reopened = dict(session.execute(
        select(JobChange.job_posting_id, func.count())
        .where(JobChange.change_type == "reopened").group_by(JobChange.job_posting_id)
    ).all())
    return repost_counts(items, reopened)


SITE_LABEL = {"linkedin_guest": "LinkedIn", "kariyernet_search": "Kariyer.net", "secretcv": "SecretCV",
              "jooble": "Jooble", "youthall": "Youthall", "techcareer": "Techcareer"}


def posting_places(session: Session) -> dict[int, list[str]]:
    places: dict[int, set[str]] = {}
    for posting_id, key in session.execute(
        select(JobPostingSource.job_posting_id, Source.key).join(Source, Source.id == JobPostingSource.source_id)
    ):
        places.setdefault(posting_id, set()).add(SITE_LABEL.get(key.split(":")[0], "Şirket sitesi"))
    return {pid: sorted(labels, key=lambda label: (label != "Şirket sitesi", label)) for pid, labels in places.items()}


def live_status(session: Session) -> str:
    last = session.scalar(
        select(CrawlRun).where(CrawlRun.finished_at.is_not(None)).order_by(CrawlRun.finished_at.desc())
    )
    open_count = session.scalar(select(func.count()).select_from(JobPosting).where(JobPosting.status != "closed"))
    if open_run(session) is not None:
        state, text = "run", "Tarama sürüyor"
    elif last is not None and now() - last.finished_at <= timedelta(hours=get_settings().health_max_age_hours):
        state, text = "ok", f"Son tarama {short_when(last.finished_at)}"
    else:
        state, text = "old", f"Son tarama {short_when(last.finished_at)}" if last else "Henüz tarama yok"
    return (f"<div class='jw-live {state}'><span class='jw-dot'></span><span>{text}</span>"
            f"<b title='açık ilan'>{open_count} açık</b></div>")


def sidebar(opts: dict, live: str) -> None:
    cities = opts["cities"]
    changed = {name for name, value in FILTER_DEFAULTS.items()
               if name != "f_view" and st.session_state.get(name) != value}
    place_n = len(changed & {"f_cities", "f_remote"})
    company_n = len(changed & {"f_sectors", "f_companies"})
    role_n = len(changed & {"f_rings", "f_categories", "f_seniority", "f_parts", "f_fullstack", "f_young"})
    other_n = len(changed & {"f_status", "f_sources", "f_since", "f_salary", "f_hidden"})
    count = active_filter_count()
    with st.sidebar:
        st.html(live)
        st.text_input("Ara", key="f_query", placeholder="java, react, veri ambarı...", icon=":material/search:",
                      label_visibility="collapsed")
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center",
                          key="jw-fhead"):
            st.html("<div class='jw-fhead'>Filtreler</div>", width="content")
            if count:
                st.button(f"Temizle ({count})", on_click=clear_filters, icon=":material/filter_alt_off:",
                          type="tertiary")
        with st.container(key="jw-filters", gap=None):
            with st.expander(f"Bildiğim teknolojiler :gray-badge[{len(st.session_state.f_known)}]", icon=":material/code:"):
                st.multiselect("Bildiğim teknolojiler", list(get_taxonomy().tech_patterns), key="f_known",
                               on_change=save_pref, args=("known",), placeholder="Teknoloji seçin",
                               label_visibility="collapsed")
                st.caption("Bunları isteyen ilanlar üste gelir ve kartta mor görünür. Dil ve çatı araçlardan ağır "
                           "basar; bilmediğin bir backend dili isteyen ilan aşağı iner.")
                missing = [(t, n) for t, n in opts["core_tags"].most_common() if t not in st.session_state.f_known][:8]
                if missing and opts["core_total"]:
                    st.caption("Bilmediklerin arasında en çok istenenler (açık yazılım ilanlarının yüzdesi):")
                    st.html("<div class='jw-tech'>" + "".join(
                        f"<span class='jw-t'>{html.escape(t)} · %{round(100 * n / opts['core_total'])}</span>"
                        for t, n in missing) + "</div>")
            with st.expander(f"Konum :primary-badge[{place_n}]" if place_n else "Konum", icon=":material/location_on:",
                             expanded=bool(place_n)):
                st.multiselect("Şehir", sorted(cities, key=lambda c: (-cities[c], city_label(c))), key="f_cities",
                               format_func=lambda c: f"{city_label(c)} ({cities[c]})", placeholder="Tüm şehirler")
                st.toggle("Uzaktan / hibrit", key="f_remote")
            with st.expander(f"Sektör ve şirket :primary-badge[{company_n}]" if company_n else "Sektör ve şirket",
                             icon=":material/apartment:", expanded=bool(company_n)):
                sector_counts = opts["sector_counts"]
                st.multiselect("Sektör", [k for k in SECTOR_LABEL if sector_counts[k]], key="f_sectors",
                               format_func=lambda k: f"{SECTOR_LABEL[k]} ({sector_counts[k]})"
                               + (f" · {SECTOR_SENIOR_MEDIAN[k]} bin" if k in SECTOR_SENIOR_MEDIAN else ""),
                               placeholder="Tüm sektörler",
                               help="Parantezde açık ilan sayısı; 'bin': Önceki Yazılımcı 2026 anketinde o sektördeki senior'ların net aylık medyanı (TL)")
                st.multiselect("Şirket", opts["companies"], key="f_companies", placeholder="Tümü")
            with st.expander(f"Pozisyon :primary-badge[{role_n}]" if role_n else "Pozisyon", icon=":material/badge:",
                             expanded=bool(role_n)):
                st.pills("Kapsam", ["core", "it_adjacent", "none"], key="f_rings", selection_mode="multi",
                         format_func=lambda r: RING_LABEL[r])
                st.multiselect("Alan", opts["categories"], key="f_categories", placeholder="Tümü",
                               format_func=lambda c: CATEGORY_LABEL.get(c, c))
                st.multiselect("Kıdem", list(SENIORITY_LABEL), key="f_seniority", placeholder="Tümü",
                               format_func=lambda s: SENIORITY_LABEL[s])
                st.multiselect("Stack'te olsun", list(PART_LABEL), key="f_parts", placeholder="Back / Front / DB",
                               format_func=lambda p: PART_LABEL[p],
                               help="Seçilenlerin hepsi: kategori ya da teknoloji etiketinden (ör. Back + DB)")
                st.toggle("Full stack profili", key="f_fullstack",
                          help="Geliştirici / backend / frontend ilanları ve hem backend hem frontend teknolojisi isteyen "
                               "diğer yazılım ilanları (yalnız mobil olanlar hariç)")
                st.toggle("Yalnızca genç yetenek", key="f_young")
            with st.expander(f"Diğer filtreler :primary-badge[{other_n}]" if other_n else "Diğer filtreler", icon=":material/tune:",
                             expanded=bool(other_n)):
                st.multiselect("Durum", list(STATUS_LABEL), key="f_status", format_func=lambda s: STATUS_LABEL[s])
                st.multiselect("Kaynak", sorted(opts["sources"].values()), key="f_sources", placeholder="Tümü")
                st.date_input("İlk görülme (şu tarihten beri)", key="f_since", format="DD.MM.YYYY")
                st.toggle("Maaş belirtilmiş", key="f_salary")
                st.toggle("Gizlenenleri göster", key="f_hidden")


def apply_filters(rows, sources: dict[int, str], sectors: dict[int, str]) -> list:
    f = st.session_state
    if f.f_query.strip():
        hits = set(fts_search(get_engine(), f.f_query, limit=500))
        rows = [r for r in rows if r[0].id in hits]
    source_ids = {sid for sid, key in sources.items() if key in f.f_sources}
    since = datetime.combine(f.f_since, datetime.min.time()) if f.f_since else None
    result = []
    for posting, company_name, cls in rows:
        ring = cls.ring if cls else "none"
        checks = [
            not f.f_companies or (company_name or posting.company_name) in f.f_companies,
            not f.f_sectors or sectors.get(posting.company_id, "diger") in f.f_sectors,
            not f.f_categories or (cls is not None and cls.category in f.f_categories),
            not f.f_rings or ring in f.f_rings,
            not f.f_status or posting.status in f.f_status,
            not f.f_seniority or (cls is not None and cls.seniority in f.f_seniority),
            not f.f_cities or (posting.city_norm or "") in f.f_cities,
            not source_ids or posting.primary_source_id in source_ids,
            since is None or posting.first_seen_at >= since,
            not f.f_young or (cls is not None and cls.category == "young_talent"),
            not f.f_remote or posting.workplace_type in ("remote", "hybrid"),
            not f.f_salary or posting.salary_min is not None,
            not f.f_fullstack or fits_fullstack(cls, posting.tech_tags_json),
            not f.f_parts or set(f.f_parts) <= stack_parts(cls, posting.tech_tags_json),
            f.f_hidden or posting.user_mark != "not_interested",
        ]
        if all(checks):
            result.append((posting, company_name, cls))
    return result


def sort_rows(rows, known: list[str]) -> list:
    mode = st.session_state.f_sort
    if mode == "seen":
        return sorted(rows, key=lambda r: r[0].first_seen_at, reverse=True)
    if mode == "posted" or not known:
        return sorted(rows, key=lambda r: r[0].posted_at or r[0].first_seen_at, reverse=True)
    return sorted(rows, key=lambda r: (fit_score(r[0].tech_tags_json, known),
                                       r[0].posted_at or r[0].first_seen_at), reverse=True)


def to_table(rows, known: list[str]) -> list[dict]:
    table = []
    for posting, company_name, cls in rows:
        hits = tech_hits(posting.tech_tags_json, known)
        table.append({
            "id": posting.id,
            "İlan": posting.title,
            "Şirket": company_name or posting.company_name or "-",
            "Yer": place(posting),
            "Alan": CATEGORY_LABEL.get(cls.category, cls.category) if cls else "",
            "Kıdem": SENIORITY_LABEL.get(cls.seniority, cls.seniority) if cls else "",
            "Teknoloji": hits + [t for t in json.loads(posting.tech_tags_json or "[]") if t not in hits],
            "Yayın": posting.posted_at or posting.first_seen_at,
            "Aç": f"/ilan?id={posting.id}",
        })
    return table


COLUMN_CONFIG = {
    "id": None,
    "İlan": st.column_config.TextColumn(width=300),
    "Şirket": st.column_config.TextColumn(width=140),
    "Yer": st.column_config.TextColumn(width=125),
    "Alan": st.column_config.TextColumn(width=125),
    "Kıdem": st.column_config.TextColumn(width=70),
    "Yayın": st.column_config.DatetimeColumn(format="DD.MM.YYYY", width=88),
    "Aç": st.column_config.LinkColumn("", display_text=":material/open_in_new:", width=40, help="İlan detayı"),
}


def set_mark(posting_ids: list[int], mark: str) -> None:
    with Session(get_engine()) as session:
        for posting in session.scalars(select(JobPosting).where(JobPosting.id.in_(posting_ids))):
            posting.user_mark = mark
            posting.is_seen_by_user = mark != "none" or posting.is_seen_by_user
        session.commit()


def mark_buttons(table: list[dict], selection_key: str) -> None:
    rows = st.session_state.get(selection_key, {}).get("selection", {}).get("rows", [])
    ids = [table[i]["id"] for i in rows if i < len(table)]
    cols = st.columns(5)
    for col, (mark, label) in zip(cols, [("seen", "Gördüm"), ("applied", "Başvurdum"),
                                         ("not_interested", "İlgilenmiyorum"), ("none", "İşareti kaldır")], strict=False):
        if col.button(label, disabled=not ids, key=f"{selection_key}-{mark}"):
            set_mark(ids, mark)
            st.rerun()
    cols[4].caption(f"{len(ids)} ilan seçili" if ids else "İşaretlemek için tablodan satır seçin")


def card_top(posting: JobPosting, company_name: str | None, sector: str, domain: str | None, places: list[str]) -> str:
    new = posting.first_seen_at >= now() - timedelta(hours=24)
    name = company_name or posting.company_name or ""
    initials = "".join(w[0] for w in re.findall(r"\w+", name)[:2]).upper()
    logo = (f"<span class='jw-logo'>{html.escape(initials)}"
            + (f"<img src='https://www.google.com/s2/favicons?domain={domain}&sz=64' alt=''>" if domain else "")
            + "</span>")
    return (f"<div class='jw-top'>{logo}<span class='jw-co'>{html.escape(name)}</span>"
            + (f"<span class='jw-sec'>{SECTOR_LABEL[sector]}</span>" if sector != "diger" else "")
            + (f"<span class='jw-src' title='Bulunduğu yer'>{icon('public')}{' · '.join(places)}</span>" if places else "")
            + ("<span class='jw-pill new'>Yeni</span>" if new else "") + "</div>")


def card_body(posting: JobPosting, cls: Classification | None, accept: float, hits: list[str],
              repost: tuple[int, list[datetime]]) -> tuple[str, str]:
    e = html.escape
    posted = posting.posted_at or posting.first_seen_at
    seen = f"İlk görüldü {long_date(posting.first_seen_at)} · son görüldü {long_date(posting.last_seen_at)}"
    when = "Yayın" if posting.posted_at else "İlk görüldü"
    date = (f"<span title='{e(when + ' ' + long_date(posted) + ' · ' + seen)}'>{icon('event')}"
            f"<b>{posted.day} {MONTHS[posted.month - 1][:3]} {posted.year}</b>"
            f"<span class='dim'> · {ago(posted)}</span></span>")
    count, earlier = repost
    rep = ""
    if count:
        tip = ("Önceki yayın: " + ", ".join(long_date(m, False) for m in earlier)) if earlier else "Kaldırılıp yeniden açıldı"
        rep = f"<span class='jw-rep' title='{e(tip)}'>{icon('repeat')}Daha önce {count} kez</span>"
    deadline = ""
    if posting.valid_through:
        days_left = (posting.valid_through.date() - now().date()).days
        deadline = (f"<span class='{'jw-dead' if days_left <= 3 else ''}'>{icon('timer')}Son başvuru "
                    f"{long_date(posting.valid_through, False)}</span>")
    pills = []
    if cls is not None:
        pills.append(("cat", CATEGORY_LABEL.get(cls.category, cls.category)))
        if cls.seniority != "unknown":
            pills.append(("sen", SENIORITY_LABEL.get(cls.seniority, cls.seniority)))
    stack = stack_label(cls, posting.tech_tags_json)
    if stack:
        pills.append(("stack", stack))
    if cls is not None and cls.is_software and cls.confidence < accept:
        pills.append(("warn", "Emin değilim"))
    if posting.status == "suspected":
        pills.append(("sen", "Kaldırılmış olabilir"))
    if posting.user_mark in ("seen", "applied"):
        pills.append(("mark", MARK_LABEL[posting.user_mark]))
    pill_html = "".join(f"<span class='jw-pill {tone}'>{e(text)}</span>" for tone, text in pills)
    tags = json.loads(posting.tech_tags_json or "[]")
    chips = [f"<span class='jw-t hit'>✓ {e(t)}</span>" for t in hits]
    chips += [f"<span class='jw-t'>{e(t)}</span>" for t in tags if t not in hits][:max(0, 8 - len(hits))]
    meta = (f"<div class='jw-meta'><span>{icon('location_on')}{e(place(posting) or 'Yer belirtilmemiş')}</span>"
            f"{date}{rep}{deadline}</div>")
    return meta, f"<div class='jw-tech'>{pill_html}{''.join(chips)}</div>" if pills or chips else ""


def job_cards(rows, accept: float, key: str, known: list[str], reposts: dict, sectors: dict[int, str],
              domains: dict[int, str | None], places: dict[int, list[str]]) -> None:
    shown = st.session_state.get(f"{key}_shown", PAGE_SIZE)
    grid = st.session_state.f_view == "Kart"
    with st.container(key=f"jw-{'kart' if grid else 'liste'}"):
        cols = st.columns(3 if grid else 1, gap="small")
    for i, (posting, company_name, cls) in enumerate(rows[:shown]):
        hits = tech_hits(posting.tech_tags_json, known)
        fit = knows_main(posting.tech_tags_json, known)
        top = card_top(posting, company_name, sectors.get(posting.company_id, "diger"), domains.get(posting.company_id),
                       places.get(posting.id, []))
        meta, chips = card_body(posting, cls, accept, hits, reposts.get(posting.id, (0, [])))
        with cols[i % len(cols)].container(border=True, key=f"{'fit' if fit else 'card'}-{key}-{posting.id}"):
            if grid:
                st.html(top)
                st.page_link(DETAIL_PAGE, label=md_escape(posting.title), query_params={"id": str(posting.id)})
                st.html(meta + chips)
                actions = st.container(horizontal=True, key=f"act-{key}-{posting.id}")
            else:
                left, mid, right = st.columns([5, 4, 1.7], gap="small", vertical_alignment="center")
                with left:
                    st.html(top)
                    st.page_link(DETAIL_PAGE, label=md_escape(posting.title), query_params={"id": str(posting.id)})
                    st.html(meta)
                if chips:
                    mid.html(chips)
                actions = right.container(horizontal=True, horizontal_alignment="right", key=f"act-{key}-{posting.id}")
            actions.link_button("İlana git" if grid else "", posting.url, icon=":material/open_in_new:",
                                help="İlana git")
            if actions.button("Başvur" if grid else "", key=f"{key}-apply-{posting.id}", icon=":material/send:",
                              help="Başvur"):
                st.switch_page(APPLY_PAGE, query_params={"id": str(posting.id)})
            if actions.button("", key=f"{key}-applied-{posting.id}", icon=":material/check:", help="Başvurdum"):
                set_mark([posting.id], "applied")
                st.rerun()
            if actions.button("", key=f"{key}-hide-{posting.id}", icon=":material/visibility_off:",
                              help="İlgilenmiyorum: bir daha gösterme"):
                set_mark([posting.id], "not_interested")
                st.rerun()
    if len(rows) > shown and st.button(f"Daha fazla göster ({len(rows) - shown} ilan daha)", key=f"{key}-more",
                                       type="tertiary"):
        st.session_state[f"{key}_shown"] = shown + PAGE_SIZE
        st.rerun()


def job_list(rows, accept: float, key: str, known: list[str], reposts: dict, sectors: dict[int, str],
             domains: dict[int, str | None], places: dict[int, list[str]], head: str) -> None:
    title, mid, right = st.columns([5.2, 2.4, 3], vertical_alignment="center")
    title.html(head)
    mid.selectbox("Sırala", list(SORT_LABEL), key="f_sort", format_func=lambda k: f"Sırala: {SORT_LABEL[k]}",
                  on_change=save_pref, args=("sort",), label_visibility="collapsed")
    right.segmented_control("Görünüm", ["Liste", "Kart", "Tablo"], key="f_view", label_visibility="collapsed",
                            format_func=lambda v: {"Liste": ":material/view_list: Liste",
                                                   "Kart": ":material/grid_view: Kart",
                                                   "Tablo": ":material/table_rows: Tablo"}[v])
    if not rows:
        st.info("Bu filtrelere uyan ilan yok.")
        return
    if st.session_state.f_view == "Tablo":
        table = to_table(rows, known)
        techs = sorted({t for row in table for t in row["Teknoloji"]}, key=lambda t: t not in known)
        config = {**COLUMN_CONFIG, "Teknoloji": st.column_config.MultiselectColumn(
            width=230, options=techs, color=["rgba(217,70,239,.35)" if t in known else "rgba(160,150,184,.18)"
                                             for t in techs])}
        st.dataframe(table, hide_index=True, column_config=config, on_select="rerun",
                     selection_mode="multi-row", key=f"{key}_table", height=min(600, 38 + 35 * len(table)))
        mark_buttons(table, f"{key}_table")
    else:
        job_cards(rows, accept, key, known, reposts, sectors, domains, places)


def page_head(title: str, subtitle: str) -> None:
    st.html(f"<div class='jw-head'><div class='jw-h1'>{title}</div><div class='jw-sub'>{subtitle}</div></div>")


def stat_tiles(items: list[tuple[str, int, str]]) -> None:
    tiles = "".join(f"<div class='jw-stat {tone}'><div class='n'>{value}</div><div class='l'>{label}</div></div>"
                    for label, value, tone in items)
    st.html(f"<div class='jw-stats'>{tiles}</div>")


def list_page(scope: str) -> None:
    tx = get_taxonomy()
    with Session(get_engine()) as session:
        opts = list_options(session)
        live = live_status(session)
        reposts = repost_info(session)
        places = posting_places(session)
        changes = []
        if scope == "today":
            changes = session.execute(
                select(JobChange.job_posting_id, JobChange.change_type).where(
                    JobChange.occurred_at >= now() - timedelta(hours=24),
                    JobChange.change_type.in_(["created", "updated", "reopened"]),
                )
            ).all()
            rows = posting_rows(session, JobPosting.id.in_({pid for pid, _ in changes}))
        else:
            rows = posting_rows(session)
    sidebar(opts, live)
    known = st.session_state.f_known
    rows = sort_rows(apply_filters(rows, opts["sources"], opts["sectors"]), known)
    fit = sum(1 for r in rows if knows_main(r[0].tech_tags_json, known))
    if scope == "today":
        ids = {r[0].id for r in rows}
        title, tip = "Bugün", "Son 24 saatte yeni, güncellenen ya da yeniden açılan ilanlar"
        kpis = [
            ("yeni", len({pid for pid, t in changes if t in ("created", "reopened")} & ids), "a"),
            ("bildiklerine uyan", fit, "g"),
            ("full stack'e uygun", sum(1 for r in rows if fits_fullstack(r[2], r[0].tech_tags_json)), "b"),
        ]
    else:
        title, tip = "Tüm ilanlar", "Filtrelere uyan bütün ilanlar"
        kpis = [("ilan", len(rows), "")] + ([("bildiklerinle eşleşiyor", fit, "g")] if known else [])
    head = (f"<div class='jw-bar'><span class='jw-h1'>{title}</span><span class='jw-i' title='{tip}'>info</span>"
            + "".join(f"<span class='jw-k {tone}'><b>{value}</b>{label}</span>" for label, value, tone in kpis)
            + "</div>")
    job_list(rows, tx.accept, scope, known, reposts, opts["sectors"], opts["domains"], places, head)


def page_today() -> None:
    list_page("today")


def page_all() -> None:
    list_page("all")


def save_manual_label(posting_id: int, is_software: bool, ring: str, category: str, seniority: str) -> None:
    current = now()
    with Session(get_engine()) as session:
        posting = session.get(JobPosting, posting_id)
        for old in session.scalars(select(Classification).where(
            Classification.job_posting_id == posting_id, Classification.is_current.is_(True)
        )):
            old.is_current = False
            old.review_status = "done"
        label = {
            "is_software": is_software, "ring": ring if is_software else "none",
            "category": category if is_software else "other", "seniority": seniority, "method": "manual",
            "score": 0.0, "confidence": 1.0, "matched_keywords": ["manual"],
        }
        session.add(Classification(
            job_posting_id=posting_id, is_software=is_software, ring=label["ring"], category=label["category"],
            seniority=seniority, method="manual", score=0.0, confidence=1.0,
            matched_keywords_json='["manual"]', review_status="done", is_current=True, created_at=current,
        ))
        # Aynı başlık bir daha geldiğinde elle verilen etiket kullanılır (TitleLabelCache).
        cache = session.get(TitleLabelCache, posting.title_norm)
        if cache is None:
            cache = TitleLabelCache(title_norm=posting.title_norm, hit_count=0, manual_count=0)
            session.add(cache)
        cache.classification_json = json.dumps(label, ensure_ascii=False)
        cache.method = "manual"
        cache.manual_count = (cache.manual_count or 0) + 1
        cache.updated_at = current
        session.commit()


def merge_postings(posting_id: int, target_id: int) -> None:
    """Muhtemel kopyayı hedef kayda bağlar: kaynak linkleri taşınır, bu kayıt 'merged' ile kapanır."""
    current = now()
    with Session(get_engine()) as session:
        posting = session.get(JobPosting, posting_id)
        target = session.get(JobPosting, target_id)
        for link in session.scalars(select(JobPostingSource).where(JobPostingSource.job_posting_id == posting_id)):
            link.job_posting_id = target_id
        target.last_seen_at = max(target.last_seen_at, posting.last_seen_at)
        posting.status = "closed"
        posting.closed_at = current
        posting.close_reason = "merged"
        diff = json.dumps({"from": posting_id, "into": target_id})
        for pid in (posting_id, target_id):
            session.add(JobChange(job_posting_id=pid, change_type="merged", field_diffs_json=diff, occurred_at=current))
        session.commit()


def split_posting(posting_id: int) -> None:
    with Session(get_engine()) as session:
        posting = session.get(JobPosting, posting_id)
        diff = json.dumps({"was_candidate_of": posting.duplicate_candidate_of_id})
        posting.duplicate_candidate_of_id = None
        session.add(JobChange(job_posting_id=posting_id, change_type="split", field_diffs_json=diff, occurred_at=now()))
        session.commit()


def page_detail() -> None:
    st.page_link(ALL_PAGE, label="Listeye dön", icon=":material/arrow_back:")
    st.title("İlan detayı")
    default_id = st.query_params.get("id", "")
    raw_id = st.text_input("İlan no", value=default_id)
    if not raw_id.strip().isdigit():
        st.info("Tüm ilanlar ya da Bugün sayfasındaki 'aç' linkiyle gelin veya ilan numarası yazın.")
        return
    posting_id = int(raw_id)
    with Session(get_engine()) as session:
        posting = session.get(JobPosting, posting_id)
        if posting is None:
            st.error(f"#{posting_id} bulunamadı")
            return
        company = session.get(Company, posting.company_id) if posting.company_id else None
        links = session.execute(
            select(JobPostingSource, Source.key).join(Source, Source.id == JobPostingSource.source_id)
            .where(JobPostingSource.job_posting_id == posting_id)
        ).all()
        changes = session.scalars(
            select(JobChange).where(JobChange.job_posting_id == posting_id).order_by(JobChange.occurred_at)
        ).all()
        classes = session.scalars(
            select(Classification).where(Classification.job_posting_id == posting_id)
            .order_by(Classification.created_at.desc())
        ).all()
        duplicate = session.get(JobPosting, posting.duplicate_candidate_of_id) if posting.duplicate_candidate_of_id else None
        repost_count, earlier = repost_info(session).get(posting_id, (0, []))
        session.expunge_all()

    st.subheader(posting.title)
    st.markdown(
        f"**{company.name if company else (posting.company_name or '-')}** · {posting.city or '-'} · {posting.workplace_type} · "
        f"durum: **{STATUS_LABEL.get(posting.status, posting.status)}**"
        + (f" ({posting.close_reason})" if posting.close_reason else "")
    )
    if st.button("Başvur", type="primary", icon=":material/send:"):
        st.switch_page(APPLY_PAGE, query_params={"id": str(posting_id)})
    dates = [
        ("Yayın", long_date(posting.posted_at) if posting.posted_at else "-",
         ago(posting.posted_at) if posting.posted_at else ""),
        ("İlk görüldü", long_date(posting.first_seen_at), ago(posting.first_seen_at)),
        ("Son görüldü", long_date(posting.last_seen_at), ago(posting.last_seen_at)),
        ("Son başvuru", long_date(posting.valid_through, False) if posting.valid_through else "-", ""),
        ("Daha önce yayınlandı", f"{repost_count} kez" if repost_count else "İlk yayın",
         ", ".join(long_date(m, False) for m in earlier)),
    ]
    st.html("<div class='jw-dates'>" + "".join(
        f"<div><div class='l'>{label}</div><div class='v'>{html.escape(value)}</div>"
        f"<div class='s'>{html.escape(sub)}</div></div>" for label, value, sub in dates
    ) + "</div>")
    if posting.salary_min:
        st.write(f"Maaş: {posting.salary_min:,.0f} - {posting.salary_max:,.0f} {posting.salary_currency}")
    tags = json.loads(posting.tech_tags_json or "[]")
    if tags:
        st.write("Teknoloji: " + ", ".join(tags))
    if duplicate is not None:
        st.warning(f"Muhtemel kopya: [#{duplicate.id} {duplicate.title}](/ilan?id={duplicate.id})")
        d1, d2 = st.columns(2)
        if d1.button(f"Birleştir (#{duplicate.id} kaydına)"):
            merge_postings(posting_id, duplicate.id)
            st.query_params["id"] = str(duplicate.id)
            st.rerun()
        if d2.button("Ayır (kopya değil)"):
            split_posting(posting_id)
            st.rerun()

    left, right = st.columns([2, 1])
    with left:
        if posting.summary:
            st.markdown(f"> {posting.summary}")
        st.markdown("#### Tam metin")
        st.write(posting.description or "(açıklama yok)")
    with right:
        st.markdown("#### Kaynaklar")
        for link, key in links:
            st.markdown(f"- [{key}]({link.url or posting.url}) · {link.first_seen_at:%d.%m} → {link.last_seen_at:%d.%m}")
        st.markdown("#### Değişiklikler")
        for change in changes:
            diff = ""
            if change.field_diffs_json:
                data = json.loads(change.field_diffs_json)
                diff = " · " + ", ".join(f"{k}" for k in data) if change.change_type == "updated" else f" · {data}"
            st.markdown(f"- {change.occurred_at:%d.%m.%Y %H:%M} {CHANGE_LABEL.get(change.change_type, change.change_type)}{diff}")
        st.markdown("#### Sınıflandırma")
        current = next((c for c in classes if c.is_current), None)
        if current is not None:
            st.write(
                f"{RING_LABEL.get(current.ring, current.ring)} / {current.category} / {current.seniority} · "
                f"güven {current.confidence:.2f} · yöntem {current.method}"
            )
            st.caption(", ".join(json.loads(current.matched_keywords_json or "[]")))
        tx = get_taxonomy()
        categories = [c["key"] for c in tx.categories]
        with st.form("manual_label"):
            is_sw = st.checkbox("Yazılımla ilgili", value=bool(current and current.is_software))
            ring = st.selectbox("Halka", ["core", "it_adjacent"], index=1 if current and current.ring == "it_adjacent" else 0,
                                format_func=lambda r: RING_LABEL[r])
            cat_index = categories.index(current.category) if current and current.category in categories else 0
            category = st.selectbox("Kategori", categories, index=cat_index)
            levels = ["intern", "junior", "mid", "senior", "lead", "management", "unknown"]
            seniority = st.selectbox("Kıdem", levels, index=levels.index(current.seniority) if current and current.seniority in levels else 6)
            if st.form_submit_button("Onayla / düzelt"):
                save_manual_label(posting_id, is_sw, ring, category, seniority)
                st.success("Elle etiket kaydedildi (aynı başlık sonraki turlarda bu etiketi alır).")
                st.rerun()
        mark = st.radio("İşaret", list(MARK_LABEL), index=list(MARK_LABEL).index(posting.user_mark or "none"),
                        format_func=lambda m: MARK_LABEL[m] or "Yok", horizontal=True)
        if mark != (posting.user_mark or "none"):
            set_mark([posting_id], mark)
            st.rerun()


def review_queue(session: Session, accept: float, review: float) -> list[int]:
    return list(session.scalars(
        select(JobPosting.id)
        .join(Classification, (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True))
        .where(
            Classification.review_status == "pending",
            Classification.confidence >= review,
            Classification.confidence < accept,
            JobPosting.status != "closed",
        )
        .order_by(JobPosting.first_seen_at.desc())
    ))


def page_review() -> None:
    from streamlit_shortcuts import shortcut_button

    st.title("Gözden geçir")
    st.caption("Kural motorunun emin olmadığı ilanlar. Kısayollar: J sonraki · K önceki · Y yazılım · N değil · C kategoriyle kaydet")
    tx = get_taxonomy()
    with Session(get_engine()) as session:
        queue = review_queue(session, tx.accept, tx.review)
        manual = session.execute(
            select(JobPosting.title, Classification.is_software, Classification.category)
            .join(Classification, Classification.job_posting_id == JobPosting.id)
            .where(Classification.method == "manual", Classification.created_at >= now() - timedelta(days=7))
            .order_by(Classification.created_at.desc())
        ).all()
    if not queue:
        st.success("Gözden geçirilecek ilan yok.")
    else:
        idx = min(st.session_state.get("review_idx", 0), len(queue) - 1)
        posting_id = queue[idx]
        with Session(get_engine()) as session:
            posting = session.get(JobPosting, posting_id)
            cls = session.scalar(select(Classification).where(
                Classification.job_posting_id == posting_id, Classification.is_current.is_(True)
            ))
            company = session.get(Company, posting.company_id) if posting.company_id else None
            session.expunge_all()
        st.progress((idx + 1) / len(queue), text=f"{idx + 1} / {len(queue)}")
        st.subheader(posting.title)
        st.markdown(
            f"**{company.name if company else (posting.company_name or '-')}** · {posting.city or '-'} · "
            f"[kaynak]({posting.url}) · [detay](/ilan?id={posting.id})"
        )
        st.info(
            f"Şu anki etiket: {RING_LABEL.get(cls.ring, cls.ring)} / {cls.category} / {cls.seniority} · "
            f"güven {cls.confidence:.2f} · {cls.method}"
        )
        st.caption("Eşleşmeler: " + ", ".join(json.loads(cls.matched_keywords_json or "[]")))
        st.write((posting.description or "(açıklama yok)")[:2500])
        categories = [c["key"] for c in tx.categories]
        c1, c2 = st.columns(2)
        category = c1.selectbox("Kategori", categories,
                                index=categories.index(cls.category) if cls.category in categories else 0)
        ring = c2.selectbox("Halka", ["core", "it_adjacent"], index=1 if cls.ring == "it_adjacent" else 0,
                            format_func=lambda r: RING_LABEL[r])
        b1, b2, b3, b4, b5 = st.columns(5)
        with b1:
            prev_clicked = shortcut_button("Önceki", "k")
        with b2:
            next_clicked = shortcut_button("Sonraki", "j")
        with b3:
            yes = shortcut_button("Yazılım", "y", type="primary")
        with b4:
            no = shortcut_button("Değil", "n")
        with b5:
            with_category = shortcut_button("Kategoriyle kaydet", "c")
        if prev_clicked:
            st.session_state["review_idx"] = max(0, idx - 1)
            st.rerun()
        if next_clicked:
            st.session_state["review_idx"] = idx + 1
            st.rerun()
        if yes or no or with_category:
            save_manual_label(posting_id, not no, ring, category, cls.seniority)
            st.session_state["review_idx"] = idx  # kuyruk kısaldı; aynı sıra bir sonraki ilan
            st.rerun()

    if manual:
        st.markdown("#### Son 7 günün elle etiketleri (kurala ekle önerisi)")
        st.caption("Kural motoru bu başlıkları yanlış biliyordu; tekrarlayan sözcükleri data/taxonomy.json'a ekleyin, "
                   "sonra `jobwatch reclassify`.")
        st.dataframe([{"Başlık": t, "Yazılım": s, "Kategori": c} for t, s, c in manual], hide_index=True)


def page_saved() -> None:
    from jobwatch.db.models import SavedSearch
    from jobwatch.notify.saved_search import WINDOW, find_matches, send

    st.title("Kaydedilmiş aramalar")
    st.caption("Zamanı gelen aramalar her sabah özetle birlikte gönderilir (eşleşme yoksa mesaj gitmez).")
    tx = get_taxonomy()
    with Session(get_engine()) as session:
        searches = session.scalars(select(SavedSearch).order_by(SavedSearch.id)).all()
        counts = {s.id: len(find_matches(session, s, now() - WINDOW.get(s.frequency, WINDOW["daily"]))) for s in searches}
        session.expunge_all()
    st.dataframe([{
        "Ad": s.name, "Kanal": s.channel, "Sıklık": s.frequency, "Son çalışma": s.last_run_at,
        "Şu an eşleşen": counts[s.id], "Filtre": s.filter_json, "Varsayılan": s.is_default,
    } for s in searches], hide_index=True)

    names = {s.name: s.id for s in searches}
    if names:
        c1, c2, c3 = st.columns([2, 1, 1])
        chosen = c1.selectbox("Arama", list(names))
        if c2.button("Test gönder"):
            with Session(get_engine()) as session:
                search = session.get(SavedSearch, names[chosen])
                items = find_matches(session, search, now() - WINDOW.get(search.frequency, WINDOW["daily"]))
                ok = send(search, items) if items else False
            (st.success if ok else st.warning)(
                f"{len(items)} ilan; gönderildi: {ok} (SMTP / Telegram ayarı boşsa gönderilmez)"
            )
        if c3.button("Sil"):
            with Session(get_engine()) as session:
                session.delete(session.get(SavedSearch, names[chosen]))
                session.commit()
            st.rerun()

    st.markdown("#### Yeni arama")
    with st.form("new_search", clear_on_submit=True):
        name = st.text_input("Ad")
        query = st.text_input("Metin araması (isteğe bağlı)", placeholder="ör. kubernetes")
        f1, f2 = st.columns(2)
        categories = f1.multiselect("Kategori", [c["key"] for c in tx.categories])
        rings = f2.multiselect("Halka", ["core", "it_adjacent"], format_func=lambda r: RING_LABEL[r])
        f3, f4 = st.columns(2)
        cities = f3.multiselect("Şehir", ["istanbul", "ankara", "izmir", "kocaeli", "remote"])
        seniority = f4.multiselect("Kıdem", ["intern", "junior", "mid", "senior", "lead", "management"])
        f5, f6, f7 = st.columns(3)
        tech = f5.text_input("Teknoloji etiketi", placeholder="ör. .NET")
        channel = f6.selectbox("Kanal", ["email", "telegram"])
        frequency = f7.selectbox("Sıklık", ["daily", "weekly"], format_func=lambda f: {"daily": "günlük", "weekly": "haftalık"}[f])
        if st.form_submit_button("Kaydet") and name.strip():
            data = {k: v for k, v in {"query": query.strip(), "categories": categories, "rings": rings, "cities": cities,
                                      "seniority": seniority, "tech": tech.strip()}.items() if v}
            with Session(get_engine()) as session:
                session.add(SavedSearch(name=name.strip(), filter_json=json.dumps(data, ensure_ascii=False),
                                        channel=channel, frequency=frequency, is_default=False))
                session.commit()
            st.rerun()


def page_sources() -> None:
    st.title("Kaynak sağlığı")
    s = get_settings()
    week_ago = now().date() - timedelta(days=6)
    with Session(get_engine()) as session:
        last_ok = session.scalar(
            select(CrawlRun).where(CrawlRun.status == "ok").order_by(CrawlRun.finished_at.desc())
        )
        running = open_run(session)
        runs = session.scalars(select(CrawlRun).order_by(CrawlRun.id.desc()).limit(10)).all()
        sources = list(session.scalars(select(Source).order_by(Source.is_active.desc(), Source.priority, Source.key)))
        health = session.execute(
            select(
                SourceHealthDaily.source_id, func.sum(SourceHealthDaily.runs), func.sum(SourceHealthDaily.successes),
            ).where(SourceHealthDaily.date >= week_ago).group_by(SourceHealthDaily.source_id)
        ).all()
        trend_rows = session.execute(
            select(SourceHealthDaily.source_id, SourceHealthDaily.date, SourceHealthDaily.avg_items)
            .where(SourceHealthDaily.date >= week_ago).order_by(SourceHealthDaily.date)
        ).all()
        last_errors = {}
        for err in session.scalars(select(CrawlError).order_by(CrawlError.occurred_at.desc()).limit(500)):
            last_errors.setdefault(err.source_id, err)
        session.expunge_all()

    max_age = timedelta(hours=s.health_max_age_hours)
    if last_ok is not None and last_ok.finished_at is not None and now() - last_ok.finished_at <= max_age:
        st.success(
            f"Son başarılı tur #{last_ok.id} - {last_ok.finished_at:%d.%m.%Y %H:%M} "
            f"(yeni {last_ok.new_count}, güncel {last_ok.updated_count}, kaldırılan {last_ok.closed_count}, "
            f"hata {last_ok.error_count})"
        )
    else:
        st.error(f"Son {s.health_max_age_hours} saatte başarılı tur yok.")
    if running is not None:
        st.warning(f"Tur şu an çalışıyor: CrawlRun #{running.id} (başladı {running.started_at:%H:%M})")

    col_run, col_probe = st.columns(2)
    with col_run:
        if st.button("Şimdi tara", disabled=running is not None):
            with Session(get_engine()) as session:
                running = open_run(session)
            if running is not None:
                st.warning(f"Tur zaten çalışıyor: CrawlRun #{running.id}")
            else:
                proc = subprocess.Popen(
                    runner_command("run"),
                    cwd=PROJECT_ROOT,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                )
                st.info(f"Tarama başlatıldı (pid {proc.pid}). Durum için sayfayı yenileyin; log: logs/jobwatch.log")
    with col_probe:
        keys = [src.key for src in sources]
        key = st.selectbox("Probe kaynağı", keys) if keys else None
        if key and st.button("Probe"):
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            result = subprocess.run(
                runner_command("probe", key),
                check=False,
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                creationflags=NO_WINDOW,
                env=env,
            )
            (st.success if result.returncode == 0 else st.error)(f"probe {key}: çıkış kodu {result.returncode}")
            st.code(result.stdout or result.stderr or "(çıktı yok)")

    rate = {sid: (ok or 0) / runs_ if runs_ else None for sid, runs_, ok in health}
    trend: dict[int, list[float]] = {}
    for sid, _, avg in trend_rows:
        trend.setdefault(sid, []).append(avg or 0)

    def problem_rank(src: Source) -> int:
        if not src.is_active:
            return 3
        if src.circuit_state == "open":
            return 0
        if src.consecutive_failures or (rate.get(src.id) is not None and rate[src.id] < 1):
            return 1
        return 2

    table = []
    for src in sorted(sources, key=lambda x: (problem_rank(x), x.priority, x.key)):
        err = last_errors.get(src.id)
        table.append({
            "Kaynak": src.key,
            "Aktif": src.is_active,
            "Devre": {"open": "🔴 açık", "half_open": "🟡 yarı açık"}.get(src.circuit_state, "🟢 kapalı"),
            "Ardışık hata": src.consecutive_failures,
            "Son başarı": src.last_success_at,
            "Son ilan": src.last_item_count,
            "7g medyan": src.baseline_item_count_median_7d,
            "7g başarı": rate.get(src.id),
            "Trend": trend.get(src.id, []),
            "Son hata": f"{err.occurred_at:%d.%m %H:%M} {err.error_type}: {(err.message or '')[:120]}" if err else "",
            "Tür": src.kind,
            "Güven": src.confidence,
            "Not": src.notes,
        })
    st.dataframe(
        table,
        hide_index=True,
        column_config={
            "7g başarı": st.column_config.ProgressColumn("7g başarı", min_value=0, max_value=1, format="percent"),
            "Trend": st.column_config.LineChartColumn("7g ilan trendi"),
            "Son başarı": st.column_config.DatetimeColumn("Son başarı", format="DD.MM HH:mm"),
        },
    )
    st.markdown("#### Model sağlığı")
    tx = get_taxonomy()
    with Session(get_engine()) as session:
        current = session.execute(
            select(Classification.method, Classification.is_software, Classification.confidence)
            .join(JobPosting, JobPosting.id == Classification.job_posting_id)
            .where(Classification.is_current.is_(True), JobPosting.status != "closed")
        ).all()
        manual_week = session.scalar(
            select(func.count()).select_from(Classification)
            .where(Classification.method == "manual", Classification.created_at >= now() - timedelta(days=7))
        )
    software = [c for c in current if c.is_software]
    unsure = [c for c in software if tx.review <= c.confidence < tx.accept]
    by_method: dict[str, int] = {}
    for c in current:
        by_method[c.method] = by_method.get(c.method, 0) + 1
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Açık ilan", len(current))
    k2.metric("Yazılım / BT-yakın", len(software))
    k3.metric("Emin değilim oranı", f"{(len(unsure) / len(software) * 100) if software else 0:.0f}%")
    k4.metric("Son 7 gün elle düzeltme", manual_week or 0)
    st.caption("Etiket yöntemi: " + ", ".join(f"{m}: {n}" for m, n in sorted(by_method.items()))
               + (" · Claude ikinci görüşü kapalı (ANTHROPIC_API_KEY boş)" if not s.anthropic_api_key else ""))

    st.markdown("#### Son turlar")
    st.dataframe(
        [{
            "Tur": r.id, "Başladı": r.started_at, "Süre (sn)": round((r.duration_ms or 0) / 1000),
            "Durum": r.status, "Tetik": r.trigger, "Kaynak": f"{r.sources_failed}/{r.sources_total} hatalı",
            "Taranan": r.fetched, "Yeni": r.new_count, "Güncel": r.updated_count, "Kaldırılan": r.closed_count,
            "Hata": r.error_count,
        } for r in runs],
        hide_index=True,
    )


def add_company(raw_name: str, name: str, category: str, watch: bool) -> str | None:
    canonical = re.sub(r"[^a-z0-9]+", "-", fold(name)).strip("-")
    path = PROJECT_ROOT / "data" / "companies.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if any(c["canonical_name"] == canonical for c in data):
        return f"{canonical} zaten listede."
    data.append({
        "name": name, "canonical_name": canonical, "category": category, "group": None,
        "parent_canonical_name": None, "career_url": None, "platform": "Kariyer.net (panelden eklendi)",
        "is_watch_only": watch, "linkedin_url": None, "kariyernet_profile_url": None, "priority": "P2",
        "priority_note": None, "confidence": None,
        "collection_method": "Kariyer.net sektör araması ve toplayıcılar (panelden eklendi)", "notes": None,
    })
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with Session(get_engine()) as session:
        company = Company(name=name, canonical_name=canonical, category=category, is_watch_only=watch,
                          platform="Kariyer.net (panelden eklendi)")
        session.add(company)
        session.flush()
        session.execute(
            update(JobPosting)
            .where(JobPosting.company_id.is_(None), JobPosting.company_name == raw_name)
            .values(company_id=company.id)
        )
        session.commit()
    return None


def page_companies() -> None:
    st.title("Şirketler")
    weeks = 13
    start = now() - timedelta(weeks=weeks)
    with Session(get_engine()) as session:
        companies = list(session.scalars(select(Company).order_by(Company.name)))
        rows = session.execute(
            select(JobPosting.company_id, JobPosting.status, JobPosting.first_seen_at, JobPosting.closed_at,
                   Classification.is_software)
            .join(Classification,
                  (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True), isouter=True)
            .where(JobPosting.company_id.is_not(None))
        ).all()
        unlisted = session.execute(
            select(JobPosting.company_name, func.count(), func.max(JobPosting.first_seen_at))
            .where(JobPosting.company_id.is_(None), JobPosting.company_name.is_not(None))
            .group_by(JobPosting.company_name)
            .order_by(func.count().desc())
        ).all()
        own_source = set(session.scalars(select(Source.company_id).where(Source.is_active.is_(True))))

    per_company: dict[int, list] = {}
    for r in rows:
        per_company.setdefault(r.company_id, []).append(r)
    table = []
    for c in companies:
        items = per_company.get(c.id, [])
        active = [r for r in items if r.status != "closed"]
        trend = [0] * weeks
        for r in items:
            if r.first_seen_at >= start:
                trend[min((r.first_seen_at - start).days // 7, weeks - 1)] += 1
        lifetimes = [(r.closed_at - r.first_seen_at).days for r in items if r.closed_at]
        short_name = re.sub(r"\s*\(.*?\)", "", c.name)
        table.append({
            "Şirket": c.name,
            "Glassdoor": f"https://www.glassdoor.com/Search/results.htm?keyword={quote(short_name)}",
            "İşteMülakat": f"https://www.google.com/search?q={quote(f'site:istemulakat.com {short_name} maaş')}",
            "Kategori": c.category,
            "Aktif ilan": len(active),
            "Aktif yazılım": sum(1 for r in active if r.is_software),
            "90 gün (haftalık yeni)": trend,
            "Medyan ömür (gün)": statistics.median(lifetimes) if lifetimes else None,
            "Kendi kaynağı": c.id in own_source,
            "İzleme listesinde": c.is_watch_only,
        })
    only_with = st.checkbox("Yalnız ilanı olan şirketler", value=True)
    if only_with:
        table = [t for t in table if t["Aktif ilan"] or sum(t["90 gün (haftalık yeni)"])]
    table.sort(key=lambda t: (-t["Aktif yazılım"], -t["Aktif ilan"], t["Şirket"]))
    st.dataframe(table, hide_index=True, column_config={
        "90 gün (haftalık yeni)": st.column_config.BarChartColumn(y_min=0),
        "Medyan ömür (gün)": st.column_config.NumberColumn(format="%.0f"),
        "Glassdoor": st.column_config.LinkColumn(display_text="Yorumlar"),
        "İşteMülakat": st.column_config.LinkColumn(display_text="Maaş, mülakat"),
    })

    st.subheader("İzleme listesi")
    st.caption("Otomatik izlenemeyen şirketler: haftada bir profiline bakıp \"Kontrol ettim\" işaretleyin. "
               "Pazartesi sabah özeti 7 günden eski kontrolleri hatırlatır.")
    limit = now() - timedelta(days=7)
    watch = [c for c in companies if c.is_watch_only]
    data = [{
        "id": c.id,
        "Şirket": c.name,
        "Profil": c.linkedin_url or c.career_url,
        "Kariyer.net": c.kariyernet_profile_url,
        "Son kontrol": c.last_manual_check_at,
        "Durum": "Kontrol bekliyor" if c.last_manual_check_at is None or c.last_manual_check_at < limit else "Güncel",
        "Kontrol ettim": False,
        "Not": c.notes or "",
    } for c in watch]
    edited = st.data_editor(
        data, hide_index=True, key="watch_editor",
        disabled=["Şirket", "Profil", "Kariyer.net", "Son kontrol", "Durum"],
        column_config={
            "id": None,
            "Profil": st.column_config.LinkColumn(),
            "Kariyer.net": st.column_config.LinkColumn(),
            "Son kontrol": st.column_config.DatetimeColumn(format="DD.MM.YYYY"),
        },
    )
    if st.button("İzleme listesini kaydet"):
        with Session(get_engine()) as session:
            for row in edited:
                company = session.get(Company, row["id"])
                company.notes = row["Not"] or None
                if row["Kontrol ettim"]:
                    company.last_manual_check_at = now()
            session.commit()
        st.rerun()
    col1, col2 = st.columns(2)
    with col1:
        others = {c.name: c.id for c in companies if not c.is_watch_only}
        pick = st.selectbox("Listeye ekle", list(others), index=None, placeholder="Şirket seçin")
        if st.button("İzleme listesine ekle", disabled=pick is None):
            with Session(get_engine()) as session:
                session.get(Company, others[pick]).is_watch_only = True
                session.commit()
            st.rerun()
    with col2:
        watched = {c.name: c.id for c in watch}
        pick_out = st.selectbox("Listeden çıkar", list(watched), index=None, placeholder="Şirket seçin")
        if st.button("Listeden çıkar", disabled=pick_out is None):
            with Session(get_engine()) as session:
                session.get(Company, watched[pick_out]).is_watch_only = False
                session.commit()
            st.rerun()

    st.subheader("Listede olmayan şirketler")
    st.caption("Kariyer.net ve toplayıcılarda sektör sözcüğüyle yakalanan ama 79'luk listede olmayan şirketler. "
               "Listeye eklenen şirketin mevcut ilanları ona bağlanır, sonraki turlarda adıyla eşleşir.")
    if not unlisted:
        st.info("Öneri yok.")
        return
    st.dataframe([{"Şirket (ilandaki ad)": n, "İlan": k, "Son görülme": last} for n, k, last in unlisted],
                 hide_index=True)
    with st.form("add_company"):
        raw = st.selectbox("İlandaki ad", [n for n, _, _ in unlisted])
        name = st.text_input("Listede görünecek ad (boşsa ilandaki ad)")
        category = st.selectbox("Kategori", sorted({c.category for c in companies}))
        watch_too = st.checkbox("İzleme listesine de ekle")
        if st.form_submit_button("Listeye ekle"):
            error = add_company(raw, name.strip() or raw, category, watch_too)
            if error:
                st.warning(error)
            else:
                st.success("Eklendi.")
                st.rerun()


EXAMS_PATH = PROJECT_ROOT / "data" / "sinavli_alimlar.json"
EXAM_STATUS = {"acik": ("Başvuru açık", "stack"), "yakinda": ("Başvuru yakında", "cat"),
               "sinav": ("Sınav süreci sürüyor", "new"), "bitti": ("Takvim geçti", "sen")}


def exam_day(text: str | None):
    return datetime.strptime(text, "%Y-%m-%d").date() if text else None


def day_text(day) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def days_left(day, today) -> str:
    days = (day - today).days
    if days < 0:
        return "geçti"
    return "bugün" if days == 0 else "yarın" if days == 1 else f"{days} gün sonra"


def exam_status(item: dict, today) -> tuple[str, int, object]:
    start, end = (exam_day(d) for d in item["basvuru"])
    if start and today < start:
        return "yakinda", 0, None
    if end and today <= end:
        return "acik", 0, None
    for index, (_, first, last) in enumerate(item["asamalar"]):
        if first is None or exam_day(last or first) >= today:
            known = [exam_day(x) for _, a, b in item["asamalar"] for x in (a, b) if x] + [d for d in (start, end) if d]
            if first is None and known and (today - max(known)).days > 90:
                break
            return "sinav", index, exam_day(first)
    return "bitti", len(item["asamalar"]), None


def exam_card(item: dict, today) -> str:
    e = html.escape
    status, next_index, _ = exam_status(item, today)
    label, tone = EXAM_STATUS[status]
    start, end = (exam_day(d) for d in item["basvuru"])
    apply_text = (f"{day_text(start)} – {day_text(end)}" if start and end else
                  f"son gün {day_text(end)}" if end else "tarih bulunamadı")
    stages = []
    for index, (name, first, last) in enumerate(item["asamalar"]):
        a, b = exam_day(first), exam_day(last)
        when = "tarih açıklanmadı" if a is None else day_text(a) + (f" – {day_text(b)}" if b else "")
        state = "past" if index < next_index else "next" if index == next_index and status == "sinav" else ""
        extra = f" · {days_left(a, today)}" if state == "next" and a else ""
        stages.append(f"<div class='jw-stage {state}'>{e(name)} <span>· {e(when)}{e(extra)}</span></div>")
    facts = " · ".join(e(str(x)) for x in (item["tur"], f"{item['kisi']} kişi" if item["kisi"] else None,
                                             item["yer"]) if x)
    links = " · ".join(f"<a href='{e(url)}' target='_blank'>{e(name)}</a>" for name, url in item["kaynaklar"])
    bt = "" if item["bt_ozel"] else "<span class='jw-pill sen'>BT'ye özel değil</span>"
    return (
        f"<div class='jw-top'><span class='jw-co'>{e(item['kurum'])}</span><span class='jw-sec'>{e(item['sektor'])}</span>"
        f"<span class='jw-pill {tone}'>{label}</span></div>"
        f"<div class='jw-exam-title'>{e(item['kadro'])}</div>"
        f"<div class='jw-meta'><span>{facts}</span></div>"
        f"<div class='jw-meta'><span>{icon('event')}Başvuru: {e(apply_text)}</span>{bt}</div>"
        f"<div class='jw-stages'>{''.join(stages)}</div>"
        f"<div class='jw-exam-note'>{e(item['sartlar'])}</div>"
        f"<div class='jw-exam-src'>{e(item['dogrulama'])} · {links}</div>"
    )


def page_exams() -> None:
    data = json.loads(EXAMS_PATH.read_text(encoding="utf-8"))
    today = now().date()
    order = list(EXAM_STATUS)
    items = sorted(data["ilanlar"], key=lambda i: (order.index(exam_status(i, today)[0]),
                                                  exam_status(i, today)[2] or datetime.max.date()))
    counts = Counter(exam_status(i, today)[0] for i in items)
    page_head("Sınavlı alımlar", f"Sınavla kadroya alan kurumların 2026 BT ilanları · "
                                 f"güncelleme {day_text(exam_day(data['guncelleme']))}")
    stat_tiles([("Başvuru açık", counts["acik"] + counts["yakinda"], "g"), ("Sınav süreci sürüyor", counts["sinav"], "a"),
                ("Takvim geçti", counts["bitti"], "b")])
    st.caption(data["not"])
    cols = st.columns(2, gap="medium")
    for index, item in enumerate(items):
        with cols[index % 2].container(border=True, key=f"exam-{index}"):
            st.html(exam_card(item, today))


def page_reports() -> None:
    from jobwatch.report import (
        build_report,
        company_report,
        distribution_report,
        lifetime_report,
        load_software,
        save_report,
        tech_report,
    )

    st.title("Raporlar")
    days = st.selectbox("Dönem", [30, 90, 180, 365], index=1, format_func=lambda d: f"Son {d} gün")
    with Session(get_engine()) as session:
        rows = load_software(session)
        if st.button("HTML olarak kaydet"):
            st.success(f"Kaydedildi: {save_report(build_report(session, days)[1])}")
    number = {"Medyan ömür (gün)": st.column_config.NumberColumn(format="%.0f"),
              "Açık ilanların medyan yaşı (gün)": st.column_config.NumberColumn(format="%.0f")}
    st.subheader("Şirketler")
    st.dataframe(company_report(rows, days), hide_index=True, column_config=number)
    st.subheader("Teknoloji trendi")
    st.caption(f"Son {days} günde ilk görülen yazılım/BT-yakın ilanlardaki etiketler, önceki {days} günle karşılaştırma.")
    tech = tech_report(rows, days)
    if tech:
        st.bar_chart(tech, x="Teknoloji", y=["Bu dönem", "Önceki dönem"], stack=False, horizontal=True)
    st.dataframe(tech, hide_index=True)
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("İlan ömrü")
        st.dataframe(lifetime_report(rows), hide_index=True, column_config=number)
    with col2:
        st.subheader("Kategori ve kıdem")
        st.dataframe(distribution_report(rows, days), hide_index=True)


def page_profile() -> None:
    page_head("Profil", "Başvurularda kullanılır · yalnız bu bilgisayarda (data/profile.json, data/cv/)")
    profile = load_profile()
    left, right = st.columns([1.7, 1], gap="large")
    with left, st.form("profile", border=False):
        values = {}
        c1, c2 = st.columns(2)
        for i, key in enumerate(["first_name", "last_name", "email", "phone", "city", "linkedin", "github", "website"]):
            values[key] = (c1 if i % 2 == 0 else c2).text_input(PROFILE_FIELDS[key], value=profile.get(key, ""))
        values["experience"] = st.text_area("Deneyim özeti", value=profile.get("experience", ""), height=130,
                                            placeholder="Kaç yıl, hangi alanlarda, öne çıkan projeler")
        values["education"] = st.text_area("Eğitim özeti", value=profile.get("education", ""), height=80)
        values["intro"] = st.text_area("Kısa tanıtım", value=profile.get("intro", ""), height=100,
                                       placeholder="Ön yazının çekirdeği olacak 2-3 cümle")
        values["salary"] = st.text_input("Maaş beklentisi", value=profile.get("salary", ""),
                                         placeholder="ör. net 150.000 TL / ay")
        u1, u2 = st.columns(2)
        cv = u1.file_uploader("CV (PDF, Türkçe)", type="pdf", help="Yeni dosya yüklenince eskisinin yerine geçer")
        cv_en = u2.file_uploader("CV (PDF, İngilizce)", type="pdf", help="İngilizce ilanlarda bu yüklenir")
        if st.form_submit_button("Kaydet", type="primary"):
            values = {key: value.strip() for key, value in values.items()}
            for key, upload in [("cv_file", cv), ("cv_file_en", cv_en)]:
                values[key] = (save_cv(upload.name, upload.getvalue(), profile.get(key, "")) if upload is not None
                               else profile.get(key, ""))
            save_profile(values)
            profile = values
            st.success("Profil kaydedildi.")
    e = html.escape
    missing = [label for key, label in PROFILE_FIELDS.items() if not profile.get(key)]
    done = len(PROFILE_FIELDS) - len(missing)
    chips = "".join(f"<span class='jw-t hit'>{e(t)}</span>" for t in st.session_state.f_known)
    cv_html = ""
    for key in ("cv_file", "cv_file_en"):
        path = CV_DIR / profile[key] if profile.get(key) else None
        cv_html += (f"<div class='jw-file'>{icon('description')}{PROFILE_FIELDS[key]}: <b>{e(path.name)}</b> · "
                    f"{path.stat().st_size // 1024} KB</div>" if path and path.is_file()
                    else f"<div class='jw-side-s'>{PROFILE_FIELDS[key]}: yüklenmedi</div>")
    right.html(
        f"<div class='jw-side'><div class='jw-side-t'>Profil doluluğu</div>"
        f"<div class='jw-meter'><i style='width:{100 * done // len(PROFILE_FIELDS)}%'></i></div>"
        f"<div class='jw-side-s'>{done} / {len(PROFILE_FIELDS)} alan"
        + (f" · eksik: {e(', '.join(missing))}" if missing else "") + "</div>"
        f"<div class='jw-side-h'>Bildiğim teknolojiler</div><div class='jw-tech'>{chips}</div>"
        "<div class='jw-side-s'>Bugün ve Tüm ilanlar sayfasının yan çubuğundaki seçimden gelir.</div>"
        f"<div class='jw-side-h'>CV</div>{cv_html}</div>"
    )


def apply_steps(status: str, linkedin: bool) -> str:
    steps = [("1 · Taslak", "ön yazı + form cevapları"),
             ("2 · Form", "LinkedIn'de siz başvurursunuz" if linkedin else "Claude portalda doldurur"),
             ("3 · Onay", "gönder · Başvurdum")]
    current = STATUSES.index(status)
    return "<div class='jw-steps'>" + "".join(
        f"<div class='jw-step {'done' if i < current else 'on' if i == current else ''}'>"
        f"<b>{'✓ ' if i < current else ''}{title}</b>{sub}</div>" for i, (title, sub) in enumerate(steps)
    ) + "</div>"


def make_draft(posting: JobPosting, company_name: str, portal: str) -> None:
    import anthropic

    key = get_settings().anthropic_api_key
    args = (posting.title, company_name, posting.description or "", load_profile(), st.session_state.f_known)
    try:
        with st.spinner("Claude taslağı yazıyor, bir dakika kadar sürebilir…"):
            draft = draft_application(anthropic.Anthropic(api_key=key), *args) if key else draft_with_claude_code(*args)
    except (anthropic.APIError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        st.error(f"Taslak alınamadı: {exc}")
        return
    save_application({
        "posting_id": posting.id, "title": posting.title, "company": company_name,
        "url": posting.apply_url or posting.url, "portal": portal, "status": "draft", "draft": draft,
        "created_at": now().isoformat(timespec="seconds"),
    })
    for name in [k for k in st.session_state if str(k).startswith(f"ap-{posting.id}-")]:
        del st.session_state[name]
    st.rerun()


def page_apply() -> None:
    st.page_link(ALL_PAGE, label="Listeye dön", icon=":material/arrow_back:")
    raw_id = st.query_params.get("id", "")
    if not raw_id.isdigit():
        page_head("Başvuru", "İlan kartındaki ya da ilan detayındaki Başvur düğmesiyle gelin.")
        return
    posting_id = int(raw_id)
    with Session(get_engine()) as session:
        posting = session.get(JobPosting, posting_id)
        company = session.get(Company, posting.company_id) if posting and posting.company_id else None
        session.expunge_all()
    if posting is None:
        st.error(f"#{posting_id} bulunamadı")
        return
    company_name = company.name if company else (posting.company_name or "")
    url = posting.apply_url or posting.url
    portal = portal_of(url)
    linkedin = portal == "LinkedIn"
    application = load_application(posting_id)
    status = application["status"] if application else ("submitted" if posting.user_mark == "applied" else "draft")
    e = html.escape
    st.html(f"<div class='jw-top'><span class='jw-co'>{e(company_name)} · {e(portal)}</span></div>"
            f"<div class='jw-head'><div class='jw-h1'>{e(posting.title)}</div></div>" + apply_steps(status, linkedin))
    l1, l2, _ = st.columns([1, 1, 3], vertical_alignment="center")
    l1.link_button("İlana git", url, icon=":material/open_in_new:", use_container_width=True)
    with l2:
        st.page_link(DETAIL_PAGE, label="İlan detayı", icon=":material/description:", query_params={"id": raw_id})
    profile = load_profile()
    if not (profile.get("first_name") and profile.get("email")):
        st.warning("Profil eksik: taslak ve form için önce Profil sayfasında ad ve e-postayı doldurun.")
        st.page_link(PROFILE_PAGE, label="Profile git", icon=":material/person:")

    if application is None:
        if status == "submitted":
            st.success("Bu ilan Başvurdum olarak işaretli.")
            return
        st.write("Claude ilan metnini ve profilinizi (CV dahil) okuyup Türkçe ve İngilizce ön yazı ile sık sorulan "
                 "form sorularının cevap taslaklarını hazırlar. Taslağı burada düzenleyip onaylarsınız.")
        st.caption("API anahtarı yoksa taslağı bu bilgisayardaki Claude Code (claude -p) Claude hesabınızla yazar.")
        if st.button("Taslak hazırla", type="primary", icon=":material/edit_note:"):
            make_draft(posting, company_name, portal)
        return

    draft = application["draft"]
    key = f"ap-{posting_id}-"
    tr, en, qa = st.tabs(["Ön yazı (TR)", "Cover letter (EN)", "Form cevapları"])
    tr.text_area("Ön yazı (TR)", draft["cover_letter_tr"], height=340, key=key + "tr", label_visibility="collapsed")
    en.text_area("Cover letter (EN)", draft["cover_letter_en"], height=340, key=key + "en",
                 label_visibility="collapsed")
    for i, item in enumerate(draft["answers"]):
        qa.text_area(item["question"], item["answer"], height=90, key=f"{key}a{i}")
    c1, c2, c3, _ = st.columns([1, 1, 1.4, 1.6])
    if c1.button("Yeniden üret", icon=":material/refresh:", use_container_width=True,
                 disabled=status in ("filled", "submitted")):
        make_draft(posting, company_name, portal)
    save = c2.button("Kaydet", use_container_width=True)
    approve = c3.button("Taslağı onayla" if status == "draft" else "Onaylandı", type="primary",
                        use_container_width=True, disabled=status != "draft")
    if save or approve:
        draft["cover_letter_tr"] = st.session_state[key + "tr"]
        draft["cover_letter_en"] = st.session_state[key + "en"]
        for i, item in enumerate(draft["answers"]):
            item["answer"] = st.session_state[f"{key}a{i}"]
        if approve:
            application["status"] = "approved"
            application["approved_at"] = now().isoformat(timespec="seconds")
        save_application(application)
        st.rerun()
    if status == "draft":
        st.caption("Taslağı onaylayınca form adımına geçilir.")
        return

    st.divider()
    note = f" Not: {application['note']}" if application.get("note") else ""
    if status == "submitted":
        st.success(f"Başvuru gönderildi, ilan Başvurdum olarak işaretli.{note}")
        return
    if linkedin:
        st.markdown("#### 2 · LinkedIn'de başvuru")
        st.write("LinkedIn'de form ve tıklama otomasyonu yok. Ön yazıyı kopyalayıp LinkedIn'de kendiniz başvurun, "
                 "sonra Başvurdum'a basın.")
        t1, t2 = st.tabs(["TR", "EN"])
        t1.code(draft["cover_letter_tr"], language=None, wrap_lines=True)
        t2.code(draft["cover_letter_en"], language=None, wrap_lines=True)
    else:
        st.markdown("#### 2 · Formu Claude doldurur")
        st.write("Bu proje klasöründe açılmış bir Claude sohbetine şunu yazın:")
        st.code(f"/basvur {posting_id}", language=None)
        st.caption("Claude portalı kendi tarayıcısında açar, formu profilinizle ve bu taslakla doldurur, CV'yi yükler. "
                   "Şifreyi, doğrulama kodunu ve CAPTCHA'yı siz girersiniz; hesap açmadan önce sorar. Dolu formun "
                   "ekran görüntüsünü gösterir ve Gönder'e yalnız siz açıkça onay verince basar.")
        if status == "filled":
            st.info(f"Form dolduruldu, gönderim Claude sohbetinde onayınızı bekliyor.{note}")
    if st.button("Başvurdum" if linkedin else "Kendim başvurdum", icon=":material/check:"):
        with Session(get_engine()) as session:
            set_status(session, posting_id, "submitted")
        st.rerun()


CSS = """
<style>
:root{--jw-line:#2E2840;--jw-mute:#958CA8;--jw-accent:#D946EF;--jw-blue:#60A5FA;--jw-amber:#F59E0B;--jw-red:#F87171}
.block-container{padding:1.6rem 2rem 3rem;max-width:1600px}
[data-testid="stApp"]:has([data-testid="stExpandSidebarButton"]) .block-container{padding-top:4.3rem}
section[data-testid="stSidebar"]{border-right:1px solid rgba(217,70,239,.22);
  background:linear-gradient(180deg,#1B1029 0%,#140C20 45%,#0E0916 100%);box-shadow:1px 0 28px rgba(217,70,239,.10)}
section[data-testid="stSidebar"]::before,section[data-testid="stSidebar"]::after{content:"";position:absolute;inset:0;
  z-index:-1;pointer-events:none;animation:jwGlow 9s ease-in-out infinite alternate}
section[data-testid="stSidebar"]::before{background:radial-gradient(110% 38% at 0% 0%,rgba(217,70,239,.26),transparent 70%)}
section[data-testid="stSidebar"]::after{background:radial-gradient(100% 34% at 100% 100%,rgba(139,92,246,.20),transparent 70%);
  animation-delay:-4.5s}
@keyframes jwGlow{from{opacity:.45}to{opacity:1}}
@media (prefers-reduced-motion:reduce){section[data-testid="stSidebar"]::before,
  section[data-testid="stSidebar"]::after{animation:none}}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"]{gap:.55rem}
[data-testid="stNavSectionHeader"] p{font-size:10.5px;font-weight:700;letter-spacing:.09em;text-transform:uppercase;
  color:#9A7BB3}
[data-testid="stNavSectionHeader"] [data-testid="stIconMaterial"]{color:#9A7BB3}
[data-testid="stSidebarNavSeparator"]{border-color:rgba(217,70,239,.2)!important}
[data-testid="stSidebarNavLink"]{border-radius:10px;transition:background .25s ease,box-shadow .25s ease,transform .25s ease}
[data-testid="stSidebarNavLink"]:hover{background:rgba(217,70,239,.12);transform:translateX(3px);
  box-shadow:0 0 0 1px rgba(217,70,239,.40),0 0 16px rgba(217,70,239,.28)}
[data-testid="stSidebarNavLink"][aria-current="page"]{
  background:linear-gradient(90deg,rgba(217,70,239,.30),rgba(217,70,239,.08))!important;
  box-shadow:inset 3px 0 0 var(--jw-accent),0 0 18px rgba(217,70,239,.20)}
[data-testid="stSidebarNavLink"][aria-current="page"] span{color:#FAE8FF!important}
[data-testid="stSidebarNavLink"][aria-current="page"]>span:first-child *{color:#E879F9!important}
.st-key-jw-filters{border:1px solid rgba(217,70,239,.20);border-radius:12px;background:rgba(15,8,24,.55);overflow:hidden}
.st-key-jw-filters [data-testid="stExpander"] details{border:none;border-radius:0;background:transparent}
.st-key-jw-filters [data-testid="stLayoutWrapper"]+[data-testid="stLayoutWrapper"] details{
  border-top:1px solid rgba(217,70,239,.10)}
.st-key-jw-filters summary{padding:.45rem .7rem;transition:background .25s ease}
.st-key-jw-filters summary:hover{background:rgba(217,70,239,.10)}
.st-key-jw-filters summary span:has(>[data-testid="stExpanderIcon"]){transition:box-shadow .25s ease}
.st-key-jw-filters summary:hover span:has(>[data-testid="stExpanderIcon"]){box-shadow:0 0 12px rgba(217,70,239,.5)}
.st-key-jw-filters summary p{font-size:14px;font-weight:500;color:#D6D0E0}
.st-key-jw-filters summary span:has(>[data-testid="stExpanderIcon"]){width:26px;height:26px;border-radius:7px;
  background:rgba(217,70,239,.12);display:inline-flex;align-items:center;justify-content:center}
.st-key-jw-filters [data-testid="stExpanderIcon"]{color:#E879F9;font-size:17px}
.jw-fhead{font-size:11.5px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:#9A7BB3;padding-left:2px}
.st-key-jw-fhead{min-height:28px}
.st-key-jw-fhead button{min-height:0;padding:0}
.st-key-jw-fhead button p,.st-key-jw-fhead button [data-testid="stIconMaterial"]{color:var(--jw-red);font-size:13px}
.jw-i{font-family:'Material Symbols Rounded';font-size:17px;line-height:1;vertical-align:-3px;margin-right:5px;
  color:var(--jw-mute);font-weight:400;font-style:normal;letter-spacing:normal;text-transform:none;white-space:nowrap}
.jw-live{display:flex;align-items:center;gap:8px;padding:7px 12px;border:1px solid rgba(217,70,239,.22);
  border-radius:999px;background:rgba(217,70,239,.06);font-size:12px;color:#B5ADC4;white-space:nowrap}
.jw-live b{margin-left:auto;color:#D9D4E2;font-weight:600}
.jw-dot{flex:none;width:8px;height:8px;border-radius:50%;background:var(--jw-accent);animation:jwPulse 2s infinite}
.jw-live.old .jw-dot{background:var(--jw-amber);animation:none}
.jw-live.run .jw-dot{background:var(--jw-blue)}
@keyframes jwPulse{0%{box-shadow:0 0 0 0 rgba(217,70,239,.55)}70%{box-shadow:0 0 0 8px rgba(217,70,239,0)}
  100%{box-shadow:0 0 0 0 rgba(217,70,239,0)}}
.jw-bar{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.jw-bar .jw-h1{font-size:22px;font-weight:700;letter-spacing:-.01em;line-height:1.2}
.jw-bar .jw-i{cursor:help;margin-right:6px}
.jw-k{border:1px solid var(--jw-line);border-radius:999px;padding:2px 11px;font-size:13px;color:#B5ADC4;
  background:#1A1626;white-space:nowrap}
.jw-k b{font-size:15px;margin-right:4px;color:#D9D4E2}
.jw-k.a b{color:var(--jw-amber)}.jw-k.g b{color:var(--jw-accent)}.jw-k.b b{color:var(--jw-blue)}
.jw-head .jw-h1{font-size:26px;font-weight:700;letter-spacing:-.01em;line-height:1.2}
.jw-head .jw-sub{color:var(--jw-mute);font-size:14px;margin-top:2px}
.jw-head .jw-sub b{color:#D9D4E2}
.jw-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.jw-stat{border:1px solid var(--jw-line);border-radius:12px;padding:6px 16px;background:linear-gradient(160deg,#1F1A2D,#181423);
  display:flex;align-items:baseline;gap:10px}
.jw-stat .n{font-size:24px;font-weight:700;line-height:1.2}
.jw-stat .l{color:var(--jw-mute);font-size:13px}
.jw-stat.g .n{color:var(--jw-accent)}.jw-stat.b .n{color:var(--jw-blue)}.jw-stat.a .n{color:var(--jw-amber)}
div[class*="st-key-card-"],div[class*="st-key-fit-"]{background:linear-gradient(160deg,#1F1A2D 0%,#1A1627 100%);
  border:1px solid var(--jw-line)!important;border-radius:12px!important;padding:10px 14px!important;gap:6px!important;
  position:relative;animation:jwIn .35s ease backwards}
:is(div[class*="st-key-card-"],div[class*="st-key-fit-"],div[class*="st-key-exam-"])::after{content:"";position:absolute;
  inset:-1px;border-radius:12px;pointer-events:none;opacity:0;
  box-shadow:0 0 0 1px rgba(217,70,239,.45),0 0 24px rgba(217,70,239,.35)}
:is(div[class*="st-key-card-"],div[class*="st-key-fit-"],div[class*="st-key-exam-"]):hover::after{opacity:1}
.st-key-jw-liste div[class*="st-key-card-"],.st-key-jw-liste div[class*="st-key-fit-"]{padding:7px 14px!important}
.st-key-jw-liste [data-testid="stVerticalBlock"],.st-key-jw-kart [data-testid="stVerticalBlock"]{gap:8px}
div[class*="st-key-card-"] [data-testid="stColumn"] [data-testid="stVerticalBlock"],
div[class*="st-key-fit-"] [data-testid="stColumn"] [data-testid="stVerticalBlock"]{gap:4px}
div[class*="st-key-act-"]{gap:6px!important}
.st-key-jw-liste .jw-top .jw-pill{margin-left:4px}
div[class*="st-key-card-"] :is(button,a)[data-testid^="stBase"],div[class*="st-key-fit-"] :is(button,a)[data-testid^="stBase"]{
  min-height:30px;height:30px;padding:0 9px;border-radius:8px;font-size:13px}
div[class*="st-key-card-"] :is(button,a)[data-testid^="stBase"] p,div[class*="st-key-fit-"] :is(button,a)[data-testid^="stBase"] p{
  font-size:13px}
div[class*="st-key-card-"]:hover{border-color:rgba(217,70,239,.7)!important}
div[class*="st-key-fit-"]{border-color:rgba(217,70,239,.35)!important;box-shadow:inset 3px 0 0 var(--jw-accent)}
div[class*="st-key-fit-"]:hover{border-color:var(--jw-accent)!important}
@keyframes jwIn{from{opacity:0;transform:translateY(6px)}}
div[class*="st-key-card-"] [data-testid="stPageLink"] a,div[class*="st-key-fit-"] [data-testid="stPageLink"] a{
  padding:0;margin:0;background:none!important}
div[class*="st-key-card-"] [data-testid="stPageLink"] a>span:has([data-testid="stIconMaterial"]),
div[class*="st-key-fit-"] [data-testid="stPageLink"] a>span:has([data-testid="stIconMaterial"]){display:none}
div[class*="st-key-card-"] [data-testid="stPageLink"] p,div[class*="st-key-fit-"] [data-testid="stPageLink"] p{
  font-size:15.5px;font-weight:600;line-height:1.3;color:#ECE8F2;white-space:normal;transition:color .15s}
div[class*="st-key-card-"] [data-testid="stPageLink"] a:hover p,div[class*="st-key-fit-"] [data-testid="stPageLink"] a:hover p{
  color:var(--jw-accent)}
.jw-top{display:flex;align-items:center;gap:8px;min-height:22px}
.jw-co{font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:#A9A1B8}
.jw-top .jw-pill{margin-left:auto}
.jw-sec{font-size:11px;font-weight:500;color:#8E85A0;margin-left:8px}
.jw-src{font-size:11.5px;font-weight:500;color:#B5ADC4;border:1px solid var(--jw-line);border-radius:999px;
  padding:0 8px 0 6px;white-space:nowrap;cursor:help}
.jw-src .jw-i{font-size:14px;margin-right:3px;vertical-align:-2px}
div[class*="st-key-card-"] .jw-co,div[class*="st-key-fit-"] .jw-co{font-size:14px;font-weight:700;letter-spacing:0;
  text-transform:none;color:#D9D4E2}
div[class*="st-key-card-"] .jw-sec,div[class*="st-key-fit-"] .jw-sec{font-size:12px;margin-left:0}
.jw-logo{flex:none;position:relative;width:24px;height:24px;border-radius:6px;background:#302A42;color:#CBC4D8;
  font-size:10.5px;font-weight:700;display:inline-flex;align-items:center;justify-content:center;overflow:hidden}
.jw-logo:has(img){background:#fff;color:#475569}
.jw-logo img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;padding:2px}
.jw-exam-title{font-size:17px;font-weight:650;margin:6px 0 4px}
.jw-stages{margin:8px 0;padding-left:10px;border-left:2px solid rgba(160,150,184,.25)}
.jw-stage{font-size:13.5px;padding:2px 0}
.jw-stage span{color:#A9A1B8}
.jw-stage.past{color:#7D7490}
.jw-stage.past span{color:#7D7490}
.jw-stage.next{font-weight:600;color:#FBBF24}
.jw-stage.next span{color:#FBBF24}
.jw-exam-note{font-size:13px;color:#BBB3CA;margin-top:6px}
.jw-exam-src{font-size:12px;color:#8E85A0;margin-top:6px}
.jw-exam-src a{color:#93C5FD}
.jw-meta{display:flex;flex-wrap:wrap;gap:2px 14px;font-size:12.5px;color:#BAB2C9}
.jw-meta b{color:#D9D4E2;font-weight:600}
.jw-meta .dim,.jw-meta .dim .jw-i{color:var(--jw-mute)}
.jw-rep,.jw-rep .jw-i{color:var(--jw-amber)}
.jw-dead,.jw-dead .jw-i{color:var(--jw-red)}
.jw-pills,.jw-tech{display:flex;flex-wrap:wrap;gap:5px;margin-top:2px}
.jw-pill{font-size:11.5px;padding:1px 9px;border-radius:999px;font-weight:600}
.jw-pill.new{background:rgba(245,158,11,.14);color:#FBBF24;box-shadow:inset 0 0 0 1px rgba(245,158,11,.3)}
.jw-pill.cat{background:rgba(96,165,250,.13);color:#93C5FD}
.jw-pill.sen{background:rgba(160,150,184,.13);color:#CEC7DA}
.jw-pill.stack{background:rgba(217,70,239,.13);color:#F0ABFC}
.jw-pill.warn{background:rgba(248,113,113,.13);color:#FCA5A5}
.jw-pill.mark{background:rgba(167,139,250,.15);color:#C4B5FD}
.jw-t{font-size:11.5px;padding:1px 7px;border-radius:6px;background:#241E33;color:#ADA5BD}
.jw-t.hit{background:rgba(217,70,239,.16);color:#F0ABFC;box-shadow:inset 0 0 0 1px rgba(217,70,239,.35);font-weight:600}
.jw-dates{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:6px 0 10px}
.jw-dates>div{border:1px solid var(--jw-line);border-radius:12px;padding:10px 14px;background:#1A1626}
.jw-dates .l{font-size:12px;color:var(--jw-mute)}.jw-dates .v{font-size:15px;font-weight:600}
.jw-dates .s{font-size:12px;color:var(--jw-mute)}
.jw-side{border:1px solid var(--jw-line);border-radius:14px;padding:14px 16px;background:#1A1626}
.jw-side-t{font-weight:600;font-size:15px}
.jw-side-h{font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#A9A1B8;margin:16px 0 6px}
.jw-side-s{font-size:12.5px;color:var(--jw-mute);margin-top:4px}
.jw-meter{height:8px;border-radius:9px;background:#241E33;overflow:hidden;margin:8px 0 2px}
.jw-meter i{display:block;height:100%;background:var(--jw-accent)}
.jw-file{border:1px dashed #433A58;border-radius:10px;padding:8px 12px;font-size:13px;margin-bottom:6px}
.jw-file b{color:#93C5FD}
.jw-steps{display:flex;gap:8px;margin:8px 0 6px}
.jw-step{flex:1;border:1px solid var(--jw-line);border-radius:10px;padding:8px 12px;font-size:12.5px;color:var(--jw-mute)}
.jw-step b{display:block;color:#D9D4E2;font-size:13.5px}
.jw-step.on{border-color:rgba(217,70,239,.55);background:rgba(217,70,239,.08)}
.jw-step.on b,.jw-step.done b{color:#F0ABFC}
[data-testid^="stBaseButton"],[data-testid="stButtonGroup"] button,[data-baseweb="select"]>div,
[data-testid="stTextInputRootElement"],.jw-k,.jw-stat{transition:border-color .15s,box-shadow .15s,color .15s}
:is([data-testid^="stBaseButton-secondary"],[data-testid="stButtonGroup"] button):hover{position:relative;z-index:1;
  border-color:var(--jw-accent)!important;color:#F5D0FE!important;
  box-shadow:0 0 0 1px rgba(217,70,239,.35),0 0 14px rgba(217,70,239,.38)}
[data-testid="stButtonGroup"] button[aria-pressed="true"]{position:relative;z-index:1;box-shadow:0 0 12px rgba(217,70,239,.35)}
[data-testid="stBaseButton-primary"]:hover{box-shadow:0 0 18px rgba(217,70,239,.6)}
:is([data-baseweb="select"]>div,[data-testid="stTextInputRootElement"]):hover{border-color:var(--jw-accent)!important;
  box-shadow:0 0 0 3px rgba(217,70,239,.16),0 0 14px rgba(217,70,239,.22)}
:is(.jw-k,.jw-stat):hover{border-color:rgba(217,70,239,.7);box-shadow:0 0 14px rgba(217,70,239,.3)}
div[class*="st-key-exam-"]{position:relative}
div[class*="st-key-exam-"]:hover{border-color:rgba(217,70,239,.7)!important}
</style>
"""

st.set_page_config(page_title="JobWatch", layout="wide")
for _name in [k for k in st.session_state if str(k).startswith("f_")]:
    st.session_state[_name] = st.session_state[_name]
init_filters()
st.html(CSS)
st.logo(str(Path(__file__).with_name("logo.svg")), size="large",
        icon_image=str(Path(__file__).with_name("logo-icon.svg")))
TODAY_PAGE =st.Page(page_today, title="Bugün", url_path="bugun", default=True, icon=":material/today:")
ALL_PAGE = st.Page(page_all, title="Tüm ilanlar", url_path="ilanlar", icon=":material/work:")
DETAIL_PAGE = st.Page(page_detail, title="İlan detayı", url_path="ilan", icon=":material/description:")
APPLY_PAGE = st.Page(page_apply, title="Başvuru", url_path="basvuru", icon=":material/send:")
PROFILE_PAGE = st.Page(page_profile, title="Profil", url_path="profil", icon=":material/person:")
st.navigation(
    {
        "İlanlar": [TODAY_PAGE, ALL_PAGE, DETAIL_PAGE, APPLY_PAGE],
        "Takip": [
            st.Page(page_exams, title="Sınavlı alımlar", url_path="sinavli-alimlar", icon=":material/assignment:"),
            st.Page(page_review, title="Gözden geçir", url_path="gozden-gecir", icon=":material/rule:"),
            st.Page(page_companies, title="Şirketler", url_path="sirketler", icon=":material/apartment:"),
            st.Page(page_saved, title="Kaydedilmiş aramalar", url_path="aramalar", icon=":material/bookmark:"),
        ],
        "Sistem": [
            st.Page(page_reports, title="Raporlar", url_path="raporlar", icon=":material/insights:"),
            st.Page(page_sources, title="Kaynak sağlığı", url_path="kaynak-sagligi", icon=":material/monitor_heart:"),
            PROFILE_PAGE,
        ],
    },
    expanded=True,
).run()
