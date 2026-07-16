"""
database.py
Central place for the SQLAlchemy instance and DB configuration.
Works out of the box with SQLite (zero setup) and transparently supports
MySQL in production by simply setting DATABASE_URL, e.g.:
    mysql+pymysql://user:password@localhost:3306/resume_screening
"""
import os
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def get_database_uri(app_instance_path: str) -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url
    # Fallback: local SQLite file, no server required.
    db_path = os.path.join(app_instance_path, "app.db")
    return f"sqlite:///{db_path}"


def init_db(app):
    db.init_app(app)
    with app.app_context():
        db.create_all()
        _seed_default_admin()


def _seed_default_admin():
    """Create a default HR/Admin login on first run so the app is usable immediately."""
    from models import User
    if User.query.count() == 0:
        admin = User(
            name="Admin User",
            email="admin@company.com",
            role="admin",
        )
        admin.set_password("Admin@123")
        db.session.add(admin)
        db.session.commit()
        print("=" * 60)
        print("Seeded default HR admin login:")
        print("  email:    admin@company.com")
        print("  password: Admin@123")
        print("Please change this password after first login.")
        print("=" * 60)
