import html
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta

import streamlit as st
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobwatch.apply import load_profile
from jobwatch.config import PROJECT_ROOT, get_settings
from jobwatch.core.clock import now
from jobwatch.core.text import fold
from jobwatch.db.engine import get_engine
from jobwatch.db.fts import search as fts_search
from jobwatch.db.models import (
    Classification,
    Company,
    CrawlRun,
    JobChange,
    JobPosting,
    JobPostingSource,
    Source,
)
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.pipeline.dedup import repost_info
from jobwatch.pipeline.profile import (
    PART_LABEL,
    fit_score,
    fits_fullstack,
    is_ai,
    knows_main,
    stack_label,
    stack_parts,
    tech_hits,
)
from jobwatch.ui.common import (
    CATEGORY_LABEL,
    MARK_LABEL,
    MONTHS,
    PAGES,
    RING_LABEL,
    SENIORITY_LABEL,
    STATUS_LABEL,
    ago,
    icon,
    long_date,
    open_run,
    set_mark,
)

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
WORKPLACE_LABEL = {"remote": "Uzaktan", "hybrid": "Hibrit", "onsite": "Ofis"}
EXPERIENCE_RE = re.compile(r"(?<!\d)(\d{1,2})(?:\s*(?:-|ila|to)?\s*(\d{1,2}))?\s*\+?\s*(?:years?|yil)\b")
EXPERIENCE_WORD_RE = re.compile(r"deneyim|tecrube|experience")
CITY_LABEL = {"istanbul": "İstanbul", "izmir": "İzmir", "canakkale": "Çanakkale", "bodrum mugla": "Bodrum, Muğla",
              "mugla": "Muğla", "eskisehir": "Eskişehir", "sanliurfa": "Şanlıurfa", "diyarbakir": "Diyarbakır",
              "remote": "Uzaktan", "": "Belirtilmemiş"}
SORT_LABEL = {"fit": "Bildiklerim önce", "posted": "Yayın tarihi", "seen": "İlk görülme"}
DAYS_LABEL = {3: "Son 3 gün", 7: "Son 1 hafta", 10: "Son 10 gün", 14: "Son 2 hafta", 30: "Son 1 ay"}
PAGE_SIZE = 20
PREFS_PATH = PROJECT_ROOT / "data" / "preferences.json"
FILTER_DEFAULTS = {
    "f_query": "", "f_cities": [], "f_sectors": [], "f_rings": ["core"], "f_fullstack": False, "f_companies": [],
    "f_categories": [], "f_seniority": [], "f_parts": [], "f_status": ["new", "active", "suspected"],
    "f_sources": [], "f_since": None, "f_remote": False, "f_salary": False, "f_young": False, "f_hidden": False,
    "f_fit": False, "f_ai": False, "f_norepost": False, "f_days": None, "f_view": "Liste",
}
SITE_LABEL = {"linkedin_guest": "LinkedIn", "kariyernet_search": "Kariyer.net", "secretcv": "SecretCV",
              "jooble": "Jooble", "youthall": "Youthall", "techcareer": "Techcareer"}
SITE_MARK = {"LinkedIn": ("in", "#0A66C2"), "Kariyer.net": ("k", "#8E2C8F"), "SecretCV": ("S", "#E5442E"),
             "Jooble": ("J", "#2B73E3"), "Youthall": ("Y", "#6A3DE8"), "Techcareer": ("t", "#12A88B")}
COLUMN_CONFIG = {
    "id": None,
    "İlan": st.column_config.TextColumn(width=300),
    "Şirket": st.column_config.TextColumn(width=140),
    "Yer": st.column_config.TextColumn(width=125),
    "Alan": st.column_config.TextColumn(width=125),
    "Kıdem": st.column_config.TextColumn(width=70),
    "Yapay zeka": st.column_config.CheckboxColumn(width=80),
    "Yayın": st.column_config.DatetimeColumn(format="DD.MM.YYYY", width=88),
    "Aç": st.column_config.LinkColumn("", display_text=":material/open_in_new:", width=40, help="İlan detayı"),
}


