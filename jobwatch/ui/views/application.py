import html
import json
import shutil
import subprocess
from urllib.parse import urlparse

import anthropic
import streamlit as st
from sqlalchemy.orm import Session

from jobwatch.apply import (
    BROWSER_PROFILE_DIR,
    STATUSES,
    draft_application,
    draft_with_claude_code,
    load_accounts,
    load_application,
    load_profile,
    portal_of,
    save_application,
    set_status,
)
from jobwatch.config import PROJECT_ROOT, get_settings
from jobwatch.core.clock import now
from jobwatch.db.engine import get_engine
from jobwatch.db.models import Company, JobPosting
from jobwatch.ui.common import PAGES, page_head


def apply_steps(status: str, linkedin: bool) -> str:
    steps = [("1 · Taslak", "ön yazı + form cevapları"),
             ("2 · Form", "LinkedIn'de siz başvurursunuz" if linkedin else "Claude portalda doldurur"),
             ("3 · Onay", "gönder · Başvurdum")]
    current = STATUSES.index(status)
    html_steps = ""
    for i, (title, sub) in enumerate(steps):
        if i < current:
            html_steps += f"<div class='jw-step done'><b>✓ {title}</b>{sub}</div>"
        elif i == current:
            html_steps += f"<div class='jw-step on'><b>{title}</b>{sub}</div>"
        else:
            html_steps += f"<div class='jw-step '><b>{title}</b>{sub}</div>"
    return f"<div class='jw-steps'>{html_steps}</div>"


