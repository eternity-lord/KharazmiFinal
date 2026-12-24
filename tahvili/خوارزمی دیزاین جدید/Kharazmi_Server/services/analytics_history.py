"""Versioned SQLite row history for accurate, prospective closing balances.

Coverage begins with an atomic baseline. Old accounting edits cannot be inferred.
Triggers capture bulk SQL writes as well as ORM writes, in the writer transaction.
All identifiers and projected columns below are fixed internal schema constants.
"""
import json
from collections import defaultdict

COLUMNS = {
    "courses": "id branch_id teacher_id title code is_deleted",
    "teachers": "id branch_id first_name last_name is_deleted",
    "students": "id first_name last_name is_deleted",
    "enrollments": "id student_id course_id branch_id register_date total_tuition total_paid discount_type discount_value is_deleted",
    "transactions": "id branch_id student_id enrollment_id course_id session_id date amount type target_wallet share_teacher share_institute is_deleted is_reversed original_receipt_amount",
    "session_logs": "id course_id session_code date status is_deleted final_teacher_cost absent_penalty_teacher is_penalty_settled",
    "class_credit_transfers": "id source_enrollment_id destination_enrollment_id amount wallet revoked_at",
}
_CLOCK = "strftime('%Y-%m-%dT%H:%M:%fZ','now')"
_TRIGGERS = {f"analytics_v1_{table}_{action}" for table in COLUMNS for action in ("insert", "update", "delete")}


def _object(alias, source):
    return "json_object(" + ", ".join(f"'{key}', {alias}.{key}" for key in source.split()) + ")"


def install_analytics_history(conn):
    """Called only during guarded startup; reset coverage if triggers were missing."""
    conn.commit()
    conn.exec_driver_sql("BEGIN IMMEDIATE")
    conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS analytics_history_meta (
        id INTEGER PRIMARY KEY CHECK (id = 1), since TEXT NOT NULL)""")
    conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS analytics_row_history (
        seq INTEGER PRIMARY KEY, source TEXT NOT NULL, row_id INTEGER NOT NULL,
        at TEXT NOT NULL, payload TEXT)""")
    conn.exec_driver_sql("""CREATE INDEX IF NOT EXISTS idx_analytics_history_row
        ON analytics_row_history (source, row_id, at DESC, seq DESC)""")
    existing = set(conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'trigger'").scalars())
    marker = conn.exec_driver_sql("SELECT since FROM analytics_history_meta WHERE id = 1").scalar()
    if marker and _TRIGGERS <= existing:
        conn.commit()
        return
    # Previous segments are retained for investigation, but not claimed as covered after a gap.
    since = conn.exec_driver_sql(f"SELECT {_CLOCK}").scalar_one()
    conn.exec_driver_sql("INSERT OR REPLACE INTO analytics_history_meta VALUES (1, ?)", (since,))
    for table, columns in COLUMNS.items():
        conn.exec_driver_sql(f"""INSERT INTO analytics_row_history (source, row_id, at, payload)
            SELECT '{table}', r.id, ?, {_object('r', columns)} FROM {table} AS r""", (since,))
        for action, ref in (("insert", "NEW"), ("update", "NEW"), ("delete", "OLD")):
            trigger = f"analytics_v1_{table}_{action}"
            conn.exec_driver_sql(f"DROP TRIGGER IF EXISTS {trigger}")
            when = ("WHEN " + " OR ".join(f"OLD.{key} IS NOT NEW.{key}" for key in columns.split())) if action == "update" else ""
            payload = "NULL" if action == "delete" else _object(ref, columns)
            tombstone = (f"""INSERT INTO analytics_row_history (source, row_id, at, payload)
                SELECT '{table}', OLD.id, {_CLOCK}, NULL WHERE OLD.id IS NOT NEW.id;""" if action == "update" else "")
            conn.exec_driver_sql(f"""CREATE TRIGGER {trigger} AFTER {action.upper()} ON {table} {when} BEGIN
                {tombstone}
                INSERT INTO analytics_row_history (source, row_id, at, payload)
                VALUES ('{table}', {ref}.id, {_CLOCK}, {payload}); END""")
    conn.commit()


def current_state(conn, sources=COLUMNS):
    return {
        table: {r["id"]: dict(r) for r in conn.exec_driver_sql(f"SELECT {', '.join(COLUMNS[table].split())} FROM {table}").mappings()}
        for table in sources
    }


def closing_state(conn, cutoff: str):
    """Latest committed projection before exclusive UTC cutoff, or unknown.

    A coverage reset invalidates earlier segments. Baseline rows use one shared
    timestamp; rows deleted before that baseline must not leak from an old epoch.
    """
    since = conn.exec_driver_sql("SELECT since FROM analytics_history_meta WHERE id = 1").scalar()
    if not since or cutoff <= since:
        return since, None
    snapshots = defaultdict(dict)
    rows = conn.exec_driver_sql("""SELECT source, row_id, payload FROM (
        SELECT source, row_id, payload,
            row_number() OVER (PARTITION BY source, row_id ORDER BY seq DESC) AS newest
        FROM analytics_row_history WHERE at >= ? AND at < ?
    ) WHERE newest = 1 AND payload IS NOT NULL""", (since, cutoff))
    for table, key, payload in rows:
        snapshots[table][key] = json.loads(payload)
    return since, {table: snapshots[table] for table in COLUMNS}
