import html
import json
import subprocess

import anthropic
import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.apply import load_profile, summarize_posting, summarize_with_claude_code
from jobwatch.config import get_settings
from jobwatch.core.clock import now
from jobwatch.db.engine import get_engine
from jobwatch.db.models import (
    Classification,
    Company,
    JobChange,
    JobPosting,
    JobPostingSource,
    Source,
)
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.pipeline.dedup import repost_info
from jobwatch.ui.common import (
    MARK_LABEL,
    PAGES,
    RING_LABEL,
    STATUS_LABEL,
    ago,
    long_date,
    save_manual_label,
    set_mark,
)

CHANGE_LABEL = {"created": "İlk görüldü", "updated": "Güncellendi", "closed": "Kaldırıldı", "reopened": "Yeniden açıldı",
                "merged": "Birleştirildi", "split": "Ayrıldı"}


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


def save_ai_summary(posting_id: int, summary: str | None) -> None:
    with Session(get_engine()) as session:
        session.get(JobPosting, posting_id).ai_summary = summary
        session.commit()


def split_posting(posting_id: int) -> None:
    with Session(get_engine()) as session:
        posting = session.get(JobPosting, posting_id)
        diff = json.dumps({"was_candidate_of": posting.duplicate_candidate_of_id})
        posting.duplicate_candidate_of_id = None
        session.add(JobChange(job_posting_id=posting_id, change_type="split", field_diffs_json=diff, occurred_at=now()))
        session.commit()


def page_detail() -> None:
    st.page_link(PAGES["all"], label="Listeye dön", icon=":material/arrow_back:")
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
    if st.button("Başvur", type="primary"):
        st.switch_page(PAGES["apply"], query_params={"id": str(posting_id)})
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
        summary = posting.ai_summary
        key = get_settings().anthropic_api_key
        if summary is None and posting.description and (key or st.button("Özet çıkar", icon=":material/summarize:")):
            args = (posting.title, company.name if company else (posting.company_name or ""), posting.description,
                    load_profile(), st.session_state.f_known)
            try:
                with st.spinner("Claude ilanı özetliyor…"):
                    if key:
                        summary = summarize_posting(anthropic.Anthropic(api_key=key), *args)
                    else:
                        summary = summarize_with_claude_code(*args)
                save_ai_summary(posting_id, summary)
                st.rerun()
            except (anthropic.APIError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
                st.caption(f"Özet alınamadı: {exc}")
        if summary:
            st.markdown("#### Özet")
            st.markdown(summary)
            if st.button("Özeti yenile", icon=":material/refresh:"):
                save_ai_summary(posting_id, None)
                st.rerun()
            with st.expander("Tam metin"):
                st.write(posting.description)
        else:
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
