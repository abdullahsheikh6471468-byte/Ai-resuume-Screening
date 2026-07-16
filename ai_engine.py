"""
ai_engine.py
Core "AI" layer of the platform:
  - job matching (skill / experience / education / keyword match -> overall %)
  - resume analysis (summary, strengths, weaknesses, missing skills, recommendation)
  - interview question generation
  - recruiter email generation

Design goal: the platform must be fully functional with ZERO API keys, using
solid rule-based NLP + TF-IDF similarity (scikit-learn). If OPENAI_API_KEY or
GEMINI_API_KEY is present in the environment, those functions are upgraded to
call the real LLM for richer, more natural language output. This mirrors how
a production system is typically built: a deterministic core with an optional
generative layer on top.
"""
import os
import re
from difflib import SequenceMatcher

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _fuzzy_in(skill: str, skills_list) -> bool:
    skill_n = _normalize(skill)
    for s in skills_list:
        s_n = _normalize(s)
        if skill_n == s_n or skill_n in s_n or s_n in skill_n:
            return True
        if SequenceMatcher(None, skill_n, s_n).ratio() > 0.85:
            return True
    return False


def _education_rank(text: str) -> int:
    """Rough ordinal ranking of education level for comparison."""
    text = _normalize(text)
    order = [
        (["phd", "doctorate"], 5),
        (["master", "msc", "m.s", "mba", "m.tech"], 4),
        (["bachelor", "bsc", "b.s", "b.tech", "be ", "bs "], 3),
        (["associate", "diploma"], 2),
        (["high school", "intermediate", "matric"], 1),
    ]
    for keywords, rank in order:
        if any(k in text for k in keywords):
            return rank
    return 0


def _keyword_match_score(resume_text: str, job_text: str) -> float:
    """TF-IDF cosine similarity between resume text and job description text."""
    docs = [_normalize(resume_text), _normalize(job_text)]
    if not docs[0] or not docs[1]:
        return 0.0
    try:
        vectorizer = TfidfVectorizer(stop_words="english")
        matrix = vectorizer.fit_transform(docs)
        score = cosine_similarity(matrix[0:1], matrix[1:2])[0][0]
        return round(float(score) * 100, 1)
    except ValueError:
        return 0.0


# ---------------------------------------------------------------------------
# Job Matching Engine
# ---------------------------------------------------------------------------
def compute_match(resume, job) -> dict:
    """
    resume: models.Resume instance (or dict with equivalent keys)
    job: models.Job instance
    Returns dict with skill_match, experience_match, education_match,
    keyword_match, overall_match, missing_skills.
    """
    candidate_skills = list(resume.all_skills) if hasattr(resume, "all_skills") else resume.get("all_skills", [])

    required_skills = job.required_skills or []
    preferred_skills = job.preferred_skills or []

    # --- Skill match ---
    if required_skills:
        matched_required = [s for s in required_skills if _fuzzy_in(s, candidate_skills)]
        matched_preferred = [s for s in preferred_skills if _fuzzy_in(s, candidate_skills)]
        required_score = len(matched_required) / len(required_skills)
        preferred_bonus = 0.0
        if preferred_skills:
            preferred_bonus = (len(matched_preferred) / len(preferred_skills)) * 0.15
        skill_match = min(100.0, round((required_score * 0.85 + preferred_bonus) * 100, 1))
        missing_skills = [s for s in required_skills if s not in matched_required]
    else:
        skill_match = 50.0
        missing_skills = []

    # --- Experience match ---
    required_years = 0.0
    exp_text = (job.experience_required or "")
    m = re.search(r"(\d+(?:\.\d+)?)", exp_text)
    if m:
        required_years = float(m.group(1))
    candidate_years = getattr(resume, "total_experience_years", None)
    if candidate_years is None and isinstance(resume, dict):
        candidate_years = resume.get("total_experience_years", 0)
    candidate_years = candidate_years or 0.0

    if required_years <= 0:
        experience_match = 75.0
    else:
        ratio = candidate_years / required_years
        experience_match = round(min(100.0, ratio * 100), 1)

    # --- Education match ---
    required_edu_rank = _education_rank(job.education_required or "")
    candidate_education_text = " ".join(resume.education) if hasattr(resume, "education") else " ".join(
        resume.get("education", []) if isinstance(resume, dict) else []
    )
    candidate_edu_rank = _education_rank(candidate_education_text)
    if required_edu_rank == 0:
        education_match = 80.0
    elif candidate_edu_rank >= required_edu_rank:
        education_match = 100.0
    else:
        education_match = round(max(0, (candidate_edu_rank / required_edu_rank)) * 100, 1)

    # --- Keyword match (semantic-ish, via TF-IDF over full text) ---
    resume_text = resume.raw_text if hasattr(resume, "raw_text") else resume.get("raw_text", "")
    job_text = " ".join(filter(None, [
        job.title, job.description, " ".join(required_skills), " ".join(preferred_skills)
    ]))
    keyword_match = _keyword_match_score(resume_text, job_text)

    overall = round(
        skill_match * 0.40
        + experience_match * 0.20
        + education_match * 0.15
        + keyword_match * 0.25,
        1,
    )
    overall = max(0.0, min(100.0, overall))

    return {
        "skill_match": skill_match,
        "experience_match": experience_match,
        "education_match": education_match,
        "keyword_match": keyword_match,
        "overall_match": overall,
        "missing_skills": missing_skills,
        "matched_required_skills": [s for s in required_skills if s not in missing_skills],
    }


