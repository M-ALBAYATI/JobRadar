import html

import streamlit as st

from jobwatch.apply import CV_DIR, PROFILE_FIELDS, load_profile, save_cv, save_profile
from jobwatch.ui.common import icon, page_head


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
                if upload is not None:
                    values[key] = save_cv(upload.name, upload.getvalue(), profile.get(key, ""))
                else:
                    values[key] = profile.get(key, "")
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
        if path and path.is_file():
            cv_html += (f"<div class='jw-file'>{icon('description')}{PROFILE_FIELDS[key]}: <b>{e(path.name)}</b> · "
                        f"{path.stat().st_size // 1024} KB</div>")
        else:
            cv_html += f"<div class='jw-side-s'>{PROFILE_FIELDS[key]}: yüklenmedi</div>"
    right.html(
        f"<div class='jw-side'><div class='jw-side-t'>Profil doluluğu</div>"
        f"<div class='jw-meter'><i style='width:{100 * done // len(PROFILE_FIELDS)}%'></i></div>"
        f"<div class='jw-side-s'>{done} / {len(PROFILE_FIELDS)} alan"
        + (f" · eksik: {e(', '.join(missing))}" if missing else "") + "</div>"
        f"<div class='jw-side-h'>Bildiğim teknolojiler</div><div class='jw-tech'>{chips}</div>"
        "<div class='jw-side-s'>Bugün ve Tüm ilanlar sayfasının yan çubuğundaki seçimden gelir.</div>"
        f"<div class='jw-side-h'>CV</div>{cv_html}</div>"
    )
