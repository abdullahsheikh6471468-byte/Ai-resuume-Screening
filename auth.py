"""
auth.py
Login / logout / session management using Flask-Login + hashed passwords.
"""
from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_user, logout_user, login_required, current_user

from database import db
from models import User, ActivityLog

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            db.session.add(ActivityLog(user_id=user.id, action="login", details="User logged in"))
            db.session.commit()
            next_url = request.args.get("next")
            return redirect(next_url or url_for("dashboard.index"))

        flash("Invalid email or password.", "danger")

    return render_template("login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    db.session.add(ActivityLog(user_id=current_user.id, action="logout", details="User logged out"))
    db.session.commit()
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/account", methods=["GET", "POST"])
@login_required
def account():
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        name = request.form.get("name", "").strip()

        if name:
            current_user.name = name

        if new_password:
            if not current_user.check_password(current_password):
                flash("Current password is incorrect.", "danger")
                return redirect(url_for("auth.account"))
            current_user.set_password(new_password)
            flash("Password updated successfully.", "success")
        else:
            flash("Profile updated.", "success")

        db.session.commit()
        return redirect(url_for("auth.account"))

    return render_template("account.html")
