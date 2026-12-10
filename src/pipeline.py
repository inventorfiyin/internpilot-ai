"""End-to-end internship discovery, Python pre-filter, strict ATS audit, CV tailoring, and email pipeline."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from src.ai_engine import AIEngine, local_evaluate_and_tailor
from src.config import TAILORED_CVS_DIR, Settings, load_company_urls
from src.database import ApplicationDB
from src.emailer import send_application_email
from src.job_discovery import JobListing, discover_all_jobs
from src.pdf_generator import generate_cv_pdf
from src.profile_builder import build_candidate_context, extract_cv_keywords_and_domain

HARD_REJECT_PATTERNS = [
    (r"\b(phd|doctorate|postgraduate|master'?s\s+required)\b", "Requires postgraduate/PhD degree"),
    (r"\b(10|8|7|5|4|3|2)\+?\s+years\s+(of\s+)?experience\b", "Requires multi-year experience (not undergraduate internship)"),
    (r"\b(senior|sr\.|staff|principal|director|vp|head\s+of|manager|lead\s+engineer)\b", "Senior/non-internship role"),
    (r"\b(graduate\s+(program|programme|scheme|trainee|engineer|analyst|role|developer)|new\s+grad|nysc|corps\s+member)\b", "Graduate/NYSC role (user is undergraduate)"),
    (r"\b(us\s+citizen(ship)?\s+(only|required)|security\s+clearance\s+required)\b", "Restricted work authorization"),
]

INTERNSHIP_SIGNAL_RE = re.compile(
    r"\b(intern|internship|co-op|coop|siwes|industrial\s+training|industrial\s+placement|student|undergraduate|summer\s+202\d)\b",
    re.IGNORECASE,
)


OFF_SEASON_SUMMER_RE = re.compile(
    r"\b(jan(uary)?[\s\-–/]+(jun(e)?|may|apr(il)?)|feb(ruary)?[\s\-–/]+(jun(e)?|jul(y)?)|spring\s+202\d|winter\s+202\d|fall\s+202\d|autumn\s+202\d|sep(tember)?[\s\-–/]+dec(ember)?|oct(ober)?[\s\-–/]+mar(ch)?)\b",
    re.IGNORECASE,
)

USA_LOCATION_RE = re.compile(
    r"\b(united\s+states|u\.s\.a?\.?|usa|san\s+francisco|new\s+york|nyc|seattle|austin|boston|chicago|los\s+angeles|mountain\s+view|palo\s+alto|menlo\s+park|sunnyvale|california|texas|massachusetts|washington,\s*dc|atlanta|denver|,\s*(ca|ny|tx|wa|ma|il|ga|co|fl|va|nc))\b",
    re.IGNORECASE,
)


def passes_pre_filter(
    job: JobListing,
    profile: dict,
    keywords: list[str] | None = None,
    region: str = "All",
) -> tuple[bool, str]:
    """Strict undergraduate-internship filter: blocks graduate/senior, off-season, and wrong-country roles."""
    title_lower = job.title.lower()
    loc_lower = (job.location or "").lower()
    combined = f"{job.title} {job.location} {job.description}".lower()

    for pattern, reason in HARD_REJECT_PATTERNS:
        if re.search(pattern, title_lower if "senior" in pattern else combined):
            return False, reason

    # Enforce country/visa filter: exclude USA unless user explicitly picked USA
    reg_norm = (region or "All").strip().lower()
    if reg_norm != "usa":
        if USA_LOCATION_RE.search(job.location or "") and "remote" not in loc_lower:
            return False, f"USA-based role excluded ({job.location})"
        if job.source != "custom_url" and re.search(r"\b(located\s+in\s+the\s+united\s+states|us\s+work\s+authorization|authorized\s+to\s+work\s+in\s+the\s+u\.?s\.?)\b", combined):
            return False, "Requires US work authorization"

    # Enforce specific country match when user picked a single country
    country_hints = {
        "nigeria": ("nigeria", "lagos", "abuja", "port harcourt", "ibadan", "kano", "ogun", "enugu", ".ng"),
        "uk": ("uk", "united kingdom", "london", "cambridge", "oxford", "manchester", "edinburgh", "bristol", "birmingham", ".co.uk"),
        "taiwan": ("taiwan", "taipei", "hsinchu", "taichung", "tainan", "kaohsiung", ".tw"),
        "germany": ("germany", "berlin", "munich", "hamburg", "frankfurt", "stuttgart", ".de"),
        "netherlands": ("netherlands", "amsterdam", "eindhoven", "rotterdam", "delft", ".nl"),
        "switzerland": ("switzerland", "zurich", "geneva", "lausanne", "basel", ".ch"),
        "canada": ("canada", "toronto", "vancouver", "montreal", "ottawa", "waterloo", ".ca"),
        "singapore": ("singapore", ".sg"),
        "japan": ("japan", "tokyo", "osaka", "kyoto", "yokohama", ".jp"),
        "australia": ("australia", "sydney", "melbourne", "brisbane", "perth", ".au"),
    }
    if reg_norm in country_hints and job.source != "custom_url":
        hints = country_hints[reg_norm]
        loc_title_url = f"{job.location} {job.title} {job.url}".lower()
        work_mode_pref = (profile.get("work_mode") or "Any").lower()
        allows_global_remote = "remote" in work_mode_pref and "remote" in loc_lower
        if not any(h in loc_title_url for h in hints) and not allows_global_remote:
            return False, f"Located outside target country ({region})"

    # Enforce undergraduate internship-only on job boards (custom_url company sites are allowed for cold outreach)
    if job.source != "custom_url":
        if not INTERNSHIP_SIGNAL_RE.search(f"{job.title} {' '.join(job.tags)} {job.description[:1000]}"):
            return False, "Not an undergraduate internship posting"

        # Strict keyword correlation: at least 1 specific user keyword (beyond generic 'intern'/'engineering') must match
        generic_words = {"intern", "internship", "engineering", "engineer", "student", "summer", "2027"}
        kw_list = [k.strip().lower() for k in (keywords or profile.get("keywords", [])) if k.strip() and k.strip().lower() not in generic_words]
        if kw_list:
            text_for_kw = f"{job.title} {' '.join(job.tags)} {job.description[:1500]}".lower()
            if not any(k in text_for_kw for k in kw_list):
                return False, "Does not match your specific discipline keywords"

    work_mode = (profile.get("work_mode") or "Any").lower()
    if "remote" in work_mode and "any" not in work_mode:
        if "onsite only" in combined or "on-site only" in combined:
            return False, "Onsite-only role (user selected Remote)"
    elif "onsite" in work_mode and "any" not in work_mode:
        if "fully remote" in combined or "remote only" in combined:
            return False, "Remote-only role (user selected Onsite)"

    # Smart duration & season filter:
    # If user picked Summer (June-September, 3 months), block off-season cycles (Jan-Jun, Spring, Winter, Fall)
    # and strict 12-month / minimum-6-month-mandatory roles, while allowing up to 6 months / 3-6 months.
    duration = (profile.get("internship_duration") or "").lower()
    if "3 month" in duration or "summer" in duration:
        if OFF_SEASON_SUMMER_RE.search(combined):
            return False, "Off-season dates (e.g., Jan-Jun/Spring/Fall; user selected Summer Jun-Sep)"
        if re.search(r"\b(12[\s-]+months?|1[\s-]+year\s+(placement|internship|co-op)|year\s+in\s+industry)\b", combined):
            return False, "Requires 12-month / 1-year placement (user selected 3-month Summer)"
        if re.search(r"\b(minimum|at\s+least|min\.?)\s+6\s+months?\b", combined):
            return False, "Requires minimum 6 months mandatory (user selected 3-month Summer)"
    elif "6 month" in duration:
        if re.search(r"\b(12[\s-]+months?\s+(only|required|mandatory)|1[\s-]+year\s+(only|mandatory))\b", combined):
            return False, "Requires 12 months mandatory (user selected 6 months)"

    return True, ""


INDUSTRY_URL_HINTS = {
    "oil_gas_energy": ("chevron", "shell", "total", "exxon", "nlng", "aradel", "seplat", "oando", "slb", "halliburton", "bakerhughes", "saipem", "technip", "nnpc", "energy", "power", "solar", "ransource", "daystar", "arnergy", "bp", "equinor", "eni", "repsol", "vestas", "orsted"),
    "fintech_banking": ("paystack", "flutterwave", "moniepoint", "kuda", "opay", "piggyvest", "cowrywise", "carbon", "fairmoney", "paga", "nomba", "remita", "interswitch", "monzo", "revolut", "wise", "starling", "stripe", "adyen", "klarna", "access", "gtbank", "zenith", "uba", "firstbank", "stanbic", "barclays", "hsbc", "rbc", "dbs"),
    "automotive_ev": ("jaguar", "landrover", "mclaren", "williams", "astonmartin", "bentley", "mercedes", "redbull", "polestar", "volvo", "bmw", "bosch", "continental", "zf", "valeo", "forvia", "hella", "mahle", "toyota", "honda", "nissan", "mazda", "porsche", "audi", "rivian", "arrival", "gogoro", "wayve", "max.ng", "moove", "roam", "spiro"),
    "embedded_semiconductor": ("arm", "tsmc", "mediatek", "nxp", "infineon", "st.com", "nordicsemi", "renesas", "asml", "qualcomm", "analog", "ti.com", "microchip", "espressif", "realtek", "novatek", "umc", "raspberrypi", "xmos", "graphcore", "u-blox", "sensirion", "delta", "advantech", "moxa"),
    "software_ai": ("gitlab", "figma", "linear", "notion", "vercel", "supabase", "anthropic", "openai", "perplexity", "mistral", "huggingface", "databricks", "cloudflare", "sentry", "datadog", "shopify", "atlassian", "canva", "andela", "seamfix"),
    "telecom_network": ("mtn", "airtel", "gloworld", "9mobile", "mainone", "ihs", "ericsson", "huawei", "vodafone", "bt.com", "nokia", "orange", "swisscom", "telus", "rogers", "singtel"),
    "chemical_pharma": ("basf", "dow", "sabic", "covestro", "evonik", "arkema", "solvay", "ineos", "johnsonmatthey", "croda", "astrazeneca", "gsk", "roche", "novartis", "sanofi", "bayer", "fidson", "emzor", "may-baker", "notore", "indorama", "lafarge", "dangote", "unilever", "nestle"),
    "construction_civil": ("julius-berger", "arup", "mottmac", "atkins", "wsp", "balfour", "laing", "kier", "mace", "costain", "skanska", "jacobs", "vinci", "bouygues", "strabag", "stantec", "aecon", "pcl", "setraco", "cappa"),
    "media_english": ("bbc", "guardian", "economist", "ft.com", "reuters", "penguin", "bloomsbury", "harpercollins", "oup", "cambridge.org", "pearson", "elsevier", "springer", "channels", "arise", "punch", "cable", "premiumtimes", "techcabal", "stears", "zikoko"),
    "policy_ngo": ("undp", "unicef", "who.int", "afdb", "ecowas", "chathamhouse", "odi.org", "budgit", "sbmintel", "nesgroup", "yiaga", "amnesty", "oxfam", "savethechildren", "redcross", "un.org", "oecd", "worldbank", "imf.org", "icrc"),
}


def prioritize_urls_by_industry(urls: list[str], company_type: str, cv_domain: str) -> list[str]:
    """Prioritize company/startup URLs matching the chosen industry, or CV domain when 'any'."""
    key = (company_type or "any").strip().lower()
    if key == "any":
        domain_to_industry = {
            "embedded": "embedded_semiconductor",
            "chemical": "chemical_pharma",
            "mechanical": "automotive_ev",
            "civil": "construction_civil",
            "electrical": "oil_gas_energy",
            "software": "software_ai",
            "english": "media_english",
            "political_science": "policy_ngo",
            "industrial_math": "fintech_banking",
            "business": "fintech_banking",
        }
        key = domain_to_industry.get(cv_domain, "any")

    hints = INDUSTRY_URL_HINTS.get(key)
    if not hints:
        return urls
    matching = [u for u in urls if any(h in u.lower() for h in hints)]
    others = [u for u in urls if u not in set(matching)]
    return matching + others


@dataclass
class PipelineSummary:
    discovered: int = 0
    already_seen: int = 0
    pre_filtered: int = 0
    matched: int = 0
    sent: int = 0
    ready_portal: int = 0
    hold_review: int = 0
    skipped: int = 0
    failed: int = 0
    warnings: list[str] | None = None
    discovered_rows: list[dict] | None = None


def run_pipeline(
    profile: dict,
    settings: Settings,
    keywords: list[str] | None = None,
    min_match_score: int | None = None,
    max_applications: int = 10,
    dry_run: bool = True,
    delivery_mode: str = "draft_only",
    region: str = "All",
    company_type: str = "any",
    use_remotive: bool = True,
    use_arbeitnow: bool = True,
    use_ats: bool = True,
    use_jsearch: bool = True,
    use_adzuna: bool = True,
    use_custom_urls: bool = True,
    include_startups: bool = True,
    use_live_web: bool = True,
    max_custom_urls: int = 15,
    db: ApplicationDB | None = None,
    output_dir: Path | None = None,
    ai_engine: AIEngine | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> PipelineSummary:
    """Run one full cycle: discover -> pre-filter -> concurrent 5-step ATS audit -> PDF -> send/hold."""
    log = log_fn or (lambda msg: None)
    db = db or ApplicationDB()
    ai: AIEngine | None = ai_engine
    if ai is None and settings.gemini_api_key:
        try:
            ai = AIEngine(api_key=settings.gemini_api_key, model=settings.gemini_model)
        except Exception as exc:
            log(f"[Fallback Mode] Could not initialize Gemini ({exc}); using built-in local ATS engine.")
            ai = None
    elif ai is None:
        log("[Fallback Mode] No Gemini API key provided; using built-in local ATS engine.")

    cv_domain, cv_kws = extract_cv_keywords_and_domain(profile.get("master_cv_text", ""))
    kw = keywords if (keywords is not None and len(keywords) > 0) else (profile.get("keywords") or cv_kws)
    # Merge CV-extracted keywords when user chose generic/custom keywords
    kw_lower_set = {k.strip().lower() for k in kw if k.strip()}
    is_software_user = cv_domain == "software" or bool(kw_lower_set & {"software", "python", "react", "javascript", "fullstack", "backend", "frontend", "web"})

    eff_remotive = use_remotive and is_software_user
    eff_arbeitnow = use_arbeitnow and is_software_user
    if (use_remotive or use_arbeitnow) and not is_software_user:
        log(f"Skipping software-only boards (Remotive/Arbeitnow) for {cv_domain} profile so you only see relevant roles.")

    threshold = min_match_score if min_match_score is not None else int(profile.get("min_match_score", 75))
    candidate_context = build_candidate_context(profile)
    company_urls = load_company_urls(region=region, include_startups=include_startups) if (use_custom_urls or include_startups) else []
    if company_urls:
        company_urls = prioritize_urls_by_industry(company_urls, company_type=company_type, cv_domain=cv_domain)

    existing_rows = db.list_applications(limit=1000)
    seen_domains = {
        r["external_id"].split(":", 1)[1].lower()
        for r in existing_rows
        if r.get("external_id", "").startswith("custom:")
    }

    log(f"Searching internships ({region}) with keywords: {', '.join(kw)}...")
    jobs, warnings = discover_all_jobs(
        keywords=kw,
        settings=settings,
        company_urls=company_urls,
        region=region,
        max_custom_urls=max_custom_urls,
        exclude_domains=seen_domains,
        use_remotive=eff_remotive,
        use_arbeitnow=eff_arbeitnow,
        use_ats=use_ats,
        use_jsearch=use_jsearch,
        use_adzuna=use_adzuna,
        use_custom_urls=use_custom_urls or include_startups,
        use_live_web=use_live_web,
    )
    for w in warnings:
        log(f"[Warning] {w}")

    summary = PipelineSummary(
        discovered=len(jobs),
        warnings=warnings,
        discovered_rows=[
            {
                "Company": j.company,
                "Role / Title": j.title,
                "Source": j.source,
                "Contact Email": j.contact_email or "",
                "Apply / Career URL": j.url,
            }
            for j in jobs[:100]
        ],
    )
    log(f"Discovered {len(jobs)} unique listings. Pre-filtering...")

    candidates: list[JobListing] = []
    for job in jobs:
        if db.already_processed(job.external_id):
            summary.already_seen += 1
            continue

        ok_pre, pre_reason = passes_pre_filter(job, profile, keywords=kw, region=region)
        if not ok_pre:
            summary.pre_filtered += 1
            summary.skipped += 1
            db.upsert_application(
                external_id=job.external_id,
                title=job.title,
                company=job.company,
                location=job.location,
                url=job.url,
                source=job.source,
                contact_email=job.contact_email,
                match_score=0,
                match_reasoning=f"Pre-filtered: {pre_reason}",
                status="skipped",
                notes=pre_reason,
            )
            continue
        candidates.append(job)

    # Rank candidates by keyword relevance in title/description so best fits are audited first
    kw_lower = [k.strip().lower() for k in kw if k.strip()]

    def _relevance(j: JobListing) -> tuple[int, int]:
        t = j.title.lower()
        d = j.description[:1500].lower()
        score = sum(3 for k in kw_lower if k in t) + sum(1 for k in kw_lower if k in d)
        if j.contact_email:
            score += 2
        if j.source in ("live_web", "custom_url", "jsearch"):
            score += 2
        return (score, 1 if "intern" in t else 0)

    candidates.sort(key=_relevance, reverse=True)
    candidates = candidates[:max_applications]

    def _audit_one(j: JobListing):
        fallback_note = ""
        if ai is not None:
            try:
                return ai.evaluate_and_tailor(profile, candidate_context, j, threshold), fallback_note
            except Exception as exc:
                fallback_note = f"  [Fallback Mode for {j.company}] Gemini unavailable ({exc}); used local ATS engine."
        return local_evaluate_and_tailor(profile, candidate_context, j, min_score=threshold), fallback_note

    log(f"Auditing {len(candidates)} internships ({'Gemini AI + Local Fallback' if ai else 'Local ATS Fallback Engine'})...")
    audit_results: list[tuple[JobListing, object]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(_audit_one, job): job for job in candidates}
        for fut in as_completed(futs):
            job = futs[fut]
            try:
                audit_obj, fb_note = fut.result()
                if fb_note:
                    log(fb_note)
                audit_results.append((job, audit_obj))
            except Exception as exc:
                summary.failed += 1
                log(f"  [Error auditing {job.company}] {exc!r}")

    for job, audit in audit_results:

        recipient = job.contact_email or audit.extracted_email
        tailored_cv = audit.tailored_cv

        cvs_dir = output_dir or TAILORED_CVS_DIR
        try:
            pdf_path = generate_cv_pdf(tailored_cv, job.company, job.title, cvs_dir)
        except Exception as exc:
            summary.failed += 1
            log(f"  [Error generating PDF] {exc}")
            continue

        audit_json = json.dumps(
            {
                "hard_filter_passed": audit.hard_filter_passed,
                "interview_probability": audit.interview_probability,
                "action_recommendation": audit.action_recommendation,
                "critical_dealbreakers": audit.critical_dealbreakers,
                "competitive_gaps": audit.competitive_gaps,
                "what_to_build_or_learn": audit.what_to_build_or_learn,
                "ats_parsing_hazards": audit.ats_parsing_hazards,
                "weak_bullet_rewrites": [r.model_dump() for r in audit.weak_bullet_rewrites],
                "why_this_company": audit.why_this_company,
                "technical_challenge_answer": audit.technical_challenge_answer,
                "gpa_requested": getattr(audit, "gpa_requested", False),
            },
            ensure_ascii=False,
        )

        is_auto_apply = (
            audit.action_recommendation.upper() == "AUTO-APPLY"
            and audit.hard_filter_passed
            and audit.match_score >= threshold
        )

        if not is_auto_apply:
            # Strict noise filter: discard ultra-low-fit roles (< 50%) so results stay high quality
            if audit.match_score < 50:
                summary.skipped += 1
                status = "skipped"
                note = f"Low fit ({audit.match_score}% < 50%): {audit.reasoning}"
            else:
                # Human-in-the-loop gate: never auto-send HOLD roles
                summary.hold_review += 1
                status = "hold_review"
                note = f"HOLD ({audit.interview_probability}): {audit.reasoning}"
                log(f"  [HOLD / REVIEW] Score {audit.match_score}% | ATS {tailored_cv.ats_pass_score}% | {audit.interview_probability}")
        else:
            summary.matched += 1
            log(f"  [AUTO-APPLY] Score {audit.match_score}% | ATS {tailored_cv.ats_pass_score}% | {audit.interview_probability}")

            if delivery_mode == "draft_to_self":
                user_email = profile.get("email", "").strip()
                draft_subject = f"[Internship Draft] {audit.email_subject} ({job.company})"
                draft_body = (
                    f"Target Role: {job.title}\n"
                    f"Company: {job.company}\n"
                    f"Apply / Career URL: {job.url}\n"
                    f"Discovered Contact Email: {recipient or 'None found (apply via URL)'}\n"
                    f"Match Score: {audit.match_score}% | ATS Pass Estimate: {tailored_cv.ats_pass_score}%\n"
                    f"Interview Odds: {audit.interview_probability}\n\n"
                    f"--- SUGGESTED EMAIL SUBJECT ---\n{audit.email_subject}\n\n"
                    f"--- SUGGESTED EMAIL BODY ---\n{audit.email_body}\n\n"
                    f"--- PORTAL Q&A: WHY THIS COMPANY? ---\n{audit.why_this_company}\n\n"
                    f"--- PORTAL Q&A: TECHNICAL CHALLENGE ---\n{audit.technical_challenge_answer}\n"
                )
                ok, note = send_application_email(
                    settings=settings,
                    to_email=user_email,
                    subject=draft_subject,
                    body=draft_body,
                    attachment_path=pdf_path,
                    dry_run=dry_run,
                )
                status = "dry_run" if (ok and dry_run) else ("draft_emailed_to_user" if ok else "draft_saved_only")
                if ok:
                    summary.sent += 1
                else:
                    summary.ready_portal += 1
            elif delivery_mode == "auto_send" and recipient:
                ok, note = send_application_email(
                    settings=settings,
                    to_email=recipient,
                    subject=audit.email_subject,
                    body=audit.email_body,
                    attachment_path=pdf_path,
                    dry_run=dry_run,
                )
                status = "dry_run" if (ok and dry_run) else ("sent" if ok else "failed")
                if ok:
                    summary.sent += 1
                else:
                    summary.failed += 1
            elif delivery_mode == "auto_send" and not recipient:
                status = "tailored_no_email"
                note = "No contact email found; apply via job URL with generated CV & portal Q&A."
                summary.ready_portal += 1
            else:
                status = "draft_saved"
                note = "Tailored CV, ATS audit & portal Q&A saved in dashboard."
                summary.ready_portal += 1

        db.upsert_application(
            external_id=job.external_id,
            title=job.title,
            company=job.company,
            location=job.location,
            url=job.url,
            source=job.source,
            contact_email=recipient,
            match_score=audit.match_score,
            ats_pass_score=tailored_cv.ats_pass_score,
            matched_keywords=", ".join(tailored_cv.matched_keywords),
            missing_keywords=", ".join(tailored_cv.missing_keywords),
            match_reasoning=audit.reasoning,
            status=status,
            email_subject=audit.email_subject,
            email_body=audit.email_body,
            cv_pdf_path=str(pdf_path),
            audit_report_json=audit_json,
            notes=note,
        )

    return summary
