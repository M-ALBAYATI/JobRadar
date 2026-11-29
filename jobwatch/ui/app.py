import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from jobwatch.ui.common import PAGES
from jobwatch.ui.views.application import page_apply
from jobwatch.ui.views.companies import page_companies
from jobwatch.ui.views.detail import page_detail
from jobwatch.ui.views.exams import page_exams
from jobwatch.ui.views.listings import init_filters, page_all, page_today
from jobwatch.ui.views.market import page_market
from jobwatch.ui.views.profile import page_profile
from jobwatch.ui.views.reports import page_reports
from jobwatch.ui.views.review import page_review
from jobwatch.ui.views.saved_searches import page_saved
from jobwatch.ui.views.sources import page_sources

HERE = Path(__file__).parent

st.set_page_config(page_title="JobRadar", page_icon=str(HERE / "logo-icon.svg"), layout="wide")
# Streamlit sayfa değişince görünmeyen widget'ların anahtarlarını siler; yeniden atamak filtreleri korur.
for _name in [k for k in st.session_state if str(k).startswith("f_")]:
    st.session_state[_name] = st.session_state[_name]
init_filters()
st.html("<style>" + (HERE / "style.css").read_text(encoding="utf-8") + "</style>")
st.logo(str(HERE / "logo.svg"), size="large", icon_image=str(HERE / "logo-icon.svg"))
PAGES["today"] = st.Page(page_today, title="Bugün", url_path="bugun", default=True, icon=":material/today:")
PAGES["all"] = st.Page(page_all, title="Tüm ilanlar", url_path="ilanlar", icon=":material/work:")
PAGES["detail"] = st.Page(page_detail, title="İlan detayı", url_path="ilan", icon=":material/description:")
PAGES["apply"] = st.Page(page_apply, title="Başvuru", url_path="basvuru", icon=":material/send:")
PAGES["profile"] = st.Page(page_profile, title="Profil", url_path="profil", icon=":material/person:")
st.navigation(
    {
        "İlanlar": [PAGES["today"], PAGES["all"], PAGES["detail"], PAGES["apply"]],
        "Takip": [
            st.Page(page_exams, title="Sınavlı alımlar", url_path="sinavli-alimlar", icon=":material/assignment:"),
            st.Page(page_review, title="Gözden geçir", url_path="gozden-gecir", icon=":material/rule:"),
            st.Page(page_companies, title="Şirketler", url_path="sirketler", icon=":material/apartment:"),
            st.Page(page_saved, title="Kaydedilmiş aramalar", url_path="aramalar", icon=":material/bookmark:"),
            st.Page(page_market, title="Piyasa analizi", url_path="piyasa-analizi", icon=":material/query_stats:"),
        ],
        "Sistem": [
            st.Page(page_reports, title="Raporlar", url_path="raporlar", icon=":material/insights:"),
            st.Page(page_sources, title="Kaynak sağlığı", url_path="kaynak-sagligi", icon=":material/monitor_heart:"),
            PAGES["profile"],
        ],
    },
    expanded=True,
).run()
