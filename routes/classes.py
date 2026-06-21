"""
routes/classes.py  —  NEXus Solution: Class Management Module
REST API for the Class -> Section -> Student hierarchy.

Endpoints:
  GET    /api/classes                    list all classes
  POST   /api/classes                    create class
  PUT    /api/classes/<cid>              update class
  DELETE /api/classes/<cid>             delete class (cascade)
  PATCH  /api/classes/<cid>/status      toggle active/inactive

  GET    /api/classes/<cid>/sections    list sections for a class
  POST   /api/classes/<cid>/sections    add section
  PUT    /api/sections/<sid>            update section
  DELETE /api/sections/<sid>            delete section (cascade)

  GET    /api/sections/<sid>/students   list students in section
  POST   /api/sections/<sid>/students   add student to section
  PUT    /api/class-students/<stid>     update class student
  DELETE /api/class-students/<stid>     delete class student

  GET    /api/classes/hierarchy         full nested tree
  GET    /api/classes/dropdown          lightweight list for dropdowns
  GET    /api/sections/dropdown         lightweight list for dropdowns
"""

from flask import Blueprint, request, jsonify
from flask_login import login_required
from db import query
from utils.auth import perm_required

classes_bp = Blueprint("classes", __name__)


# ================================================================
# HELPERS
# ================================================================
def safe_class(row):
    return {
        "id":          row["id"],
        "name":        row["name"],
        "code":        row["code"],
        "description": row.get("description") or "",
        "status":      row["status"],
        "createdAt":   str(row.get("created_at", "")),
    }


def safe_section(row):
    return {
        "id":        row["id"],
        "classId":   row["class_id"],
        "name":      row["name"],
        "capacity":  row.get("capacity") or 40,
        "room":      row.get("room") or "",
        "createdAt": str(row.get("created_at", "")),
    }


def safe_class_student(row):
    return {
        "id":        row["id"],
        "sectionId": row["section_id"],
        "name":      row["name"],
        "rollNo":    row["roll_no"],
        "email":     row.get("email") or "",
        "phone":     row.get("phone") or "",
        "status":    row.get("status") or "active",
        "createdAt": str(row.get("created_at", "")),
    }


# ================================================================
# CLASSES — CRUD
# ================================================================

@classes_bp.route("/api/classes", methods=["GET"])
@login_required
def api_get_classes():
    rows = query("""
        SELECT c.*,
               COUNT(DISTINCT s.id)   AS section_count,
               (
                 SELECT COUNT(*)
                 FROM   students st
                 JOIN   sections sec ON sec.id = st.section_id
                 WHERE  sec.class_id = c.id
                   AND  st.section_id IS NOT NULL
               ) AS student_count
        FROM   classes c
        LEFT JOIN sections s  ON s.class_id = c.id
        GROUP BY c.id
        ORDER BY c.name
    """)
    result = []
    for r in rows:
        d = safe_class(r)
        d["sectionCount"] = r["section_count"]
        d["studentCount"]  = r["student_count"]
        result.append(d)
    return jsonify(result)


@classes_bp.route("/api/classes", methods=["POST"])
@perm_required("classes")
def api_add_class():
    data = request.get_json(force=True, silent=True) or {}
    name = data.get("name", "").strip()
    code = data.get("code", "").strip().upper()

    if not name:
        return jsonify({"error": "Class name is required"}), 400
    if not code:
        return jsonify({"error": "Class code is required"}), 400
    if query("SELECT id FROM classes WHERE name=%s", (name,), one=True):
        return jsonify({"error": "A class with this name already exists"}), 409
    if query("SELECT id FROM classes WHERE code=%s", (code,), one=True):
        return jsonify({"error": "A class with this code already exists"}), 409

    try:
        query(
            "INSERT INTO classes (name, code, description, status) VALUES (%s,%s,%s,%s)",
            (name, code, data.get("description", ""), data.get("status", "active")),
            commit=True,
        )
        new = query("SELECT * FROM classes WHERE code=%s", (code,), one=True)
        return jsonify({"success": True, "class": safe_class(new)}), 201
    except Exception as e:
        return jsonify({"error": f"Failed to create class: {str(e)}"}), 500


