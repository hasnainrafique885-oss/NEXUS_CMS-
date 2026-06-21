"""
utils/auth.py  —  Flask-Login User model, decorators, utility functions
"""

import json
from datetime import datetime
from functools import wraps
from flask import jsonify, session
from flask_login import LoginManager, UserMixin, login_required, current_user
from db import query

login_manager = LoginManager()
login_manager.login_view = "index"

@login_manager.unauthorized_handler
def _unauthorized():
    """Return JSON 401 for API calls — never HTML redirect for /api/ routes."""
    from flask import request as _req, jsonify as _json, redirect, url_for
    if _req.path.startswith("/api/"):
        return _json({"error": "session_expired",
                      "message": "Session expire ho gayi. Please page refresh karein."}), 401
    return redirect(url_for("index"))


# ================================================================
# USER MODEL
# ================================================================
class User(UserMixin):
    def __init__(self, user_id, role, name, is_sub_admin=False, permissions=None, allowed_classes=None):
        self.id              = user_id
        self.role            = role
        self.name            = name
        self.is_sub_admin    = is_sub_admin
        self.permissions     = permissions or []
        self.allowed_classes = allowed_classes or []  # list of class IDs; empty = all classes

    def can_access(self, page):
        if self.role != "admin":   return True
        if not self.is_sub_admin:  return True
        if page in {"dashboard", "portals", "settings", "subadmins"}:
            return False
        return page in self.permissions


@login_manager.user_loader
def load_user(user_id):
    info = session.get("user_info")
    if not info or str(info.get("id")) != str(user_id):
        return None
    return User(
        info["id"], info["role"], info["name"],
        info.get("is_sub_admin", False),
        info.get("permissions", []),
        info.get("allowed_classes", [])
    )


# ================================================================
# DECORATORS
# ================================================================
def admin_required(f):
    """Only full admins (not sub-admins) can access."""
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if current_user.role != "admin" or current_user.is_sub_admin:
            return jsonify({"error": "Full admin access required"}), 403
        return f(*args, **kwargs)
    return decorated


def perm_required(page):
    """Sub-admins need explicit permission for this page."""
    def decorator(f):
        @wraps(f)
        @login_required
        def decorated(*args, **kwargs):
            if not current_user.can_access(page):
                return jsonify({"error": f"Permission denied for: {page}"}), 403
            return f(*args, **kwargs)
        return decorated
    return decorator


# ================================================================
# UTILITY FUNCTIONS
# ================================================================
def ts():
    """Current timestamp in milliseconds (used as unique IDs)."""
    return int(datetime.now().timestamp() * 1000)


def next_id(table, prefix, id_col="id"):
    """Generate next sequential ID like S001, T005, E003."""
    rows = query(f"SELECT {id_col} FROM {table}")
    nums = [int(r[id_col][1:]) for r in rows if str(r[id_col])[1:].isdigit()]
    return prefix + str(max(nums, default=0) + 1).zfill(3)


def safe_student(s):
    """Remove password_hash before sending student data to frontend."""
    d = {k: v for k, v in s.items() if k != "password_hash"}
    d["classId"]   = d.get("class_id")
    d["sectionId"] = d.get("section_id")
    return d


def safe_teacher(t):
    """Remove password_hash and include all assigned classes from teacher_assignments."""
    from db import query as _q
    d = {k: v for k, v in t.items() if k != "password_hash"}
    d["classId"]   = d.get("class_id")
    d["sectionId"] = d.get("section_id")
    # Fetch all assigned classes from teacher_assignments table
    try:
        rows = _q(
            """SELECT ta.class_id, ta.section_id,
                      c.name AS class_name, c.code AS class_code,
                      s.name AS section_name
               FROM teacher_assignments ta
               LEFT JOIN classes  c ON c.id = ta.class_id
               LEFT JOIN sections s ON s.id = ta.section_id
               WHERE ta.teacher_id = %s""",
            (t.get("id"),)
        )
        d["assignedClasses"] = [
            {
                "class_id":    r.get("class_id"),
                "class_name":  r.get("class_name") or "",
                "class_code":  r.get("class_code") or "",
                "section_id":  r.get("section_id") or None,
                "section_name":r.get("section_name") or "",
            }
            for r in rows
        ] if rows else []
    except Exception:
        d["assignedClasses"] = []
    return d


def parse_permissions(raw):
    """Parse permissions field (may be JSON string or list)."""
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except Exception:
            return []
    return raw or []