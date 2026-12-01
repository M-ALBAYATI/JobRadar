import json
import re
import statistics
from datetime import timedelta
from urllib.parse import quote

import streamlit as st
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from jobwatch.config import PROJECT_ROOT
from jobwatch.core.clock import now
from jobwatch.core.text import fold
from jobwatch.db.engine import get_engine
from jobwatch.db.models import Classification, Company, JobPosting, Source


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
            .where(JobPosting.company_id.is_not(None), JobPosting.scope == "watch")
        ).all()
        unlisted = session.execute(
            select(JobPosting.company_name, func.count(), func.max(JobPosting.first_seen_at))
            .where(JobPosting.company_id.is_(None), JobPosting.company_name.is_not(None), JobPosting.scope == "watch")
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