@classes_bp.route("/api/classes/<int:cid>", methods=["PUT"])
@perm_required("classes")
def api_update_class(cid):
    cls = query("SELECT * FROM classes WHERE id=%s", (cid,), one=True)
    if not cls:
        return jsonify({"error": "Class not found"}), 404

    data = request.get_json(force=True, silent=True) or {}
    sets, args = [], []

    for field, col in [("name","name"),("code","code"),("description","description"),("status","status")]:
        if field in data:
            val = data[field].strip() if isinstance(data[field], str) else data[field]
            if field == "code":
                val = val.upper()
            sets.append(f"{col}=%s")
            args.append(val)

    if not sets:
        return jsonify({"success": True, "class": safe_class(cls)})

    try:
        args.append(cid)
        query(f"UPDATE classes SET {','.join(sets)} WHERE id=%s", args, commit=True)
        updated = query("SELECT * FROM classes WHERE id=%s", (cid,), one=True)
        return jsonify({"success": True, "class": safe_class(updated)})
    except Exception as e:
        return jsonify({"error": f"Failed to update class: {str(e)}"}), 500


@classes_bp.route("/api/classes/<int:cid>", methods=["DELETE"])
@perm_required("classes")
def api_delete_class(cid):
    cls = query("SELECT id FROM classes WHERE id=%s", (cid,), one=True)
    if not cls:
        return jsonify({"error": "Class not found"}), 404
    query("DELETE FROM classes WHERE id=%s", (cid,), commit=True)
    return jsonify({"success": True})


@classes_bp.route("/api/classes/<int:cid>/status", methods=["PATCH"])
@perm_required("classes")
def api_toggle_class_status(cid):
    cls = query("SELECT * FROM classes WHERE id=%s", (cid,), one=True)
    if not cls:
        return jsonify({"error": "Class not found"}), 404
    new_status = "inactive" if cls["status"] == "active" else "active"
    query("UPDATE classes SET status=%s WHERE id=%s", (new_status, cid), commit=True)
    return jsonify({"success": True, "status": new_status})


# ================================================================
# SECTIONS — CRUD
# ================================================================

@classes_bp.route("/api/classes/<int:cid>/sections", methods=["GET"])
@login_required
def api_get_sections(cid):
    cls = query("SELECT id FROM classes WHERE id=%s", (cid,), one=True)
    if not cls:
        return jsonify({"error": "Class not found"}), 404

    rows = query("""
        SELECT s.*,
               (SELECT COUNT(*) FROM students st WHERE st.section_id = s.id) AS student_count
        FROM   sections s
        WHERE  s.class_id = %s
        ORDER BY s.name
    """, (cid,))

    result = []
    for r in rows:
        d = safe_section(r)
        d["studentCount"] = r["student_count"]
        result.append(d)
    return jsonify(result)


@classes_bp.route("/api/classes/<int:cid>/sections", methods=["POST"])
@perm_required("classes")
def api_add_section(cid):
    cls = query("SELECT id FROM classes WHERE id=%s", (cid,), one=True)
    if not cls:
        return jsonify({"error": "Class not found"}), 404

    data = request.get_json(force=True, silent=True) or {}
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"error": "Section name is required"}), 400
    if query("SELECT id FROM sections WHERE class_id=%s AND name=%s", (cid, name), one=True):
        return jsonify({"error": "Section name already exists in this class"}), 409

    try:
        query(
            "INSERT INTO sections (class_id, name, capacity, room) VALUES (%s,%s,%s,%s)",
            (cid, name, data.get("capacity", 40), data.get("room", "")),
            commit=True,
        )
        new = query("SELECT * FROM sections WHERE class_id=%s AND name=%s", (cid, name), one=True)
        return jsonify({"success": True, "section": safe_section(new)}), 201
    except Exception as e:
        return jsonify({"error": f"Failed to create section: {str(e)}"}), 500


@classes_bp.route("/api/sections/<int:sid>", methods=["PUT"])
@perm_required("classes")
def api_update_section(sid):
    sec = query("SELECT * FROM sections WHERE id=%s", (sid,), one=True)
    if not sec:
        return jsonify({"error": "Section not found"}), 404

    data = request.get_json(force=True, silent=True) or {}
    sets, args = [], []

    for field, col in [("name","name"),("capacity","capacity"),("room","room")]:
        if field in data:
            sets.append(f"{col}=%s")
            args.append(data[field])

    if not sets:
        return jsonify({"success": True, "section": safe_section(sec)})

    try:
        args.append(sid)
        query(f"UPDATE sections SET {','.join(sets)} WHERE id=%s", args, commit=True)
        updated = query("SELECT * FROM sections WHERE id=%s", (sid,), one=True)
        return jsonify({"success": True, "section": safe_section(updated)})
    except Exception as e:
        return jsonify({"error": f"Failed to update section: {str(e)}"}), 500


