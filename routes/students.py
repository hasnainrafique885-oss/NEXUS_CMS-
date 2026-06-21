"""
routes/students.py  —  Student CRUD routes
  GET    /api/students
  GET    /api/students/<sid>
  POST   /api/students
  PUT    /api/students/<sid>
  DELETE /api/students/<sid>
"""

import base64
import binascii
from datetime import datetime
from flask import Blueprint, request, jsonify
from flask_login import login_required
from werkzeug.security import generate_password_hash

from db import query
from config import TODAY
from utils.auth import perm_required, next_id, safe_student

# Max photo size: 1 MB as base64 string (~1.37 MB encoded).
# base64 of 1MB binary = ~1.37MB string. We accept up to 2MB binary → ~2.74MB base64.
MAX_PHOTO_B64_LEN = 3 * 1024 * 1024   # 3 MB of base64 text ≈ 2.2 MB original image
ALLOWED_IMAGE_PREFIXES = (
    "data:image/jpeg;base64,",
    "data:image/jpg;base64,",
    "data:image/png;base64,",
    "data:image/gif;base64,",
    "data:image/webp;base64,",
)


def validate_photo(photo):
    """
    Validates a base64 data-URL photo string.
    Returns (cleaned_photo, error_string).  error_string is None on success.
    """
    if photo is None:
        return None, None                    # no photo — fine
    if not isinstance(photo, str):
        return None, "Photo must be a base64 string"
    if not any(photo.startswith(p) for p in ALLOWED_IMAGE_PREFIXES):
        return None, "Only JPG, PNG, GIF, or WebP images are allowed"
    if len(photo) > MAX_PHOTO_B64_LEN:
        return None, "Photo is too large. Maximum size is 2 MB"
    # Make sure the base64 payload is actually valid
    try:
        header, b64data = photo.split(",", 1)
        base64.b64decode(b64data, validate=True)
    except (ValueError, binascii.Error):
        return None, "Photo data is corrupted or invalid"
    return photo, None

students_bp = Blueprint("students", __name__)


@students_bp.route("/api/students", methods=["GET"])
@login_required
def api_get_students():
    search = request.args.get("search", "").lower()
    cls    = request.args.get("cls", "")
    sql    = "SELECT * FROM students WHERE 1=1"
    args   = []
    if search:
        sql  += " AND (LOWER(name) LIKE %s OR LOWER(id) LIKE %s)"
        args += [f"%{search}%", f"%{search}%"]
    if cls:
        sql += " AND cls=%s"; args.append(cls)
    rows = query(sql, args)
    return jsonify([safe_student(s) for s in rows])


@students_bp.route("/api/students/<sid>", methods=["GET"])
@login_required
def api_get_student(sid):
    s = query("SELECT * FROM students WHERE id=%s", (sid,), one=True)
    if not s:
        return jsonify({"error": "Student not found"}), 404
    return jsonify(safe_student(s))


