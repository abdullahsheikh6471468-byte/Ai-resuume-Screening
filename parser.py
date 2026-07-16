"""
parser.py
Resume text extraction (PDF/DOCX) and structured field/skill parsing.

Uses pdfplumber for PDF, python-docx for DOCX, and regex/heuristics for
field extraction (no heavyweight model download needed, so it works fully
offline in restricted network environments).
"""
import os
import re

import pdfplumber
import docx

# ---------------------------------------------------------------------------
# A reasonably broad, curated skills dictionary. Extend this list to widen
# detection coverage for your industry.
# ---------------------------------------------------------------------------
TECHNICAL_SKILLS = [
    "python", "java", "javascript", "typescript", "c++", "c#", "c", "php", "ruby", "go", "golang",
    "rust", "swift", "kotlin", "scala", "r", "matlab", "sql", "nosql", "html", "css", "sass",
    "react", "react.js", "angular", "vue", "vue.js", "next.js", "node.js", "nodejs", "express",
    "django", "flask", "fastapi", "spring", "spring boot", ".net", "asp.net", "laravel",
    "mysql", "postgresql", "postgres", "mongodb", "sqlite", "redis", "oracle", "firebase",
    "aws", "azure", "gcp", "google cloud", "docker", "kubernetes", "terraform", "ansible",
    "jenkins", "ci/cd", "git", "github", "gitlab", "bitbucket", "linux", "bash", "shell scripting",
    "machine learning", "deep learning", "nlp", "natural language processing", "computer vision",
    "tensorflow", "pytorch", "keras", "scikit-learn", "pandas", "numpy", "spacy", "opencv",
    "data science", "data analysis", "data engineering", "etl", "power bi", "tableau", "excel",
    "rest api", "restful api", "graphql", "microservices", "system design", "oop",
    "agile", "scrum", "jira", "figma", "ui/ux", "android", "ios", "flutter", "react native",
    "hadoop", "spark", "airflow", "kafka", "rabbitmq", "elasticsearch", "webpack", "redux",
    "unit testing", "selenium", "cypress", "junit", "pytest", "devops", "cybersecurity",
    "blockchain", "solidity", "salesforce", "sap", "wordpress", "seo",
]

SOFT_SKILLS = [
    "communication", "leadership", "teamwork", "team work", "problem solving", "problem-solving",
    "critical thinking", "time management", "adaptability", "creativity", "collaboration",
    "attention to detail", "work ethic", "conflict resolution", "decision making",
    "project management", "mentoring", "presentation skills", "negotiation", "flexibility",
    "self-motivated", "self motivated", "analytical skills", "interpersonal skills",
]

SECTION_HEADERS = {
    "experience": ["experience", "work experience", "employment history", "professional experience"],
    "education": ["education", "academic background", "qualifications"],
    "projects": ["projects", "personal projects", "academic projects"],
    "certifications": ["certifications", "certificates", "licenses"],
    "skills": ["skills", "technical skills", "core competencies"],
    "languages": ["languages", "language proficiency"],
}

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"(\+?\d{1,3}[\s.-]?)?(\(?\d{2,4}\)?[\s.-]?)?\d{3,4}[\s.-]?\d{3,4}")
LINKEDIN_RE = re.compile(r"(https?://)?(www\.)?linkedin\.com/[A-Za-z0-9_\-/%.]+", re.IGNORECASE)
GITHUB_RE = re.compile(r"(https?://)?(www\.)?github\.com/[A-Za-z0-9_\-/%.]+", re.IGNORECASE)
YEARS_RE = re.compile(r"(\d+(?:\.\d+)?)\+?\s*(?:years|yrs)\b", re.IGNORECASE)


def extract_text(filepath: str) -> str:
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".pdf":
        return _extract_pdf_text(filepath)
    if ext in (".docx", ".doc"):
        return _extract_docx_text(filepath)
    raise ValueError(f"Unsupported file type: {ext}")


def _extract_pdf_text(filepath: str) -> str:
    text_parts = []
    with pdfplumber.open(filepath) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            text_parts.append(page_text)
    return "\n".join(text_parts)


