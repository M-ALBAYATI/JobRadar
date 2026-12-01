import json
from datetime import timedelta

import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session
from streamlit_shortcuts import shortcut_button

from jobwatch.core.clock import now
from jobwatch.db.engine import get_engine
from jobwatch.db.models import Classification, Company, JobPosting
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.ui.common import RING_LABEL, save_manual_label


def review_queue(session: Session, accept: float, review: float) -> list[int]:
    return list(session.scalars(
        select(JobPosting.id)
        .join(Classification, (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True))
        .where(
            Classification.review_status == "pending",
            Classification.confidence >= review,
            Classification.confidence < accept,
            JobPosting.status != "closed",
            JobPosting.scope == "watch",
        )
        .order_by(JobPosting.first_seen_at.desc())
    ))


def page_review() -> None:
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