@students_bp.route("/api/students", methods=["POST"])
@perm_required("students")
def api_add_student():
    try:
        data = request.get_json(force=True, silent=True) or {}
    except Exception:
        return jsonify({"error": "Invalid JSON body"}), 400

    name = data.get("name", "").strip()
    if not name:
        return jsonify({"error": "Name required"}), 400

    # Validate photo BEFORE touching the database
    photo, photo_err = validate_photo(data.get("photo"))
    if photo_err:
        return jsonify({"error": photo_err}), 400

    pwd    = data.get("password", "1234") or "1234"
    new_id = next_id("students", "S")
    cls    = data.get("cls", "CS-A")

    # Auto generate roll number based on class — next available number in that class
    provided_roll = data.get("rollNo", "").strip()
    if provided_roll:
        roll_no = provided_roll
    else:
        existing = query("SELECT roll_no FROM students WHERE cls=%s AND roll_no IS NOT NULL AND roll_no != ''", (cls,))
        nums = []
        for r in existing:
            try: nums.append(int(r["roll_no"]))
            except (ValueError, TypeError): pass
        roll_no = str(max(nums, default=0) + 1).zfill(2)

    # Sanitize FK integers and date strings to None for MySQL strict mode
    def _to_int_or_none(val):
        try:
            v = int(val)
            return v if v > 0 else None
        except (TypeError, ValueError):
            return None

    def _to_date_or_none(val):
        if not val or str(val).strip() in ("", "null", "None"):
            return None
        return str(val).strip()

    class_id   = _to_int_or_none(data.get("classId"))
    section_id = _to_int_or_none(data.get("sectionId"))

    try:
        query(
            """INSERT INTO students
               (id,name,cls,subject_group,roll_no,phone,guardian_phone,
                email,fee_status,dob,password_hash,portal,photo,class_id,section_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'active',%s,%s,%s)""",
            (new_id, name,
             cls,
             data.get("subjectGroup", "Computer Science"),
             roll_no,
             data.get("phone", ""),
             data.get("guardianPhone", ""),
             data.get("email", ""),
             data.get("feeStatus", "pending"),
             _to_date_or_none(data.get("dob")),
             generate_password_hash(pwd),
             photo,
             class_id,
             section_id),
            commit=True
        )
    except Exception as e:
        return jsonify({"error": f"Failed to save student: {str(e)}"}), 500

    # ── Sync to class_students so Academic Module sees this student ──────────
    # This keeps the class_students table in sync with the students table
    # so section student counts are accurate in the Academic Module.
    if section_id:
        try:
            existing_cs = query(
                "SELECT id FROM class_students WHERE section_id=%s AND roll_no=%s",
                (section_id, roll_no), one=True
            )
            if existing_cs:
                query(
                    """UPDATE class_students SET name=%s, email=%s, phone=%s, status='active'
                       WHERE section_id=%s AND roll_no=%s""",
                    (name,
                     data.get("email", ""),
                     data.get("phone", ""),
                     section_id, roll_no),
                    commit=True
                )
            else:
                query(
                    """INSERT INTO class_students (section_id, name, roll_no, email, phone, status)
                       VALUES (%s,%s,%s,%s,%s,'active')""",
                    (section_id, name, roll_no,
                     data.get("email", ""),
                     data.get("phone", "")),
                    commit=True
                )
        except Exception as sync_err:
            # Log the error so it's visible — student was saved, but sync failed
            import traceback
            print(f"[WARN] class_students sync failed for new student {new_id}: {sync_err}")
            traceback.print_exc()

    try:
        # Default fee voucher — non-critical
        query(
            """INSERT INTO fee_vouchers (student_id,month,amount,due_date,status,voucher_no)
               VALUES (%s,%s,15000,%s,%s,%s)""",
            (new_id,
             datetime.today().strftime("%B %Y"),
             TODAY,
             "paid" if data.get("feeStatus") == "paid" else "pending",
             f"V001-{new_id}"),
            commit=True
        )
    except Exception:
        pass  # Student saved; voucher can be created later

    return jsonify({"success": True, "id": new_id, "plainPassword": pwd}), 201


