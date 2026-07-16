"""
app.py
Main Flask application: wires up blueprints, routes, and ties together
parsing (parser.py), matching/AI (ai_engine.py), and analytics (analytics.py).
"""
import os
import uuid
from datetime import datetime

from dotenv import load_dotenv
from flask import (
    Flask, render_template, redirect, url_for, request, flash, jsonify, send_from_directory
)
from flask_login import LoginManager, login_required, current_user
from werkzeug.utils import secure_filename

load_dotenv()

from database import db, init_db, get_database_uri
from models import (
    User, Job, Applicant, Resume, Application, CandidateScore,
    InterviewQuestion, EmailTemplate, ActivityLog
)
import parser as resume_parser
import ai_engine
import analytics
from auth import auth_bp

ALLOWED_EXTENSIONS = {"pdf", "docx"}
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret-key-change-me")
    app.instance_path = os.path.join(BASE_DIR, "instance")
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

    app.config["SQLALCHEMY_DATABASE_URI"] = get_database_uri(app.instance_path)
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
    max_mb = int(os.getenv("MAX_CONTENT_LENGTH_MB", "10"))
    app.config["MAX_CONTENT_LENGTH"] = max_mb * 1024 * 1024

    init_db(app)

    login_manager = LoginManager()
    login_manager.login_view = "auth.login"
    login_manager.login_message_category = "info"
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    app.register_blueprint(auth_bp)
    register_routes(app)

    @app.context_processor
    def inject_globals():
        return {"current_year": datetime.utcnow().year}

    return app


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def register_routes(app):

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    @app.route("/")
    @login_required
    def dashboard_root():
        return redirect(url_for("dashboard.index"))

    from flask import Blueprint
    dashboard_bp = Blueprint("dashboard", __name__)

    @dashboard_bp.route("/dashboard")
    @login_required
    def index():
        stats = analytics.dashboard_stats()
        charts = {
            "applications_per_job": analytics.applications_per_job(),
            "skill_distribution": analytics.skill_distribution(8),
            "experience_distribution": analytics.experience_distribution(),
            "match_score_buckets": analytics.match_score_buckets(),
        }
        return render_template("dashboard.html", stats=stats, charts=charts)

    app.register_blueprint(dashboard_bp)

    # ------------------------------------------------------------------
    # Job Management
    # ------------------------------------------------------------------
    @app.route("/jobs")
    @login_required
    def jobs_list():
        query = Job.query.order_by(Job.created_at.desc())
        search = request.args.get("q", "").strip()
        if search:
            query = query.filter(Job.title.ilike(f"%{search}%"))
        jobs = query.all()
        return render_template("jobs.html", jobs=jobs, search=search)

    @app.route("/jobs/new", methods=["GET", "POST"])
    @login_required
    def job_new():
        if request.method == "POST":
            job = Job(
                title=request.form.get("title", "").strip(),
                company_name=request.form.get("company_name", "").strip(),
                department=request.form.get("department", "").strip(),
                location=request.form.get("location", "").strip(),
                employment_type=request.form.get("employment_type", "").strip(),
                experience_required=request.form.get("experience_required", "").strip(),
                education_required=request.form.get("education_required", "").strip(),
                salary_range=request.form.get("salary_range", "").strip(),
                description=request.form.get("description", "").strip(),
                created_by=current_user.id,
            )
            job.required_skills = _split_csv(request.form.get("required_skills", ""))
            job.preferred_skills = _split_csv(request.form.get("preferred_skills", ""))
            db.session.add(job)
            db.session.commit()
            db.session.add(ActivityLog(user_id=current_user.id, action="job_created", details=job.title))
            db.session.commit()
            flash(f"Job '{job.title}' created successfully.", "success")
            return redirect(url_for("jobs_list"))
        return render_template("job_form.html", job=None)

    @app.route("/jobs/<int:job_id>/edit", methods=["GET", "POST"])
    @login_required
    def job_edit(job_id):
        job = Job.query.get_or_404(job_id)
        if request.method == "POST":
            job.title = request.form.get("title", "").strip()
            job.company_name = request.form.get("company_name", "").strip()
            job.department = request.form.get("department", "").strip()
            job.location = request.form.get("location", "").strip()
            job.employment_type = request.form.get("employment_type", "").strip()
            job.experience_required = request.form.get("experience_required", "").strip()
            job.education_required = request.form.get("education_required", "").strip()
            job.salary_range = request.form.get("salary_range", "").strip()
            job.description = request.form.get("description", "").strip()
            job.required_skills = _split_csv(request.form.get("required_skills", ""))
            job.preferred_skills = _split_csv(request.form.get("preferred_skills", ""))
            db.session.commit()
            flash("Job updated successfully.", "success")
            return redirect(url_for("jobs_list"))
        return render_template("job_form.html", job=job)

    @app.route("/jobs/<int:job_id>/delete", methods=["POST"])
    @login_required
    def job_delete(job_id):
        job = Job.query.get_or_404(job_id)
        title = job.title
        db.session.delete(job)
        db.session.commit()
        flash(f"Job '{title}' deleted.", "info")
        return redirect(url_for("jobs_list"))

    @app.route("/jobs/<int:job_id>")
    @login_required
    def job_view(job_id):
        job = Job.query.get_or_404(job_id)
        applications = (
            Application.query.filter_by(job_id=job.id)
            .join(CandidateScore, isouter=True)
            .order_by(CandidateScore.overall_match.desc().nullslast())
            .all()
        )
        return render_template("job_view.html", job=job, applications=applications)

    # ------------------------------------------------------------------
    # Resume Upload + Parsing + AI Matching
    # ------------------------------------------------------------------
    @app.route("/upload", methods=["GET", "POST"])
    @login_required
    def upload():
        jobs = Job.query.filter_by(status="open").order_by(Job.created_at.desc()).all()

        if request.method == "POST":
            job_id = request.form.get("job_id")
            job = Job.query.get(job_id) if job_id else None
            if not job:
                flash("Please select a job to match resumes against.", "danger")
                return redirect(url_for("upload"))

            files = request.files.getlist("resumes")
            if not files or all(f.filename == "" for f in files):
                flash("Please choose at least one resume file (PDF or DOCX).", "danger")
                return redirect(url_for("upload"))

            processed, failed = 0, []
            for file in files:
                if file.filename == "":
                    continue
                if not allowed_file(file.filename):
                    failed.append(f"{file.filename} (unsupported type)")
                    continue
                try:
                    _process_resume_upload(file, job)
                    processed += 1
                except Exception as exc:  # keep batch upload resilient
                    failed.append(f"{file.filename} ({exc})")

            if processed:
                flash(f"{processed} resume(s) processed and matched against '{job.title}'.", "success")
            if failed:
                flash("Some files failed: " + "; ".join(failed), "warning")

            return redirect(url_for("job_view", job_id=job.id))

        return render_template("upload.html", jobs=jobs)

    # ------------------------------------------------------------------
    # Candidates: search/filter + profile
    # ------------------------------------------------------------------
    @app.route("/candidates")
    @login_required
    def candidates_list():
        query = (
            db.session.query(Application, CandidateScore, Applicant, Job)
            .join(CandidateScore, Application.id == CandidateScore.application_id, isouter=True)
            .join(Applicant, Application.applicant_id == Applicant.id)
            .join(Job, Application.job_id == Job.id)
        )

        name = request.args.get("name", "").strip()
        job_id = request.args.get("job_id", "").strip()
        min_match = request.args.get("min_match", "").strip()
        recommendation = request.args.get("recommendation", "").strip()
        status = request.args.get("status", "").strip()

        if name:
            query = query.filter(Applicant.name.ilike(f"%{name}%"))
        if job_id:
            query = query.filter(Job.id == int(job_id))
        if min_match:
            query = query.filter(CandidateScore.overall_match >= float(min_match))
        if recommendation:
            query = query.filter(CandidateScore.recommendation == recommendation)
        if status:
            query = query.filter(Application.status == status)

        query = query.order_by(CandidateScore.overall_match.desc().nullslast())
        results = query.all()
        jobs = Job.query.all()

        return render_template(
            "candidates.html", results=results, jobs=jobs,
            filters=request.args,
        )

    @app.route("/candidates/<int:application_id>")
    @login_required
    def candidate_profile(application_id):
        application = Application.query.get_or_404(application_id)
        resume = application.resume
        job = application.job
        score = application.score
        questions = InterviewQuestion.query.filter_by(application_id=application.id).all()
        return render_template(
            "candidate_profile.html", application=application, resume=resume,
            job=job, score=score, applicant=application.applicant, questions=questions
        )

    @app.route("/candidates/<int:application_id>/status", methods=["POST"])
    @login_required
    def candidate_update_status(application_id):
        application = Application.query.get_or_404(application_id)
        new_status = request.form.get("status")
        if new_status in ("applied", "shortlisted", "rejected", "needs_review"):
            application.status = new_status
            db.session.commit()
            flash(f"Candidate marked as {new_status.replace('_', ' ').title()}.", "success")
        return redirect(url_for("candidate_profile", application_id=application.id))

    @app.route("/candidates/<int:application_id>/generate-questions", methods=["POST"])
    @login_required
    def generate_questions(application_id):
        application = Application.query.get_or_404(application_id)
        InterviewQuestion.query.filter_by(application_id=application.id).delete()

        match = {
            "matched_required_skills": [
                s for s in application.job.required_skills if s in application.resume.all_skills
            ]
        }
        questions = ai_engine.generate_interview_questions(application.resume, application.job, match)
        for q in questions:
            db.session.add(InterviewQuestion(
                application_id=application.id,
                question_text=q["question"],
                category=q.get("category", "General"),
            ))
        db.session.commit()
        flash("Interview questions generated.", "success")
        return redirect(url_for("candidate_profile", application_id=application.id))

    @app.route("/candidates/<int:application_id>/generate-email", methods=["POST"])
    @login_required
    def generate_email_route(application_id):
        application = Application.query.get_or_404(application_id)
        email_type = request.form.get("email_type", "follow_up")
        email = ai_engine.generate_email(
            email_type,
            application.applicant.name,
            application.job.title,
            application.job.company_name,
        )
        record = EmailTemplate(
            application_id=application.id,
            email_type=email_type,
            subject=email["subject"],
            body=email["body"],
        )
        db.session.add(record)
        db.session.commit()
        return jsonify({"subject": email["subject"], "body": email["body"]})

    @app.route("/candidates/<int:application_id>/resume-file")
    @login_required
    def download_resume(application_id):
        application = Application.query.get_or_404(application_id)
        directory, filename = os.path.split(application.resume.filepath)
        return send_from_directory(directory, filename, as_attachment=True,
                                    download_name=application.resume.filename)

    # ------------------------------------------------------------------
    # Recruitment Analytics
    # ------------------------------------------------------------------
    @app.route("/analytics")
    @login_required
    def analytics_page():
        charts = {
            "top_skills": analytics.top_skills_and_tech(10),
            "education_distribution": analytics.education_distribution(),
            "experience_distribution": analytics.experience_distribution(),
            "shortlisted_vs_rejected": analytics.shortlisted_vs_rejected(),
            "monthly_hiring_trends": analytics.monthly_hiring_trends(6),
            "match_score_buckets": analytics.match_score_buckets(),
        }
        highest_matches = analytics.highest_match_candidates(5)
        return render_template("analytics.html", charts=charts, highest_matches=highest_matches)

    # ------------------------------------------------------------------
    # Error handlers
    # ------------------------------------------------------------------
    @app.errorhandler(404)
    def not_found(e):
        return render_template("404.html"), 404

    @app.errorhandler(413)
    def too_large(e):
        flash("File too large. Please upload a smaller resume.", "danger")
        return redirect(url_for("upload"))


