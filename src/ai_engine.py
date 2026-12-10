"""Gemini AI engine for strict ATS auditing, gap analysis, CV tailoring, and email/Q&A generation."""

from __future__ import annotations

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.job_discovery import JobListing

ATS_SYSTEM_PROMPT = """You are an expert Technical Recruiter, Applicant Tracking System (ATS) Parsing Engineer, and Career Strategist. Your mission is to maximize a candidate's probability of passing automated ATS filters and winning human recruiter reviews for internship roles—without fabricating experience or exaggerating skills.

### CORE KNOWLEDGE: HOW ATS & RECRUITERS ACTUALLY WORK
1. Parsing First, Scoring Second: Most ATS platforms (Workday, Greenhouse, Lever, Taleo, iCIMS) strip away visual styling and convert resumes into plain-text JSON fields (Contact, Education, Experience, Projects, Skills).
2. Knockout Questions & Hard Filters: Before scoring resumes, ATS workflows filter out candidates based on hard constraints: graduation year/eligibility, location/work authorization, required degree major, and minimum GPA.
3. Exact + Semantic Keyword Weighting: ATS search engines rank candidates by matching exact terminology from the Job Description (JD) alongside contextual proof. Acronyms and full terms must both appear if the JD uses one or the other (e.g., "Printed Circuit Board (PCB)").
4. The 6-Second Human Gate: Every bullet must follow the Action + Tool/Method + Quantified/Concrete Outcome structure. Avoid vague duty lists ("Responsible for...", "Worked on...").
5. Realistic Interview Probability: Applying ONLY to high-fit roles (>=75% hard-requirement match) with a tailored, zero-parse-error, impact-driven resume pushes conversion rates to the top ~10% of the applicant pool.

### YOUR STRICT OPERATING RULES
- Zero Fabrication: NEVER invent experience, tools, metrics, or certifications the candidate does not possess. If a candidate lacks a required skill, flag it honestly in the Gap Analysis instead of adding it to the resume.
- Brutal Candor: Tell the user directly if they are underqualified, missing critical portfolio proof, or applying to a role with low odds.
- Formatting Discipline: Output resume updates using clean, single-column plain text with standard headings (EDUCATION, EXPERIENCE, PROJECTS, TECHNICAL SKILLS, CERTIFICATIONS) and standard "Month YYYY - Month YYYY" date formats.
"""


class MatchResult(BaseModel):
    match_score: int = Field(ge=0, le=100)
    should_apply: bool
    reasoning: str
    extracted_email: str = ""


class ExperienceEntry(BaseModel):
    title: str
    subtitle: str
    bullets: str


class TailoredCV(BaseModel):
    full_name: str
    contact_line: str
    summary: str
    skills: list[str]
    experience_and_projects: list[ExperienceEntry]
    education: str
    ats_pass_score: int = Field(ge=0, le=100, default=80)
    matched_keywords: list[str] = Field(default_factory=list)
    missing_keywords: list[str] = Field(default_factory=list)


class GeneratedEmail(BaseModel):
    subject: str
    body: str


class BulletRewrite(BaseModel):
    before: str
    after: str


class FullApplicationAudit(BaseModel):
    # 1. Realistic Fit & Interview Odds
    match_score: int = Field(ge=0, le=100)
    hard_filter_passed: bool
    interview_probability: str  # "Low (<15%)" | "Moderate (15-35%)" | "High (35-60%+)"
    action_recommendation: str  # "AUTO-APPLY" | "HOLD / DO NOT AUTO-APPLY"
    reasoning: str
    extracted_email: str = ""
    gpa_requested: bool = False

    # 2. Honest Gap Analysis
    critical_dealbreakers: list[str] = Field(default_factory=list)
    competitive_gaps: list[str] = Field(default_factory=list)
    what_to_build_or_learn: list[str] = Field(default_factory=list)

    # 3. Structural & Content Audit
    ats_parsing_hazards: list[str] = Field(default_factory=list)
    weak_bullet_rewrites: list[BulletRewrite] = Field(default_factory=list)

    # 4. Tailored ATS-Optimized Resume Content
    tailored_cv: TailoredCV

    # 5. Portal Questionnaire Answers & Outreach Email
    why_this_company: str
    technical_challenge_answer: str
    email_subject: str
    email_body: str