def make_draft(posting: JobPosting, company_name: str, portal: str) -> None:
    key = get_settings().anthropic_api_key
    args = (posting.title, company_name, posting.description or "", load_profile(), st.session_state.f_known)
    try:
        with st.spinner("Claude taslağı yazıyor, bir dakika kadar sürebilir…"):
            if key:
                draft = draft_application(anthropic.Anthropic(api_key=key), *args)
            else:
                draft = draft_with_claude_code(*args)
    except (anthropic.APIError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        st.error(f"Taslak alınamadı: {exc}")
        return
    save_application({
        "posting_id": posting.id, "title": posting.title, "company": company_name,
        "url": posting.apply_url or posting.url, "portal": portal, "status": "draft", "draft": draft,
        "created_at": now().isoformat(timespec="seconds"),
    })
    for name in [k for k in st.session_state if str(k).startswith(f"ap-{posting.id}-")]:
        del st.session_state[name]
    st.rerun()


def start_claude(posting_id: int) -> None:
    exe = shutil.which("claude")
    if exe is None:
        st.session_state.claude_error = "Claude Code bulunamadı: claude komutu kurulu değil ya da PATH'te yok."
        return
    browser = {"command": "cmd", "args": ["/c", "npx", "-y", "chrome-devtools-mcp@1.9.0", "--userDataDir",
                                          str(BROWSER_PROFILE_DIR), "--no-usage-statistics", "--no-performance-crux"]}
    mcp_config = json.dumps({"mcpServers": {"basvuru-tarayici": browser}})
    try:
        subprocess.Popen([exe, f"/basvur {posting_id}", "--permission-mode", "auto", "--mcp-config", mcp_config,
                          "--strict-mcp-config"], cwd=PROJECT_ROOT,
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    except OSError as exc:
        st.session_state.claude_error = f"Claude Code açılamadı: {exc}"
        return
    st.session_state.claude_started = posting_id


def page_apply() -> None:
    st.page_link(PAGES["all"], label="Listeye dön", icon=":material/arrow_back:")
    raw_id = st.query_params.get("id", "")
    if not raw_id.isdigit():
        page_head("Başvuru", "İlan kartındaki ya da ilan detayındaki Başvur düğmesiyle gelin.")
        return
    posting_id = int(raw_id)
    with Session(get_engine()) as session:
        posting = session.get(JobPosting, posting_id)
        company = session.get(Company, posting.company_id) if posting and posting.company_id else None
        session.expunge_all()
    if posting is None:
        st.error(f"#{posting_id} bulunamadı")
        return
    company_name = company.name if company else (posting.company_name or "")
    url = posting.apply_url or posting.url
    portal = portal_of(url)
    linkedin = portal == "LinkedIn"
    application = load_application(posting_id)
    if application:
        status = application["status"]
    elif posting.user_mark == "applied":
        status = "submitted"
    else:
        status = "draft"
    e = html.escape
    st.html(f"<div class='jw-top'><span class='jw-co'>{e(company_name)} · {e(portal)}</span></div>"
            f"<div class='jw-head'><div class='jw-h1'>{e(posting.title)}</div></div>" + apply_steps(status, linkedin))
    l1, l2, _ = st.columns([1, 1, 3], vertical_alignment="center")
    l1.link_button("İlana git", url, icon=":material/open_in_new:", use_container_width=True)
    with l2:
        st.page_link(PAGES["detail"], label="İlan detayı", icon=":material/description:", query_params={"id": raw_id})
    profile = load_profile()
    if not (profile.get("first_name") and profile.get("email")):
        st.warning("Profil eksik: taslak ve form için önce Profil sayfasında ad ve e-postayı doldurun.")
        st.page_link(PAGES["profile"], label="Profile git", icon=":material/person:")

    if application is None:
        if status == "submitted":
            st.success("Bu ilan Başvurdum olarak işaretli.")
            return
        st.write("Claude ilan metnini ve profilinizi (CV dahil) okuyup Türkçe ve İngilizce ön yazı ile sık sorulan "
                 "form sorularının cevap taslaklarını hazırlar. Taslağı burada düzenleyip onaylarsınız.")
        st.caption("API anahtarı yoksa taslağı bu bilgisayardaki Claude Code (claude -p) Claude hesabınızla yazar.")
        if st.button("Taslak hazırla", type="primary", icon=":material/edit_note:"):
            make_draft(posting, company_name, portal)
        return

    draft = application["draft"]
    key = f"ap-{posting_id}-"
    tr, en, qa = st.tabs(["Ön yazı (TR)", "Cover letter (EN)", "Form cevapları"])
    tr.text_area("Ön yazı (TR)", draft["cover_letter_tr"], height=340, key=key + "tr", label_visibility="collapsed")
    en.text_area("Cover letter (EN)", draft["cover_letter_en"], height=340, key=key + "en",
                 label_visibility="collapsed")
    for i, item in enumerate(draft["answers"]):
        qa.text_area(item["question"], item["answer"], height=90, key=f"{key}a{i}")
    c1, c2, c3, _ = st.columns([1, 1, 1.4, 1.6])
    if c1.button("Yeniden üret", icon=":material/refresh:", use_container_width=True,
                 disabled=status in ("filled", "submitted")):
        make_draft(posting, company_name, portal)
    save = c2.button("Kaydet", use_container_width=True)
    approve = c3.button("Taslağı onayla" if status == "draft" else "Onaylandı", type="primary",
                        use_container_width=True, disabled=status != "draft")
    if save or approve:
        draft["cover_letter_tr"] = st.session_state[key + "tr"]
        draft["cover_letter_en"] = st.session_state[key + "en"]
        for i, item in enumerate(draft["answers"]):
            item["answer"] = st.session_state[f"{key}a{i}"]
        if approve:
            application["status"] = "approved"
            application["approved_at"] = now().isoformat(timespec="seconds")
        save_application(application)
        if approve and not linkedin:
            start_claude(posting_id)
        st.rerun()
    if status == "draft":
        st.caption("Taslağı onaylayınca Claude yeni bir pencerede açılır ve formu kendisi doldurmaya başlar.")
        return

    st.divider()
    note = f" Not: {application['note']}" if application.get("note") else ""
    if status == "submitted":
        st.success(f"Başvuru gönderildi, ilan Başvurdum olarak işaretli.{note}")
        return
    if linkedin:
        st.markdown("#### 2 · LinkedIn'de başvuru")
        st.write("LinkedIn'de form ve tıklama otomasyonu yok. Ön yazıyı kopyalayıp LinkedIn'de kendiniz başvurun, "
                 "sonra Başvurdum'a basın.")
        t1, t2 = st.tabs(["TR", "EN"])
        t1.code(draft["cover_letter_tr"], language=None, wrap_lines=True)
        t2.code(draft["cover_letter_en"], language=None, wrap_lines=True)
    else:
        st.markdown("#### 2 · Formu Claude doldurur")
        if "claude_error" in st.session_state:
            st.error(st.session_state.pop("claude_error"))
        elif st.session_state.get("claude_started") == posting_id and status == "approved":
            st.info("Claude yeni bir pencerede açıldı ve formu dolduruyor. Gönder'den önce o pencerede onayınızı "
                    "soracak.")
        if status == "approved" and st.button("Claude'u yeniden aç", icon=":material/smart_toy:"):
            start_claude(posting_id)
            st.rerun()
        st.caption("Claude portalı kendi tarayıcısında açar, formu profilinizle ve bu taslakla doldurur, CV'yi yükler. "
                   "Şifreyi, doğrulama kodunu ve CAPTCHA'yı siz girersiniz; hesap açmadan önce sorar. Dolu formun "
                   "ekran görüntüsünü gösterir ve Gönder'e yalnız siz açıkça onay verince basar.")
        host = urlparse(url).netloc.lower()
        account = load_accounts().get(host)
        if account is None:
            st.caption(f"{host} için kayıtlı hesap bilgisi yok; Claude ilk başvuruda hesabınız olup olmadığını sorar.")
        elif account["status"] == "var":
            last_login = account.get("last_login", "-").replace("T", " ")
            st.caption(f"{host} hesabı var · {account.get('email', '-')} · son giriş {last_login}")
        else:
            st.caption(f"{host} hesabı yok; Claude açmadan önce sorar.")
        st.caption("Şifreleri Claude'un açtığı tarayıcıya ya da bir şifre yöneticisine kaydedin; her portalda yalnız "
                   "ilk seferde uğraşırsınız.")
        if status == "filled":
            st.info(f"Form dolduruldu, gönderim Claude sohbetinde onayınızı bekliyor.{note}")
    if st.button("Başvurdum" if linkedin else "Kendim başvurdum", icon=":material/check:"):
        with Session(get_engine()) as session:
            set_status(session, posting_id, "submitted")
        st.rerun()
