"""InternPilot AI — High-Craft Dark Glassmorphic UI, Tactile 3D, Multi-User Isolated & Secure."""

from __future__ import annotations

import hmac
import html
import json
import shutil
import time
import uuid
from pathlib import Path
from urllib.parse import quote, urlparse
import streamlit as st

from src.analytics import AnalyticsDB
from src.config import (
    PROFILE_TEMPLATE_PATH,
    Settings,
    cleanup_old_sessions,
    get_session_paths,
    load_profile,
)
from src.database import ApplicationDB
from src.emailer import send_application_email
from src.pipeline import run_pipeline
from src.profile_builder import (
    extract_cv_keywords_and_domain,
    extract_text_from_pdf,
    fetch_github_summary,
    fetch_portfolio_summary,
)

JOB_TRACKS = {
    "Custom / Auto-Detect from My CV (All Majors)": "",
    "Embedded Systems, Electronics & IoT": "embedded, firmware, stm32, esp32, pcb, kicad, hardware, iot, robotics, intern",
    "Chemical, Petroleum & Process Engineering": "chemical, process, petroleum, refinery, hse, polymer, lab, plant, energy, intern",
    "Mechanical, Aerospace & Robotics": "mechanical, cad, solidworks, robotics, manufacturing, thermal, automotive, aerospace, intern",
    "Civil, Structural & Construction": "civil, structural, autocad, construction, geotechnical, site, infrastructure, intern",
    "Electrical, Power & Renewable Energy": "electrical, power, solar, substation, grid, protection, control, instrumentation, intern",
    "Software, AI & Data": "software, python, javascript, react, backend, fullstack, data, ai, ml, intern",
    "Political Science, Policy, Law & NGOs": "political science, policy, governance, diplomacy, international relations, research, ngo, advocacy, intern",
    "English, Literature, Media & Communications": "english, writing, editing, journalism, communications, editorial, publishing, media, copywriting, intern",
    "Industrial Mathematics, Statistics & Actuarial": "mathematics, statistics, actuarial, operations research, modeling, analytics, quantitative, excel, intern",
    "Business, Finance & Accounting": "finance, accounting, analyst, operations, product, marketing, consulting, business, intern",
}

REGION_MAP = {
    "All Visa-Friendly Countries (Excludes USA)": "All",
    "Nigeria": "nigeria",
    "United Kingdom": "uk",
    "Taiwan": "taiwan",
    "Germany": "germany",
    "Netherlands": "netherlands",
    "Switzerland": "switzerland",
    "Canada": "canada",
    "Singapore": "singapore",
    "Japan": "japan",
    "Australia": "australia",
    "Europe & Nordic (France, Sweden, Ireland, Denmark)": "europe_global",
    "United States (Only if you have US work authorization)": "usa",
}

DURATION_OPTIONS = [
    "Summer 2027 (Jun-Sep / 3 months)",
    "6 Months (SIWES / Industrial Training)",
    "12 Months (Year in Industry / Co-op)",
    "Flexible / Any Internship Duration",
]

WORK_MODE_OPTIONS = [
    "Any (Remote, Hybrid, or Onsite)",
    "Remote",
    "Hybrid",
    "Onsite",
]

COMPANY_TYPES = {
    "Any (Auto-Match Based on My CV)": "any",
    "Oil, Gas & Energy": "oil_gas_energy",
    "Fintech & Banking": "fintech_banking",
    "Automotive, EV & Mobility": "automotive_ev",
    "Embedded, Hardware & Semiconductors": "embedded_semiconductor",
    "Software, AI & Cloud": "software_ai",
    "Telecom & Networking": "telecom_network",
    "Chemical, Pharma & Manufacturing": "chemical_pharma",
    "Construction, Civil & Real Estate": "construction_civil",
    "Media, Publishing & Communications": "media_english",
    "Policy, NGOs & Government": "policy_ngo",
}

st.set_page_config(page_title="InternPilot AI — Internship Apply Bot", page_icon="⚡", layout="wide")