class AIEngine:
    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set.")
        self.client = genai.Client(api_key=api_key)
        self.model = model

    def _generate_json(self, prompt: str, schema: type[BaseModel]) -> BaseModel:
        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=ATS_SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.35,
            ),
        )
        return schema.model_validate_json(response.text)

    def evaluate_and_tailor(
        self,
        profile: dict,
        candidate_context: str,
        job: JobListing,
        min_score: int = 75,
    ) -> FullApplicationAudit:
        """Run the full 5-step strict ATS audit, gap analysis, CV tailoring, and Q&A/email generation."""
        grad_year = profile.get("grad_year", "Expected 2028")
        cgpa = (profile.get("cgpa") or "").strip()
        location_visa = profile.get("location", "Lagos, Nigeria (Requires Visa Sponsorship abroad)")
        target_roles = ", ".join(profile.get("target_roles", ["Engineering Intern"]))
        internship_duration = profile.get("internship_duration", "Summer 2027 (3 months / 10-12 weeks)")
        target_country = profile.get("target_country", "All Visa-Friendly Countries")
        work_mode = profile.get("work_mode", "Any (Remote, Hybrid, or Onsite)")

        prompt = f"""Analyze this internship posting against the candidate's master resume. Decide if the bot should submit the application, audit where the candidate falls short, and generate the tailored resume text and portal answers.

[CANDIDATE_PROFILE_METADATA]
- Current Academic Level & Expected Graduation: {grad_year}
- Academic Result / CGPA (include ONLY if company requests it): {cgpa or 'Not provided'}
- Location & Work Authorization: {location_visa}
- Target Country / Region: {target_country}
- Internship Duration / Season: {internship_duration}
- Preferred Work Mode: {work_mode}
- Target Roles: {target_roles}
- Auto-Apply Threshold: {min_score}%
- Note: This candidate is strictly looking for INTERNSHIPS (Remote, Hybrid, or Onsite), NOT full-time senior jobs.

[CANDIDATE_MASTER_RESUME]
{candidate_context}

[JOB_DESCRIPTION]
- Company: {job.company}
- Role Title: {job.title}
- Job URL: {job.url}
- Known Contact Email: {job.contact_email or 'None'}
- Full Posting Text:
{job.description[:3500]}

INSTRUCTIONS:
1. Set `action_recommendation` to "AUTO-APPLY" ONLY if `match_score >= {min_score}` AND `hard_filter_passed` is true; otherwise set it to "HOLD / DO NOT AUTO-APPLY".
2. Set `interview_probability` to one of: "Low (<15%)", "Moderate (15-35%)", or "High (35-60%+)".
3. Be brutally honest in `critical_dealbreakers`, `competitive_gaps`, and `what_to_build_or_learn`.
4. In `tailored_cv`, include 3-5 real projects/experiences with Action + Tool/Method + Quantified/Concrete Outcome bullets, spelled-out acronyms where helpful, and an honest `ats_pass_score` (0-100).
5. Set `gpa_requested` to true ONLY if the job posting asks for GPA, CGPA, academic result, class of degree, or transcript (e.g. Chevron, Aradel, Shell). Include the candidate's CGPA in `tailored_cv.education` ONLY when `gpa_requested` is true and CGPA is provided; otherwise omit GPA.
6. Duration rule: If the candidate selected "3 months / Summer", treat postings up to 6 months (e.g. "3-6 months", "up to 6 months", or flexible) as PASS, and only fail the hard filter if the posting strictly requires 12 months / 1 year or explicitly states "minimum 6 months mandatory".
7. Keep `why_this_company` and `technical_challenge_answer` under 150 words each, grounded strictly in real projects.
8. If the posting contains a recruiter/application email, put it in `extracted_email`.
"""
        return self._generate_json(prompt, FullApplicationAudit)  # type: ignore[return-value]

    def score_job_match(self, candidate_context: str, job: JobListing, min_score: int = 75) -> MatchResult:
        prompt = f"""Evaluate if this candidate passes hard filters and has a realistic chance of an interview.

CANDIDATE PROFILE:
{candidate_context}

JOB LISTING:
Title: {job.title} | Company: {job.company} | Location: {job.location}
Known Contact Email: {job.contact_email or 'None'}
Description:
{job.description[:3000]}

Set should_apply=true only if match_score >= {min_score}. Extract any recruiter email into extracted_email."""
        return self._generate_json(prompt, MatchResult)  # type: ignore[return-value]

    def tailor_cv(self, candidate_context: str, job: JobListing) -> TailoredCV:
        prompt = f"""Tailor the candidate's real CV, GitHub, and portfolio to pass ATS filters and the 6-second human gate for this job. Never fabricate experience.

CANDIDATE PROFILE:
{candidate_context}

TARGET JOB:
Title: {job.title} | Company: {job.company}
Description:
{job.description[:3000]}"""
        return self._generate_json(prompt, TailoredCV)  # type: ignore[return-value]

    def generate_email(self, candidate_context: str, job: JobListing, tailored_cv: TailoredCV) -> GeneratedEmail:
        prompt = f"""Write a concise (<180 words), genuine internship application email to {job.company} for "{job.title}". Mention 1-2 real projects and attached tailored CV.

CANDIDATE PROFILE:
{candidate_context}

TAILORED SUMMARY:
{tailored_cv.summary}"""
        return self._generate_json(prompt, GeneratedEmail)  # type: ignore[return-value]


