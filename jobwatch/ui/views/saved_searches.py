import json

import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.core.clock import now
from jobwatch.db.engine import get_engine
from jobwatch.db.models import SavedSearch
from jobwatch.notify.saved_search import WINDOW, find_matches, send
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.ui.common import RING_LABEL


def page_saved() -> None:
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
                ok = False
                if items:
                    ok = send(search, items)
            message = f"{len(items)} ilan; gönderildi: {ok} (SMTP / Telegram ayarı boşsa gönderilmez)"
            if ok:
                st.success(message)
            else:
                st.warning(message)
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
            fields = {"query": query.strip(), "categories": categories, "rings": rings, "cities": cities,
                      "seniority": seniority, "tech": tech.strip()}
            data = {key: value for key, value in fields.items() if value}
            with Session(get_engine()) as session:
                session.add(SavedSearch(name=name.strip(), filter_json=json.dumps(data, ensure_ascii=False),
                                        channel=channel, frequency=frequency, is_default=False))
                session.commit()
            st.rerun()
