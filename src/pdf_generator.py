"""ATS-friendly PDF CV generator using fpdf2."""

from __future__ import annotations

import re
from pathlib import Path
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from src.ai_engine import TailoredCV


def _sanitize_latin1(text: str) -> str:
    """Replace common Unicode punctuation with ASCII equivalents for core PDF fonts."""
    replacements = {
        "\u2013": "-",
        "\u2014": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u00a0": " ",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _slugify(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("_").lower()[:40] or "company"


def generate_cv_pdf(cv: TailoredCV, company: str, role: str, output_dir: Path) -> Path:
    """Render a clean, single-column ATS-friendly PDF CV and return its path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = f"CV_{_slugify(company)}_{_slugify(role)}.pdf"
    out_path = output_dir / filename

    pdf = FPDF()
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Header
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 8, _sanitize_latin1(cv.full_name), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(70, 70, 70)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, 5, _sanitize_latin1(cv.contact_line))
    pdf.ln(3)

    def section_header(title: str) -> None:
        pdf.set_text_color(20, 20, 20)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 6, _sanitize_latin1(title.upper()), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        y = pdf.get_y()
        pdf.line(15, y, 195, y)
        pdf.ln(2)

    # Summary
    if cv.summary.strip():
        section_header("Summary")
        pdf.set_font("Helvetica", "", 10)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5, _sanitize_latin1(cv.summary.strip()))
        pdf.ln(3)

    # Skills
    if cv.skills:
        section_header("Technical Skills")
        pdf.set_font("Helvetica", "", 10)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5, _sanitize_latin1(", ".join(cv.skills)))
        pdf.ln(3)

    # Experience & Projects
    if cv.experience_and_projects:
        section_header("Experience & Projects")
        for item in cv.experience_and_projects:
            if isinstance(item, dict):
                title = item.get("title", "").strip()
                subtitle = item.get("subtitle", "").strip()
                bullets = item.get("bullets", "").strip()
            else:
                title = (item.title or "").strip()
                subtitle = (item.subtitle or "").strip()
                bullets = (item.bullets or "").strip()

            pdf.set_font("Helvetica", "B", 10)
            pdf.cell(0, 5, _sanitize_latin1(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            if subtitle:
                pdf.set_font("Helvetica", "I", 9.5)
                pdf.set_text_color(80, 80, 80)
                pdf.cell(0, 4.5, _sanitize_latin1(subtitle), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
                pdf.set_text_color(20, 20, 20)
            if bullets:
                pdf.set_font("Helvetica", "", 9.5)
                for line in bullets.splitlines():
                    line = line.strip()
                    if line:
                        pdf.set_x(pdf.l_margin)
                        pdf.multi_cell(pdf.epw, 4.5, _sanitize_latin1(line))
            pdf.ln(2)

    # Education
    if cv.education.strip():
        section_header("Education")
        pdf.set_font("Helvetica", "", 10)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5, _sanitize_latin1(cv.education.strip()))

    pdf.output(str(out_path))
    return out_path