def _inject_theme_css(theme_mode: str) -> None:
    if theme_mode == "Light":
        tokens = """
        --bg-base: #F4F6FB;
        --text-primary: #0F172A;
        --text-secondary: #475569;
        --glass-bg: rgba(255, 255, 255, 0.72);
        --glass-border: rgba(15, 23, 42, 0.08);
        --glass-top: rgba(255, 255, 255, 0.9);
        --accent-primary: #4F46E5;
        --accent-secondary: #0891B2;
        --orb-1: rgba(99, 102, 241, 0.16);
        --orb-2: rgba(6, 182, 212, 0.14);
        --orb-3: rgba(139, 92, 246, 0.12);
        """
    else:
        # Dark-first & System sleek #0B0E14 design tokens
        tokens = """
        --bg-base: #0B0E14;
        --text-primary: #F3F4F6;
        --text-secondary: #9CA3AF;
        --glass-bg: rgba(255, 255, 255, 0.04);
        --glass-border: rgba(255, 255, 255, 0.08);
        --glass-top: rgba(255, 255, 255, 0.16);
        --accent-primary: #6366F1;
        --accent-secondary: #06B6D4;
        --orb-1: rgba(99, 102, 241, 0.20);
        --orb-2: rgba(6, 182, 212, 0.15);
        --orb-3: rgba(139, 92, 246, 0.14);
        """

    st.markdown(
        f"""
        <style>
        :root {{
            {tokens}
            --radius-lg: 18px;
            --radius-md: 14px;
            --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
            --shadow-elevated: 0 12px 32px rgba(0, 0, 0, 0.32), 0 2px 6px rgba(0, 0, 0, 0.22);
        }}

        /* Prevent Streamlit from dimming screen brightness during widget reruns */
        .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], section.main {{
            opacity: 1 !important;
            filter: none !important;
            transition: none !important;
        }}
        [data-testid="stStatusWidget"] {{ opacity: 0.9; }}

        .stApp {{
            background-color: var(--bg-base) !important;
            color: var(--text-primary);
            overflow-x: hidden;
        }}
        .block-container {{
            position: relative;
            z-index: 1;
            padding-top: 1.25rem;
            padding-bottom: 3rem;
            max-width: 1200px;
        }}

        /* Ambient moving radial orbs behind layout */
        .ambient-bg {{
            position: fixed;
            inset: 0;
            z-index: 0;
            pointer-events: none;
            overflow: hidden;
        }}
        .orb {{
            position: absolute;
            border-radius: 50%;
            filter: blur(80px);
            animation: floatOrb 18s ease-in-out infinite alternate;
        }}
        .orb-1 {{ width: 420px; height: 420px; top: -110px; left: -80px; background: var(--orb-1); }}
        .orb-2 {{ width: 380px; height: 380px; top: 30%; right: -100px; background: var(--orb-2); animation-delay: -6s; }}
        .orb-3 {{ width: 340px; height: 340px; bottom: -90px; left: 32%; background: var(--orb-3); animation-delay: -12s; }}
        @keyframes floatOrb {{
            0% {{ transform: translate3d(0, 0, 0) scale(1); }}
            100% {{ transform: translate3d(28px, -22px, 0) scale(1.07); }}
        }}

        /* Hero glass surface */
        .glass-hero {{
            background: linear-gradient(135deg, rgba(99, 102, 241, 0.22) 0%, rgba(15, 23, 42, 0.72) 55%, rgba(6, 182, 212, 0.16) 100%);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            color: #F3F4F6;
            padding: clamp(1.25rem, 2.5vw, 2rem);
            border-radius: var(--radius-lg);
            margin-bottom: 1.25rem;
            border: 1px solid var(--glass-border);
            border-top: 1px solid var(--glass-top);
            box-shadow: var(--shadow-elevated);
        }}
        .glass-hero h1 {{
            margin: 0 0 0.4rem 0;
            font-size: clamp(1.35rem, 2.6vw, 2.05rem);
            font-weight: 800;
            letter-spacing: -0.025em;
            color: #F3F4F6;
        }}
        .glass-hero p {{
            margin: 0;
            color: #CBD5E1;
            font-size: clamp(0.88rem, 1.3vw, 1rem);
            line-height: 1.55;
        }}
        .step-pills {{ display: flex; gap: 0.55rem; flex-wrap: wrap; margin-top: 1rem; }}
        .step-pill {{
            background: rgba(255, 255, 255, 0.08);
            color: #E2E8F0;
            padding: 0.32rem 0.82rem;
            border-radius: 999px;
            font-size: 0.79rem;
            font-weight: 600;
            border: 1px solid rgba(255, 255, 255, 0.12);
        }}

        /* Primary glass cards with restrained 3D hover on hover-capable devices */
        div[data-testid="stVerticalBlockBorderWrapper"] {{
            background: var(--glass-bg);
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border: 1px solid var(--glass-border) !important;
            border-top: 1px solid var(--glass-top) !important;
            border-radius: var(--radius-md) !important;
            box-shadow: 0 6px 20px rgba(0, 0, 0, 0.18);
            transform: perspective(900px) translateY(0);
            transition: transform 220ms var(--ease-out), box-shadow 220ms var(--ease-out), border-color 220ms var(--ease-out);
        }}
        @media (hover: hover) {{
            div[data-testid="stVerticalBlockBorderWrapper"]:hover {{
                transform: perspective(900px) translateY(-3px) rotateX(0.8deg);
                box-shadow: 0 14px 32px rgba(99, 102, 241, 0.16), 0 4px 12px rgba(0, 0, 0, 0.25);
                border-color: rgba(99, 102, 241, 0.35) !important;
            }}
        }}

        /* Tactile physical primary CTA buttons */
        button[kind="primary"] {{
            background: linear-gradient(180deg, #6366F1 0%, #4F46E5 100%) !important;
            color: #FFFFFF !important;
            border: 1px solid rgba(255, 255, 255, 0.18) !important;
            border-top: 1px solid rgba(255, 255, 255, 0.32) !important;
            box-shadow: 0 4px 14px rgba(79, 70, 229, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.22) !important;
            transition: transform 180ms var(--ease-out), box-shadow 180ms var(--ease-out) !important;
        }}
        @media (hover: hover) {{
            button[kind="primary"]:hover {{
                transform: translateY(-2px);
                box-shadow: 0 8px 22px rgba(99, 102, 241, 0.45) !important;
            }}
        }}
        button[kind="primary"]:active {{ transform: scale(0.98) !important; }}
        button:focus-visible, a:focus-visible {{
            outline: 2px solid var(--accent-secondary) !important;
            outline-offset: 2px !important;
        }}

        /* Metric glass tiles */
        div[data-testid="stMetric"] {{
            background: var(--glass-bg);
            backdrop-filter: blur(12px);
            padding: 0.9rem 1rem;
            border-radius: var(--radius-md);
            border: 1px solid var(--glass-border);
            border-top: 1px solid var(--glass-top);
        }}

        /* Status badges */
        .badge {{
            display: inline-block;
            padding: 0.22rem 0.65rem;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 700;
            margin-right: 0.35rem;
            margin-bottom: 0.25rem;
        }}
        .badge-auto {{ background: rgba(16, 185, 129, 0.16); color: #34D399; border: 1px solid rgba(52, 211, 153, 0.35); }}
        .badge-hold {{ background: rgba(245, 158, 11, 0.16); color: #FBBF24; border: 1px solid rgba(251, 191, 36, 0.35); }}
        .badge-ats {{ background: rgba(6, 182, 212, 0.16); color: #22D3EE; border: 1px solid rgba(34, 211, 238, 0.32); }}
        .badge-gpa {{ background: rgba(139, 92, 246, 0.18); color: #C4B5FD; border: 1px solid rgba(196, 181, 253, 0.35); }}

        /* Footer */
        .app-footer {{
            margin-top: 2.5rem;
            padding: 1.25rem 0 0.5rem 0;
            border-top: 1px solid var(--glass-border);
            text-align: center;
            font-size: 0.88rem;
            color: var(--text-secondary);
        }}
        .app-footer a {{ color: #818CF8; text-decoration: none; font-weight: 600; }}
        .app-footer a:hover {{ text-decoration: underline; color: var(--accent-secondary); }}

        @media (prefers-reduced-motion: reduce) {{
            .orb, div[data-testid="stVerticalBlockBorderWrapper"], button {{
                animation: none !important;
                transition: none !important;
            }}
        }}
        @media (max-width: 768px) {{
            .block-container {{ padding-left: 0.75rem; padding-right: 0.75rem; padding-top: 0.85rem; }}
            .glass-hero {{ padding: 1.15rem 1rem; border-radius: 14px; }}
            .step-pill {{ font-size: 0.72rem; padding: 0.24rem 0.58rem; }}
        }}
        </style>
        <div class="ambient-bg" aria-hidden="true">
            <div class="orb orb-1"></div>
            <div class="orb orb-2"></div>
            <div class="orb orb-3"></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _gmail_compose_url(to_email: str, subject: str, body: str) -> str:
    return (
        "https://mail.google.com/mail/?view=cm&fs=1"
        f"&to={quote(to_email or '')}"
        f"&su={quote(subject or '')}"
        f"&body={quote(body or '')}"
    )


def _suggest_domain_email(url: str) -> str:
    try:
        host = urlparse(url).netloc.replace("www.", "").strip()
        if host and "." in host:
            return f"careers@{host}"
    except Exception:
        pass
    return ""


def _render_application_card(app: dict, key_prefix: str, rank_num: int | None = None, settings_obj: Settings | None = None, db_obj: ApplicationDB | None = None) -> None:
    ats_score = int(app.get("ats_pass_score") or 0)
    audit = {}
    if app.get("audit_report_json"):
        try:
            audit = json.loads(app["audit_report_json"])
        except Exception:
            audit = {}

    rec = audit.get("action_recommendation", app["status"].upper())
    badge_cls = "badge-auto" if rec == "AUTO-APPLY" else "badge-hold"
    status_map = {
        "sent": "✅ APPLIED (EMAIL SENT)",
        "draft_emailed_to_user": "📩 DRAFT EMAILED TO YOU",
        "dry_run": "🧪 DRY RUN (READY TO SEND)",
        "tailored_no_email": "🔗 PORTAL APPLY ONLY",
        "draft_saved": "📝 DRAFT READY",
        "hold_review": "⏸️ HOLD / REVIEW",
        "failed": "❌ EMAIL FAILED",
    }
    status_label = status_map.get(app["status"], app["status"].upper())

    found_email = (app.get("contact_email") or "").strip()
    suggested_email = found_email or _suggest_domain_email(app.get("url", ""))
    email_status_note = f"✅ Found on site: {found_email}" if found_email else (f"💡 Suggested format (verify on site): {suggested_email}" if suggested_email else "No email found — apply via website link")

    with st.container(border=True):
        safe_title = html.escape(str(app.get("title", "")))
        safe_company = html.escape(str(app.get("company", "")))
        safe_rec = html.escape(str(rec))
        safe_status = html.escape(str(status_label))
        gpa_badge = "<span class='badge badge-gpa'>🎓 GPA/Result Requested</span>" if audit.get("gpa_requested") else ""
        rank_badge_safe = f"<span class='badge badge-auto'>🏆 #{rank_num} Best Fit</span>" if rank_num == 1 else (f"<span class='badge badge-ats'>#{rank_num}</span>" if rank_num else "")

        st.markdown(
            f"{rank_badge_safe}"
            f"<span class='badge {badge_cls}'>{safe_rec}</span>"
            f"<span class='badge badge-ats'>ATS Pass: {ats_score}%</span>"
            f"<span class='badge badge-ats'>{safe_status}</span>"
            f"{gpa_badge}"
            f"<br><strong>{safe_title}</strong> @ <strong>{safe_company}</strong> — Match: <strong>{int(app.get('match_score') or 0)}%</strong>",
            unsafe_allow_html=True,
        )
        st.caption(
            f"Source: {app['source']} | Location: {app['location']} | "
            f"Interview Odds: {audit.get('interview_probability', 'N/A')} | {email_status_note}"
        )

        # Editable recipient email so user always sees & controls who they are emailing
        target_email = st.text_input(
            "To (Company Email to Send To)",
            value=suggested_email,
            key=f"{key_prefix}_to_{app['id']}",
            placeholder="careers@company.com",
        )

        btn1, btn2, btn3, btn4 = st.columns(4)
        with btn1:
            if app.get("url"):
                st.link_button("Apply on Site ↗", app["url"], use_container_width=True)
        with btn2:
            pdf_path = Path(app.get("cv_pdf_path") or "")
            if pdf_path.exists():
                st.download_button(
                    "Download CV (PDF)",
                    data=pdf_path.read_bytes(),
                    file_name=pdf_path.name,
                    mime="application/pdf",
                    key=f"{key_prefix}_dl_{app['id']}",
                    use_container_width=True,
                )
        with btn3:
            gmail_url = _gmail_compose_url(target_email, app.get("email_subject", ""), app.get("email_body", ""))
            st.link_button("Gmail Draft ✉️", gmail_url, use_container_width=True)
        with btn4:
            can_send_now = bool(target_email and "@" in target_email and settings_obj and settings_obj.smtp_user and settings_obj.smtp_password)
            if st.button("Send Now 🚀", key=f"{key_prefix}_send_{app['id']}", disabled=not can_send_now, use_container_width=True, help="Connect your Gmail in the left sidebar to send directly."):
                ok, note = send_application_email(
                    settings=settings_obj,
                    to_email=target_email.strip(),
                    subject=app.get("email_subject", f"Internship Application - {app['company']}"),
                    body=app.get("email_body", ""),
                    attachment_path=Path(app.get("cv_pdf_path") or ""),
                    dry_run=False,
                )
                if ok:
                    if db_obj is not None:
                        db_obj.mark_sent(app["external_id"], target_email.strip())
                    st.success(note)
                    st.rerun()
                else:
                    st.error(note)

        with st.expander("View Email Draft, Interview Boost Tips & Portal Q&A"):
            st.write(f"**AI Reasoning:** {app['match_reasoning']}")
            if app.get("matched_keywords"):
                st.write(f"**✅ Matched ATS Keywords:** {app['matched_keywords']}")
            if app.get("missing_keywords"):
                st.write(f"**⚠️ Missing Keywords (Close these to boost interview odds):** {app['missing_keywords']}")

            if app.get("email_subject"):
                st.text_input("Subject", value=app["email_subject"], key=f"{key_prefix}_subj_{app['id']}")
                st.text_area("Email Body", value=app["email_body"], height=140, key=f"{key_prefix}_body_{app['id']}")

            if audit:
                if audit.get("critical_dealbreakers"):
                    st.write("**Critical Dealbreakers:** " + "; ".join(audit["critical_dealbreakers"]))
                if audit.get("competitive_gaps"):
                    st.write("**Competitive Gaps:** " + "; ".join(audit["competitive_gaps"]))
                if audit.get("what_to_build_or_learn"):
                    st.write("**🚀 Build/Learn to Boost Interview Chances (2–6 wks):** " + "; ".join(audit["what_to_build_or_learn"]))
                if audit.get("why_this_company"):
                    st.text_area("Portal Q&A — Why this company?", value=audit["why_this_company"], height=90, key=f"{key_prefix}_why_{app['id']}")
                if audit.get("technical_challenge_answer"):
                    st.text_area("Portal Q&A — Technical challenge", value=audit["technical_challenge_answer"], height=90, key=f"{key_prefix}_chal_{app['id']}")


def _render_ranked_sections(apps_list: list[dict], key_prefix: str, settings_obj: Settings, db_obj: ApplicationDB) -> None:
    open_jobs = [a for a in apps_list if a.get("source") != "custom_url"]
    cold_companies = [a for a in apps_list if a.get("source") == "custom_url"]

    def _job_rank_key(a: dict) -> tuple[int, int, int]:
        rec = ""
        if a.get("audit_report_json"):
            try:
                rec = json.loads(a["audit_report_json"]).get("action_recommendation", "")
            except Exception:
                pass
        return (1 if rec == "AUTO-APPLY" else 0, int(a.get("ats_pass_score") or 0), int(a.get("match_score") or 0))

    open_jobs.sort(key=_job_rank_key, reverse=True)
    cold_companies.sort(
        key=lambda a: (1 if a.get("contact_email") else 0, int(a.get("ats_pass_score") or 0), int(a.get("match_score") or 0)),
        reverse=True,
    )

    st.subheader("🎯 Top Ranked Open Internships (#1 Best Fit → Down)")
    if open_jobs:
        for idx, app_item in enumerate(open_jobs, start=1):
            _render_application_card(app_item, key_prefix=f"{key_prefix}_open", rank_num=idx, settings_obj=settings_obj, db_obj=db_obj)
    else:
        st.info("No direct open internship postings matched your CV keywords in this run — check the Good-Fit Companies for Cold Outreach below!")

    st.subheader("🏢 Good-Fit Companies for Cold Outreach (Email, Draft & Tailored CV Ready)")
    st.caption("Companies matching your CV's field even if no open internship is currently posted. Review the recipient email, attach your tailored CV, and reach out directly.")
    if cold_companies:
        for idx, comp_item in enumerate(cold_companies, start=1):
            _render_application_card(comp_item, key_prefix=f"{key_prefix}_cold", rank_num=idx, settings_obj=settings_obj, db_obj=db_obj)
    else:
        st.info("Enable 'Curated Major Companies' or 'Include 500+ Startups' to generate cold-outreach targets in your field.")


# Theme switcher in top-right (dark-first default)
top_l, top_r = st.columns([4, 1])
with top_r:
    theme_mode = st.selectbox("Theme", ["Dark", "System", "Light"], index=0, label_visibility="collapsed")
_inject_theme_css(theme_mode)

server_settings = Settings()
analytics = AnalyticsDB(database_url=server_settings.database_url)
portal_param = st.query_params.get("portal", "")

# ==============================================================================
# HIDDEN OWNER TRAFFIC ROUTE (?portal=<ADMIN_ROUTE_KEY>)
# ==============================================================================
is_valid_admin_route = bool(
    server_settings.admin_route_key
    and server_settings.admin_password
    and server_settings.admin_username
    and portal_param
    and hmac.compare_digest(portal_param, server_settings.admin_route_key)
)
if is_valid_admin_route:
    st.markdown(
        """
        <div class="glass-hero">
          <h1>🔒 InternPilot AI — Owner Traffic Monitor</h1>
          <p>Private aggregate usage dashboard. Zero CVs, emails, or API keys are ever collected or stored.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    remaining = analytics.is_admin_locked()
    if remaining > 0:
        st.error(f"Too many failed attempts. Try again in {remaining}s.")
        st.stop()

    if not st.session_state.get("is_admin"):
        with st.form("admin_login_form"):
            u_in = st.text_input("Username")
            p_in = st.text_input("Password", type="password")
            if st.form_submit_button("Sign In", type="primary"):
                ok_user = hmac.compare_digest(u_in.strip(), server_settings.admin_username)
                ok_pass = hmac.compare_digest(p_in, server_settings.admin_password)
                if ok_user and ok_pass:
                    analytics.clear_admin_failures()
                    st.session_state["is_admin"] = True
                    st.rerun()
                else:
                    locked_for = analytics.record_admin_failure(max_attempts=5, lock_seconds=300)
                    if locked_for > 0:
                        st.error(f"Too many failed attempts. Locked for {locked_for // 60} minutes.")
                    else:
                        st.error("Invalid credentials.")
        st.stop()

    traffic = analytics.get_summary()
    t1, t2, t3, t4 = st.columns(4)
    t1.metric("Unique Visitors", traffic["unique_visitors"])
    t2.metric("Consented Visits", traffic["total_visits"])
    t3.metric("Total Bot Runs", traffic["total_runs"])
    t4.metric("Jobs Discovered", traffic["total_discovered"])

    if traffic["daily"]:
        st.markdown("### Daily Visitors & Bot Runs")
        st.bar_chart(traffic["daily"], x="day", y=["visitors", "runs"])

    c_reg, c_rec = st.columns(2)
    with c_reg:
        if traffic["regions"]:
            st.markdown("### Popular Target Regions")
            st.dataframe(traffic["regions"], use_container_width=True)
    with c_rec:
        if traffic["recent"]:
            st.markdown("### Recent Anonymous Events")
            st.dataframe(traffic["recent"], use_container_width=True)

    st.markdown(
        """
        <div class="app-footer">
          Made by <strong>Fiyinfoluwa Akinyemi</strong> · <a href="?">Back to Public App</a>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.stop()

# ==============================================================================
# PUBLIC MULTI-USER APP (Isolated Session + Legal Terms & Privacy Gate)
# ==============================================================================
if "session_id" not in st.session_state:
    cleanup_old_sessions(max_age_hours=24)
    st.session_state["session_id"] = uuid.uuid4().hex[:12]
if "profile" not in st.session_state:
    st.session_state["profile"] = load_profile(PROFILE_TEMPLATE_PATH)

session_id: str = st.session_state["session_id"]
profile: dict = st.session_state["profile"]
db_path, cvs_dir = get_session_paths(session_id)
db = ApplicationDB(db_path=db_path)

st.markdown(
    """
    <div class="glass-hero">
      <h1>⚡ InternPilot AI — Smart Internship Apply Bot</h1>
      <p>Discover summer &amp; SIWES internships across 2,700+ companies &amp; startups in Nigeria, UK, Taiwan &amp; Europe — audit your fit with strict ATS rules, tailor a clean PDF CV per role, and send or open 1-click Gmail drafts.</p>
      <div class="step-pills">
        <span class="step-pill">1. Accept Terms &amp; Privacy</span>
        <span class="step-pill">2. Upload CV &amp; Pick Country</span>
        <span class="step-pill">3. Search, Tailor &amp; Apply</span>
        <span class="step-pill">🔒 Zero-Leak Isolated Session</span>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Legal Terms & Privacy Consent Gate (GDPR / NDPR compliant)
if not st.session_state.get("accepted_terms"):
    with st.container(border=True):
        st.subheader("📜 Terms of Use & Privacy Policy")
        st.markdown(
            """
            Before using **InternPilot AI**, please review and accept how your data is handled:
            - **Your CV, Email & API Keys Stay Private:** Your uploaded CV, email address, phone number, generated PDFs, and API keys are stored **only in your isolated temporary session** and are never logged, shared with other users, or sold.
            - **Usage & Name Analytics (With Your Consent):** When you run the bot, we log the **Display Name** you entered alongside aggregate usage metrics (hashed session ID, page visits, selected region/duration/work mode, and job counts) in the owner's private analytics dashboard so the owner can see who is using the service and monitor traffic. **We never log your CV text, email address, phone number, or API keys.**
            - **User Responsibility:** You are responsible for reviewing tailored CVs and application emails before sending, and for complying with third-party job portal terms.
            - **No Guarantee:** ATS pass estimates and interview odds are advisory estimates only and do not guarantee employment.
            """
        )
        agree = st.checkbox("I have read and accept the Terms of Use & Privacy Policy.")
        if st.button("Continue to InternPilot AI →", type="primary", disabled=not agree):
            st.session_state["accepted_terms"] = True
            try:
                analytics.record_visit(session_id)
            except Exception:
                pass
            st.rerun()
    st.markdown(
        """
        <div class="app-footer">
          Made by <strong>Fiyinfoluwa Akinyemi</strong> ·
          <a href="https://inventorfiyin.github.io/" target="_blank">Portfolio</a> ·
          <a href="https://github.com/inventorfiyin" target="_blank">GitHub</a>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.stop()

with st.sidebar:
    st.header("🔑 AI & Email Setup")
    st.caption("Everything stays in your private browser session.")

    model_options = ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.5-pro", "gemini-2.5-flash", "Custom"]
    selected_model = st.selectbox("Gemini AI Model", model_options, index=0)
    gemini_model = (
        st.text_input("Custom Model ID", value="gemini-3.5-flash-lite")
        if selected_model == "Custom"
        else selected_model
    )

    user_gemini_key = st.text_input(
        "Gemini API Key (Optional — fallback built in)",
        value=st.session_state.get("gemini_key", ""),
        type="password",
        help="Free at https://aistudio.google.com/apikey",
    )
    st.session_state["gemini_key"] = user_gemini_key
    effective_gemini_key = user_gemini_key or server_settings.gemini_api_key

    if st.button("Test Gemini Connection", use_container_width=True):
        if not effective_gemini_key:
            st.info("No key entered — built-in Local ATS Fallback Engine will be used.")
        else:
            try:
                from google import genai
                client = genai.Client(api_key=effective_gemini_key)
                client.models.generate_content(model=gemini_model, contents="Reply OK")
                st.success(f"Connected ({gemini_model})!")
            except Exception:
                st.error("Connection failed. Built-in Local ATS Fallback Engine will handle runs automatically.")

    with st.expander("📧 Optional: Connect Gmail (for Auto-Send)"):
        st.caption("Skip this if you want 1-click **Gmail Draft** buttons instead.")
        smtp_user = st.text_input("Your Gmail", value=st.session_state.get("smtp_user", ""), placeholder="you@gmail.com")
        smtp_pass = st.text_input("Gmail App Password (16 chars)", value=st.session_state.get("smtp_pass", ""), type="password")
        smtp_host = st.selectbox(
            "Email Provider (Allowlisted)",
            ["smtp.gmail.com", "smtp.office365.com", "smtp-mail.outlook.com", "smtp.mail.yahoo.com", "smtp.zoho.com"],
            index=0,
        )
        smtp_port = st.number_input("SMTP Port", value=587, step=1)
        st.session_state["smtp_user"] = smtp_user
        st.session_state["smtp_pass"] = smtp_pass

    with st.expander("🔍 Optional: LinkedIn & Indeed Key"):
        user_jsearch_key = st.text_input(
            "RapidAPI JSearch Key",
            value=st.session_state.get("jsearch_key", ""),
            type="password",
        )
        st.session_state["jsearch_key"] = user_jsearch_key
        effective_jsearch_key = user_jsearch_key or server_settings.rapidapi_jsearch_key

    st.markdown("---")
    if st.button("🗑️ Clear My Session Data", use_container_width=True):
        session_dir = db_path.parent
        if session_dir.exists():
            shutil.rmtree(session_dir, ignore_errors=True)
        st.session_state["profile"] = load_profile(PROFILE_TEMPLATE_PATH)
        st.session_state["session_id"] = uuid.uuid4().hex[:12]
        st.rerun()

settings = Settings(
    gemini_api_key=effective_gemini_key,
    gemini_model=gemini_model,
    smtp_host=smtp_host,
    smtp_port=int(smtp_port),
    smtp_user=smtp_user,
    smtp_password=smtp_pass,
    sender_name=profile.get("full_name", ""),
    rapidapi_jsearch_key=effective_jsearch_key,
    adzuna_app_id="",
    adzuna_app_key="",
)

if "active_step" not in st.session_state:
    st.session_state["active_step"] = 1

nav1, nav2, nav3 = st.columns(3)
with nav1:
    if st.button("1️⃣ Your CV & Preferences", type="primary" if st.session_state["active_step"] == 1 else "secondary", use_container_width=True):
        st.session_state["active_step"] = 1
        st.rerun()
with nav2:
    if st.button("2️⃣ Search & Apply", type="primary" if st.session_state["active_step"] == 2 else "secondary", use_container_width=True):
        st.session_state["active_step"] = 2
        st.rerun()
with nav3:
    if st.button("3️⃣ Drafts, ATS Audit & Links", type="primary" if st.session_state["active_step"] == 3 else "secondary", use_container_width=True):
        st.session_state["active_step"] = 3
        st.rerun()

st.markdown("---")
active_step = st.session_state["active_step"]

if active_step == 1:
    st.subheader("Upload Your CV & Pick Internship Preferences")

    uploaded_pdf = st.file_uploader("Upload your CV (PDF, max 5 MB) — extracts text automatically", type=["pdf"])
    if uploaded_pdf is not None:
        if uploaded_pdf.size > 5 * 1024 * 1024:
            st.error("PDF file is too large (max 5 MB).")
        else:
            try:
                extracted = extract_text_from_pdf(uploaded_pdf.read())
                if extracted:
                    profile["master_cv_text"] = extracted
                    detected_domain, detected_kws = extract_cv_keywords_and_domain(extracted)
                    profile["keywords"] = detected_kws
                    st.success(f"Extracted CV ({len(extracted)} chars) and auto-detected field: **{detected_domain}** ({', '.join(detected_kws[:6])}). Click **Save** below.")
                else:
                    st.warning("No text found in PDF. Please paste your CV text below.")
            except Exception:
                st.error("Could not read that PDF. Please paste your CV text below.")

    track_choice = st.selectbox("What type of internship do you want?", list(JOB_TRACKS.keys()), index=0)

    with st.form("profile_form"):
        c1, c2 = st.columns(2)
        with c1:
            full_name = st.text_input("Full Name *", value=profile.get("full_name", ""), placeholder="e.g. Chinedu Okafor")
            email = st.text_input("Your Email *", value=profile.get("email", ""), placeholder="e.g. chinedu@gmail.com")
            grad_year = st.text_input("Academic Level & Graduation", value=profile.get("grad_year", "Undergraduate (Expected 2028)"))
            location = st.text_input("Location & Visa Status", value=profile.get("location", ""), placeholder="e.g. Lagos, Nigeria (Open to relocation)")
        with c2:
            cgpa = st.text_input(
                "Academic Result / CGPA (optional — added ONLY if company asks, e.g. Chevron/Aradel)",
                value=profile.get("cgpa", ""),
                placeholder="e.g. 4.65 / 5.00 (First Class)",
            )
            github_username = st.text_input("GitHub Username (optional)", value=profile.get("github_username", ""))
            portfolio_url = st.text_input("Portfolio URL (optional)", value=profile.get("portfolio_url", ""))
            linkedin_url = st.text_input("LinkedIn URL (optional)", value=profile.get("linkedin_url", ""))

        d1, d2, d3, d4 = st.columns(4)
        with d1:
            cur_dur = profile.get("internship_duration", DURATION_OPTIONS[0])
            internship_duration = st.selectbox("Duration / Season", DURATION_OPTIONS, index=DURATION_OPTIONS.index(cur_dur) if cur_dur in DURATION_OPTIONS else 0)
        with d2:
            country_keys = list(REGION_MAP.keys())
            cur_country = profile.get("target_country", country_keys[0])
            target_country = st.selectbox("Target Country / Region", country_keys, index=country_keys.index(cur_country) if cur_country in country_keys else 0)
        with d3:
            comp_keys = list(COMPANY_TYPES.keys())
            cur_comp = profile.get("company_type_label", comp_keys[0])
            company_type_label = st.selectbox("Company Type / Industry", comp_keys, index=comp_keys.index(cur_comp) if cur_comp in comp_keys else 0)
        with d4:
            cur_mode = profile.get("work_mode", WORK_MODE_OPTIONS[0])
            work_mode = st.selectbox("Work Mode", WORK_MODE_OPTIONS, index=WORK_MODE_OPTIONS.index(cur_mode) if cur_mode in WORK_MODE_OPTIONS else 0)

        track_kw = JOB_TRACKS[track_choice]
        if not track_kw and profile.get("master_cv_text"):
            _, auto_kws = extract_cv_keywords_and_domain(profile["master_cv_text"])
            default_kw = ", ".join(auto_kws)
        else:
            default_kw = track_kw or ", ".join(profile.get("keywords", ["intern"]))
        keywords_input = st.text_input("Keywords (auto-detected from CV or track — editable)", value=default_kw)
        master_cv_text = st.text_area(
            "Your CV Text *",
            value=profile.get("master_cv_text", ""),
            height=210,
            placeholder="Paste your CV text here (or upload PDF above)...",
        )

        if st.form_submit_button("Save My Profile & Preferences", type="primary"):
            parsed_kws = [k.strip() for k in keywords_input.split(",") if k.strip()]
            if (not track_kw and master_cv_text.strip()) and (not parsed_kws or parsed_kws == ["intern"]):
                _, parsed_kws = extract_cv_keywords_and_domain(master_cv_text)
            profile.update(
                {
                    "full_name": full_name.strip(),
                    "email": email.strip(),
                    "grad_year": grad_year.strip(),
                    "cgpa": cgpa.strip(),
                    "location": location.strip(),
                    "internship_duration": internship_duration,
                    "target_country": target_country,
                    "company_type_label": company_type_label,
                    "work_mode": work_mode,
                    "github_username": github_username.strip(),
                    "portfolio_url": portfolio_url.strip(),
                    "linkedin_url": linkedin_url.strip(),
                    "keywords": parsed_kws,
                    "master_cv_text": master_cv_text.strip(),
                }
            )
            st.success(f"Saved! Active keywords: {', '.join(parsed_kws[:6])}. Go to **2️⃣ Search & Apply**.")

    b1, b2 = st.columns(2)
    with b1:
        if st.button("Sync GitHub Repositories", use_container_width=True):
            if not profile.get("github_username"):
                st.warning("Save a GitHub username first.")
            else:
                try:
                    with st.spinner("Syncing GitHub..."):
                        profile["github_summary"] = fetch_github_summary(profile["github_username"])
                    st.success("GitHub synced!")
                except Exception:
                    st.error("Could not fetch GitHub repos.")
    with b2:
        if st.button("Sync Portfolio Website", use_container_width=True):
            if not profile.get("portfolio_url"):
                st.warning("Save a Portfolio URL first.")
            else:
                try:
                    with st.spinner("Syncing portfolio..."):
                        profile["portfolio_summary"] = fetch_portfolio_summary(profile["portfolio_url"])
                    st.success("Portfolio synced!")
                except Exception:
                    st.error("Could not fetch portfolio URL.")

    if profile.get("github_summary") or profile.get("portfolio_summary"):
        with st.expander("👀 Preview Synced GitHub & Portfolio Data (Included in AI CV Tailoring)"):
            if profile.get("github_summary"):
                st.text(profile["github_summary"])
            if profile.get("portfolio_summary"):
                st.text(profile["portfolio_summary"][:1500])

    st.markdown("")
    if st.button("Next: 2️⃣ Search & Apply →", type="primary", use_container_width=True):
        st.session_state["active_step"] = 2
        st.rerun()

elif active_step == 2:
    if st.button("← Back to 1️⃣ Your CV & Preferences"):
        st.session_state["active_step"] = 1
        st.rerun()
    st.subheader("Fast Internship Search & ATS Tailor")

    if not profile.get("master_cv_text"):
        st.warning("⚠️ Add your CV in **1️⃣ Your CV & Preferences** first.")

    # Putting controls inside st.form prevents screen dimming/reruns while adjusting +/- counters
    with st.form("search_run_form"):
        col1, col2 = st.columns(2)
        with col1:
            keywords_str = st.text_input("Search Keywords", value=", ".join(profile.get("keywords", ["engineering", "intern"])))
            region_keys = list(REGION_MAP.keys())
            saved_region = profile.get("target_country", region_keys[0])
            region_label = st.selectbox("Target Country / Region", region_keys, index=region_keys.index(saved_region) if saved_region in region_keys else 0)
            comp_keys = list(COMPANY_TYPES.keys())
            saved_comp = profile.get("company_type_label", comp_keys[0])
            run_company_type_label = st.selectbox("Company Type / Industry", comp_keys, index=comp_keys.index(saved_comp) if saved_comp in comp_keys else 0)
            min_score = st.slider("Auto-Apply Threshold (Match %)", 0, 100, int(profile.get("min_match_score", 75)))
            c_s1, c_s2 = st.columns(2)
            with c_s1:
                max_apps = st.number_input("Max internships to audit", 1, 50, 20)
            with c_s2:
                max_sites = st.number_input("Company websites to scan", 0, 100, 40, help="Rotates across 2,700+ companies & startups without repeating.")

        with col2:
            st.markdown("**Search Sources (Parallel & Fast)**")
            use_live_web = st.checkbox("Live Web Search (Open Internet Internships)", value=True)
            use_startups = st.checkbox("Include 2,700+ Companies & Startups (Less Crowded)", value=True)
            use_custom = st.checkbox("Curated Major Employers (Nigeria, UK, Taiwan, EU)", value=True)
            use_ats = st.checkbox("Tech & Hardware ATS Boards (Greenhouse / Lever / Ashby)", value=True)
            use_jsearch = st.checkbox("LinkedIn, Indeed & Glassdoor (RapidAPI JSearch)", value=bool(settings.rapidapi_jsearch_key))
            use_remotive = st.checkbox("Remotive (Software/Remote API)", value=True)
            use_arbeitnow = st.checkbox("Arbeitnow (Europe/Remote API)", value=True)

        delivery_choice = st.radio(
            "Email & Draft Mode",
            options=[
                "Generate Tailored CV + 1-Click Gmail Drafts (No Gmail password needed)",
                "Email Tailored CV + Draft to MY inbox",
                "Auto-send directly to companies (requires Gmail App Password in sidebar)",
            ],
            index=0,
        )
        dry_run = st.toggle("Dry Run (turn ON only to test without sending real SMTP emails)", value=False)

        if not settings.gemini_api_key:
            st.info("ℹ️ No Gemini API key entered — using the **Built-in Local ATS Fallback Engine** (works offline, no key needed).")

        ready_to_run = bool(profile.get("master_cv_text"))
        submitted = st.form_submit_button("⚡ Start Fast Bot Run", type="primary", disabled=not ready_to_run)

    if submitted:
        delivery_mode = "auto_send" if "Auto-send" in delivery_choice else ("draft_to_self" if "MY inbox" in delivery_choice else "draft_only")
        kw_list = [k.strip() for k in keywords_str.split(",") if k.strip()]
        log_box = st.empty()
        logs: list[str] = []

        def _log(msg: str) -> None:
            logs.append(msg)
            log_box.code("\n".join(logs[-18:]), language="text")

        with st.spinner("Searching live web + 2,700+ companies/startups and running ATS audit..."):
            summary = run_pipeline(
                profile=profile,
                settings=settings,
                keywords=kw_list,
                min_match_score=min_score,
                max_applications=int(max_apps),
                dry_run=dry_run,
                delivery_mode=delivery_mode,
                region=REGION_MAP[region_label],
                company_type=COMPANY_TYPES[run_company_type_label],
                use_remotive=use_remotive,
                use_arbeitnow=use_arbeitnow,
                use_ats=use_ats,
                use_jsearch=use_jsearch,
                use_adzuna=False,
                use_custom_urls=use_custom,
                include_startups=use_startups,
                use_live_web=use_live_web,
                max_custom_urls=int(max_sites),
                db=db,
                output_dir=cvs_dir,
                log_fn=_log,
            )

        try:
            analytics.record_run(
                session_id=session_id,
                region=REGION_MAP[region_label],
                duration=profile.get("internship_duration", ""),
                work_mode=profile.get("work_mode", ""),
                discovered=summary.discovered,
                matched=summary.matched,
                hold_review=summary.hold_review,
                user_name=profile.get("full_name", ""),
            )
        except Exception:
            pass

        st.success(
            f"Finished! Discovered: {summary.discovered} | Auto-Apply: {summary.matched} | "
            f"Drafts/Portal Ready: {summary.ready_portal} | Hold/Review: {summary.hold_review} | "
            f"Filtered Out: {summary.skipped}"
        )

        if summary.discovered_rows:
            st.session_state["last_discovered_rows"] = summary.discovered_rows

        recent_apps = [a for a in db.list_applications(limit=40) if a["status"] != "skipped"]
        if recent_apps:
            _render_ranked_sections(recent_apps, key_prefix="run", settings_obj=settings, db_obj=db)
        else:
            st.info("No internships passed the strict location, season, and >=50% match filters in this run. Try broadening keywords or increasing 'Company websites to scan'.")

        if st.session_state.get("last_discovered_rows"):
            with st.expander(f"🌐 All Discovered Company Jobs, Links & Found Emails ({len(st.session_state['last_discovered_rows'])})"):
                st.dataframe(
                    st.session_state["last_discovered_rows"],
                    use_container_width=True,
                    column_config={"Apply / Career URL": st.column_config.LinkColumn("Apply / Career URL")},
                )

        nav_b1, nav_b2 = st.columns(2)
        with nav_b1:
            if st.button("← Back to 1️⃣ Edit CV & Filters", use_container_width=True, key="step2_back_btm"):
                st.session_state["active_step"] = 1
                st.rerun()
        with nav_b2:
            if st.button("Go to 3️⃣ Saved Drafts & Audits →", use_container_width=True, key="step2_next_btm"):
                st.session_state["active_step"] = 3
                st.rerun()

elif active_step == 3:
    b_top1, b_top2 = st.columns(2)
    with b_top1:
        if st.button("← Back to 2️⃣ Search & Apply", use_container_width=True, key="step3_back2"):
            st.session_state["active_step"] = 2
            st.rerun()
    with b_top2:
        if st.button("← Back to 1️⃣ Your CV & Preferences", use_container_width=True, key="step3_back1"):
            st.session_state["active_step"] = 1
            st.rerun()
    st.subheader("Your Tailored CVs, 1-Click Gmail Drafts & ATS Audits")
    stats = db.get_stats()
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Audited", stats.get("total", 0))
    m2.metric("Emailed / Inbox", stats.get("sent", 0) + stats.get("draft_emailed_to_user", 0))
    m3.metric("Drafts & Portals", stats.get("dry_run", 0) + stats.get("draft_saved", 0) + stats.get("tailored_no_email", 0) + stats.get("hold_review", 0))
    m4.metric("Filtered Out", stats.get("skipped", 0))

    apps = [a for a in db.list_applications() if a["status"] != "skipped"]
    if not apps:
        st.info("No results yet. Go back to **2️⃣ Search & Apply** to run the bot.")
    else:
        _render_ranked_sections(apps, key_prefix="tab3", settings_obj=settings, db_obj=db)

    st.markdown("")
    if st.button("← Back to 2️⃣ Search & Apply", use_container_width=True, key="step3_back_btm"):
        st.session_state["active_step"] = 2
        st.rerun()

st.markdown(
    """
    <div class="app-footer">
      Made by <strong>Fiyinfoluwa Akinyemi</strong> ·
      <a href="https://inventorfiyin.github.io/" target="_blank">Portfolio</a> ·
      <a href="https://github.com/inventorfiyin" target="_blank">GitHub</a>
    </div>
    """,
    unsafe_allow_html=True,
)
