import html
from datetime import timedelta

import streamlit as st
from sqlalchemy.orm import Session

from jobwatch.db.engine import get_engine
from jobwatch.core.clock import now
from jobwatch.market import market_summary
from jobwatch.market_crawl import (
    FRESH_FOR,
    SOURCES,
    UNSUPPORTED,
    Outcome,
    available_sources,
    is_fresh,
    last_scans,
    scan_market,
)
from jobwatch.ui.common import SENIORITY_LABEL, ago, long_date, stat_tiles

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


def _outcome_line(outcomes) -> str:
    parts = []
    for o in outcomes:
        if o.status == "skipped":
            parts.append(f"{o.label}: atlandı ({o.note})")
        elif o.status == "error" and not o.found:
            parts.append(f"{o.label}: taranamadı ({o.note})")
        else:
            extra = f"; {o.note}" if o.note else ""
            parts.append(f"{o.label}: {o.scanned} sonuçtan {o.found} tanesi sorguyla eşleşti ({o.new} yeni{extra})")
    return " · ".join(parts)


def scan_panel(query: str) -> None:
    """Geniş kaynaklarda istek üzerine tarama; aynı sorgu + kaynak 6 saatte bir."""
    query = " ".join(query.split())
    if len(query) < 2:
        return
    with Session(get_engine()) as session:
        scans = last_scans(session, query)
    current = now()
    due = [s for s in available_sources() if not is_fresh(scans.get(s.name), current)]
    auto = not scans and st.session_state.get("m_scanned") != query
    c1, c2 = st.columns([4, 1], vertical_alignment="center")
    if scans:
        latest = max(r.scanned_at for r in scans.values())
        next_at = min(r.scanned_at for r in scans.values()) + FRESH_FOR
        wait = "" if due else f" · yeniden tarama {max(1, int((next_at - current).total_seconds() // 3600))} saat sonra"
        c1.caption(f"Son tarama: {ago(latest)}{wait}")
    else:
        c1.caption("Bu sorgu geniş kaynaklarda henüz taranmadı.")
    clicked = c2.button("Şimdi tara", icon=":material/travel_explore:", disabled=not due, width="stretch",
                        help="Aynı sorgu aynı kaynakta 6 saat dolmadan yeniden taranmaz.")
    if clicked or auto:
        st.session_state["m_scanned"] = query
        labels = ", ".join(s.label for s in due)
        with st.spinner(f"{labels} taranıyor… (kaynak başına en çok 3 sayfa / 60 ilan)"):
            try:
                st.session_state["m_outcomes"] = (query, scan_market(query))
            except Exception as exc:  # tarama hatası sayfayı düşürmesin
                st.session_state["m_outcomes"] = None
                st.warning(f"Tarama yapılamadı: {type(exc).__name__}")
            else:
                st.rerun()
    shown = st.session_state.get("m_outcomes")
    if shown and shown[0] == query:
        st.caption(_outcome_line(shown[1]))
    elif scans:
        outs = [Outcome(s.name, s.label, scans[s.name].status, scans[s.name].result_count, scans[s.name].new_count,
                        scans[s.name].note, scans[s.name].scanned_at, scans[s.name].scanned_count)
                for s in SOURCES if s.name in scans]
        usable = {s.name for s in available_sources()}
        outs += [Outcome(s.name, s.label, "skipped", note="API anahtarı yok") for s in SOURCES if s.name not in usable]
        outs += [Outcome(n, label, "skipped", note=why) for n, (label, why) in UNSUPPORTED.items()]
        st.caption(_outcome_line(outs))


def page_market() -> None:
    tip = ("Kayıtlı ilanlardan hesaplanır, yeni tarama yapmaz. Tarih olarak ilanın yayın tarihi, "
           "yoksa ilk görüldüğü tarih kullanılır. Önceki dönem, aynı uzunluktaki bir önceki aralıktır. "
           "Arama yapınca Kariyer.net, LinkedIn ve (anahtar varsa) Jooble o kelimeyle taranır; "
           "bu ilanlar Bugün ve Tüm ilanlar listelerine girmez.")
    st.html(f"<div class='jw-bar'><span class='jw-h1'>Piyasa analizi</span>"
            f"<span class='jw-i' title='{html.escape(tip, quote=True)}'>info</span></div>")
    c1, c2 = st.columns([3, 2])
    query = c1.text_input("Arama", key="m_query", placeholder="Örn. .NET, Python, React (boş: tüm ilanlar)")
    choice = c2.segmented_control("Süre", list(WINDOWS), default="Son 1 ay", key="m_window") or "Son 1 ay"

    scan_panel(query)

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
                hide_index=True, width="stretch")
        else:
            st.caption("Etiket bulunamadı.")
        st.subheader("Kıdem")
        st.dataframe([{"Kıdem": SENIORITY_LABEL.get(k, k), "İlan": n, "Oran": _pct(n, s.count)}
                      for k, n in s.seniority], hide_index=True, width="stretch")
    with right:
        st.subheader("En sık başlıklar")
        st.dataframe([{"Başlık": t, "İlan": n} for t, n in s.titles], hide_index=True, width="stretch")
        st.subheader("Şehir")
        st.dataframe([{"Şehir": c.title(), "İlan": n, "Oran": _pct(n, s.count)} for c, n in s.cities],
                     hide_index=True, width="stretch")
        st.subheader("Çalışma şekli")
        st.dataframe([{"Şekil": WORKPLACE_LABEL[k], "İlan": n, "Oran": _pct(n, s.count)}
                      for k, n in s.workplace.items()], hide_index=True, width="stretch")