def posting_rows(session: Session, where=None):
    stmt = (
        select(JobPosting, Company.name, Classification)
        .join(Company, JobPosting.company_id == Company.id, isouter=True)
        .join(
            Classification,
            (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True),
            isouter=True,
        )
        .where(JobPosting.scope == "watch")
        .order_by(JobPosting.first_seen_at.desc())
    )
    if where is not None:
        stmt = stmt.where(where)
    return session.execute(stmt).all()


def load_prefs() -> dict:
    try:
        return json.loads(PREFS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_pref(name: str) -> None:
    prefs = load_prefs()
    prefs[name] = st.session_state[f"f_{name}"]
    PREFS_PATH.write_text(json.dumps(prefs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def filter_defaults() -> dict:
    return {**FILTER_DEFAULTS, "f_cities": [fold(load_profile().get("city") or "İstanbul")]}


def init_filters() -> None:
    prefs = load_prefs()
    for name, value in filter_defaults().items():
        value = prefs.get(name[2:], value)
        st.session_state.setdefault(name, list(value) if isinstance(value, list) else value)
    if isinstance(st.session_state.f_since, str):
        st.session_state.f_since = date.fromisoformat(st.session_state.f_since)
    st.session_state.setdefault("f_known", prefs.get("known", [".NET"]))
    st.session_state.setdefault("f_sort", prefs.get("sort", "fit"))


def save_filters() -> None:
    prefs = load_prefs()
    old = dict(prefs)
    for name in FILTER_DEFAULTS:
        value = st.session_state.get(name)
        prefs[name[2:]] = value.isoformat() if isinstance(value, date) else value
    if prefs != old:
        PREFS_PATH.write_text(json.dumps(prefs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def clear_filters() -> None:
    for name, value in filter_defaults().items():
        if name != "f_view":
            st.session_state[name] = list(value) if isinstance(value, list) else value


def place(posting: JobPosting) -> str:
    city = (posting.city or "").split(",")[0].split("(")[0].strip()
    return " · ".join(x for x in [city, WORKPLACE_LABEL.get(posting.workplace_type, "")] if x)


def city_label(code: str) -> str:
    return CITY_LABEL.get(code) or code.title()


def short_when(moment: datetime) -> str:
    days = (now().date() - moment.date()).days
    if days == 0:
        day = "bugün"
    elif days == 1:
        day = "dün"
    else:
        day = f"{moment.day} {MONTHS[moment.month - 1]}"
    return f"{day} {moment:%H:%M}"


def md_escape(text: str) -> str:
    return re.sub(r"([\\`*_\[\]<>#|~])", r"\\\1", text)


def list_options(session: Session) -> dict:
    open_cities = session.scalars(select(JobPosting.city_norm).where(JobPosting.status != "closed", JobPosting.scope == "watch"))
    companies = {c.id: c for c in session.scalars(select(Company))}
    sectors = {}
    for company in companies.values():
        parent = companies.get(company.parent_company_id)
        category = parent.category if company.category == "teknoloji_istiraki" and parent else company.category
        sectors[company.id] = SECTOR_OF_CATEGORY.get(category, "diger")
    open_companies = session.scalars(select(JobPosting.company_id).where(JobPosting.status != "closed", JobPosting.scope == "watch"))
    domains = {c["canonical_name"]: c.get("domain") for c in
               json.loads((PROJECT_ROOT / "data" / "companies.json").read_text(encoding="utf-8"))}
    core_tags = [json.loads(t or "[]") for t in session.scalars(
        select(JobPosting.tech_tags_json)
        .join(Classification, (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True))
        .where(JobPosting.status != "closed", Classification.ring == "core", JobPosting.scope == "watch"))]
    return {
        "core_tags": Counter(tag for tags in core_tags for tag in set(tags)),
        "core_total": len(core_tags),
        "sectors": sectors,
        "domains": {c.id: domains.get(c.canonical_name) for c in companies.values()},
        "sector_counts": Counter(sectors.get(c, "diger") for c in open_companies),
        "companies": sorted({n for n in session.scalars(select(JobPosting.company_name).where(JobPosting.scope == "watch").distinct()) if n}),
        "sources": {s.id: s.key for s in session.scalars(select(Source))},
        "categories": sorted(set(session.scalars(select(Classification.category).distinct())),
                             key=lambda c: CATEGORY_LABEL.get(c, c)),
        "cities": Counter(c or "" for c in open_cities),
    }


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
    open_count = session.scalar(select(func.count()).select_from(JobPosting).where(JobPosting.status != "closed", JobPosting.scope == "watch"))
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
    changed = {name for name, value in filter_defaults().items()
               if name != "f_view" and st.session_state.get(name) != value}
    place_n = len(changed & {"f_cities", "f_remote"})
    company_n = len(changed & {"f_sectors", "f_companies"})
    role_n = len(changed & {"f_rings", "f_categories", "f_seniority", "f_parts", "f_young"})
    other_n = len(changed & {"f_status", "f_sources", "f_since", "f_salary", "f_hidden"})
    count = len(changed)
    with st.sidebar:
        st.html(live)
        st.text_input("Ara", key="f_query", placeholder="java, react, veri ambarı...", icon=":material/search:",
                      label_visibility="collapsed")
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center",
                          key="jw-fhead"):
            st.html("<div class='jw-fhead'>Filtreler</div>", width="content")
            if count:
                st.button(f"Filtreleri sıfırla ({count})", on_click=clear_filters, icon=":material/filter_alt_off:",
                          type="tertiary")
        st.checkbox("Full stack'e uygun", key="f_fullstack",
                    help="Geliştirici / backend / frontend ilanları ve hem backend hem frontend teknolojisi isteyen "
                         "diğer yazılım ilanları (yalnız mobil olanlar hariç)")
        st.checkbox("Bana uygun", key="f_fit", help="Bildiğin ana teknolojilere uyan ilanlar (✓ Sana uygun)")
        st.checkbox("Yapay zeka", key="f_ai",
                    help="Başlığında AI, LLM, ML, GenAI, agentic, yapay zeka, veri bilimi gibi bir ifade geçen ya da "
                         "Veri bilimi / AI alanında olup LLM / ML isteyen ilanlar")
        st.checkbox("Tekrar yayınlananları gizle", key="f_norepost",
                    help="Aynı şirketin aynı başlık ve şehirle son 90 günde daha önce yayınladığı ya da kaldırıp yeniden "
                         "açtığı ilanlar (↻ rozetli olanlar)")
        st.pills("Yayın tarihi", list(DAYS_LABEL), key="f_days", format_func=lambda d: DAYS_LABEL[d],
                 label_visibility="collapsed")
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
                               format_func=lambda c: f"{city_label(c)} ({cities[c]})", placeholder="Tüm şehirler",
                               help="Uzaktan ilanlar her şehir seçiminde gösterilir")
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
            not f.f_cities or (posting.city_norm or "") in f.f_cities or posting.city_norm == "remote"
            or posting.workplace_type == "remote",
            not source_ids or posting.primary_source_id in source_ids,
            since is None or posting.first_seen_at >= since,
            not f.f_days or (posting.posted_at or posting.first_seen_at) >= now() - timedelta(days=f.f_days),
            not f.f_young or (cls is not None and cls.category == "young_talent"),
            not f.f_remote or posting.workplace_type in ("remote", "hybrid"),
            not f.f_salary or posting.salary_min is not None,
            not f.f_fullstack or fits_fullstack(cls, posting.tech_tags_json),
            not f.f_fit or knows_main(posting.tech_tags_json, f.f_known),
            not f.f_ai or is_ai(cls, posting.title_norm, posting.tech_tags_json),
            not f.f_norepost or not posting.repost_count,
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
            "Yapay zeka": is_ai(cls, posting.title_norm, posting.tech_tags_json),
            "Teknoloji": hits + [t for t in json.loads(posting.tech_tags_json or "[]") if t not in hits],
            "Yayın": posting.posted_at or posting.first_seen_at,
            "Aç": f"/ilan?id={posting.id}",
        })
    return table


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


def card_top(posting: JobPosting, company_name: str | None, sector: str, domain: str | None, places: list[str],
             fit: bool, ai: bool, earlier: list[datetime]) -> str:
    new = posting.first_seen_at >= now() - timedelta(hours=24) and not posting.repost_count
    name = company_name or posting.company_name or ""
    initials = "".join(w[0] for w in re.findall(r"\w+", name)[:2]).upper()
    logo = f"<span class='jw-logo'>{html.escape(initials)}"
    if domain:
        logo += f"<img src='https://www.google.com/s2/favicons?domain={domain}&sz=64' alt=''>"
    logo += "</span>"
    top = f"<div class='jw-top'>{logo}<span class='jw-co'>{html.escape(name)}</span><span class='jw-co-sub'>"
    if sector != "diger":
        top += f"<span class='jw-sec'>{SECTOR_LABEL[sector]}</span>"
    for label in places:
        if label in SITE_MARK:
            text, color = SITE_MARK[label]
            top += (f"<span class='jw-src' title='Bulunduğu yer'><b class='jw-site' style='background:{color}'>{text}</b>"
                    f"{label}</span>")
        elif domain:
            top += (f"<span class='jw-src' title='Şirketin kendi kariyer sitesi'><img class='jw-site' alt='' "
                    f"src='https://www.google.com/s2/favicons?domain={domain}&sz=64'>{label}</span>")
        else:
            top += f"<span class='jw-src' title='Şirketin kendi kariyer sitesi'>{icon('apartment')}{label}</span>"
    top += "</span><span class='jw-badges'>"
    if new:
        top += "<span class='jw-pill new'>Yeni</span>"
    if posting.repost_count:
        tip = ("Önceki yayın: " + ", ".join(long_date(m, False) for m in earlier)) if earlier else "Kaldırılıp yeniden açıldı"
        top += (f"<span class='jw-pill rep' title='{html.escape(tip)}'>↻ {posting.repost_count + 1}. kez yayında"
                "</span>")
    if fit:
        top += "<span class='jw-pill fit' title='Bildiğin ana teknolojilere uyuyor'>✓ Sana uygun</span>"
    if ai:
        top += "<span class='jw-pill ai'>Yapay zeka</span>"
    return top + "</span></div>"


def experience_need(text: str | None) -> str:
    for m in EXPERIENCE_RE.finditer(text or ""):
        low = int(m.group(1))
        high = int(m.group(2)) if m.group(2) else None
        if not 1 <= low <= 15 or (high is not None and not low < high <= 20):
            continue
        # "75 yıllık şirket" gibi sayılar deneyim sayılmasın: yakınında deneyim sözcüğü aranır.
        if not EXPERIENCE_WORD_RE.search(text[max(0, m.start() - 50):m.end() + 90]):
            continue
        return f"{low}-{high} yıl deneyim" if high else f"{low}+ yıl deneyim"
    return ""


def card_body(posting: JobPosting, cls: Classification | None, accept: float, hits: list[str]) -> tuple[str, str]:
    e = html.escape
    posted = posting.posted_at or posting.first_seen_at
    seen = f"İlk görüldü {long_date(posting.first_seen_at)} · son görüldü {long_date(posting.last_seen_at)}"
    when = "Yayın" if posting.posted_at else "İlk görüldü"
    date = (f"<span title='{e(when + ' ' + long_date(posted) + ' · ' + seen)}'>{icon('event')}"
            f"<b>{posted.day} {MONTHS[posted.month - 1][:3]} {posted.year}</b>"
            f"<span class='dim'> · {ago(posted)}</span></span>")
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
    need = experience_need(posting.description_norm)
    exp = f"<span class='jw-exp'>{icon('work_history')}{need}</span>" if need else ""
    meta = (f"<div class='jw-meta'><span>{icon('location_on')}{e(place(posting) or 'Yer belirtilmemiş')}</span>"
            f"{exp}{date}{deadline}</div>")
    return meta, f"<div class='jw-tech'>{pill_html}{''.join(chips)}</div>" if pills or chips else ""


def job_cards(rows, accept: float, key: str, known: list[str], reposts: dict, sectors: dict[int, str],
              domains: dict[int, str | None], places: dict[int, list[str]]) -> None:
    shown = st.session_state.get(f"{key}_shown", PAGE_SIZE)
    grid = st.session_state.f_view == "Kart"
    box = st.container(key=f"jw-{'kart' if grid else 'liste'}")
    cols = box.columns(3 if grid else 1, gap="small")
    for i, (posting, company_name, cls) in enumerate(rows[:shown]):
        if grid and i and i % 3 == 0:
            cols = box.columns(3, gap="small")
        hits = tech_hits(posting.tech_tags_json, known)
        fit = knows_main(posting.tech_tags_json, known)
        top = card_top(posting, company_name, sectors.get(posting.company_id, "diger"), domains.get(posting.company_id),
                       places.get(posting.id, []), fit, is_ai(cls, posting.title_norm, posting.tech_tags_json),
                       reposts.get(posting.id, (0, []))[1])
        meta, chips = card_body(posting, cls, accept, hits)
        with cols[i % len(cols)].container(border=True, key=f"{'fit' if fit else 'card'}-{key}-{posting.id}"):
            if grid:
                st.html(top)
                st.page_link(PAGES["detail"], label=md_escape(posting.title), query_params={"id": str(posting.id)})
                st.html(meta + chips)
                actions = st.container(horizontal=True, key=f"act-{key}-{posting.id}")
            else:
                left, mid, right = st.columns([5, 4, 2], gap="small", vertical_alignment="center")
                with left:
                    st.html(top)
                    st.page_link(PAGES["detail"], label=md_escape(posting.title), query_params={"id": str(posting.id)})
                    st.html(meta)
                if chips:
                    mid.html(chips)
                actions = right.container(horizontal=True, horizontal_alignment="right", key=f"act-{key}-{posting.id}")
            actions.link_button("İlana git" if grid else "", posting.url, icon=":material/open_in_new:",
                                help="İlana git")
            if actions.button("Başvur", key=f"{key}-apply-{posting.id}", help="Başvur"):
                st.switch_page(PAGES["apply"], query_params={"id": str(posting.id)})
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
    save_filters()
    known = st.session_state.f_known
    rows = sort_rows(apply_filters(rows, opts["sources"], opts["sectors"]), known)
    fit = sum(1 for r in rows if knows_main(r[0].tech_tags_json, known))
    ai = sum(1 for r in rows if is_ai(r[2], r[0].title_norm, r[0].tech_tags_json))
    if scope == "today":
        ids = {r[0].id for r in rows if not r[0].repost_count}
        title, tip = "Bugün", "Son 24 saatte yeni, güncellenen ya da yeniden açılan ilanlar"
        kpis = [
            ("yeni", len({pid for pid, t in changes if t in ("created", "reopened")} & ids), "a"),
            ("bildiklerine uyan", fit, "g"),
            ("full stack'e uygun", sum(1 for r in rows if fits_fullstack(r[2], r[0].tech_tags_json)), "b"),
            ("yapay zeka", ai, "ai"),
        ]
    else:
        title, tip = "Tüm ilanlar", "Filtrelere uyan bütün ilanlar"
        kpis = ([("ilan", len(rows), "")] + ([("bildiklerinle eşleşiyor", fit, "g")] if known else [])
                + [("yapay zeka", ai, "ai")])
    head = (f"<div class='jw-bar'><span class='jw-h1'>{title}</span><span class='jw-i' title='{tip}'>info</span>"
            + "".join(f"<span class='jw-k {tone}'><b>{value}</b>{label}</span>" for label, value, tone in kpis)
            + "</div>")
    job_list(rows, tx.accept, scope, known, reposts, opts["sectors"], opts["domains"], places, head)


def page_today() -> None:
    list_page("today")


def page_all() -> None:
    list_page("all")