def _extract_docx_text(filepath: str) -> str:
    document = docx.Document(filepath)
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def _find_name(text: str) -> str:
    """Heuristic: the first non-empty line that looks like a human name."""
    for line in text.strip().splitlines()[:8]:
        line = line.strip()
        if not line or len(line) > 60:
            continue
        if EMAIL_RE.search(line) or PHONE_RE.search(line):
            continue
        words = line.split()
        if 1 < len(words) <= 4 and all(w.replace(".", "").isalpha() or w[0].isupper() for w in words):
            return line.title() if line.isupper() else line
    return "Unknown Candidate"


def _extract_section(text: str, section_key: str) -> str:
    """Grab the block of text under a section heading until the next heading."""
    lines = text.splitlines()
    headers_flat = [h for headers in SECTION_HEADERS.values() for h in headers]
    start_idx = None
    for i, line in enumerate(lines):
        clean = line.strip().lower().strip(":")
        if clean in SECTION_HEADERS[section_key]:
            start_idx = i + 1
            break
    if start_idx is None:
        return ""
    end_idx = len(lines)
    for j in range(start_idx, len(lines)):
        clean = lines[j].strip().lower().strip(":")
        if clean in headers_flat and clean not in SECTION_HEADERS[section_key]:
            end_idx = j
            break
    return "\n".join(lines[start_idx:end_idx]).strip()


def _split_bullets(section_text: str):
    items = []
    for line in section_text.splitlines():
        line = line.strip(" \t-•*").strip()
        if len(line) > 2:
            items.append(line)
    return items


def _detect_skills(text: str, skill_list):
    text_lower = text.lower()
    found = []
    for skill in skill_list:
        pattern = r"(?<![a-zA-Z0-9])" + re.escape(skill.lower()) + r"(?![a-zA-Z0-9])"
        if re.search(pattern, text_lower):
            found.append(skill)
    return found


def _estimate_years_experience(text: str) -> float:
    matches = YEARS_RE.findall(text)
    years = [float(m) for m in matches if m]
    return max(years) if years else 0.0


def parse_resume(filepath: str) -> dict:
    """Extract structured fields from a resume file. Returns a dict ready to
    populate Applicant + Resume models."""
    raw_text = extract_text(filepath)

    email_match = EMAIL_RE.search(raw_text)
    linkedin_match = LINKEDIN_RE.search(raw_text)
    github_match = GITHUB_RE.search(raw_text)

    # Phone: search line by line to avoid grabbing years/numbers out of context
    phone = ""
    for line in raw_text.splitlines()[:15]:
        m = PHONE_RE.search(line)
        if m and len(re.sub(r"\D", "", m.group())) >= 7:
            phone = m.group().strip()
            break

    technical_skills = _detect_skills(raw_text, TECHNICAL_SKILLS)
    soft_skills = _detect_skills(raw_text, SOFT_SKILLS)

    education_text = _extract_section(raw_text, "education")
    experience_text = _extract_section(raw_text, "experience")
    projects_text = _extract_section(raw_text, "projects")
    certifications_text = _extract_section(raw_text, "certifications")
    languages_text = _extract_section(raw_text, "languages")

    data = {
        "name": _find_name(raw_text),
        "email": email_match.group() if email_match else "",
        "phone": phone,
        "address": "",
        "linkedin": linkedin_match.group() if linkedin_match else "",
        "github": github_match.group() if github_match else "",
        "raw_text": raw_text,
        "technical_skills": technical_skills,
        "soft_skills": soft_skills,
        "education": _split_bullets(education_text) or ([education_text] if education_text else []),
        "experience": _split_bullets(experience_text) or ([experience_text] if experience_text else []),
        "projects": _split_bullets(projects_text) or ([projects_text] if projects_text else []),
        "certifications": _split_bullets(certifications_text) or ([certifications_text] if certifications_text else []),
        "languages": _split_bullets(languages_text) or ([languages_text] if languages_text else []),
        "total_experience_years": _estimate_years_experience(raw_text),
    }
    return data
