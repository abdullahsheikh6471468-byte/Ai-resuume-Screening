"""
analytics.py
Aggregate queries powering the dashboard KPIs and the Recruitment Analytics
charts (Chart.js consumes the JSON this module builds).
"""
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import func

from database import db
from models import Job, Applicant, Application, CandidateScore, Resume


def dashboard_stats():
    total_jobs = Job.query.count()
    total_applicants = Applicant.query.count()
    shortlisted = Application.query.filter_by(status="shortlisted").count()
    rejected = Application.query.filter_by(status="rejected").count()

    avg_match = db.session.query(func.avg(CandidateScore.overall_match)).scalar() or 0

    recent_apps = (
        Application.query.order_by(Application.applied_at.desc()).limit(8).all()
    )

    return {
        "total_jobs": total_jobs,
        "total_applicants": total_applicants,
        "shortlisted": shortlisted,
        "rejected": rejected,
        "avg_match": round(avg_match, 1),
        "recent_applications": recent_apps,
    }


def applications_per_job():
    rows = (
        db.session.query(Job.title, func.count(Application.id))
        .join(Application, Application.job_id == Job.id, isouter=True)
        .group_by(Job.id)
        .order_by(Job.id.desc())
        .limit(10)
        .all()
    )
    return {"labels": [r[0] for r in rows], "data": [r[1] for r in rows]}


def skill_distribution(top_n: int = 10):
    counter = Counter()
    resumes = Resume.query.all()
    for r in resumes:
        for skill in r.all_skills:
            counter[skill] += 1
    common = counter.most_common(top_n)
    return {"labels": [c[0] for c in common], "data": [c[1] for c in common]}


def experience_distribution():
    buckets = {"0-1 yrs": 0, "1-3 yrs": 0, "3-5 yrs": 0, "5-10 yrs": 0, "10+ yrs": 0}
    for r in Resume.query.all():
        yrs = r.total_experience_years or 0
        if yrs < 1:
            buckets["0-1 yrs"] += 1
        elif yrs < 3:
            buckets["1-3 yrs"] += 1
        elif yrs < 5:
            buckets["3-5 yrs"] += 1
        elif yrs < 10:
            buckets["5-10 yrs"] += 1
        else:
            buckets["10+ yrs"] += 1
    return {"labels": list(buckets.keys()), "data": list(buckets.values())}


def education_distribution():
    counter = Counter()
    for r in Resume.query.all():
        if not r.education:
            counter["Not specified"] += 1
            continue
        text = " ".join(r.education).lower()
        if "phd" in text or "doctorate" in text:
            counter["PhD"] += 1
        elif "master" in text or "msc" in text or "mba" in text:
            counter["Master's"] += 1
        elif "bachelor" in text or "bsc" in text or "b.tech" in text or "be " in text:
            counter["Bachelor's"] += 1
        elif "diploma" in text or "associate" in text:
            counter["Diploma"] += 1
        else:
            counter["Other"] += 1
    return {"labels": list(counter.keys()), "data": list(counter.values())}


def match_score_buckets():
    buckets = {"0-25%": 0, "25-50%": 0, "50-75%": 0, "75-90%": 0, "90-100%": 0}
    for score in CandidateScore.query.all():
        m = score.overall_match or 0
        if m < 25:
            buckets["0-25%"] += 1
        elif m < 50:
            buckets["25-50%"] += 1
        elif m < 75:
            buckets["50-75%"] += 1
        elif m < 90:
            buckets["75-90%"] += 1
        else:
            buckets["90-100%"] += 1
    return {"labels": list(buckets.keys()), "data": list(buckets.values())}


def shortlisted_vs_rejected():
    shortlisted = Application.query.filter_by(status="shortlisted").count()
    rejected = Application.query.filter_by(status="rejected").count()
    other = Application.query.filter(
        ~Application.status.in_(["shortlisted", "rejected"])
    ).count()
    return {
        "labels": ["Shortlisted", "Rejected", "In Review"],
        "data": [shortlisted, rejected, other],
    }


def monthly_hiring_trends(months: int = 6):
    """Grouped in Python (rather than a DB-specific date function) so this
    works identically on SQLite and MySQL."""
    today = datetime.utcnow()
    month_keys = [_shift_month(today, -i).strftime("%Y-%m") for i in range(months - 1, -1, -1)]
    counts = {k: 0 for k in month_keys}

    all_apps = Application.query.with_entities(Application.applied_at).all()
    for (applied_at,) in all_apps:
        if not applied_at:
            continue
        key = applied_at.strftime("%Y-%m")
        if key in counts:
            counts[key] += 1

    labels = [datetime.strptime(k, "%Y-%m").strftime("%b %Y") for k in month_keys]
    data = [counts[k] for k in month_keys]
    return {"labels": labels, "data": data}


def _shift_month(date_obj, delta_months):
    month = date_obj.month - 1 + delta_months
    year = date_obj.year + month // 12
    month = month % 12 + 1
    return date_obj.replace(year=year, month=month, day=1)


def top_skills_and_tech(top_n=8):
    return skill_distribution(top_n)


def highest_match_candidates(limit=5):
    rows = (
        db.session.query(CandidateScore, Application)
        .join(Application, CandidateScore.application_id == Application.id)
        .order_by(CandidateScore.overall_match.desc())
        .limit(limit)
        .all()
    )
    return rows
