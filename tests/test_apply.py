import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from jobwatch import apply
from jobwatch.db.models import JobPosting


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(apply, "PROFILE_PATH", tmp_path / "profile.json")
    monkeypatch.setattr(apply, "CV_DIR", tmp_path / "cv")
    monkeypatch.setattr(apply, "APPLY_DIR", tmp_path / "applications")
    monkeypatch.setattr(apply, "ACCOUNTS_PATH", tmp_path / "portal_accounts.json")
    return tmp_path


class FakeMessages:
    def __init__(self, text: str, stop_reason: str = "end_turn"):
        self.text = text
        self.stop_reason = stop_reason
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(stop_reason=self.stop_reason, content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=self.text),
        ])


def fake_client(text: str, stop_reason: str = "end_turn"):
    return SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(text, stop_reason)))


def test_profile_and_cv_roundtrip(data_dir):
    assert apply.load_profile() == {}
    apply.save_profile({"first_name": "Ayşe", "city": "İstanbul"})
    assert apply.load_profile() == {"first_name": "Ayşe", "city": "İstanbul"}
    assert apply.save_cv("eski.pdf", b"%PDF-1") == "eski.pdf"
    assert apply.save_cv("yeni.pdf", b"%PDF-2", "eski.pdf") == "yeni.pdf"
    apply.save_cv("cv-en.pdf", b"%PDF-3")
    assert sorted(p.name for p in (data_dir / "cv").iterdir()) == ["cv-en.pdf", "yeni.pdf"]
    assert apply.cv_path({"cv_file_en": "cv-en.pdf"}).name == "cv-en.pdf"


def test_portal_accounts(data_dir):
    assert apply.load_accounts() == {}
    url = "https://garanti.wd3.myworkdayjobs.com/tr-TR/login"
    assert apply.save_account(url, "yok") == {"status": "yok"}
    account = apply.save_account(url, "var", "ayse@example.com", logged_in=True)
    assert account["email"] == "ayse@example.com" and account["last_login"]
    apply.save_account("https://garanti.wd3.myworkdayjobs.com/job/123", "var")
    accounts = apply.load_accounts()
    assert list(accounts) == ["garanti.wd3.myworkdayjobs.com"]
    assert accounts["garanti.wd3.myworkdayjobs.com"]["email"] == "ayse@example.com"
    with pytest.raises(ValueError):
        apply.save_account(url, "belki")


def test_portal_of():
    assert apply.portal_of("https://tr.linkedin.com/jobs/view/123") == "LinkedIn"
    assert apply.portal_of("https://ing.wd3.myworkdayjobs.com/ING/job/Istanbul/x") == "Workday"
    assert apply.portal_of("https://jobs.lever.co/iyzico/abc") == "Lever"
    assert apply.portal_of("https://architecht.hrpeak.com/ilan/1") == "HRPeak"
    assert apply.portal_of("https://www.ornek.com.tr/kariyer") == "ornek.com.tr"
    assert apply.portal_of(None) == "-"


def test_draft_sends_profile_cv_and_posting(data_dir):
    apply.save_cv("cv.pdf", b"%PDF-1.4 test")
    profile = {"first_name": "Ayşe", "last_name": "Yılmaz", "experience": "8 yıl .NET", "cv_file": "cv.pdf",
               "cv_file_en": "cv-en.pdf"}
    draft = {"cover_letter_tr": "Sayın İşe Alım Ekibi,", "cover_letter_en": "Dear Hiring Team,",
             "answers": [{"question": "Neden biz?", "answer": "Çünkü..."}]}
    client = fake_client(json.dumps(draft, ensure_ascii=False))
    assert apply.draft_application(client, "Senior .NET Developer", "ING", "C# ve Angular", profile, [".NET"]) == draft
    sent = client.beta.messages.kwargs
    assert sent["model"] == apply.MODEL
    assert sent["output_config"]["format"]["schema"] == apply.DRAFT_SCHEMA
    document, text = sent["messages"][0]["content"]
    assert document["type"] == "document" and document["source"]["media_type"] == "application/pdf"
    assert "Ayşe" in text["text"] and "8 yıl .NET" in text["text"] and "C# ve Angular" in text["text"]
    assert "cv.pdf" not in text["text"] and "cv-en.pdf" not in text["text"]