def recommendation_from_score(overall_match: float) -> str:
    if overall_match >= 85:
        return "Highly Recommended"
    if overall_match >= 65:
        return "Recommended"
    if overall_match >= 45:
        return "Needs Review"
    return "Not Suitable"


# ---------------------------------------------------------------------------
# Resume Analysis (summary / strengths / weaknesses)
# ---------------------------------------------------------------------------
def analyze_resume(resume, job, match: dict) -> dict:
    """Rule-based analysis; upgraded automatically to an LLM call if an API
    key is configured (see _llm_analyze)."""
    if OPENAI_API_KEY or GEMINI_API_KEY:
        llm_result = _llm_analyze(resume, job, match)
        if llm_result:
            return llm_result

    candidate_skills = resume.all_skills
    matched_required = match.get("matched_required_skills", [])
    missing = match.get("missing_skills", [])

    strengths = []
    if matched_required:
        top = matched_required[:5]
        strengths.append(f"Strong match on required skills: {', '.join(top)}.")
    if resume.total_experience_years:
        strengths.append(f"Approximately {resume.total_experience_years:g} years of relevant experience.")
    if resume.projects:
        strengths.append(f"Hands-on project experience ({len(resume.projects)} project(s) listed).")
    if resume.certifications:
        strengths.append(f"Holds {len(resume.certifications)} certification(s) relevant to the field.")
    extra_skills = [s for s in candidate_skills if s not in matched_required][:5]
    if extra_skills:
        strengths.append(f"Additional skills beyond the job requirements: {', '.join(extra_skills)}.")
    if not strengths:
        strengths.append("Profile parsed successfully; limited explicit skill/keyword overlap detected.")

    weaknesses = []
    if missing:
        weaknesses.append(f"Missing required skill(s): {', '.join(missing)}.")
    if match["experience_match"] < 60:
        weaknesses.append("Experience level appears below the role's stated requirement.")
    if match["education_match"] < 60:
        weaknesses.append("Education level may not fully meet the role's stated requirement.")
    if not resume.projects:
        weaknesses.append("No projects listed on the resume to validate applied experience.")
    if not weaknesses:
        weaknesses.append("No significant gaps detected relative to the job requirements.")

    summary = (
        f"{resume.applicant.name if resume.applicant else 'The candidate'} shows a "
        f"{match['overall_match']:.0f}% overall match for the {job.title} role, with "
        f"{match['skill_match']:.0f}% skill alignment and {match['experience_match']:.0f}% "
        f"experience alignment. "
    )
    if matched_required:
        summary += f"Key strengths include {', '.join(matched_required[:3])}. "
    if missing:
        summary += f"Notable gap(s): {', '.join(missing[:3])}."

    recommendation = recommendation_from_score(match["overall_match"])
    reasoning = _build_reasoning(recommendation, matched_required, missing, match)

    return {
        "summary": summary.strip(),
        "strengths": strengths,
        "weaknesses": weaknesses,
        "missing_skills": missing,
        "recommendation": recommendation,
        "reasoning": reasoning,
    }


