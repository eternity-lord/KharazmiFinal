"""Versioned legacy schema migrations; data changes are inside the startup guard."""
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.engine import Connection

# Historical definitions, with their original defaults and one-time backfills.
# Order is immutable after release: version numbers are assigned in this order.
COLUMN_PATCHES = [('enrollments', 'is_deleted', 'BOOLEAN NOT NULL DEFAULT FALSE', None),
 ('installments', 'is_deleted', 'BOOLEAN NOT NULL DEFAULT FALSE', None),
 ('session_logs', 'is_deleted', 'BOOLEAN NOT NULL DEFAULT FALSE', None),
 ('users', 'branch_id', 'INTEGER', 'UPDATE users SET branch_id = 1 WHERE branch_id IS NULL;'),
 ('teachers', 'branch_id', 'INTEGER', 'UPDATE teachers SET branch_id = 1 WHERE branch_id IS NULL;'),
 ('students', 'branch_id', 'INTEGER', 'UPDATE students SET branch_id = 1 WHERE branch_id IS NULL;'),
 ('courses', 'branch_id', 'INTEGER', 'UPDATE courses SET branch_id = 1 WHERE branch_id IS NULL;'),
 ('enrollments', 'branch_id', 'INTEGER', 'UPDATE enrollments SET branch_id = 1 WHERE branch_id IS NULL;'),
 ('transactions', 'branch_id', 'INTEGER', 'UPDATE transactions SET branch_id = 1 WHERE branch_id IS NULL;'),
 ('rooms', 'branch_id', 'INTEGER', 'UPDATE rooms SET branch_id = 1 WHERE branch_id IS NULL;'),
 ('students',
  'is_suspended',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE students SET is_suspended = FALSE WHERE is_suspended IS NULL;'),
 ('courses',
  'is_suspended',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE courses SET is_suspended = FALSE WHERE is_suspended IS NULL;'),
 ('courses', 'is_deleted', 'BOOLEAN DEFAULT FALSE', 'UPDATE courses SET is_deleted = FALSE WHERE is_deleted IS NULL;'),
 ('teachers',
  'is_deleted',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE teachers SET is_deleted = FALSE WHERE is_deleted IS NULL;'),
 ('students',
  'is_deleted',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE students SET is_deleted = FALSE WHERE is_deleted IS NULL;'),
 ('students', 'user_id', 'INTEGER', None),
 ('students', 'parent_user_id', 'INTEGER', None),
 ('courses',
  'class_type',
  "VARCHAR DEFAULT 'خصوصی'",
  "UPDATE courses SET class_type = 'خصوصی' WHERE class_type IS NULL;"),
 ('courses',
  'rule_prepay_institute',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE courses SET rule_prepay_institute = FALSE WHERE rule_prepay_institute IS NULL;'),
 ('courses',
  'rule_prepay_teacher',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE courses SET rule_prepay_teacher = FALSE WHERE rule_prepay_teacher IS NULL;'),
 ('courses',
  'rule_calc_absent',
  'BOOLEAN DEFAULT TRUE',
  'UPDATE courses SET rule_calc_absent = TRUE WHERE rule_calc_absent IS NULL;'),
 ('courses',
  'is_admin_approved',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE courses SET is_admin_approved = FALSE WHERE is_admin_approved IS NULL;'),
 ('courses', 'is_paused', 'BOOLEAN DEFAULT FALSE', 'UPDATE courses SET is_paused = FALSE WHERE is_paused IS NULL;'),
 ('courses', 'capacity', 'INTEGER', None),
 ('courses', 'rejection_reason', 'TEXT', None),
 ('courses', 'pending_since', 'TIMESTAMP', None),
 ('settlements', 'session_ids_json', 'TEXT', None),
 ('settlements', 'payout_transaction_id', 'INTEGER', None),
 ('settlements',
  'is_reversed',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE settlements SET is_reversed = FALSE WHERE is_reversed IS NULL;'),
 ('settlements', 'reversal_reason', 'TEXT', None),
 ('settlements', 'reversed_at', 'TIMESTAMP', None),
 ('transactions', 'settlement_id', 'INTEGER', None),
 ('courses',
  'bg_color',
  "VARCHAR DEFAULT '#FFFFFF'",
  "UPDATE courses SET bg_color = '#FFFFFF' WHERE bg_color IS NULL;"),
 ('courses',
  'teacher_session_price',
  'BIGINT DEFAULT 0',
  'UPDATE courses SET teacher_session_price = 0 WHERE teacher_session_price IS NULL;'),
 ('transactions', 'type', 'VARCHAR', None),
 ('transactions',
  'share_teacher',
  'BIGINT DEFAULT 0',
  'UPDATE transactions SET share_teacher = 0 WHERE share_teacher IS NULL;'),
 ('transactions',
  'share_institute',
  'BIGINT DEFAULT 0',
  'UPDATE transactions SET share_institute = 0 WHERE share_institute IS NULL;'),
 ('transactions', 'target_wallet', 'VARCHAR', None),
 ('transactions',
  'is_deleted',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE transactions SET is_deleted = FALSE WHERE is_deleted IS NULL;'),
 ('transactions',
  'is_reversed',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE transactions SET is_reversed = FALSE WHERE is_reversed IS NULL;'),
 ('attendances',
  'is_billed',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE attendances SET is_billed = FALSE WHERE is_billed IS NULL;'),
 ('attendances', 'excused', 'BOOLEAN DEFAULT FALSE', 'UPDATE attendances SET excused = FALSE WHERE excused IS NULL;'),
 ('attendances',
  'is_deleted',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE attendances SET is_deleted = FALSE WHERE is_deleted IS NULL;'),
 ('teachers',
  'wallet_balance',
  'BIGINT DEFAULT 0',
  'UPDATE teachers SET wallet_balance = 0 WHERE wallet_balance IS NULL;'),
 ('students', 'version', 'INTEGER DEFAULT 1', 'UPDATE students SET version = 1 WHERE version IS NULL;'),
 ('teachers', 'version', 'INTEGER DEFAULT 1', 'UPDATE teachers SET version = 1 WHERE version IS NULL;'),
 ('teachers', 'teacher_code', 'INTEGER', None),
 ('students', 'student_code', 'INTEGER', None),
 ('session_logs', 'session_code', 'INTEGER', None),
 ('transactions', 'remittance_number', 'INTEGER', None),
 ('transactions', 'idempotency_key', 'VARCHAR', None),
 ('transactions', 'session_id', 'INTEGER', None),
 ('transactions', 'sessions_covered', 'INTEGER', None),
 ('institute_settings', 'footer_text', "VARCHAR DEFAULT 'با تشکر'", None),
 ('institute_settings', 'card_number', "VARCHAR DEFAULT '۶۰۳۷۹۹۷۹۷۹۷۹۷۹۷۹'", None),
 ('institute_settings', 'manager_mobile_1', "VARCHAR DEFAULT '09121112222'", None),
 ('institute_settings', 'manager_mobile_2', "VARCHAR DEFAULT '09123334444'", None),
 ('institute_settings', 'card_number_1', "VARCHAR DEFAULT '۶۰۳۷۹۹۷۹۷۹۷۹۷۹۷۹'", None),
 ('institute_settings', 'card_holder_1', "VARCHAR DEFAULT 'خانم لطفی'", None),
 ('institute_settings', 'card_number_2', "VARCHAR DEFAULT '۵۸۹۲۱۰۱۰۱۰۱۰۱۰۱۰'", None),
 ('institute_settings', 'card_holder_2', "VARCHAR DEFAULT 'آقای علوی'", None),
 ('institute_settings', 'teachers_active', 'BOOLEAN DEFAULT TRUE', None),
 ('courses', 'room_id', 'INTEGER', None),
 ('institute_settings', 'live_session_max_minutes', 'INTEGER DEFAULT 180', None),
 ('institute_settings',
  'teacher_settlement_alert_days',
  'INTEGER DEFAULT 30',
  'UPDATE institute_settings SET teacher_settlement_alert_days = 30 WHERE teacher_settlement_alert_days IS NULL;'),
 ('crm_leads', 'branch_id', 'INTEGER DEFAULT 1', 'UPDATE crm_leads SET branch_id = 1 WHERE branch_id IS NULL;'),
 ('crm_leads', 'converted_at', 'TIMESTAMP', None),
 ('crm_leads',
  'converted_student_id',
  'INTEGER',
  'UPDATE crm_leads SET converted_student_id = (SELECT students.id FROM students WHERE students.student_mobile = '
  "crm_leads.mobile LIMIT 1) WHERE status = 'REGISTERED' AND converted_student_id IS NULL;"),
 ('session_logs', 'start_time', 'VARCHAR', None),
 ('session_logs', 'end_time', 'VARCHAR', None),
 ('session_logs',
  'absent_penalty_teacher',
  'BIGINT DEFAULT 0',
  'UPDATE session_logs SET absent_penalty_teacher = 0 WHERE absent_penalty_teacher IS NULL;'),
 ('session_logs',
  'absent_penalty_institute',
  'BIGINT DEFAULT 0',
  'UPDATE session_logs SET absent_penalty_institute = 0 WHERE absent_penalty_institute IS NULL;'),
 ('installments',
  'paid_amount',
  'BIGINT DEFAULT 0',
  'UPDATE installments SET paid_amount = CASE WHEN is_paid THEN amount ELSE 0 END WHERE paid_amount IS NULL;'),
 ('session_logs',
  'is_penalty_settled',
  'BOOLEAN DEFAULT FALSE',
  'UPDATE session_logs SET is_penalty_settled = CASE WHEN id IN (SELECT DISTINCT session_id FROM attendances WHERE '
  "is_billed = TRUE AND status IN ('Present', 'Late')) THEN TRUE ELSE FALSE END WHERE is_penalty_settled IS NULL;"),
 ('payments', 'gateway', 'VARCHAR', None),
 ('payments', 'claimed_at', 'TIMESTAMP', None)]


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[Connection], int]


def _columns(conn: Connection, table: str) -> set[str]:
    return {row[1] for row in conn.exec_driver_sql(f'PRAGMA table_info("{table}")')}


def _role_patch(conn: Connection) -> int:
    if 'sub_role' in _columns(conn, 'users'):
        return 0
    conn.exec_driver_sql('ALTER TABLE users ADD COLUMN sub_role VARCHAR')
    result = conn.exec_driver_sql(
        "UPDATE users SET sub_role = CASE "
        "WHEN role IN ('teacher', 'student', 'parent', 'secretary') THEN role "
        "WHEN username LIKE 'teacher:%' THEN 'teacher' "
        "WHEN username LIKE 'student:%' THEN 'student' "
        "WHEN username LIKE 'parent:%' THEN 'parent' ELSE 'admin' END "
        "WHERE sub_role IS NULL OR TRIM(sub_role) = ''"
    )
    return max(result.rowcount, 0) + 1


def _column_patch(table: str, column: str, sql_type: str, update_sql: str | None) -> Callable[[Connection], int]:
    def run(conn: Connection) -> int:
        if column in _columns(conn, table):
            return 0
        # Legacy branch backfills assume branch 1. Do not invent an orphaned
        # assignment when an existing database has no such branch.
        if column == 'branch_id' and update_sql:
            has_rows = conn.exec_driver_sql(f'SELECT EXISTS(SELECT 1 FROM "{table}")').scalar_one()
            has_default = conn.exec_driver_sql('SELECT EXISTS(SELECT 1 FROM branches WHERE id=1)').scalar_one()
            if has_rows and not has_default:
                print('Migration blocked: legacy default branch is missing', flush=True)
                raise RuntimeError('Legacy branch backfill requires a default branch')
        conn.exec_driver_sql(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {sql_type}')
        changed = 1
        if update_sql:
            if table == 'transactions' and 'idempotency_key' in _columns(conn, table):
                update_sql_safe = update_sql.rstrip(';') + " AND (idempotency_key IS NULL OR TRIM(idempotency_key) = '' OR idempotency_key NOT IN (SELECT idempotency_key FROM transactions WHERE idempotency_key IS NOT NULL AND TRIM(idempotency_key) <> '' GROUP BY idempotency_key HAVING COUNT(*) > 1))"
            else:
                update_sql_safe = update_sql
            changed += max(conn.exec_driver_sql(update_sql_safe).rowcount, 0)
        return changed
    return run


def _index_patch(statements: tuple[str, ...]) -> Callable[[Connection], int]:
    def run(conn: Connection) -> int:
        for statement in statements:
            conn.exec_driver_sql(statement)
        return len(statements)
    return run


def _next_number(conn: Connection, name: str, initial: int) -> int:
    row = conn.exec_driver_sql('SELECT current_value FROM sequence_counters WHERE name=?', (name,)).first()
    if row is None:
        conn.exec_driver_sql('INSERT INTO sequence_counters (name,current_value) VALUES (?,?)', (name, initial))
        return initial
    value = row[0] + 1
    conn.exec_driver_sql('UPDATE sequence_counters SET current_value=? WHERE name=?', (value, name))
    return value


def _number_patch(table: str, column: str, sequence: str, initial: int, condition: str) -> Callable[[Connection], int]:
    def run(conn: Connection) -> int:
        rows = conn.exec_driver_sql(f'SELECT id FROM "{table}" WHERE {condition} ORDER BY id').fetchall()
        for row in rows:
            value: int | str = _next_number(conn, sequence, initial)
            if table == 'courses':
                value = str(value)
            conn.exec_driver_sql(f'UPDATE "{table}" SET "{column}"=? WHERE id=?', (value, row[0]))
        return len(rows)
    return run


def _number_remittances(conn: Connection) -> int:
    ambiguous = "(target_wallet IS NULL OR target_wallet NOT IN ('teacher','institute') OR (idempotency_key IS NOT NULL AND TRIM(idempotency_key) <> '' AND idempotency_key IN (SELECT idempotency_key FROM transactions WHERE idempotency_key IS NOT NULL AND TRIM(idempotency_key) <> '' GROUP BY idempotency_key HAVING COUNT(*) > 1)))"
    skipped = conn.exec_driver_sql(f"SELECT COUNT(*) FROM transactions WHERE remittance_number IS NULL AND type='deposit' AND {ambiguous}").scalar_one()
    print(f"Skipped ambiguous rows: {skipped}")
    rows = conn.exec_driver_sql(f"SELECT id,target_wallet FROM transactions WHERE remittance_number IS NULL AND type='deposit' AND NOT {ambiguous} ORDER BY id").fetchall()
    for row in rows:
        name = 'remittance_teacher' if row[1] == 'teacher' else 'remittance_institute'
        value = _next_number(conn, name, 100001)
        conn.exec_driver_sql('UPDATE transactions SET remittance_number=? WHERE id=?', (value, row[0]))
    return len(rows)


def _create_payment_operation_tables(conn: Connection) -> int:
    from models import PaymentOperation, PaymentOperationReceipt
    PaymentOperation.__table__.create(bind=conn, checkfirst=True)
    PaymentOperationReceipt.__table__.create(bind=conn, checkfirst=True)
    return 2


def _add_teacher_rate_history(conn: Connection) -> int:
    return sum(_column_patch(table, name, 'TEXT', None)(conn) for table, name in (
        ('courses', 'teacher_rate_history'),
        ('session_logs', 'teacher_rate_snapshot'),
        ('live_sessions', 'teacher_rate_snapshot'),
    ))


def _build_migrations() -> list[Migration]:
    items: list[tuple[str, Callable[[Connection], int]]] = [('users_sub_role', _role_patch)]
    special = [
        ('students', 'profile_image', 'VARCHAR', None),
        ('enrollments', 'discount_type', "VARCHAR DEFAULT 'none'", "UPDATE enrollments SET discount_type = 'none' WHERE discount_type IS NULL"),
        ('enrollments', 'discount_value', 'BIGINT DEFAULT 0', 'UPDATE enrollments SET discount_value = 0 WHERE discount_value IS NULL'),
    ]
    for table, column, sql_type, update in special + COLUMN_PATCHES:
        items.append((f'column_{table}_{column}', _column_patch(table, column, sql_type, update)))
    indexes = [
        ('session_course_date', ('CREATE UNIQUE INDEX IF NOT EXISTS uq_session_course_date_active ON session_logs (course_id, date) WHERE is_deleted = FALSE',)),
        ('attendance_session_student', ('CREATE UNIQUE INDEX IF NOT EXISTS uq_attendance_session_student ON attendances (session_id, student_id)',)),
        ('transaction_student_date', ('CREATE INDEX IF NOT EXISTS ix_transactions_student_date ON transactions (student_id, date)',)),
        ('teacher_code', ('CREATE UNIQUE INDEX IF NOT EXISTS uq_teachers_teacher_code ON teachers (teacher_code)',)),
        ('student_code', ('CREATE UNIQUE INDEX IF NOT EXISTS uq_students_student_code ON students (student_code)',)),
        ('session_code', ('CREATE UNIQUE INDEX IF NOT EXISTS uq_session_logs_session_code ON session_logs (session_code)',)),
        ('transaction_idempotency', ('CREATE INDEX IF NOT EXISTS ix_transactions_idempotency_key ON transactions (idempotency_key)',)),
    ]
    for name, sql in indexes:
        items.append((f'index_{name}', _index_patch(sql)))
    sequences = [
        ('teachers', 'teacher_code', 'teacher', 101, 'teacher_code IS NULL'),
        ('students', 'student_code', 'student', 100001, 'student_code IS NULL'),
        ('courses', 'code', 'class', 100001, "code IS NULL OR code = ''"),
        ('session_logs', 'session_code', 'session', 100001, 'session_code IS NULL'),
    ]
    for table, column, sequence, initial, condition in sequences:
        items.append((f'number_{table}_{column}', _number_patch(table, column, sequence, initial, condition)))
    items.append(('number_remittances', _number_remittances))
    items.append(('payment_operation_tables', _create_payment_operation_tables))
    items.append(('column_courses_teacher_session_total', _column_patch('courses', 'teacher_session_total', 'BIGINT', None)))
    items.append(('column_attendances_fixed_teacher_selected', _column_patch('attendances', 'fixed_teacher_selected', 'BOOLEAN', None)))
    items.append(('teacher_rate_history_and_snapshots', _add_teacher_rate_history))
    items.append(('column_transactions_receipt_class_snapshot', _column_patch('transactions', 'receipt_class_snapshot', 'JSON', None)))
    items.append(('column_enrollments_withdrawal_session_basis', _column_patch('enrollments', 'withdrawal_session_basis', 'JSON', None)))
    items.append(('column_transactions_original_receipt_amount', _column_patch('transactions', 'original_receipt_amount', 'BIGINT', None)))
    items.append(("column_students_archive_identity_removed", _column_patch(
        "students", "archive_identity_removed", "BOOLEAN NOT NULL DEFAULT FALSE", None)))
    for name, sql_type in (('manager_contact_name', 'VARCHAR(120)'), ('manager_contact_phone', 'VARCHAR(40)')):
        items.append((f'column_institute_settings_{name}', _column_patch('institute_settings', name, sql_type, None)))
    items.append(("column_enrollments_is_suspended", _column_patch(
        "enrollments", "is_suspended", "BOOLEAN NOT NULL DEFAULT FALSE", None)))
    from services.class_gender import backfill_class_gender

    items.append(("backfill_class_gender_from_enrollment", backfill_class_gender))
    return [Migration(i, name, run) for i, (name, run) in enumerate(items, start=1)]


MIGRATIONS = _build_migrations()


def run_legacy_migrations(conn: Connection) -> list[tuple[int, str, int]]:
    """Inspect real schema and apply each missing/necessary numbered operation once."""
    legacy_index = conn.exec_driver_sql("SELECT count(*) FROM sqlite_master WHERE type='index' AND name='uq_transactions_idempotency_key'").scalar_one()
    if legacy_index:
        print(f'Startup warning legacy_unique_payment_index={legacy_index}')
    exists = conn.exec_driver_sql("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='schema_version'").scalar_one()
    recorded = conn.exec_driver_sql('SELECT version,name FROM schema_version ORDER BY version').all() if exists else []
    expected = [(m.version, m.name) for m in MIGRATIONS[:len(recorded)]]
    if [tuple(row) for row in recorded] != expected:
        raise RuntimeError('Incompatible schema migration history')
    ambiguous_groups = 0
    if 'idempotency_key' in _columns(conn, 'transactions'):
        operation_table = conn.exec_driver_sql("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='payment_operations'").scalar_one()
        legacy_only = "AND idempotency_key NOT IN (SELECT operation_key FROM payment_operations)" if operation_table else ""
        ambiguous_groups = conn.exec_driver_sql(f"SELECT COUNT(*) FROM (SELECT idempotency_key FROM transactions WHERE idempotency_key IS NOT NULL AND TRIM(idempotency_key) <> '' {legacy_only} GROUP BY idempotency_key HAVING COUNT(*) > 1)").scalar_one()
    print(f'Startup legacy_ambiguous_payment_groups={ambiguous_groups}')
    if not exists:
        conn.exec_driver_sql('CREATE TABLE schema_version (version INTEGER PRIMARY KEY, name TEXT NOT NULL)')
    applied = []
    for migration in MIGRATIONS[len(recorded):]:
        count = migration.apply(conn)
        conn.exec_driver_sql('INSERT INTO schema_version(version,name) VALUES (?,?)', (migration.version, migration.name))
        applied.append((migration.version, migration.name, count))
    conn.commit()
    return applied