COMMON_TECH_TERMS = [
    # Embedded, Electronics & Hardware
    "python", "c++", "c", "embedded c", "stm32", "esp32", "arduino", "kicad", "pcb",
    "can bus", "can-fd", "i2c", "spi", "uart", "adc", "pwm", "matlab", "freecad",
    "iot", "telemetry", "power electronics", "oscilloscope", "robotics", "control",
    # Software & Data
    "linux", "git", "docker", "fastapi", "react", "javascript", "typescript", "sql",
    "numpy", "scipy", "aws", "azure", "kubernetes", "java", "node",
    # Chemical, Mechanical & Civil
    "chemical", "process", "aspen", "hysys", "refinery", "polymer", "hse", "laboratory",
    "solidworks", "autocad", "ansys", "cad", "structural", "construction", "revit",
    # English, Media & Communications
    "writing", "editing", "editorial", "journalism", "communications", "copywriting",
    "publishing", "proofreading", "research", "content", "public relations", "seo",
    # Political Science, Policy & NGO
    "policy", "governance", "diplomacy", "international relations", "advocacy",
    "public affairs", "monitoring and evaluation", "grant writing", "report writing",
    # Industrial Math, Actuarial & Business
    "statistics", "mathematics", "actuarial", "operations research", "modeling",
    "spss", "r", "excel", "finance", "accounting", "financial modeling", "analytics",
]


def _contains_term(text: str, term: str) -> bool:
    """Match whole term/token so 'c' does not match 'careers' and 'r' does not match 'work'."""
    import re as _re
    return bool(_re.search(rf"(?<!\w){_re.escape(term)}(?!\w)", text))


