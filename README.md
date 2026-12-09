# AI Internship Apply Bot

A Python + Streamlit bot that discovers internships across job search APIs, ATS boards (Greenhouse, Lever, Ashby), and custom company career websites, scores your acceptance likelihood using **Gemini AI**, tailors your CV (from your master CV + GitHub + portfolio) to pass ATS checks naturally, generates a clean PDF, and sends personalized application emails via SMTP/Gmail.

## Setup

1. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in:
   - `GEMINI_API_KEY`
   - `SMTP_USER` and `SMTP_PASSWORD` (for Gmail, create an App Password)
   - Optional: `RAPIDAPI_JSEARCH_KEY` (covers LinkedIn/Indeed/Glassdoor via JSearch API) and `ADZUNA_APP_ID` / `ADZUNA_APP_KEY`
3. Run the web dashboard:
   ```powershell
   streamlit run app.py
   ```
4. In the **My Profile & Sources** tab:
   - Paste your master CV, GitHub username, and portfolio URL, then click **Save Profile**
   - Click **Sync GitHub Repositories** and **Sync Portfolio Website**
   - Add your target company career URLs
5. In the **Run Bot** tab:
   - Start with **Dry Run** enabled to review the generated PDFs and emails in **Applications Tracker**, then turn off Dry Run when ready for automated sending.

## Scaling to 1,000+ Companies

Add company board slugs to `data/ats_companies.json` (under `greenhouse`, `lever`, `ashby`) and custom career URLs to `data/company_urls.txt`.
