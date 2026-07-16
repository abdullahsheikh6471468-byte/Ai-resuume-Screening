# TalentLens — AI Resume Screening & Candidate Ranking System

A full-stack HR platform that parses resumes, matches candidates against job
descriptions with an AI scoring engine, ranks applicants, and generates
recruiter tooling (interview questions, outreach emails, analytics).

## Tech Stack

- **Backend:** Python + Flask, Flask-Login, Flask-SQLAlchemy
- **Database:** SQLite by default (zero setup) — fully MySQL-compatible, just set `DATABASE_URL`
- **Parsing:** pdfplumber (PDF), python-docx (DOCX), regex/heuristics for field extraction
- **AI/Matching:** TF-IDF + cosine similarity (scikit-learn) and rule-based scoring for skill/experience/education match, with an optional pluggable OpenAI/Gemini upgrade for richer LLM-generated summaries, interview questions, and emails
- **Frontend:** Server-rendered Jinja2 templates, vanilla CSS/JS, Chart.js for analytics

## Quick Start

```bash
python3 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env                # then edit SECRET_KEY etc.

python app.py                       # runs on http://localhost:5000
```

On first run the app automatically creates all tables and seeds a demo login:

```
email:    admin@company.com
password: Admin@123
```

**Change this password immediately** via Account settings after logging in.

## Using MySQL instead of SQLite

Set `DATABASE_URL` in `.env`, e.g.:

```
DATABASE_URL=mysql+pymysql://username:password@localhost:3306/resume_screening
```

Create the database first (`CREATE DATABASE resume_screening;`) — the app
will create all tables automatically via SQLAlchemy on first run.

## Optional: enable richer AI (OpenAI/Gemini)

The platform is fully functional out of the box with zero API keys, using a
deterministic TF-IDF + rule-based NLP engine (`ai_engine.py`). If you set
`OPENAI_API_KEY` in `.env`, resume summaries, interview questions, and
generated emails are automatically upgraded to call the LLM for more natural
phrasing — with automatic fallback to the rule-based engine if the call fails.

## How matching works

For each resume uploaded against a job:

- **Skill Match** — required/preferred skills vs. skills detected in the resume (fuzzy matched)
- **Experience Match** — years of experience mentioned vs. years required
- **Education Match** — education level detected vs. level required
- **Keyword Match** — TF-IDF cosine similarity between full resume text and job description
- **Overall Match** — weighted blend (40% skills, 20% experience, 15% education, 25% keyword)

Candidates are ranked by Overall Match and given a recommendation band:
Highly Recommended (85%+), Recommended (65–84%), Needs Review (45–64%), Not Suitable (<45%).

## Project Structure

```
app.py              Flask app + all routes
models.py           SQLAlchemy models (10 tables per spec)
database.py         DB init + default admin seeding
parser.py           PDF/DOCX text extraction + field/skill parsing
ai_engine.py         Matching engine, resume analysis, interview Qs, emails
auth.py             Login/logout/session/password management
analytics.py        Dashboard + analytics chart data aggregation
templates/          Jinja2 templates (Bootstrap-free custom design system)
static/css/style.css Design system (primary #2563EB, secondary #1E293B, accent #10B981)
static/js/app.js     Sidebar toggle, tabs, email modal
uploads/            Uploaded resume files (gitignored in production)
```

## Security notes for production use

- Passwords are hashed with Werkzeug's `generate_password_hash` (PBKDF2)
- File uploads are restricted to `.pdf` / `.docx` and size-limited (`MAX_CONTENT_LENGTH_MB`)
- All DB queries go through SQLAlchemy's ORM (parameterized — no raw SQL injection surface)
- Set a strong, random `SECRET_KEY` in production and serve behind HTTPS
- Consider adding rate limiting (e.g. Flask-Limiter) on `/login` for production deployments
