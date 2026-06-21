"""
routes/admin.py  —  Admin-only routes
  GET/POST/PUT/DELETE  /api/subadmins
  POST                 /api/subadmins/<said>/toggle
  POST                 /api/settings/admin-password
  GET                  /api/dashboard
  GET                  /api/reports/attendance
  GET                  /api/reports/grades
  GET                  /api/reports/fees
  GET                  /api/system-info
"""

import json
from flask import Blueprint, request, jsonify
from flask_login import login_required
from werkzeug.security import generate_password_hash, check_password_hash

from db import query
from config import TODAY, SUBJECT_GROUPS, SUB_ADMIN_PERMS
from utils.auth import admin_required, perm_required, ts

admin_bp = Blueprint("admin", __name__)


# ================================================================
# SUB-ADMINS
# ================================================================
@admin_bp.route("/api/subadmins", methods=["GET"])
@admin_required
def api_get_subadmins():
    from db import column_exists
    if column_exists("sub_admins", "allowed_classes"):
        rows = query("SELECT id,name,username,permissions,allowed_classes,portal,created_at FROM sub_admins")
    else:
        rows = query("SELECT id,name,username,permissions,portal,created_at FROM sub_admins")
        rows = [{**r, "allowed_classes": None} for r in rows]
    return jsonify(rows)


@admin_bp.route("/api/subadmins", methods=["POST"])
@admin_required
def api_add_subadmin():
    data     = request.get_json() or {}
    name     = data.get("name",     "").strip()
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
    perms    = [p for p in data.get("permissions", []) if p in SUB_ADMIN_PERMS]
    allowed_classes = data.get("allowed_classes", [])
    if isinstance(allowed_classes, list):
        allowed_classes = [int(x) for x in allowed_classes if str(x).isdigit() or isinstance(x, int)]

    if not all([name, username, password]):
        return jsonify({"error": "All fields required"}), 400
    if username == "admin":
        return jsonify({"error": "Reserved username"}), 400
    if query("SELECT id FROM sub_admins WHERE username=%s", (username,), one=True):
        return jsonify({"error": "Username already taken"}), 400

    said = "SA" + str(ts())
    pw_hash = generate_password_hash(password)

    # Ensure allowed_classes column exists (MySQL 5.x compatible)
    from db import add_column_safe
    add_column_safe("sub_admins", "allowed_classes", "JSON DEFAULT NULL")

    # Insert sub-admin
    try:
        query(
            "INSERT INTO sub_admins (id,name,username,password_hash,permissions,allowed_classes) VALUES (%s,%s,%s,%s,%s,%s)",
            (said, name, username, pw_hash, json.dumps(perms), json.dumps(allowed_classes)),
            commit=True
        )
    except Exception as e:
        err = str(e).lower()
        if "allowed_classes" in err or "unknown column" in err or "1054" in err:
            # Column still missing — insert without it
            query(
                "INSERT INTO sub_admins (id,name,username,password_hash,permissions) VALUES (%s,%s,%s,%s,%s)",
                (said, name, username, pw_hash, json.dumps(perms)),
                commit=True
            )
        else:
            return jsonify({"error": f"Failed to create sub-admin: {str(e)}"}), 500

    return jsonify({"success": True, "id": said}), 201


@admin_bp.route("/api/subadmins/<said>", methods=["PUT"])
@admin_required
def api_edit_subadmin(said):
    sa = query("SELECT * FROM sub_admins WHERE id=%s", (said,), one=True)
    if not sa:
        return jsonify({"error": "Sub-admin not found"}), 404

    data       = request.get_json() or {}
    sets, args = [], []

    if "name"     in data: sets.append("name=%s");         args.append(data["name"])
    if "username" in data: sets.append("username=%s");     args.append(data["username"])
    if "password" in data: sets.append("password_hash=%s"); args.append(generate_password_hash(data["password"]))
    if "permissions" in data:
        perms = [p for p in data["permissions"] if p in SUB_ADMIN_PERMS]
        sets.append("permissions=%s"); args.append(json.dumps(perms))
    if "allowed_classes" in data:
        ac = data["allowed_classes"]
        if isinstance(ac, list):
            ac = [int(x) for x in ac if str(x).isdigit() or isinstance(x, int)]
        sets.append("allowed_classes=%s"); args.append(json.dumps(ac))

    if sets:
        args.append(said)
        query(f"UPDATE sub_admins SET {','.join(sets)} WHERE id=%s", args, commit=True)

    return jsonify({"success": True})


@admin_bp.route("/api/subadmins/<said>", methods=["DELETE"])
@admin_required
def api_delete_subadmin(said):
    sa = query("SELECT id FROM sub_admins WHERE id=%s", (said,), one=True)
    if not sa:
        return jsonify({"error": "Sub-admin not found"}), 404
    query("DELETE FROM sub_admins WHERE id=%s", (said,), commit=True)
    return jsonify({"success": True})


@admin_bp.route("/api/subadmins/<said>/toggle", methods=["POST"])
@admin_required
def api_toggle_subadmin(said):
    sa = query("SELECT portal FROM sub_admins WHERE id=%s", (said,), one=True)
    if not sa:
        return jsonify({"error": "Sub-admin not found"}), 404
    new_p = "inactive" if sa["portal"] == "active" else "active"
    query("UPDATE sub_admins SET portal=%s WHERE id=%s", (new_p, said), commit=True)
    return jsonify({"success": True, "portal": new_p})


