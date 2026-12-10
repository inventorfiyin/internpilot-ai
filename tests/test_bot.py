"""Unit tests for the Internship Apply Bot."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from src.ai_engine import BulletRewrite, ExperienceEntry, FullApplicationAudit, TailoredCV
from src.config import Settings, get_session_paths, load_company_urls, load_profile
from src.database import ApplicationDB
from src.job_discovery import JobListing, extract_emails_from_html, search_live_web_internships
from src.pdf_generator import generate_cv_pdf
from src.pipeline import passes_pre_filter, run_pipeline
from src.profile_builder import build_candidate_context


def _make_audit(
    score: int = 90,
    hard_pass: bool = True,
    rec: str = "AUTO-APPLY",
    ats_score: int = 92,
) -> FullApplicationAudit:
    return FullApplicationAudit(
        match_score=score,
        hard_filter_passed=hard_pass,
        interview_probability="High (35-60%+)" if rec == "AUTO-APPLY" else "Low (<15%)",
        action_recommendation=rec,
        reasoning="Strong Python & embedded fit." if rec == "AUTO-APPLY" else "Missing required years.",
        extracted_email="",
        critical_dealbreakers=[] if rec == "AUTO-APPLY" else ["Requires 5+ years experience"],
        competitive_gaps=["Kubernetes"],
        what_to_build_or_learn=["Build a small Dockerized FastAPI service"],
        ats_parsing_hazards=[],
        weak_bullet_rewrites=[BulletRewrite(before="Worked on API", after="Engineered FastAPI service handling 500 req/s")],
        tailored_cv=TailoredCV(
            full_name="Ada Lovelace",
            contact_line="ada@example.com | github.com/ada",
            summary="Python and embedded systems intern candidate.",
            skills=["Python", "FastAPI", "STM32"],
            experience_and_projects=[ExperienceEntry(title="API", subtitle="Python", bullets="- Built API")],
            education="B.Eng. EEE (2028)",
            ats_pass_score=ats_score,
            matched_keywords=["Python", "FastAPI"],
            missing_keywords=["Kubernetes"],
        ),
        why_this_company="Excited by Acme's embedded telemetry platform.",
        technical_challenge_answer="Reduced diagnostic time by 95% using multi-threaded Python.",
        email_subject="Backend Intern Application - Ada",
        email_body="Hi Acme team, attached is my tailored CV.",
    )


def test_extract_emails_prioritizes_careers_and_filters_assets():
    html = """
    <html><body>
      <img src="logo@2x.png">
      <a href="mailto:info@acme.io">Info</a>
      <p>Send resumes to careers@acme.io or noise@sentry.io</p>
    </body></html>
    """
    emails = extract_emails_from_html(html)
    assert emails[0] == "careers@acme.io"
    assert "info@acme.io" in emails
    assert all("sentry.io" not in e and "@2x.png" not in e for e in emails)


def test_generate_cv_pdf_creates_nonempty_pdf(tmp_path: Path):
    cv = TailoredCV(
        full_name="Ada Lovelace",
        contact_line="ada@example.com | github.com/ada",
        summary="CS student building backend APIs in Python — focused on reliability.",
        skills=["Python", "FastAPI", "SQL", "Docker"],
        experience_and_projects=[
            ExperienceEntry(
                title="Distributed Task Queue",
                subtitle="Personal Project | Python, Redis",
                bullets="- Built worker pool handling 500 jobs/sec.\n- Added retry & dead-letter support.",
            )
        ],
        education="B.Sc. Computer Science (2027)",
    )
    pdf_path = generate_cv_pdf(cv, "Acme Corp", "Backend Intern", tmp_path)
    assert pdf_path.exists()
    assert pdf_path.stat().st_size > 500


def test_database_deduplication_and_stats(tmp_path: Path):
    db = ApplicationDB(db_path=tmp_path / "test.db")
    assert not db.already_processed("job:1")
    db.upsert_application(
        external_id="job:1",
        title="SWE Intern",
        company="Acme",
        location="Remote",
        url="https://acme.io/jobs/1",
        source="greenhouse",
        contact_email="jobs@acme.io",
        match_score=85,
        match_reasoning="Strong Python match.",
        status="sent",
    )
    assert db.already_processed("job:1")
    stats = db.get_stats()
    assert stats["sent"] == 1
    assert stats["total"] == 1


def test_build_candidate_context():
    profile = {
        "full_name": "Ada",
        "email": "ada@example.com",
        "master_cv_text": "Python developer",
        "github_summary": "Repo: cool-api",
        "portfolio_summary": "Portfolio: ada.dev",
    }
    ctx = build_candidate_context(profile)
    assert "Python developer" in ctx
    assert "Repo: cool-api" in ctx
    assert "Portfolio: ada.dev" in ctx


def test_pre_filter_rejects_phd_required():
    job = JobListing(
        external_id="x:1",
        title="Research Intern",
        company="Lab",
        location="Remote",
        url="https://lab.io",
        source="remotive",
        description="PhD required in quantum physics.",
    )
    ok, reason = passes_pre_filter(job, {})
    assert not ok
    assert "PhD" in reason


def test_pipeline_dry_run_with_mocked_ai_and_discovery(tmp_path: Path, monkeypatch):
    fake_job = JobListing(
        external_id="custom:acme.io",
        title="Backend Intern",
        company="Acme",
        location="Remote",
        url="https://acme.io/careers",
        source="custom_url",
        description="Looking for Python & FastAPI intern.",
        contact_email="careers@acme.io",
    )
    monkeypatch.setattr("src.pipeline.discover_all_jobs", lambda **kwargs: ([fake_job], []))
    monkeypatch.setattr("src.pipeline.TAILORED_CVS_DIR", tmp_path / "cvs")

    mock_ai = MagicMock()
    mock_ai.evaluate_and_tailor.return_value = _make_audit(score=90, hard_pass=True, rec="AUTO-APPLY", ats_score=92)

    db = ApplicationDB(db_path=tmp_path / "pipe.db")
    summary = run_pipeline(
        profile={"full_name": "Ada", "master_cv_text": "Python", "keywords": ["python"]},
        settings=Settings(),
        dry_run=True,
        delivery_mode="auto_send",
        db=db,
        ai_engine=mock_ai,
    )
    assert summary.discovered == 1
    assert summary.matched == 1
    assert summary.sent == 1
    rows = db.list_applications()
    assert len(rows) == 1
    assert rows[0]["status"] == "dry_run"
    assert rows[0]["ats_pass_score"] == 92
    assert "Python" in rows[0]["matched_keywords"]
    audit_data = json.loads(rows[0]["audit_report_json"])
    assert audit_data["action_recommendation"] == "AUTO-APPLY"
    assert Path(rows[0]["cv_pdf_path"]).exists()


def test_pipeline_hold_review_gate(tmp_path: Path, monkeypatch):
    fake_job = JobListing(
        external_id="custom:shell.com",
        title="Process Engineering Intern",
        company="Shell",
        location="Lagos",
        url="https://www.shell.com.ng/careers.html",
        source="custom_url",
        description="Chemical engineering process simulation.",
        contact_email="hr@shell.example",
    )
    monkeypatch.setattr("src.pipeline.discover_all_jobs", lambda **kwargs: ([fake_job], []))
    monkeypatch.setattr("src.pipeline.TAILORED_CVS_DIR", tmp_path / "cvs")

    mock_ai = MagicMock()
    mock_ai.evaluate_and_tailor.return_value = _make_audit(
        score=60, hard_pass=False, rec="HOLD / DO NOT AUTO-APPLY", ats_score=65
    )

    db = ApplicationDB(db_path=tmp_path / "hold.db")
    summary = run_pipeline(
        profile={"full_name": "Ada", "master_cv_text": "EEE", "keywords": ["intern"]},
        settings=Settings(),
        dry_run=False,
        delivery_mode="auto_send",
        db=db,
        ai_engine=mock_ai,
    )
    assert summary.hold_review == 1
    assert summary.sent == 0
    rows = db.list_applications()
    assert rows[0]["status"] == "hold_review"


def test_load_company_urls_by_region():
    all_urls = load_company_urls(region="All")
    ng_urls = load_company_urls(region="nigeria")
    uk_urls = load_company_urls(region="uk")
    tw_urls = load_company_urls(region="taiwan")
    assert len(all_urls) >= 130
    assert len(ng_urls) >= 30
    assert len(uk_urls) >= 30
    assert len(tw_urls) >= 20


def test_pipeline_draft_to_self_mode(tmp_path: Path, monkeypatch):
    fake_job = JobListing(
        external_id="custom:mtn.ng",
        title="Telecom Engineering Intern",
        company="MTN Nigeria",
        location="Lagos",
        url="https://www.mtn.ng/careers/",
        source="custom_url",
        description="Looking for Electrical/Telecom Engineering Intern.",
        contact_email="",
    )
    monkeypatch.setattr("src.pipeline.discover_all_jobs", lambda **kwargs: ([fake_job], []))
    monkeypatch.setattr("src.pipeline.TAILORED_CVS_DIR", tmp_path / "cvs")

    mock_ai = MagicMock()
    mock_ai.evaluate_and_tailor.return_value = _make_audit(score=88, hard_pass=True, rec="AUTO-APPLY", ats_score=89)

    db = ApplicationDB(db_path=tmp_path / "draft_self.db")
    summary = run_pipeline(
        profile={"full_name": "Test Student", "email": "student@example.com", "master_cv_text": "Engineering", "keywords": ["intern"]},
        settings=Settings(),
        dry_run=True,
        delivery_mode="draft_to_self",
        db=db,
        ai_engine=mock_ai,
    )
    assert summary.matched == 1
    assert summary.sent == 1
    rows = db.list_applications()
    assert rows[0]["status"] == "dry_run"


def test_pre_filter_enforces_internships_only_and_work_mode():
    full_time_job = JobListing(
        external_id="remotive:99",
        title="Backend Engineer",
        company="Acme",
        location="Remote",
        url="https://remotive.com/99",
        source="remotive",
        description="Full-time backend role building APIs.",
    )
    ok, reason = passes_pre_filter(full_time_job, {"work_mode": "Any"})
    assert not ok
    assert "internship" in reason.lower()

    onsite_intern = JobListing(
        external_id="remotive:100",
        title="Software Engineering Intern",
        company="Acme",
        location="London",
        url="https://remotive.com/100",
        source="remotive",
        description="Summer 2027 internship. This is an onsite only role in London.",
    )
    ok_remote, reason_remote = passes_pre_filter(onsite_intern, {"work_mode": "Remote"})
    assert not ok_remote
    assert "Onsite-only" in reason_remote

    ok_any, _ = passes_pre_filter(onsite_intern, {"work_mode": "Any (Remote, Hybrid, or Onsite)"})
    assert ok_any


def test_public_template_has_no_personal_data_and_sessions_are_isolated():
    template = load_profile()
    assert template.get("email", "") == ""
    assert template.get("master_cv_text", "") == ""

    db1, cvs1 = get_session_paths("user_alpha")
    db2, cvs2 = get_session_paths("user_beta")
    assert db1 != db2
    assert cvs1 != cvs2


def test_search_live_web_internships_parses_rss(monkeypatch):
    sample_rss = """<?xml version="1.0" encoding="utf-8" ?>
    <rss version="2.0"><channel>
      <item>
        <title>Embedded Systems Summer Intern - Arm UK</title>
        <link>https://careers.arm.com/job/embedded-intern</link>
        <description>Summer 2027 embedded C and STM32 internship in Cambridge.</description>
      </item>
    </channel></rss>"""

    class FakeResp:
        text = sample_rss
        def raise_for_status(self): pass

    monkeypatch.setattr("src.job_discovery.requests.get", lambda *a, **kw: FakeResp())
    results = search_live_web_internships(["embedded"], region="uk")
    assert len(results) == 1
    assert results[0].source == "live_web"
    assert "Arm" in results[0].title


def test_gemini_schema_has_no_additional_properties():
    schema_str = json.dumps(FullApplicationAudit.model_json_schema())
    assert "additionalProperties" not in schema_str


def test_pipeline_runs_without_api_key_using_local_fallback(tmp_path: Path, monkeypatch):
    fake_job = JobListing(
        external_id="live:arm",
        title="Embedded Systems Intern",
        company="Arm",
        location="Cambridge, UK",
        url="https://careers.arm.com/intern",
        source="live_web",
        description="Looking for an intern with Python, C, STM32, and PCB KiCad skills.",
        contact_email="careers@arm.example",
    )
    monkeypatch.setattr("src.pipeline.discover_all_jobs", lambda **kwargs: ([fake_job], []))
    db = ApplicationDB(db_path=tmp_path / "nokey.db")
    summary = run_pipeline(
        profile={
            "full_name": "Akinyemi Fiyinfoluwa",
            "email": "fiyin@example.com",
            "master_cv_text": "Built STM32 and KiCad PCB telemetry with Python and Embedded C.",
            "keywords": ["embedded", "stm32", "python", "kicad"],
        },
        settings=Settings(gemini_api_key=""),
        min_match_score=60,
        dry_run=True,
        delivery_mode="draft_only",
        db=db,
        output_dir=tmp_path / "cvs",
    )
    assert summary.failed == 0
    assert summary.matched == 1
    rows = db.list_applications()
    assert len(rows) == 1
    assert Path(rows[0]["cv_pdf_path"]).exists()
    assert rows[0]["ats_pass_score"] >= 60


def test_pipeline_falls_back_when_gemini_raises(tmp_path: Path, monkeypatch):
    fake_job = JobListing(
        external_id="live:dyson",
        title="Hardware Engineering Intern",
        company="Dyson",
        location="UK",
        url="https://careers.dyson.com/intern",
        source="live_web",
        description="Embedded C, PCB, and Python testing intern.",
    )
    monkeypatch.setattr("src.pipeline.discover_all_jobs", lambda **kwargs: ([fake_job], []))

    failing_ai = MagicMock()
    failing_ai.evaluate_and_tailor.side_effect = RuntimeError("API key invalid")

    db = ApplicationDB(db_path=tmp_path / "fail_ai.db")
    summary = run_pipeline(
        profile={
            "full_name": "Test User",
            "master_cv_text": "Embedded C, PCB, Python projects.",
            "keywords": ["pcb", "python"],
        },
        settings=Settings(gemini_api_key="bad-key"),
        min_match_score=50,
        delivery_mode="draft_only",
        db=db,
        output_dir=tmp_path / "cvs",
        ai_engine=failing_ai,
    )
    assert summary.failed == 0
    assert summary.matched == 1
    assert len(db.list_applications()) == 1


def test_conditional_gpa_only_when_company_requests():
    from src.ai_engine import local_evaluate_and_tailor

    profile = {
        "full_name": "Test Student",
        "grad_year": "B.Eng. EEE (2028)",
        "cgpa": "4.70 / 5.00",
        "master_cv_text": "Embedded C, Python, Power Electronics",
        "keywords": ["embedded", "python"],
    }
    chevron_job = JobListing(
        external_id="ng:chevron",
        title="Electrical Engineering Intern",
        company="Chevron Nigeria",
        location="Lagos",
        url="https://nigeria.chevron.com/careers",
        source="custom_url",
        description="Minimum CGPA of 3.5/5.0 required. Attach academic transcript.",
    )
    other_job = JobListing(
        external_id="uk:arm",
        title="Embedded Intern",
        company="Arm",
        location="Cambridge",
        url="https://careers.arm.com/",
        source="custom_url",
        description="Looking for Embedded C and Python skills.",
    )
    res_chevron = local_evaluate_and_tailor(profile, "Embedded C Python", chevron_job)
    res_other = local_evaluate_and_tailor(profile, "Embedded C Python", other_job)
    assert res_chevron.gpa_requested is True
    assert "4.70 / 5.00" in res_chevron.tailored_cv.education
    assert res_other.gpa_requested is False
    assert "4.70 / 5.00" not in res_other.tailored_cv.education
    assert len(load_company_urls(region="nigeria")) >= 60


def test_duration_filter_allows_up_to_6_months_for_3_month_summer():
    prof_3m = {"internship_duration": "Summer 2027 (3 months / 10-12 weeks)", "work_mode": "Any"}

    up_to_6m = JobListing(
        external_id="j:1",
        title="Hardware Engineering Intern",
        company="Arm",
        location="UK",
        url="https://careers.arm.com",
        source="remotive",
        description="Summer internship, duration 3-6 months (up to 6 months).",
    )
    ok_6m, _ = passes_pre_filter(up_to_6m, prof_3m)
    assert ok_6m is True

    strict_12m = JobListing(
        external_id="j:2",
        title="Engineering Intern",
        company="Bosch",
        location="UK",
        url="https://bosch.de",
        source="remotive",
        description="12-month placement / Year in Industry for engineering students.",
    )
    ok_12m, reason_12m = passes_pre_filter(strict_12m, prof_3m)
    assert ok_12m is False
    assert "12-month" in reason_12m

    min_6m = JobListing(
        external_id="j:3",
        title="Software Intern",
        company="SAP",
        location="Germany",
        url="https://sap.com",
        source="remotive",
        description="Minimum 6 months internship required.",
    )
    ok_min6, _ = passes_pre_filter(min_6m, prof_3m)
    assert ok_min6 is False


def test_analytics_db_tracks_unique_visitors_and_runs_without_pii(tmp_path: Path):
    from src.analytics import AnalyticsDB

    adb = AnalyticsDB(db_path=tmp_path / "analytics.db")
    adb.record_visit("sess_1")
    adb.record_visit("sess_1")
    adb.record_visit("sess_2")
    adb.record_run(
        session_id="sess_1",
        region="nigeria",
        duration="Summer 2027 (3 months / 10-12 weeks)",
        work_mode="Any",
        discovered=42,
        matched=5,
        hold_review=2,
        user_name="Chinedu Okafor",
    )
    summary = adb.get_summary()
    assert summary["unique_visitors"] == 2
    assert summary["total_visits"] == 3
    assert summary["total_runs"] == 1
    assert summary["total_discovered"] == 42
    assert summary["regions"][0]["region"] == "nigeria"
    assert summary["recent"][0]["user_name"] == "Chinedu Okafor"


def test_undergraduate_filter_rejects_graduate_nysc_and_unrelated_keywords():
    grad_job = JobListing(
        external_id="g:1",
        title="Graduate Engineering Trainee",
        company="Shell",
        location="Lagos",
        url="https://shell.com",
        source="remotive",
        description="2027 Graduate Programme for recent graduates and NYSC.",
    )
    ok_g, reason_g = passes_pre_filter(grad_job, {"keywords": ["engineering", "intern"]}, keywords=["engineering", "intern"])
    assert not ok_g
    assert "Graduate" in reason_g

    unrelated_intern = JobListing(
        external_id="g:2",
        title="Social Media Marketing Intern",
        company="BrandCo",
        location="Remote",
        url="https://brand.co",
        source="remotive",
        description="Manage Instagram and TikTok campaigns.",
    )
    ok_u, reason_u = passes_pre_filter(unrelated_intern, {}, keywords=["embedded", "stm32", "intern"])
    assert not ok_u
    assert "keywords" in reason_u.lower()

    assert len(load_company_urls(region="All")) >= 200
    assert len(load_company_urls(region="nigeria")) >= 80


def test_startups_list_has_over_500_urls():
    from src.config import STARTUP_URLS_PATH, _read_urls_from_file

    startups = _read_urls_from_file(STARTUP_URLS_PATH, region="All")
    combined = load_company_urls(region="All", include_startups=True)
    assert len(startups) >= 500
    assert len(combined) >= 650


def test_cv_domain_detection_and_1000_plus_companies():
    from src.profile_builder import extract_cv_keywords_and_domain

    eng_dom, eng_kws = extract_cv_keywords_and_domain("B.A. English & Literature. Experience in editorial, copywriting, journalism, and publishing.")
    assert eng_dom == "english"
    assert "journalism" in eng_kws

    pol_dom, _ = extract_cv_keywords_and_domain("B.Sc. Political Science. Research in public policy, governance, diplomacy, and NGO advocacy.")
    assert pol_dom == "political_science"

    math_dom, _ = extract_cv_keywords_and_domain("B.Sc. Industrial Mathematics. Actuarial modeling, statistics, operations research, and SPSS.")
    assert math_dom == "industrial_math"

    # Software Engineering Intern must NOT match Chemical Engineering keywords
    sw_job = JobListing(
        external_id="sw:1",
        title="Software Engineering Intern",
        company="SaaSCo",
        location="Remote",
        url="https://saas.co",
        source="remotive",
        description="React, TypeScript, and Node.js web development internship.",
    )
    ok_chem, _ = passes_pre_filter(sw_job, {}, keywords=["chemical", "process", "engineering", "intern"])
    assert not ok_chem

    all_urls = load_company_urls(region="All", include_startups=True)
    assert len(all_urls) >= 1000


def test_summer_blocks_jan_june_no_usa_and_2500_plus_companies():
    prof_summer = {"internship_duration": "Summer 2027 (Jun-Sep / 3 months)", "work_mode": "Any"}

    jan_jun = JobListing(
        external_id="s:1",
        title="Embedded Systems Intern (January - June 2027)",
        company="Bosch",
        location="Germany",
        url="https://bosch.de",
        source="live_web",
        description="6-month internship from January - June 2027.",
    )
    ok_jj, reason_jj = passes_pre_filter(jan_jun, prof_summer, keywords=["embedded"], region="germany")
    assert not ok_jj
    assert "Off-season" in reason_jj

    usa_role = JobListing(
        external_id="s:2",
        title="Embedded Systems Summer 2027 Intern",
        company="SomeUSCo",
        location="San Francisco, CA, USA",
        url="https://someusco.com",
        source="greenhouse",
        description="Summer 2027 embedded C internship in San Francisco.",
    )
    ok_us, reason_us = passes_pre_filter(usa_role, prof_summer, keywords=["embedded"], region="All")
    assert not ok_us
    assert "USA" in reason_us

    all_urls = load_company_urls(region="All", include_startups=True)
    assert len(all_urls) >= 2500


def test_security_ssrf_strict_score_and_no_hardcoded_secrets():
    from src.job_discovery import _is_safe_public_url

    assert not _is_safe_public_url("http://127.0.0.1:8080/admin")
    assert not _is_safe_public_url("http://169.254.169.254/latest/meta-data")
    assert not _is_safe_public_url("file:///etc/passwd")
    assert _is_safe_public_url("https://careers.arm.com/")

    cfg_src = Path("src/config.py").read_text(encoding="utf-8")
    app_src = Path("app.py").read_text(encoding="utf-8")
    assert "123456789" not in cfg_src and "123456789" not in app_src
    assert "Fiyin#Ops2027" not in cfg_src and "Fiyin#Ops2027" not in app_src


def test_strict_single_country_blocks_other_locations():
    prof = {"internship_duration": "Summer 2027 (Jun-Sep / 3 months)", "work_mode": "Any"}
    uk_job = JobListing(
        external_id="uk:1",
        title="Embedded Systems Intern",
        company="LondonTech",
        location="London, UK",
        url="https://londontech.co.uk",
        source="greenhouse",
        description="Summer 2027 embedded internship in London.",
    )
    ok_ng, reason = passes_pre_filter(uk_job, prof, keywords=["embedded"], region="nigeria")
    assert not ok_ng
    assert "nigeria" in reason.lower()


def test_proof_all_security_and_ux_fixes(tmp_path: Path, monkeypatch):
    import smtplib
    from src.analytics import AnalyticsDB
    from src.emailer import _clean_header, send_application_email
    from src.ai_engine import local_evaluate_and_tailor

    # 1. SMTP SSRF blocked (127.0.0.1 rejected before any socket opens)
    ok_ssrf, msg_ssrf = send_application_email(
        Settings(smtp_host="127.0.0.1", smtp_user="u@gmail.com", smtp_password="pw"),
        to_email="hr@company.com",
        subject="Test",
        body="Body",
        dry_run=False,
    )
    assert not ok_ssrf and "Unsupported SMTP host" in msg_ssrf

    # 2. SMTP Auth Error returns friendly error, no unhandled exception
    class FakeSMTP:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self): pass
        def login(self, u, p): raise smtplib.SMTPAuthenticationError(535, b"Bad credentials")

    monkeypatch.setattr("src.emailer.smtplib.SMTP", FakeSMTP)
    ok_auth, msg_auth = send_application_email(
        Settings(smtp_host="smtp.gmail.com", smtp_user="u@gmail.com", smtp_password="wrong"),
        to_email="hr@company.com",
        subject="Test",
        body="Body",
        dry_run=False,
        delay_seconds=0,
    )
    assert not ok_auth and "Authentication failed" in msg_auth

    # 3. Header injection stripped
    assert "\r" not in _clean_header("Hi\r\nBcc: evil@x.com")
    assert "\n" not in _clean_header("Hi\r\nBcc: evil@x.com")

    # 4. Server-side admin lockout persists across new instances (incognito-proof)
    adb1 = AnalyticsDB(db_path=tmp_path / "lock.db")
    for _ in range(5):
        adb1.record_admin_failure(max_attempts=5, lock_seconds=300)
    adb2 = AnalyticsDB(db_path=tmp_path / "lock.db")
    assert adb2.is_admin_locked() > 0
    adb2.clear_admin_failures()
    assert adb2.is_admin_locked() == 0

    # 5. Sparse JS-only custom_url company gets >= 65% cold-outreach score
    spa_company = JobListing(
        external_id="custom:chevron.com",
        title="Careers | Chevron",
        company="Chevron",
        location="Nigeria",
        url="https://nigeria.chevron.com/careers",
        source="custom_url",
        description="Enable JavaScript to view careers.",
    )
    res_spa = local_evaluate_and_tailor({"keywords": ["embedded"]}, "Embedded", spa_company)
    assert res_spa.match_score >= 65

    # 6. Send Now updates DB status to 'sent'
    db = ApplicationDB(db_path=tmp_path / "sent.db")
    db.upsert_application("x:1", "Intern", "Acme", "Lagos", "https://acme.ng", "custom_url", "", 80, "Good", "draft_saved")
    db.mark_sent("x:1", "hr@acme.ng")
    row = db.list_applications()[0]
    assert row["status"] == "sent"
    assert row["contact_email"] == "hr@acme.ng"


def test_prioritize_urls_by_industry_and_cv_fallback():
    from src.pipeline import prioritize_urls_by_industry

    sample = [
        "https://www.bbc.co.uk/careers",
        "https://www.paystack.com/careers",
        "https://www.shell.com.ng/careers.html",
        "https://www.polestar.com/global/about/careers/",
    ]
    fintech = prioritize_urls_by_industry(sample, company_type="fintech_banking", cv_domain="software")
    assert fintech[0] == "https://www.paystack.com/careers"

    oil_gas = prioritize_urls_by_industry(sample, company_type="oil_gas_energy", cv_domain="software")
    assert oil_gas[0] == "https://www.shell.com.ng/careers.html"

    # When 'any', uses CV domain ('mechanical' -> automotive_ev)
    auto_cv = prioritize_urls_by_industry(sample, company_type="any", cv_domain="mechanical")
    assert auto_cv[0] == "https://www.polestar.com/global/about/careers/"