@classes_bp.route("/api/sections/<int:sid>", methods=["DELETE"])
@perm_required("classes")
def api_delete_section(sid):
    sec = query("SELECT id FROM sections WHERE id=%s", (sid,), one=True)
    if not sec:
        return jsonify({"error": "Section not found"}), 404
    query("DELETE FROM sections WHERE id=%s", (sid,), commit=True)
    return jsonify({"success": True})


# ================================================================
# CLASS STUDENTS — CRUD (uses class_students table)
# ================================================================

@classes_bp.route("/api/sections/<int:sid>/students", methods=["GET"])
@login_required
def api_get_class_students(sid):
    sec = query("SELECT id FROM sections WHERE id=%s", (sid,), one=True)
    if not sec:
        return jsonify({"error": "Section not found"}), 404

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "")
    page   = max(1, int(request.args.get("page",  1)))
    limit  = max(1, min(100, int(request.args.get("limit", 20))))
    offset = (page - 1) * limit

    sql  = "SELECT * FROM class_students WHERE section_id=%s"
    args = [sid]
    if search:
        sql  += " AND (LOWER(name) LIKE %s OR roll_no LIKE %s OR LOWER(email) LIKE %s)"
        args += [f"%{search.lower()}%", f"%{search}%", f"%{search.lower()}%"]
    if status:
        sql += " AND status=%s"; args.append(status)

    total = query(f"SELECT COUNT(*) AS cnt FROM ({sql}) t", args, one=True)["cnt"]
    sql  += " ORDER BY roll_no LIMIT %s OFFSET %s"
    args += [limit, offset]
    rows  = query(sql, args)

    return jsonify({
        "students":   [safe_class_student(r) for r in rows],
        "total":      total,
        "page":       page,
        "limit":      limit,
        "totalPages": max(1, (total + limit - 1) // limit),
    })


@classes_bp.route("/api/sections/<int:sid>/students", methods=["POST"])
@perm_required("classes")
def api_add_class_student(sid):
    sec = query("SELECT id FROM sections WHERE id=%s", (sid,), one=True)
    if not sec:
        return jsonify({"error": "Section not found"}), 404

    data    = request.get_json(force=True, silent=True) or {}
    name    = data.get("name", "").strip()
    roll_no = data.get("rollNo", "").strip()

    if not name:
        return jsonify({"error": "Student name is required"}), 400
    if not roll_no:
        return jsonify({"error": "Roll number is required"}), 400
    if query("SELECT id FROM class_students WHERE section_id=%s AND roll_no=%s", (sid, roll_no), one=True):
        return jsonify({"error": "Roll number already exists in this section"}), 409

    try:
        query(
            """INSERT INTO class_students (section_id, name, roll_no, email, phone, status)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (sid, name, roll_no,
             data.get("email", ""), data.get("phone", ""),
             data.get("status", "active")),
            commit=True,
        )
        new = query(
            "SELECT * FROM class_students WHERE section_id=%s AND roll_no=%s",
            (sid, roll_no), one=True
        )
        return jsonify({"success": True, "student": safe_class_student(new)}), 201
    except Exception as e:
        return jsonify({"error": f"Failed to add student: {str(e)}"}), 500


@classes_bp.route("/api/class-students/<int:stid>", methods=["PUT"])
@perm_required("classes")
def api_update_class_student(stid):
    st = query("SELECT * FROM class_students WHERE id=%s", (stid,), one=True)
    if not st:
        return jsonify({"error": "Student not found"}), 404

    data = request.get_json(force=True, silent=True) or {}
    sets, args = [], []

    for field, col in [
        ("name","name"), ("rollNo","roll_no"),
        ("email","email"), ("phone","phone"), ("status","status"),
    ]:
        if field in data:
            sets.append(f"{col}=%s")
            args.append(data[field])

    if not sets:
        return jsonify({"success": True, "student": safe_class_student(st)})

    try:
        args.append(stid)
        query(f"UPDATE class_students SET {','.join(sets)} WHERE id=%s", args, commit=True)
        updated = query("SELECT * FROM class_students WHERE id=%s", (stid,), one=True)
        return jsonify({"success": True, "student": safe_class_student(updated)})
    except Exception as e:
        return jsonify({"error": f"Failed to update student: {str(e)}"}), 500


@classes_bp.route("/api/class-students/<int:stid>", methods=["DELETE"])
@perm_required("classes")
def api_delete_class_student(stid):
    st = query("SELECT * FROM class_students WHERE id=%s", (stid,), one=True)
    if not st:
        return jsonify({"error": "Student not found"}), 404

    section_id = st["section_id"]
    roll_no    = st.get("roll_no") or ""

    # ── FIX: Also unlink the matching real student from students table ────────
    # Academics hierarchy reads students.section_id directly — if we don't
    # clear it, the student keeps appearing in the Academic Module even after
    # being removed from the section here.
    if section_id and roll_no:
        real_stu = query(
            "SELECT id FROM students WHERE section_id=%s AND roll_no=%s",
            (section_id, roll_no), one=True
        )
        if real_stu:
            query(
                "UPDATE students SET section_id=NULL, class_id=NULL WHERE id=%s",
                (real_stu["id"],), commit=True
            )

    query("DELETE FROM class_students WHERE id=%s", (stid,), commit=True)
    return jsonify({"success": True})


# ================================================================
# HIERARCHY & DROPDOWNS
# ================================================================

@classes_bp.route("/api/classes/hierarchy", methods=["GET"])
@login_required
def api_get_hierarchy():
    # FIX: count students from `students` table (section_id FK) NOT class_students
    # class_students can have stale rows; students table is always authoritative
    classes = query("""
        SELECT c.*,
               COUNT(DISTINCT s.id) AS section_count,
               (
                 SELECT COUNT(*)
                 FROM   students st
                 JOIN   sections sec ON sec.id = st.section_id
                 WHERE  sec.class_id = c.id
               ) AS student_count
        FROM   classes c
        LEFT JOIN sections s ON s.class_id = c.id
        GROUP BY c.id
        ORDER BY c.name
    """)

    result = []
    for cls in classes:
        cls_dict = safe_class(cls)
        cls_dict["sectionCount"] = cls["section_count"]
        cls_dict["studentCount"] = cls["student_count"]  # will be recalculated below too

        # FIX: count section students from students table directly
        sections = query("""
            SELECT s.*,
                   (SELECT COUNT(*) FROM students st WHERE st.section_id = s.id) AS student_count
            FROM   sections s
            WHERE  s.class_id = %s
            ORDER BY s.name
        """, (cls["id"],))

        cls_dict["sections"] = []
        for sec in sections:
            sec_dict = safe_section(sec)

            # Pull real students from the `students` table (FK-linked via section_id).
            # Also include any rows from `class_students` that aren't already in `students`.
            real_students = query("""
                SELECT id AS sid, name, roll_no, email, phone, portal AS status
                FROM   students
                WHERE  section_id = %s
                ORDER  BY roll_no
            """, (sec["id"],))

            # Format real students the same shape as safe_class_student
            real_mapped = []
            real_ids_set = set()
            for rs in real_students:
                real_ids_set.add(rs["sid"])
                real_mapped.append({
                    "id":        rs["sid"],
                    "sectionId": sec["id"],
                    "name":      rs["name"],
                    "rollNo":    rs["roll_no"] or "",
                    "email":     rs["email"] or "",
                    "phone":     rs["phone"] or "",
                    "status":    rs["status"] or "active",
                    "createdAt": "",
                    "source":    "students",
                })

            # Include class_students rows ONLY for pure academic-module additions:
            # i.e. students added via the Section UI directly who have NEVER been
            # registered in the students table at all.
            #
            # A class_students row is STALE (skip it) if:
            #   • Its roll_no already appears in real_mapped (from students table), OR
            #   • ANY row exists in students table with that roll_no in ANY section
            #     (means student was registered, possibly then deleted — stale)
            #
            # A class_students row is VALID (include it) if:
            #   • roll_no is NOT in real_mapped, AND
            #   • NO row exists in students table with that roll_no at all
            #     (true pure academic-module-only entry)
            real_rollnos = {s["rollNo"] for s in real_mapped}
            cs_rows = query(
                "SELECT * FROM class_students WHERE section_id=%s ORDER BY roll_no",
                (sec["id"],)
            )
            for cs in cs_rows:
                if cs["roll_no"] in real_rollnos:
                    continue  # already shown from students table
                # Check if ANY student with this roll_no exists in students table
                # (registered student — even if deleted from this section, stale row)
                any_real = query(
                    "SELECT id FROM students WHERE roll_no=%s LIMIT 1",
                    (cs["roll_no"],), one=True
                )
                if any_real:
                    # Stale row — real student exists or existed; skip this ghost
                    continue
                # Pure academic-only entry — safe to show
                cs_dict = safe_class_student(cs)
                cs_dict["source"] = "class_students"
                real_mapped.append(cs_dict)

            sec_dict["students"]     = real_mapped
            sec_dict["studentCount"] = len(real_mapped)
            cls_dict["sections"].append(sec_dict)

        # Recount total students in class from all sources
        cls_dict["studentCount"] = sum(
            len(s["students"]) for s in cls_dict["sections"]
        )

        result.append(cls_dict)

    return jsonify(result)




# ================================================================
# CLEANUP UTILITY — run once to remove stale class_students rows
# DELETE /api/class-students/cleanup
# ================================================================
@classes_bp.route("/api/class-students/cleanup", methods=["POST"])
@perm_required("classes")
def api_cleanup_class_students():
    """
    Remove all class_students rows that have NO matching student in the
    students table (i.e. the student was deleted but the row was left behind).
    Call this once after deploying the fix to clean up existing stale data.
    """
    # Find ALL stale class_students rows:
    # Category A: roll_no exists in students table but student was removed/moved from section
    #   → the sync-row was left behind after student deletion
    # Category B: roll_no doesn't exist in students table at all AND was never a pure
    #   academic-only entry (i.e. the class_students row was created by the sync code
    #   when a student was added, but then the student was deleted and class_students
    #   wasn't cleaned up properly)
    #
    # Simplest safe rule:
    #   STALE = class_students row where the same (section_id, roll_no) combo
    #           does NOT exist in students table WITH that exact section_id
    #           AND the roll_no DOES appear somewhere in students table
    #           (meaning it was a synced student who got deleted or moved)
    #
    # We DELETE all class_students rows where roll_no appears in students table
    # (anywhere) but NOT in students with section_id = cs.section_id.
    # This cleans up deleted students AND moved students in one pass.
    stale_synced = query("""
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

    # Also find rows where the section itself no longer exists (FK might be missing)
    orphan_section = query("""
        SELECT cs.id
        FROM   class_students cs
        WHERE  NOT EXISTS (
            SELECT 1 FROM sections s WHERE s.id = cs.section_id
        )
    """)

    all_ids = list({r["id"] for r in (stale_synced or [])} |
                   {r["id"] for r in (orphan_section or [])})

    if not all_ids:
        return jsonify({"success": True, "removed": 0, "message": "No stale rows found"})

    placeholders = ",".join(["%s"] * len(all_ids))
    query(f"DELETE FROM class_students WHERE id IN ({placeholders})", all_ids, commit=True)
    return jsonify({
        "success": True,
        "removed": len(all_ids),
        "message": f"Removed {len(all_ids)} stale class_students rows"
    })

@classes_bp.route("/api/classes/dropdown", methods=["GET"])
@login_required
def api_classes_dropdown():
    rows = query("SELECT id, name, code FROM classes WHERE status='active' ORDER BY name")
    return jsonify([{"id": r["id"], "name": r["name"], "code": r["code"]} for r in rows])


@classes_bp.route("/api/sections/dropdown", methods=["GET"])
@login_required
def api_sections_dropdown():
    cid = request.args.get("class_id", "")
    if cid:
        rows = query(
            "SELECT s.id, s.name, s.class_id, c.name AS class_name "
            "FROM sections s JOIN classes c ON c.id=s.class_id "
            "WHERE s.class_id=%s ORDER BY s.name",
            (cid,),
        )
    else:
        rows = query(
            "SELECT s.id, s.name, s.class_id, c.name AS class_name "
            "FROM sections s JOIN classes c ON c.id=s.class_id "
            "ORDER BY c.name, s.name"
        )
    return jsonify([
        {"id": r["id"], "name": r["name"],
         "classId": r["class_id"], "className": r["class_name"]}
        for r in rows
    ])