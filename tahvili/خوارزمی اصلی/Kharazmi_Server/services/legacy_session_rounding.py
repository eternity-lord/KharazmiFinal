"""Explicit, auditable SQLite repair of historical session charges; never a startup migration."""

import hashlib
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from typing import Any

from financial_calculations import round_session_share
from services.legacy_withdrawal_repair import wallet_delta
from services.sqlite_backup import backup_database
from today_summary import parse_project_date

_TOTALS = ('final_teacher_cost', 'final_institute_share', 'absent_penalty_teacher', 'absent_penalty_institute')


def _rows(db: sqlite3.Connection, query: str, *args: Any) -> list[sqlite3.Row]:
    return db.execute(query, args).fetchall()


def _proof(db: sqlite3.Connection, student_id: int, course_id: int, enrollment_id: int | None, session_date: str):
    """Don't recalculate using today's tariff or guess who covered a charge."""
    student = db.execute('SELECT * FROM students WHERE id=? AND is_deleted=0', (student_id,)).fetchone()
    registrations = _rows(db, 'SELECT * FROM enrollments WHERE student_id=? AND course_id=?', student_id, course_id)
    if (not student or len(registrations) != 1 or registrations[0]['is_deleted'] != 0
            or registrations[0]['withdrawal_session_basis'] not in (None, 'null')
            or enrollment_id not in (None, registrations[0]['id'])):
        return None
    try:
        registered = parse_project_date(registrations[0]['register_date'])
        day = parse_project_date(session_date)
    except (TypeError, ValueError):
        return None
    if registered is None or day is None or registered > day:
        return None
    if db.execute('SELECT 1 FROM class_credit_transfers WHERE student_id=? LIMIT 1', (student_id,)).fetchone():
        return None
    if db.execute('SELECT 1 FROM class_credit_refunds r JOIN transactions t ON t.id=r.receipt_id '
                  'WHERE t.student_id=? LIMIT 1', (student_id,)).fetchone():
        return None
    wallet = [int(student[key] or 0) for key in ('wallet_teacher', 'wallet_institute')]
    computed = [0, 0]
    cash_ids = []
    for row in _rows(db, 'SELECT * FROM transactions WHERE student_id=? AND is_deleted=0 AND is_reversed=0 ORDER BY id',
                     student_id):
        if row['type'] == 'session_charge' and row['amount'] == row['share_teacher'] == row['share_institute'] == 0:
            continue
        if not isinstance(row['amount'], int) or row['original_receipt_amount'] is not None:
            return None
        delta = wallet_delta(row)
        if delta is None or any(not isinstance(amount, int) for amount in delta):
            return None
        computed[0] += delta[0]
        computed[1] += delta[1]
        if row['type'] == 'deposit':
            cash_ids.append([row['id'], row['enrollment_id'], row['course_id'], *delta])
    if computed != wallet or sum(wallet) != (student['wallet_balance'] or 0):
        return None
    return wallet, cash_ids


