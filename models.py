"""
models.py
All SQLAlchemy models for the AI Resume Screening & Candidate Ranking System.

Tables (per spec):
  users, jobs, applicants, resumes, resume_skills, applications,
  candidate_scores, interview_questions, email_templates, activity_logs
"""
import json
from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from database import db


def _dumps(value):
    """Store lists/dicts as JSON text (MySQL/SQLite friendly)."""
    return json.dumps(value or [])


def _loads(value):
    if not value:
        return []
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return []


class User(db.Model, UserMixin):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="admin")  # admin / hr
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    jobs = db.relationship("Job", backref="creator", lazy=True)

    def set_password(self, raw_password: str):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)


class Job(db.Model):
    __tablename__ = "jobs"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    company_name = db.Column(db.String(150))
    department = db.Column(db.String(100))
    location = db.Column(db.String(150))
    employment_type = db.Column(db.String(50))  # Full-time, Part-time, Contract, Remote
    experience_required = db.Column(db.String(100))
    education_required = db.Column(db.String(150))
    required_skills_json = db.Column("required_skills", db.Text)
    preferred_skills_json = db.Column("preferred_skills", db.Text)
    salary_range = db.Column(db.String(100))
    description = db.Column(db.Text)
    status = db.Column(db.String(20), default="open")  # open / closed
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    applications = db.relationship("Application", backref="job", lazy=True, cascade="all, delete-orphan")

    @property
    def required_skills(self):
        return _loads(self.required_skills_json)

    @required_skills.setter
    def required_skills(self, value):
        self.required_skills_json = _dumps(value)

    @property
    def preferred_skills(self):
        return _loads(self.preferred_skills_json)

    @preferred_skills.setter
    def preferred_skills(self, value):
        self.preferred_skills_json = _dumps(value)

    @property
    def applicant_count(self):
        return len(self.applications)


class Applicant(db.Model):
    __tablename__ = "applicants"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150))
    email = db.Column(db.String(150), index=True)
    phone = db.Column(db.String(50))
    address = db.Column(db.String(255))
    linkedin = db.Column(db.String(255))
    github = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    resumes = db.relationship("Resume", backref="applicant", lazy=True, cascade="all, delete-orphan")
    applications = db.relationship("Application", backref="applicant", lazy=True, cascade="all, delete-orphan")


class Resume(db.Model):
    __tablename__ = "resumes"

    id = db.Column(db.Integer, primary_key=True)
    applicant_id = db.Column(db.Integer, db.ForeignKey("applicants.id"), nullable=False)
    filename = db.Column(db.String(255))
    filepath = db.Column(db.String(500))
    raw_text = db.Column(db.Text)

    technical_skills_json = db.Column("technical_skills", db.Text)
    soft_skills_json = db.Column("soft_skills", db.Text)
    education_json = db.Column("education", db.Text)
    experience_json = db.Column("experience", db.Text)
    certifications_json = db.Column("certifications", db.Text)
    projects_json = db.Column("projects", db.Text)
    languages_json = db.Column("languages", db.Text)
    total_experience_years = db.Column(db.Float, default=0)

    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)

    resume_skills = db.relationship("ResumeSkill", backref="resume", lazy=True, cascade="all, delete-orphan")

    def _prop(name):
        json_field = f"{name}_json"

        def getter(self):
            return _loads(getattr(self, json_field))

        def setter(self, value):
            setattr(self, json_field, _dumps(value))

        return property(getter, setter)

    technical_skills = _prop("technical_skills")
    soft_skills = _prop("soft_skills")
    education = _prop("education")
    experience = _prop("experience")
    certifications = _prop("certifications")
    projects = _prop("projects")
    languages = _prop("languages")

    @property
    def all_skills(self):
        return list(dict.fromkeys(self.technical_skills + self.soft_skills))


class ResumeSkill(db.Model):
    __tablename__ = "resume_skills"

    id = db.Column(db.Integer, primary_key=True)
    resume_id = db.Column(db.Integer, db.ForeignKey("resumes.id"), nullable=False)
    skill_name = db.Column(db.String(100), nullable=False)
    skill_type = db.Column(db.String(20), default="technical")  # technical / soft


class Application(db.Model):
    __tablename__ = "applications"

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(db.Integer, db.ForeignKey("jobs.id"), nullable=False)
    applicant_id = db.Column(db.Integer, db.ForeignKey("applicants.id"), nullable=False)
    resume_id = db.Column(db.Integer, db.ForeignKey("resumes.id"), nullable=False)
    status = db.Column(db.String(20), default="applied")  # applied / shortlisted / rejected / needs_review
    applied_at = db.Column(db.DateTime, default=datetime.utcnow)

    resume = db.relationship("Resume")
    score = db.relationship("CandidateScore", backref="application", uselist=False, cascade="all, delete-orphan")
    interview_questions = db.relationship("InterviewQuestion", backref="application", lazy=True, cascade="all, delete-orphan")
    emails = db.relationship("EmailTemplate", backref="application", lazy=True, cascade="all, delete-orphan")


class CandidateScore(db.Model):
    __tablename__ = "candidate_scores"

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False)

    skill_match = db.Column(db.Float, default=0)
    experience_match = db.Column(db.Float, default=0)
    education_match = db.Column(db.Float, default=0)
    keyword_match = db.Column(db.Float, default=0)
    overall_match = db.Column(db.Float, default=0)

    recommendation = db.Column(db.String(30))  # Highly Recommended / Recommended / Needs Review / Not Suitable
    summary = db.Column(db.Text)
    strengths_json = db.Column("strengths", db.Text)
    weaknesses_json = db.Column("weaknesses", db.Text)
    missing_skills_json = db.Column("missing_skills", db.Text)
    reasoning = db.Column(db.Text)

    computed_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def strengths(self):
        return _loads(self.strengths_json)

    @strengths.setter
    def strengths(self, value):
        self.strengths_json = _dumps(value)

    @property
    def weaknesses(self):
        return _loads(self.weaknesses_json)

    @weaknesses.setter
    def weaknesses(self, value):
        self.weaknesses_json = _dumps(value)

    @property
    def missing_skills(self):
        return _loads(self.missing_skills_json)

    @missing_skills.setter
    def missing_skills(self, value):
        self.missing_skills_json = _dumps(value)


class InterviewQuestion(db.Model):
    __tablename__ = "interview_questions"

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50))  # Technical / Behavioral / Project / Role-specific
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class EmailTemplate(db.Model):
    __tablename__ = "email_templates"

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=True)
    email_type = db.Column(db.String(30))  # invitation / rejection / shortlisting / follow_up
    subject = db.Column(db.String(255))
    body = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    action = db.Column(db.String(255))
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