def test_draft_with_claude_code(data_dir, monkeypatch):
    apply.save_cv("cv.pdf", b"%PDF-1.4 test")
    draft = {"cover_letter_tr": "Sayın İşe Alım Ekibi,", "cover_letter_en": "Dear Hiring Team,", "answers": []}
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(stdout=json.dumps({"is_error": False, "structured_output": draft}), stderr="")

    monkeypatch.setattr(apply.shutil, "which", lambda name: "claude.exe")
    monkeypatch.setattr(apply.subprocess, "run", fake_run)
    profile = {"first_name": "Ayşe", "cv_file": "cv.pdf"}
    assert apply.draft_with_claude_code("Senior .NET Developer", "ING", "C# ve Angular", profile, [".NET"]) == draft
    args, kwargs = calls[0]
    assert args[0] == "claude.exe" and "-p" in args and "--strict-mcp-config" in args
    assert json.loads(args[args.index("--json-schema") + 1]) == apply.DRAFT_SCHEMA
    assert args[args.index("--tools") + 1] == "Read" and kwargs["cwd"] == data_dir / "cv"
    assert "cv.pdf" in kwargs["input"] and "Ayşe" in kwargs["input"] and "C# ve Angular" in kwargs["input"]

    monkeypatch.setattr(apply.subprocess, "run", lambda args, **kwargs: SimpleNamespace(
        stdout=json.dumps({"is_error": True, "result": "Not logged in"}), stderr=""))
    with pytest.raises(ValueError, match="Not logged in"):
        apply.draft_with_claude_code("Başlık", "Şirket", "", {"first_name": "Ayşe"}, [])


def test_draft_without_cv_and_refusal(data_dir):
    client = fake_client("{}", stop_reason="refusal")
    with pytest.raises(ValueError):
        apply.draft_application(client, "Başlık", "Şirket", "", {"first_name": "Ayşe"}, [])
    assert [c["type"] for c in client.beta.messages.kwargs["messages"][0]["content"]] == ["text"]


def test_set_status_marks_applied(data_dir, session):
    posting = JobPosting(
        cross_key="k1", title="Senior .NET Developer", title_norm="senior net developer", url="https://x",
        status="active", first_seen_at=datetime(2026, 11, 28), last_seen_at=datetime(2026, 11, 28),
    )
    session.add(posting)
    session.commit()
    with pytest.raises(ValueError):
        apply.set_status(session, posting.id, "filled")
    apply.save_application({"posting_id": posting.id, "status": "approved"})
    apply.set_status(session, posting.id, "filled", note="Workday hesabı açıldı")
    assert apply.load_application(posting.id)["note"] == "Workday hesabı açıldı"
    assert session.get(JobPosting, posting.id).user_mark != "applied"
    apply.set_status(session, posting.id, "submitted")
    assert apply.load_application(posting.id)["status"] == "submitted"
    assert session.get(JobPosting, posting.id).user_mark == "applied"
    with pytest.raises(ValueError):
        apply.set_status(session, posting.id, "bitti")


def test_summarize_posting_and_refusal():
    client = fake_client("- **Pozisyon:** Backend\n")
    summary = apply.summarize_posting(client, "Backend Developer", "Banka", "C# ve SQL", {"experience": "5 yıl .NET"},
                                      [".NET"])
    assert summary == "- **Pozisyon:** Backend"
    sent = client.beta.messages.kwargs
    assert sent["system"] == apply.SUMMARY_SYSTEM
    assert "5 yıl .NET" in sent["messages"][0]["content"] and "Bildiği teknolojiler: .NET" in sent["messages"][0]["content"]
    with pytest.raises(ValueError):
        apply.summarize_posting(fake_client("", stop_reason="refusal"), "x", "y", "z", {}, [])


def test_summarize_with_claude_code(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(stdout=json.dumps({"is_error": False, "result": "- **Pozisyon:** Backend\n"}), stderr="")

    monkeypatch.setattr(apply.shutil, "which", lambda name: "claude.exe")
    monkeypatch.setattr(apply.subprocess, "run", fake_run)
    assert apply.summarize_with_claude_code("Backend", "ING", "C# ve SQL", {}, [".NET"]) == "- **Pozisyon:** Backend"
    args, kwargs = calls[0]
    assert args[args.index("--system-prompt") + 1] == apply.SUMMARY_SYSTEM and args[args.index("--tools") + 1] == ""
    assert "C# ve SQL" in kwargs["input"]

    monkeypatch.setattr(apply.subprocess, "run", lambda args, **kwargs: SimpleNamespace(
        stdout=json.dumps({"is_error": True, "result": "Not logged in"}), stderr=""))
    with pytest.raises(ValueError, match="Not logged in"):
        apply.summarize_with_claude_code("x", "y", "z", {}, [])
