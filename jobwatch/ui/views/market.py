import html
from datetime import timedelta

import streamlit as st
from sqlalchemy.orm import Session

from jobwatch.db.engine import get_engine
from jobwatch.market import market_summary
from jobwatch.ui.common import SENIORITY_LABEL, long_date, stat_tiles

WINDOWS = {"Son 24 saat": timedelta(days=1), "Son 1 hafta": timedelta(weeks=1),
           "Son 1 ay": timedelta(days=30), "Son 6 ay": timedelta(days=182)}
WORKPLACE_LABEL = {"remote": "Uzaktan", "hybrid": "Hibrit", "onsite": "Ofiste", "unknown": "Belirtilmemiş"}


def _delta(cur: int, prev: int) -> str:
    if cur > prev:
        return f"{cur} <small>↑{cur - prev}</small>"
    if cur < prev:
        return f"{cur} <small>↓{prev - cur}</small>"
    return str(cur)


def _pct(n: int, total: int) -> str:
    return f"%{round(100 * n / total)}" if total else "–"


def page_market() -> None:
    tip = ("Kayıtlı ilanlardan hesaplanır, yeni tarama yapmaz. Tarih olarak ilanın yayın tarihi, "
           "yoksa ilk görüldüğü tarih kullanılır. Önceki dönem, aynı uzunluktaki bir önceki aralıktır.")
    st.html(f"<div class='jw-bar'><span class='jw-h1'>Piyasa analizi</span>"
            f"<span class='jw-i' title='{html.escape(tip, quote=True)}'>info</span></div>")
    c1, c2 = st.columns([3, 2])
    query = c1.text_input("Arama", key="m_query", placeholder="Örn. .NET, Python, React (boş: tüm ilanlar)")
    choice = c2.segmented_control("Süre", list(WINDOWS), default="Son 1 ay", key="m_window") or "Son 1 ay"

    with Session(get_engine()) as session:
        s = market_summary(session, query, WINDOWS[choice])

    if s.data_short:
        since = long_date(s.oldest, with_time=False) if s.oldest else "–"
        st.caption(f"Veri bu kadar geriye gitmiyor: eşleşen en eski ilan {since}. "
                   "Karşılaştırma bu yüzden eksik kalabilir.")

    stat_tiles([
        ("ilan (önceki döneme göre)", _delta(s.count, s.prev_count), "g"),
        ("önceki dönem", s.prev_count, ""),
        ("uzaktan", s.workplace["remote"], ""),
        ("hibrit", s.workplace["hybrid"], ""),
        ("ofiste", s.workplace["onsite"], ""),
    ])
    st.caption(f"{s.count} ilandan {s.salary_count} tanesinde maaş yazıyor.")

    if not s.count:
        st.info("Bu süre içinde eşleşen ilan yok.")
        return

    left, right = st.columns(2)
    with left:
        st.subheader("Birlikte istenen teknolojiler")
        if s.tags:
            st.dataframe(
                [{"Teknoloji": t.tag, "İlan": t.count, "Oran": f"%{t.pct:g}",
                  "Önceki dönem": f"{t.prev_count} (%{t.prev_pct:g})"} for t in s.tags],
                hide_index=True, use_container_width=True)
        else:
            st.caption("Etiket bulunamadı.")
        st.subheader("Kıdem")
        st.dataframe([{"Kıdem": SENIORITY_LABEL.get(k, k), "İlan": n, "Oran": _pct(n, s.count)}
                      for k, n in s.seniority], hide_index=True, use_container_width=True)
    with right:
        st.subheader("En sık başlıklar")
        st.dataframe([{"Başlık": t, "İlan": n} for t, n in s.titles], hide_index=True, use_container_width=True)
        st.subheader("Şehir")
        st.dataframe([{"Şehir": c.title(), "İlan": n, "Oran": _pct(n, s.count)} for c, n in s.cities],
                     hide_index=True, use_container_width=True)
        st.subheader("Çalışma şekli")
        st.dataframe([{"Şekil": WORKPLACE_LABEL[k], "İlan": n, "Oran": _pct(n, s.count)}
                      for k, n in s.workplace.items()], hide_index=True, use_container_width=True)