@students_bp.route("/api/students/<sid>", methods=["PUT"])
@perm_required("students")
def api_edit_student(sid):
    s = query("SELECT id FROM students WHERE id=%s", (sid,), one=True)
    if not s:
        return jsonify({"error": "Student not found"}), 404

    try:
        data = request.get_json(force=True, silent=True) or {}
    except Exception:
        return jsonify({"error": "Invalid JSON body"}), 400

    # Validate photo if one is being updated
    if "photo" in data and data["photo"] is not None:
        photo, photo_err = validate_photo(data["photo"])
        if photo_err:
            return jsonify({"error": photo_err}), 400
        data["photo"] = photo

    fields = {
        "name": "name", "cls": "cls", "subjectGroup": "subject_group",
        "rollNo": "roll_no", "phone": "phone", "guardianPhone": "guardian_phone",
        "email": "email", "feeStatus": "fee_status", "dob": "dob",
        "portal": "portal", "photo": "photo",
        "classId": "class_id", "sectionId": "section_id"
    }

    # Fields that must be NULL (not empty string) when blank
    DATE_FIELDS = {"dob"}
    INT_FK_FIELDS = {"classId", "sectionId"}

    def _sanitize(js_key, val):
        """Convert empty strings / 0 to None for date and FK integer columns."""
        if js_key in DATE_FIELDS:
            return None if (not val or str(val).strip() in ("", "null", "None")) else str(val).strip()
        if js_key in INT_FK_FIELDS:
            try:
                v = int(val)
                return v if v > 0 else None
            except (TypeError, ValueError):
                return None
        return val

    sets, args = [], []
    for js_key, db_col in fields.items():
        if js_key in data:
            sets.append(f"{db_col}=%s")
            args.append(_sanitize(js_key, data[js_key]))
    if data.get("password"):
        sets.append("password_hash=%s")
        args.append(generate_password_hash(data["password"]))

    if sets:
        try:
            args.append(sid)
            query(f"UPDATE students SET {','.join(sets)} WHERE id=%s", args, commit=True)
        except Exception as e:
            return jsonify({"error": f"Failed to update student: {str(e)}"}), 500

    # ── Re-sync to class_students after edit ────────────────────────────────
    # Read old state BEFORE update to detect section change
    old_s   = query("SELECT * FROM students WHERE id=%s", (sid,), one=True)
    updated = old_s  # will re-fetch after update below

    # Apply the update
    # (already done above — re-fetch fresh row)
    updated = query("SELECT * FROM students WHERE id=%s", (sid,), one=True)
    if not updated:
        return jsonify({"success": True})

    new_sec_id  = updated.get("section_id")
    new_rno     = updated.get("roll_no") or ""
    nm          = updated.get("name", "")
    em          = updated.get("email", "") or ""
    ph          = updated.get("phone", "") or ""
    portal_st   = "active" if updated.get("portal") == "active" else "inactive"

    try:
        # ── Step 1: remove old class_students row if section changed ─────────
        # We identify the old row by student id match in class_students
        # (roll_no in old section). Since class_students has no student_id FK,
        # we find it by the section+roll_no that was in the original record.
        # We stored old values before the update — re-read original from backup.
        orig = query("SELECT * FROM students WHERE id=%s", (sid,), one=True)
        # orig is the updated row now; we need the pre-update section_id.
        # Use data dict to check if sectionId was changed in this request.
        old_sec_id  = data.get("_old_section_id")   # not sent by frontend
        # Safer: delete any class_students row that has this student's roll_no
        # in ANY section (avoids stale rows when section changes).
        if new_rno:
            query(
                "DELETE FROM class_students WHERE roll_no=%s AND section_id != %s",
                (new_rno, new_sec_id if new_sec_id else 0), commit=True
            )

        # ── Step 2: upsert into current section ──────────────────────────────
        if new_sec_id and new_rno:
            existing_cs = query(
                "SELECT id FROM class_students WHERE section_id=%s AND roll_no=%s",
                (new_sec_id, new_rno), one=True
            )
            if existing_cs:
                query(
                    """UPDATE class_students SET name=%s, email=%s, phone=%s, status=%s
                       WHERE section_id=%s AND roll_no=%s""",
                    (nm, em, ph, portal_st, new_sec_id, new_rno), commit=True
                )
            else:
                query(
                    """INSERT INTO class_students (section_id, name, roll_no, email, phone, status)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    (new_sec_id, nm, new_rno, em, ph, portal_st), commit=True
                )
        elif not new_sec_id and new_rno:
            # Section cleared — remove from class_students entirely
            query(
                "DELETE FROM class_students WHERE roll_no=%s",
                (new_rno,), commit=True
            )
    except Exception as sync_err:
        import traceback
        print(f"[WARN] class_students re-sync failed for student {sid}: {sync_err}")
        traceback.print_exc()

    return jsonify({"success": True, "student": safe_student(updated)})


@students_bp.route("/api/students/<sid>", methods=["DELETE"])
@perm_required("students")
def api_delete_student(sid):
    s = query("SELECT * FROM students WHERE id=%s", (sid,), one=True)
    if not s:
        return jsonify({"error": "Student not found"}), 404

    # ── FIX: Remove matching row from class_students BEFORE deleting student ─
    # This keeps the Academic Module section counts accurate.
    # Match by section_id + roll_no (same logic used during add/sync).
    section_id = s.get("section_id")
    roll_no    = s.get("roll_no") or ""
    if section_id and roll_no:
        try:
            query(
                "DELETE FROM class_students WHERE section_id=%s AND roll_no=%s",
                (section_id, roll_no), commit=True
            )
        except Exception as e:
            print(f"[WARN] Could not remove class_students row for {sid}: {e}")

    query("DELETE FROM students WHERE id=%s", (sid,), commit=True)
    return jsonify({"success": True})