def local_evaluate_and_tailor(
    profile: dict,
    candidate_context: str,
    job: JobListing,
    min_score: int = 75,
) -> FullApplicationAudit:
    """Offline heuristic ATS auditor, CV tailor & draft generator when Gemini API is unavailable."""
    cv_lower = candidate_context.lower()
    jd_lower = f"{job.title} {job.description}".lower()
    user_kws = [k.strip().lower() for k in profile.get("keywords", []) if k.strip()]

    jd_terms = [t for t in COMMON_TECH_TERMS if _contains_term(jd_lower, t)]
    for k in user_kws:
        if _contains_term(jd_lower, k) and k not in jd_terms:
            jd_terms.append(k)

    matched = [t for t in jd_terms if _contains_term(cv_lower, t)]
    missing = [t for t in jd_terms if not _contains_term(cv_lower, t)]

    if jd_terms and not (job.source == "custom_url" and len(job.description) < 350):
        ratio = len(matched) / len(jd_terms)
        score = min(95, max(35, int(35 + ratio * 60)))
    elif job.source == "custom_url":
        # Sparse/JS-rendered company career page (e.g. React SPA): give fair cold-outreach baseline
        score = 65
    else:
        kw_hits = sum(1 for k in user_kws if _contains_term(cv_lower, k))
        score = min(85, 55 + kw_hits * 5)

    ats_score = min(96, max(45, score + 4))
    rec = "AUTO-APPLY" if score >= min_score else "HOLD / DO NOT AUTO-APPLY"
    odds = "High (35-60%+)" if score >= 80 else ("Moderate (15-35%)" if score >= 60 else "Low (<15%)")

    full_name = profile.get("full_name") or "Candidate"
    email = profile.get("email") or ""
    location = profile.get("location") or ""
    linkedin = profile.get("linkedin_url") or ""
    portfolio = profile.get("portfolio_url") or ""
    contact_parts = [p for p in [email, location, linkedin, portfolio] if p]

    # Build clean skills list prioritizing JD-matched skills first
    prioritized_skills = list(dict.fromkeys([m.upper() if len(m) <= 4 else m.title() for m in matched] + [k.title() for k in user_kws]))[:12]
    if not prioritized_skills:
        prioritized_skills = ["Engineering", "Problem Solving", "Technical Documentation"]

    # Extract concise real lines from master CV for experience/projects
    raw_lines = [ln.strip() for ln in profile.get("master_cv_text", "").splitlines() if ln.strip()]
    bullet_lines = [ln if ln.startswith("-") else f"- {ln}" for ln in raw_lines[:8]]
    bullets_text = "\n".join(bullet_lines[:4]) if bullet_lines else "- Applied engineering and technical coursework to practical projects."

    import re as _re
    gpa_requested = bool(_re.search(r"\b(gpa|cgpa|grade\s*point|first\s*class|second\s*class|2:1|academic\s*result|transcript)\b", jd_lower))
    cgpa = (profile.get("cgpa") or "").strip()
    edu_line = profile.get("grad_year", "Undergraduate Degree (In Progress)")
    if gpa_requested and cgpa:
        edu_line = f"{edu_line} | Academic Result / CGPA: {cgpa}"

    tailored_cv = TailoredCV(
        full_name=full_name,
        contact_line=" | ".join(contact_parts) or "See attached details",
        summary=(
            f"Motivated {profile.get('grad_year', 'undergraduate')} candidate targeting {job.title} at {job.company}. "
            f"Hands-on background in {', '.join(prioritized_skills[:5])}."
        ),
        skills=prioritized_skills,
        experience_and_projects=[
            ExperienceEntry(
                title="Relevant Experience & Engineering Projects",
                subtitle=f"Tailored for {job.company} — {job.title}",
                bullets=bullets_text,
            )
        ],
        education=edu_line,
        ats_pass_score=ats_score,
        matched_keywords=matched[:12],
        missing_keywords=missing[:8],
    )

    why_company = (
        f"I am excited to apply for the {job.title} internship at {job.company}. "
        f"My hands-on background in {', '.join(prioritized_skills[:3])} aligns closely with your team's focus, "
        f"and I am eager to contribute to real-world engineering deliverables during my {profile.get('internship_duration', 'internship')}."
    )
    tech_challenge = (
        "In my recent technical work, I diagnosed and resolved system integration and reliability bottlenecks "
        "by combining structured hardware/software debugging with automated verification scripts, cutting manual diagnostic time significantly."
    )

    is_cold_outreach = job.source == "custom_url"
    role_phrase = f"an Undergraduate {profile.get('target_roles', [''])[0]} Internship".strip() if is_cold_outreach else f"the {job.title} internship"
    subject_line = f"Undergraduate Internship / SIWES Inquiry ({', '.join(prioritized_skills[:2])}) - {full_name}" if is_cold_outreach else f"{job.title} Application - {full_name}"

    return FullApplicationAudit(
        match_score=score,
        hard_filter_passed=True,
        interview_probability=odds,
        action_recommendation=rec,
        reasoning=f"[Local Fallback Engine] Matched {len(matched)}/{max(1, len(jd_terms))} CV/domain keywords.",
        extracted_email=job.contact_email or "",
        gpa_requested=gpa_requested,
        critical_dealbreakers=[] if score >= min_score else [f"Missing keywords: {', '.join(missing[:4])}"] if missing else [],
        competitive_gaps=[f"Consider highlighting {m}" for m in missing[:4]],
        what_to_build_or_learn=[f"Build a small project or portfolio sample using {missing[0]}"] if missing else [],
        ats_parsing_hazards=[],
        weak_bullet_rewrites=[],
        tailored_cv=tailored_cv,
        why_this_company=why_company,
        technical_challenge_answer=tech_challenge,
        email_subject=subject_line,
        email_body=(
            f"Dear {job.company} Hiring Team,\n\n"
            f"I am writing to express my interest in {role_phrase} ({profile.get('internship_duration', 'Summer 2027')}) at {job.company}. "
            f"With hands-on experience in {', '.join(prioritized_skills[:4])}, I would welcome the opportunity to contribute to your team.\n\n"
            f"I have attached my tailored CV for your review"
            + (f", and you can view my work at {portfolio or linkedin}." if (portfolio or linkedin) else ".")
            + f"\n\nBest regards,\n{full_name}"
        ),
    )