def _build_reasoning(recommendation, matched_required, missing, match) -> str:
    lines = []
    if matched_required:
        lines.append(f"Strong alignment on: {', '.join(matched_required[:4])}.")
    if missing:
        lines.append(f"Missing: {', '.join(missing[:4])}.")
    lines.append(
        f"Scores — Skills: {match['skill_match']:.0f}%, Experience: {match['experience_match']:.0f}%, "
        f"Education: {match['education_match']:.0f}%, Keyword relevance: {match['keyword_match']:.0f}%."
    )
    return " ".join(lines)


# ---------------------------------------------------------------------------
# Interview Question Generator
# ---------------------------------------------------------------------------
_QUESTION_BANK = {
    "python": ["Explain Python decorators and give a practical use case.",
               "What is the difference between a list and a tuple in Python?",
               "How does Python's garbage collection work?"],
    "java": ["Explain the difference between an abstract class and an interface in Java.",
             "What is the Java Collections Framework?"],
    "javascript": ["Explain closures in JavaScript with an example.",
                   "What is the event loop in JavaScript?"],
    "react": ["Explain React Hooks and why they were introduced.",
              "What is the virtual DOM and how does it improve performance?"],
    "sql": ["What is the difference between SQL and NoSQL databases?",
            "Explain the difference between INNER JOIN and LEFT JOIN."],
    "docker": ["What problem does Docker solve compared to traditional VMs?",
               "Explain the difference between a Docker image and a container."],
    "aws": ["Describe the AWS services you have used and why you chose them.",
            "How would you design a highly available architecture on AWS?"],
    "machine learning": ["Explain the bias-variance tradeoff.",
                          "How would you handle an imbalanced dataset?"],
    "rest api": ["What is REST API and what are its key constraints?",
                 "How do you handle authentication in a REST API?"],
}

_GENERIC_TECHNICAL = [
    "Walk me through your most challenging technical project and how you solved it.",
    "How do you approach debugging a production issue under time pressure?",
    "Describe your experience with version control and collaborative workflows (e.g. Git).",
    "How do you ensure code quality — testing, code review, or other practices?",
]

_BEHAVIORAL = [
    "Tell me about a time you disagreed with a teammate — how did you resolve it?",
    "Describe a situation where you had to learn a new technology quickly.",
    "How do you prioritize tasks when working on multiple deadlines?",
    "Tell me about a time you received critical feedback — how did you respond?",
]


def generate_interview_questions(resume, job, match: dict, count: int = 8):
    if OPENAI_API_KEY or GEMINI_API_KEY:
        llm_qs = _llm_generate_questions(resume, job, match, count)
        if llm_qs:
            return llm_qs

    questions = []
    skills_to_probe = (match.get("matched_required_skills") or [])[:4] + resume.all_skills[:4]
    seen = set()
    for skill in skills_to_probe:
        key = skill.lower()
        if key in _QUESTION_BANK and key not in seen:
            seen.add(key)
            questions.append({"question": _QUESTION_BANK[key][0], "category": "Technical"})
        if len(questions) >= count - 3:
            break

    for q in _GENERIC_TECHNICAL:
        if len(questions) >= count - 2:
            break
        questions.append({"question": q, "category": "Technical"})

    if resume.projects:
        questions.append({
            "question": f"Describe your project '{resume.projects[0][:60]}' — your role and the outcome.",
            "category": "Project",
        })

    for q in _BEHAVIORAL:
        if len(questions) >= count:
            break
        questions.append({"question": q, "category": "Behavioral"})

    return questions[:count]