def preview_session(db: sqlite3.Connection, session_id: int) -> dict:
    charges = _rows(db, "SELECT * FROM transactions WHERE session_id=? AND type='session_charge' "
                   'AND is_deleted=0 AND is_reversed=0 ORDER BY id', session_id)
    if not any((row['share_teacher'] or 0) % 1000 or (row['share_institute'] or 0) % 1000
               for row in charges if isinstance(row['share_teacher'] or 0, int)
               and isinstance(row['share_institute'] or 0, int)):
        return {'session_id': session_id, 'status': 'unchanged'}

    def review(reason: str) -> dict:
        return {'session_id': session_id, 'status': 'manual_review', 'reason': reason}

    session = db.execute('SELECT * FROM session_logs WHERE id=? AND is_deleted=0', (session_id,)).fetchone()
    if not session:
        return review('no_active_session')
    course_id = session['course_id']
    course = db.execute('SELECT teacher_id FROM courses WHERE id=? AND is_deleted=0', (course_id,)).fetchone()
    if not course:
        return review('no_active_class')
    attendance_rows = _rows(db, 'SELECT * FROM attendances WHERE session_id=? AND is_deleted=0', session_id)
    attendance = {row['student_id']: row for row in attendance_rows}
    if len(attendance) != len(attendance_rows):
        return review('ambiguous_attendance')
    # The flags can be incomplete in a restored old DB. Also inspect immutable
    # settlement snapshots, refusing to guess when a historical scope is missing.
    settlement_review = ('teacher_already_settled'
                         if session['is_penalty_settled'] or any(row['is_billed'] for row in attendance_rows) else None)
    for payout in _rows(db, 'SELECT teacher_id, session_ids_json FROM settlements WHERE is_reversed IS NOT 1'):
        try:
            ids = json.loads(payout['session_ids_json'] or 'null')
        except ValueError:
            ids = None
        if not isinstance(ids, list) or any(type(item) is not int for item in ids):
            if payout['teacher_id'] == course['teacher_id']:
                settlement_review = settlement_review or 'unverified_settlement_scope'
        elif session_id in ids:
            settlement_review = 'teacher_already_settled'

    old_totals = [0] * 4
    new_totals = [0] * 4
    student_ids = set()
    changes = []
    wallet_review = False
    for charge in charges:
        sid = charge['student_id']
        fee_t, fee_i = charge['share_teacher'], charge['share_institute']
        record = attendance.get(sid)
        if (sid is None or sid in student_ids or record is None or record['status'] not in ('Present', 'Late', 'Absent')
                or charge['course_id'] not in (None, course_id) or charge['remittance_number'] is not None
                or not isinstance(fee_t, int) or not isinstance(fee_i, int) or min(fee_t, fee_i) < 0
                or charge['amount'] != -(fee_t + fee_i)):
            return review('unverified_session_charge')
        student_ids.add(sid)
        absent = record['status'] == 'Absent'
        teacher_bucket = 2 if absent and not record['fixed_teacher_selected'] else 0
        institute_bucket = 3 if absent else 1
        before = [fee_t, fee_i]
        after = [round_session_share(fee) for fee in before]
        for slot, old, new in zip((teacher_bucket, institute_bucket), before, after, strict=True):
            old_totals[slot] += old
            new_totals[slot] += new
        if before == after:
            continue
        change: dict[str, Any] = {'charge_id': charge['id'], 'student_id': sid, 'before': before, 'after': after}
        changes.append(change)
        if settlement_review:
            continue
        proof = _proof(db, sid, course_id, charge['enrollment_id'], session['date'])
        if proof is None:
            wallet_review = True
            continue
        wallet, cash = proof
        change.update(wallet_before=wallet, cash=cash)

    if old_totals != [session[key] or 0 for key in _TOTALS]:
        return review('session_totals_do_not_match')
    if reason := settlement_review or ('unverified_wallet_or_enrollment' if wallet_review else None):
        return {**review(reason), 'before': old_totals, 'after': new_totals,
                'difference': sum(new_totals) - sum(old_totals)}
    present = sum(row['status'] in ('Present', 'Late') for row in attendance_rows)
    fixed_count = sum(bool(row['fixed_teacher_selected']) for row in attendance_rows if row['status'] == 'Absent')
    penalty_count = sum(row['status'] == 'Absent' and not row['excused'] for row in attendance_rows)
    # Only the old informational per-person field is an average; posted shares
    # and the session total remain the sum of the actual charge rows.
    teacher_unit = new_totals[0] // max(1, present + fixed_count) if present + fixed_count else new_totals[2] // max(1, penalty_count)
    institute_unit = new_totals[1] // present if present else new_totals[3] // max(1, penalty_count)
    return {'session_id': session_id, 'session_code': session['session_code'], 'course_id': course_id,
            'date': session['date'], 'status': 'ready', 'before': old_totals, 'after': new_totals,
            'difference': sum(new_totals) - sum(old_totals), 'cost_per_student': teacher_unit + institute_unit,
            'charges': changes}


