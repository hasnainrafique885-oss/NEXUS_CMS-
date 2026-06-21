"""
app.py  —  NEXus Solution CMS — Entry Point
"""

from flask import Flask, render_template
from live_reload import start_watcher, dev_reload_stream
from config import SECRET_KEY, SESSION_PERMANENT, PERMANENT_SESSION_LIFETIME
from utils.auth import login_manager

from routes.auth        import auth_bp
from routes.students    import students_bp
from routes.teachers    import teachers_bp
from routes.attendance  import attendance_bp
from routes.academics   import academics_bp
from routes.fees        import fees_bp
from routes.assignments import assignments_bp
from routes.admin       import admin_bp
from routes.classes     import classes_bp


def create_app():
    app = Flask(__name__)
    app.secret_key                           = SECRET_KEY
    app.config["SESSION_PERMANENT"]          = SESSION_PERMANENT
    app.config["PERMANENT_SESSION_LIFETIME"] = PERMANENT_SESSION_LIFETIME
    app.config["MAX_CONTENT_LENGTH"]         = 10 * 1024 * 1024   # 10 MB

    login_manager.init_app(app)

    for bp in [auth_bp, students_bp, teachers_bp, attendance_bp,
               academics_bp, fees_bp, assignments_bp, admin_bp, classes_bp]:
        app.register_blueprint(bp)

    # ── Auto-migration: ensure DB columns added after initial release exist ──
    _run_migrations()

    @app.route("/")
    def index():
        return render_template("index.html")

    # ── Dev-only: live reload SSE endpoint ────────────────────────
    @app.route("/dev-reload")
    def dev_reload():
        return dev_reload_stream()

    return app


def _run_migrations():
    """
    Run safe startup migrations — MySQL 5.x / 8.x compatible.
    Uses INFORMATION_SCHEMA checks instead of IF NOT EXISTS syntax.
    Silent when everything is already applied — no terminal spam.
    """
    from db import run_migrations, add_column_safe, query

    # ── sub_admins ─────────────────────────────────────────────
    run_migrations([
        {"table": "sub_admins", "column": "allowed_classes",
         "definition": "JSON DEFAULT NULL"},
    ], label="sub_admins")

    # ── exams ──────────────────────────────────────────────────
    run_migrations([
        {"table": "exams", "column": "class_id",
         "definition": "INT DEFAULT NULL"},
        {"table": "exams", "column": "section_id",
         "definition": "INT DEFAULT NULL"},
    ], label="exams")

    # ── complaints ─────────────────────────────────────────────
    run_migrations([
        {"table": "complaints", "column": "student_cls",
         "definition": "VARCHAR(50) DEFAULT NULL"},
        {"table": "complaints", "column": "student_section",
         "definition": "VARCHAR(100) DEFAULT NULL"},
    ], label="complaints")

    # ── Seed default passwords (idempotent — safe on every startup) ──
    # Moved out of __main__ so this also runs in production under gunicorn.
    try:
        from utils.seed import seed_sample_passwords
        seed_sample_passwords()
    except Exception as e:
        print(f"[warn] Seed skipped: {e}")

    # ── One-time cleanup: remove stale class_students rows on every startup ──
    # This fixes ghost students that appear in Academic Module after deletion.
    try:
        result = query("""
            SELECT cs.id
            FROM   class_students cs
            WHERE  EXISTS (
                SELECT 1 FROM students s WHERE s.roll_no = cs.roll_no
            )
            AND NOT EXISTS (
                SELECT 1 FROM students s
                WHERE  s.roll_no    = cs.roll_no
                  AND  s.section_id = cs.section_id
            )
        """)
        if result:
            ids = [r["id"] for r in result]
            ph  = ",".join(["%s"] * len(ids))
            query(f"DELETE FROM class_students WHERE id IN ({ph})", ids, commit=True)
            print(f"[cleanup] Removed {len(ids)} stale class_students row(s)")
        else:
            print("[cleanup] class_students table is clean")
    except Exception as ce:
        print(f"[warn] Startup cleanup skipped: {ce}")


app = create_app()

if __name__ == "__main__":
    print("=" * 62)
    print("  NEXus Solution — College Management System")
    print("  Flask + MySQL  |  http://127.0.0.1:5000")
    print("=" * 62)
    start_watcher()          # start file-change watcher for live reload (dev only)
    app.run(debug=True, port=5000)