import os
import subprocess
import sys
from datetime import timedelta

import streamlit as st
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobwatch.config import PROJECT_ROOT, get_settings
from jobwatch.core.clock import now
from jobwatch.db.engine import get_engine
from jobwatch.db.models import (
    Classification,
    CrawlError,
    CrawlRun,
    JobPosting,
    Source,
    SourceHealthDaily,
)
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.ui.common import open_run

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def runner_command(*args: str) -> list[str]:
    return [sys.executable, "-m", "jobwatch", *args]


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
            if result.returncode == 0:
                st.success(f"probe {key}: çıkış kodu {result.returncode}")
            else:
                st.error(f"probe {key}: çıkış kodu {result.returncode}")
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
            .where(Classification.is_current.is_(True), JobPosting.status != "closed", JobPosting.scope == "watch")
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
