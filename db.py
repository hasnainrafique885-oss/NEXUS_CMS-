"""
db.py  —  MySQL connection helper for NEXus CMS
Uses PyMySQL (pure Python, no system libs needed).
Install: pip install pymysql
"""

import os
import pymysql
import pymysql.cursors

# ──────────────────────────────────────────────────────────────
#  🔧  Config comes from environment variables.
#      Locally, these fall back to safe defaults below.
#      In production (Render/Railway/etc.) set these in the
#      host's "Environment Variables" / "Variables" dashboard.
# ──────────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":        os.environ.get("DB_HOST", "localhost"),
    "port":        int(os.environ.get("DB_PORT", 3306)),
    "user":        os.environ.get("DB_USER", "root"),
    "password":    os.environ.get("DB_PASSWORD", "123456"),
    "database":    os.environ.get("DB_NAME", "nexus_cms"),
    "cursorclass": pymysql.cursors.DictCursor,
    "charset":     "utf8mb4",
    "autocommit":  False,
}


def get_db():
    """Return a new MySQL connection."""
    return pymysql.connect(**DB_CONFIG)


def query(sql, args=None, one=False, commit=False):
    """
    Run a SQL query and return results.

    query("SELECT * FROM students")                         -> list of dicts
    query("SELECT * FROM students WHERE id=%s", ('S001',), one=True) -> single dict or None
    query("INSERT INTO ...", (...,), commit=True)           -> lastrowid
    """
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args or ())
            if commit:
                conn.commit()
                return cur.lastrowid
            if one:
                return cur.fetchone()
            return cur.fetchall()
    except Exception as e:
        if commit:
            try:
                conn.rollback()
            except Exception:
                pass
        print(f"[DB ERROR] SQL: {sql} | Args: {args} | Error: {e}")
        raise
    finally:
        conn.close()


# ================================================================
# MIGRATION HELPERS — MySQL 5.x / 8.x compatible
# ================================================================

def column_exists(table: str, column: str) -> bool:
    """
    Check if a column exists in a table using INFORMATION_SCHEMA.
    Works on ALL MySQL versions (no IF NOT EXISTS syntax needed).
    """
    try:
        row = query(
            """SELECT COUNT(*) AS cnt
               FROM INFORMATION_SCHEMA.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE()
                 AND TABLE_NAME   = %s
                 AND COLUMN_NAME  = %s""",
            (table, column),
            one=True,
        )
        return (row or {}).get("cnt", 0) > 0
    except Exception:
        return False


def enum_has_value(table: str, column: str, value: str) -> bool:
    """
    Check if an ENUM column already contains a specific value.
    Uses INFORMATION_SCHEMA.COLUMNS — works on all MySQL versions.
    """
    try:
        row = query(
            """SELECT COLUMN_TYPE
               FROM INFORMATION_SCHEMA.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE()
                 AND TABLE_NAME   = %s
                 AND COLUMN_NAME  = %s""",
            (table, column),
            one=True,
        )
        if not row:
            return False
        return f"'{value}'" in (row.get("COLUMN_TYPE") or "")
    except Exception:
        return False


def add_column_safe(table: str, column: str, definition: str, after: str = None) -> bool:
    """
    Add a column to a table ONLY if it doesn't already exist.
    Compatible with MySQL 5.x and 8.x (no IF NOT EXISTS syntax).

    Args:
        table:      Table name
        column:     Column name to add
        definition: SQL type + constraints e.g. "INT DEFAULT 100"
        after:      Optional — column name to insert after (AFTER clause)

    Returns:
        True  — column was added
        False — column already existed (skipped)
    """
    if column_exists(table, column):
        return False  # Already exists — skip silently

    after_clause = f" AFTER `{after}`" if after else ""
    sql = f"ALTER TABLE `{table}` ADD COLUMN `{column}` {definition}{after_clause}"
    try:
        query(sql, commit=True)
        return True
    except Exception as e:
        print(f"[migration] FAILED adding {table}.{column}: {e}")
        return False


def run_migrations(migrations: list, label: str = ""):
    """
    Execute a list of migration specs cleanly.
    Each spec is a dict:
        {"table": "...", "column": "...", "definition": "...", "after": "..."}
    OR for ENUM modifications:
        {"type": "enum_modify", "table": "...", "column": "...", "new_type": "ENUM(...) DEFAULT '...'"}

    Prints a clean summary — no repeated DB ERROR spam.
    """
    prefix = f"[migration:{label}]" if label else "[migration]"
    added = 0
    skipped = 0
    failed = 0

    for spec in migrations:
        if spec.get("type") == "enum_modify":
            # ENUM column modification — check if already has all needed values
            table  = spec["table"]
            column = spec["column"]
            check_val = spec.get("check_value")  # value to check before modifying
            if check_val and enum_has_value(table, column, check_val):
                skipped += 1
                continue
            try:
                query(
                    f"ALTER TABLE `{table}` MODIFY COLUMN `{column}` {spec['new_type']}",
                    commit=True
                )
                added += 1
            except Exception as e:
                failed += 1
                print(f"{prefix} ENUM modify failed on {table}.{column}: {e}")
        else:
            result = add_column_safe(
                table      = spec["table"],
                column     = spec["column"],
                definition = spec["definition"],
                after      = spec.get("after"),
            )
            if result:
                added += 1
            else:
                skipped += 1

    if added or failed:
        status = f"{added} added"
        if skipped: status += f", {skipped} already existed"
        if failed:  status += f", {failed} FAILED"
        print(f"{prefix} Done — {status}")
    # If everything was already applied — silent (no spam)