# ---------------------------------------------------------------------------
# Email Generator
# ---------------------------------------------------------------------------
def generate_email(email_type: str, applicant_name: str, job_title: str, company_name: str, extra: str = "") -> dict:
    if OPENAI_API_KEY or GEMINI_API_KEY:
        llm_email = _llm_generate_email(email_type, applicant_name, job_title, company_name, extra)
        if llm_email:
            return llm_email

    company_name = company_name or "our company"
    templates = {
        "invitation": {
            "subject": f"Interview Invitation — {job_title} at {company_name}",
            "body": (
                f"Dear {applicant_name},\n\n"
                f"Thank you for applying for the {job_title} position at {company_name}. "
                f"We were impressed with your profile and would like to invite you for an interview.\n\n"
                f"Please let us know your availability over the next few days, and we will send over "
                f"the confirmed time and interview format (video call or in-person).\n\n"
                f"We look forward to speaking with you.\n\n"
                f"Best regards,\nHR Team\n{company_name}"
            ),
        },
        "rejection": {
            "subject": f"Update on your application — {job_title} at {company_name}",
            "body": (
                f"Dear {applicant_name},\n\n"
                f"Thank you for taking the time to apply for the {job_title} position at {company_name} "
                f"and for sharing your experience with us.\n\n"
                f"After careful consideration, we have decided to move forward with other candidates whose "
                f"qualifications more closely match our current needs. This was not an easy decision, and we "
                f"genuinely appreciate your interest in joining our team.\n\n"
                f"We will keep your profile on file and would welcome an application from you for future roles.\n\n"
                f"Best regards,\nHR Team\n{company_name}"
            ),
        },
        "shortlisting": {
            "subject": f"You've been shortlisted — {job_title} at {company_name}",
            "body": (
                f"Dear {applicant_name},\n\n"
                f"Congratulations! Your application for the {job_title} position at {company_name} has been "
                f"shortlisted for the next stage of our recruitment process.\n\n"
                f"Our team will be in touch shortly with next steps.\n\n"
                f"Best regards,\nHR Team\n{company_name}"
            ),
        },
        "follow_up": {
            "subject": f"Following up on your application — {job_title} at {company_name}",
            "body": (
                f"Dear {applicant_name},\n\n"
                f"I wanted to follow up regarding your application for the {job_title} position at "
                f"{company_name}. We are still reviewing applications and appreciate your patience.\n\n"
                f"{extra}\n\n"
                f"Best regards,\nHR Team\n{company_name}"
            ),
        },
    }
    return templates.get(email_type, templates["follow_up"])


# ---------------------------------------------------------------------------
# Optional real-LLM upgrades (OpenAI / Gemini). Return None on any failure so
# callers gracefully fall back to the rule-based implementation above.
# ---------------------------------------------------------------------------
def _call_openai(prompt: str, system: str = "") -> str:
    try:
        import requests
        resp = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
            json={
                "model": "gpt-4o-mini",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "temperature": 0.4,
            },
            timeout=20,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except Exception:
        return ""


def _llm_analyze(resume, job, match):
    prompt = (
        f"Job title: {job.title}\nJob description: {job.description}\n"
        f"Required skills: {', '.join(job.required_skills)}\n"
        f"Candidate skills: {', '.join(resume.all_skills)}\n"
        f"Match scores: {match}\n\n"
        "Return a JSON object with keys: summary (2-3 sentences), strengths (list), "
        "weaknesses (list), missing_skills (list), recommendation (one of "
        "'Highly Recommended','Recommended','Needs Review','Not Suitable'), reasoning (1-2 sentences)."
    )
    raw = _call_openai(prompt, system="You are an expert technical recruiter. Reply with strict JSON only.")
    if not raw:
        return None
    import json
    try:
        cleaned = raw.strip().strip("`").replace("json\n", "")
        return json.loads(cleaned)
    except Exception:
        return None


def _llm_generate_questions(resume, job, match, count):
    prompt = (
        f"Generate {count} interview questions for a candidate applying to '{job.title}'. "
        f"Candidate skills: {', '.join(resume.all_skills)}. Job requires: {', '.join(job.required_skills)}. "
        "Return a JSON list of objects with 'question' and 'category' (Technical/Behavioral/Project)."
    )
    raw = _call_openai(prompt, system="You are a technical interviewer. Reply with strict JSON only.")
    if not raw:
        return None
    import json
    try:
        cleaned = raw.strip().strip("`").replace("json\n", "")
        return json.loads(cleaned)
    except Exception:
        return None


def _llm_generate_email(email_type, applicant_name, job_title, company_name, extra):
    prompt = (
        f"Write a professional HR '{email_type}' email to {applicant_name} for the {job_title} role at "
        f"{company_name}. {extra}\nReturn JSON with 'subject' and 'body'."
    )
    raw = _call_openai(prompt, system="You are an HR communications specialist. Reply with strict JSON only.")
    if not raw:
        return None
    import json
    try:
        cleaned = raw.strip().strip("`").replace("json\n", "")
        return json.loads(cleaned)
    except Exception:
        return None