# ================================================================
# SETTINGS
# ================================================================
@admin_bp.route("/api/settings/admin-password", methods=["POST"])
@admin_required
def api_change_admin_password():
    data    = request.get_json() or {}
    cur     = data.get("currentPassword",  "")
    new_p   = data.get("newPassword",      "")
    confirm = data.get("confirmPassword",  "")

    if not all([cur, new_p, confirm]):
        return jsonify({"error": "All fields required"}), 400
    if len(new_p) < 6:
        return jsonify({"error": "At least 6 characters"}), 400
    if new_p != confirm:
        return jsonify({"error": "Passwords do not match"}), 400

    cfg = query("SELECT * FROM admin_config LIMIT 1", one=True)
    if not cfg or not check_password_hash(cfg["password_hash"], cur):
        return jsonify({"error": "Current password is incorrect"}), 400

    query("UPDATE admin_config SET password_hash=%s WHERE id=%s",
          (generate_password_hash(new_p), cfg["id"]), commit=True)
    return jsonify({"success": True, "message": "Admin password updated!"})


# ================================================================
# DASHBOARD
# ================================================================
@admin_bp.route("/api/dashboard", methods=["GET"])
@login_required
def api_dashboard():
    def count(table, where=""):
        sql = f"SELECT COUNT(*) as c FROM {table}"
        if where: sql += f" WHERE {where}"
        return query(sql, one=True)["c"]

    total_s = count("students")
    present = query(
        "SELECT COUNT(*) as c FROM attendance WHERE date=%s AND status='present'",
        (TODAY,), one=True
    )["c"]

    return jsonify({
        "totalStudents":    total_s,
        "totalTeachers":    count("teachers"),
        "presentToday":     present,
        "absentToday":      total_s - present,
        "feePaid":          count("students", "fee_status='paid'"),
        "feePending":       count("students", "fee_status='pending'"),
        "feeOverdue":       count("students", "fee_status='overdue'"),
        "totalAssignments": count("assignments"),
        "pendingGrading":   count("submissions", "status='submitted'"),
        "totalComplaints":  count("complaints"),
        "totalExams":       count("exams"),
        "totalNotices":     count("notices"),
        "subAdmins":        count("sub_admins"),
    })


# ================================================================
# REPORTS
# ================================================================
@admin_bp.route("/api/reports/attendance", methods=["GET"])
@perm_required("reports")
def api_report_attendance():
    cls  = request.args.get("cls", "ALL")
    pool = query("SELECT * FROM students") if cls == "ALL" \
           else query("SELECT * FROM students WHERE cls=%s", (cls,))

    result = []
    for s in pool:
        rows  = query("SELECT status FROM attendance WHERE student_id=%s", (s["id"],))
        total = len(rows)
        pres  = sum(1 for r in rows if r["status"] == "present")
        pct   = round(pres / total * 100) if total else 0
        result.append({
            "id":      s["id"],      "name":   s["name"],
            "cls":     s["cls"],     "rollNo": s["roll_no"],
            "present": pres,
            "absent":  sum(1 for r in rows if r["status"] == "absent"),
            "late":    sum(1 for r in rows if r["status"] == "late"),
            "total":   total,        "percent": pct,
            "status":  "Regular" if pct >= 75 else "Short",
        })
    return jsonify(result)


@admin_bp.route("/api/reports/grades", methods=["GET"])
@perm_required("reports")
def api_report_grades():
    cls  = request.args.get("cls", "ALL")
    pool = query("SELECT * FROM students") if cls == "ALL" \
           else query("SELECT * FROM students WHERE cls=%s", (cls,))

    result = []
    for s in pool:
        subs = SUBJECT_GROUPS.get(s.get("subject_group", "Computer Science"), [])
        rows = query("SELECT * FROM grades WHERE student_id=%s", (s["id"],))
        sg   = {r["subject"]: r for r in rows}
        tots = [sg.get(sub, {}).get("total", 0) for sub in subs]
        avg  = round(sum(tots) / len(tots)) if tots else 0
        result.append({
            "id":       s["id"],  "name":   s["name"],
            "cls":      s["cls"], "rollNo": s["roll_no"],
            "subjects": {
                sub: {
                    "midterm":  sg.get(sub, {}).get("midterm",     0),
                    "final":    sg.get(sub, {}).get("final_marks", 0),
                    "internal": sg.get(sub, {}).get("internal",    0),
                    "total":    sg.get(sub, {}).get("total",       0),
                } for sub in subs
            },
            "average": avg,
            "passed":  avg >= 45,
        })
    return jsonify(result)


@admin_bp.route("/api/reports/fees", methods=["GET"])
@perm_required("reports")
def api_report_fees():
    pool = query("SELECT * FROM students")
    return jsonify([{
        "id":        s["id"],
        "name":      s["name"],
        "cls":       s["cls"],
        "feeStatus": s["fee_status"],
        "vouchers":  query("SELECT * FROM fee_vouchers WHERE student_id=%s", (s["id"],))
    } for s in pool])


@admin_bp.route("/api/system-info", methods=["GET"])
@admin_required
def api_system_info():
    def count(table):
        return query(f"SELECT COUNT(*) as c FROM {table}", one=True)["c"]
    return jsonify({
        "totalStudents":    count("students"),
        "totalTeachers":    count("teachers"),
        "totalAssignments": count("assignments"),
        "totalSubmissions": count("submissions"),
        "subAdmins":        count("sub_admins"),
        "complaints":       count("complaints"),
    })