def _plan(db: sqlite3.Connection, session_id: int | None) -> dict:
    ids = ([session_id] if session_id is not None else [row[0] for row in db.execute('''
        SELECT DISTINCT session_id FROM transactions
        WHERE type='session_charge' AND is_deleted=0 AND is_reversed=0 AND session_id IS NOT NULL
          AND (share_teacher % 1000 != 0 OR share_institute % 1000 != 0)
        ORDER BY session_id
    ''')])
    items = [preview_session(db, sid) for sid in ids]
    orphaned = db.execute('''SELECT count(*) FROM transactions WHERE type='session_charge' AND session_id IS NULL
        AND is_deleted=0 AND is_reversed=0 AND (share_teacher % 1000 != 0 OR share_institute % 1000 != 0)''').fetchone()[0]
    sessions = [item for item in items if item['status'] != 'unchanged']
    wallets: dict[int, dict[str, Any]] = {}
    for case in sessions:
        if case['status'] != 'ready':
            continue
        for charge in case['charges']:
            sid, before = charge['student_id'], charge['wallet_before']
            wallet = wallets.setdefault(sid, {'student_id': sid, 'before': before, 'after': list(before)})
            for side in (0, 1):
                wallet['after'][side] += charge['before'][side] - charge['after'][side]
    fingerprint = hashlib.sha256(json.dumps([session_id, sessions, orphaned], sort_keys=True).encode()).hexdigest()
    return {'confirmation': fingerprint, 'sessions': sessions, 'wallets': list(wallets.values()),
            'unlinked_charges_for_manual_review': orphaned}


def _post(db: sqlite3.Connection, plan: dict, actor: str) -> int:
    deltas: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for case in plan['sessions']:
        if case['status'] != 'ready':
            continue
        for charge in case['charges']:
            teacher, institute = charge['after']
            old_t, old_i = charge['before']
            # Only charge rows are changed. Receipts, installments and payouts are untouched.
            if db.execute('UPDATE transactions SET amount=?,share_teacher=?,share_institute=?,description=?,is_deleted=? '
                          "WHERE id=? AND type='session_charge' AND is_deleted=0 AND is_reversed=0",
                          (-(teacher + institute), teacher, institute,
                           f'هزینهٔ جلسه پس از گرد کردن (معلم: {teacher}، آموزشگاه: {institute})',
                           int(teacher + institute == 0), charge['charge_id'])).rowcount != 1:
                raise RuntimeError('Charge did not match the reviewed row.')
            delta = deltas[charge['student_id']]
            delta[0] += old_t - teacher
            delta[1] += old_i - institute
        db.execute('UPDATE session_logs SET final_teacher_cost=?,final_institute_share=?,absent_penalty_teacher=?,'
                   'absent_penalty_institute=?,cost_per_student=? WHERE id=?',
                   (*case['after'], case['cost_per_student'], case['session_id']))
        db.execute("INSERT INTO activity_logs(admin_username,action,target_id,details,timestamp) "
                   "VALUES (?,'legacy_session_rounding',?,?,CURRENT_TIMESTAMP)",
                   (actor, case['session_id'], json.dumps(case, sort_keys=True)))
    for sid, (delta_t, delta_i) in deltas.items():
        t, i = db.execute('SELECT COALESCE(wallet_teacher,0),COALESCE(wallet_institute,0) FROM students WHERE id=?',
                          (sid,)).fetchone()
        db.execute('UPDATE students SET wallet_teacher=?,wallet_institute=?,wallet_balance=? WHERE id=?',
                   (t + delta_t, i + delta_i, t + delta_t + i + delta_i, sid))
    return len(deltas)


def run(database: Path, *, session_id: int | None = None, confirmation: str | None = None,
        actor: str = 'local-server-admin') -> dict:
    """Read-only unless a matching current preview is explicitly confirmed."""
    path = database.resolve(strict=True)
    source = path.as_uri()
    mode = 'rw' if confirmation is not None else 'ro'
    with closing(sqlite3.connect(f'{source}?mode={mode}', uri=True, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE' if confirmation is not None else 'BEGIN')
        plan = _plan(db, session_id)
        if confirmation is None:
            return plan
        if plan['confirmation'] != confirmation:
            raise ValueError('The preview changed. Preview again; no changes were saved.')
        if not any(case['status'] == 'ready' for case in plan['sessions']):
            return {**plan, 'students_updated': 0, 'backup': None}
        with closing(sqlite3.connect(f'{source}?mode=ro', uri=True, timeout=5)) as reader:
            backup = backup_database(reader, path)
        updated = _post(db, plan, actor)
        if [tuple(row) for row in db.execute('PRAGMA quick_check')] != [('ok',)]:
            raise RuntimeError('Integrity check failed; the repair was rolled back.')
        return {**plan, 'students_updated': updated, 'backup': backup.name}