def _split_csv(text):
    return [s.strip() for s in text.split(",") if s.strip()]


def _process_resume_upload(file, job):
    """Save file -> parse -> upsert Applicant -> create Resume ->
    create/refresh Application -> compute AI match + analysis."""
    ext = file.filename.rsplit(".", 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(UPLOAD_FOLDER, unique_name)
    file.save(filepath)

    parsed = resume_parser.parse_resume(filepath)

    applicant = None
    if parsed["email"]:
        applicant = Applicant.query.filter_by(email=parsed["email"]).first()
    if not applicant:
        applicant = Applicant(
            name=parsed["name"], email=parsed["email"], phone=parsed["phone"],
            address=parsed["address"], linkedin=parsed["linkedin"], github=parsed["github"],
        )
        db.session.add(applicant)
        db.session.flush()
    else:
        applicant.name = applicant.name or parsed["name"]
        applicant.phone = applicant.phone or parsed["phone"]
        applicant.linkedin = applicant.linkedin or parsed["linkedin"]
        applicant.github = applicant.github or parsed["github"]

    resume = Resume(
        applicant_id=applicant.id,
        filename=secure_filename(file.filename),
        filepath=filepath,
        raw_text=parsed["raw_text"],
        total_experience_years=parsed["total_experience_years"],
    )
    resume.technical_skills = parsed["technical_skills"]
    resume.soft_skills = parsed["soft_skills"]
    resume.education = parsed["education"]
    resume.experience = parsed["experience"]
    resume.certifications = parsed["certifications"]
    resume.projects = parsed["projects"]
    resume.languages = parsed["languages"]
    db.session.add(resume)
    db.session.flush()

    for skill in parsed["technical_skills"]:
        db.session.add(ResumeSkillSafe(resume.id, skill, "technical"))
    for skill in parsed["soft_skills"]:
        db.session.add(ResumeSkillSafe(resume.id, skill, "soft"))

    application = Application(job_id=job.id, applicant_id=applicant.id, resume_id=resume.id)
    db.session.add(application)
    db.session.flush()

    match = ai_engine.compute_match(resume, job)
    analysis = ai_engine.analyze_resume(resume, job, match)

    score = CandidateScore(
        application_id=application.id,
        skill_match=match["skill_match"],
        experience_match=match["experience_match"],
        education_match=match["education_match"],
        keyword_match=match["keyword_match"],
        overall_match=match["overall_match"],
        recommendation=analysis["recommendation"],
        summary=analysis["summary"],
        reasoning=analysis.get("reasoning", ""),
    )
    score.strengths = analysis["strengths"]
    score.weaknesses = analysis["weaknesses"]
    score.missing_skills = analysis["missing_skills"]
    db.session.add(score)

    db.session.commit()


def ResumeSkillSafe(resume_id, skill_name, skill_type):
    from models import ResumeSkill
    return ResumeSkill(resume_id=resume_id, skill_name=skill_name, skill_type=skill_type)


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
