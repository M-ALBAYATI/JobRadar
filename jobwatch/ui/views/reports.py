import streamlit as st
from sqlalchemy.orm import Session

from jobwatch.db.engine import get_engine
from jobwatch.report import (
    build_report,
    company_report,
    distribution_report,
    lifetime_report,
    load_software,
    save_report,
    tech_report,
)


def page_reports() -> None:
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
