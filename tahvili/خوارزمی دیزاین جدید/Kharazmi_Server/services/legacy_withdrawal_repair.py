"""Conservative reconstruction of fully covered historical attendance costs."""
import json

from today_summary import parse_project_date


def wallet_delta(row):
    amount = row['amount']
    if row['type'] == 'session_charge':
        teacher, institute = row['share_teacher'] or 0, row['share_institute'] or 0
        if teacher >= 0 and institute >= 0 and amount == -(teacher + institute) and amount < 0:
            return -teacher, -institute
    if row['type'] == 'deposit' and amount > 0:
        if row['target_wallet'] == 'teacher':
            return amount, 0
        if row['target_wallet'] == 'institute':
            return 0, amount
        if row['target_wallet'] == 'both':
            teacher, institute = row['share_teacher'] or 0, row['share_institute'] or 0
            if min(teacher, institute) >= 0 and teacher + institute == amount:
                return teacher, institute
    return None


def plan_repair(db, old):
    """Return a plan only when both the attendance and the cash reconcile unambiguously."""
    eid, sid, cid = old['id'], old['student_id'], old['course_id']
    registrations = db.execute('SELECT * FROM enrollments WHERE student_id=? AND course_id=?', (sid, cid)).fetchall()
    new = [row for row in registrations if not row['is_deleted']]
    if len(registrations) != 2 or len(new) != 1 or old['total_tuition'] or old['withdrawal_session_basis']:
        return None
    start, cutoff = map(parse_project_date, (old['register_date'], new[0]['register_date']))
    if not start or not cutoff or start >= cutoff:
        return None

    student = db.execute('SELECT * FROM students WHERE id=?', (sid,)).fetchone()
    if not student or student['is_deleted']:
        return None
    wallets = tuple(student[key] or 0 for key in ('wallet_teacher', 'wallet_institute'))
    rows = db.execute('SELECT * FROM transactions WHERE student_id=?', (sid,)).fetchall()
    live = [row for row in rows if not row['is_deleted'] and not row['is_reversed']]
    deltas = [wallet_delta(row) for row in live]
    if any(delta is None for delta in deltas) or tuple(map(sum, zip(*deltas, strict=True))) != wallets:
        return None  # Other cash operations or an unexplained opening balance: manual review.
    if any(row['original_receipt_amount'] is not None for row in rows):
        return None
    if db.execute('SELECT 1 FROM class_credit_transfers WHERE student_id=? LIMIT 1', (sid,)).fetchone():
        return None
    if db.execute('SELECT 1 FROM class_credit_refunds r JOIN transactions t ON t.id=r.receipt_id '
                  'WHERE t.student_id=? LIMIT 1', (sid,)).fetchone():
        return None
    paid = [wallet_delta(row) for row in live if row['enrollment_id'] == eid]
    if not paid or any(delta is None or min(delta) < 0 for delta in paid):
        return None
    for receipt in live:
        if receipt['enrollment_id'] != eid:
            continue
        day = parse_project_date(receipt['date'])
        if not day or not start <= day < cutoff or receipt['course_id'] not in (None, cid):
            return None
    # Any explicit class-wide forgiveness makes automatic reconstruction unsafe.
    if db.execute("SELECT 1 FROM class_deletion_requests WHERE course_id=? AND status='approved' "
                  "AND forgive_session_charges=1 LIMIT 1", (cid,)).fetchone():
        return None
    received = tuple(map(sum, zip(*paid, strict=True)))
    if sum(received) != old['total_paid']:
        return None

    settlements = {}
    for row in db.execute('SELECT * FROM settlements WHERE is_reversed=0'):
        try:
            session_ids = json.loads(row['session_ids_json'] or 'null')
        except ValueError:
            continue
        if isinstance(session_ids, list):
            for item in session_ids:
                if type(item) is int:
                    settlements.setdefault((row['teacher_id'], item), []).append(row['id'])
    fees = []
    charged_sessions = set()
    for session in db.execute('SELECT s.*, c.teacher_id FROM session_logs s JOIN courses c ON c.id=s.course_id '
                              'WHERE s.course_id=? AND s.is_deleted=0', (cid,)):
        session_day = parse_project_date(session['date'])
        if session_day is None:
            return None
        if not start <= session_day < cutoff:
            continue
        session_id = session['id']
        attendance = db.execute('SELECT * FROM attendances WHERE student_id=? AND session_id=? AND is_deleted=0',
                                (sid, session_id)).fetchall()
        if not attendance:
            continue
        charges = [row for row in rows if row['session_id'] == session_id and row['type'] == 'session_charge']
        settled = settlements.get((session['teacher_id'], session_id), [])
        if (len(attendance) != 1 or attendance[0]['status'] not in ('Present', 'Late')
                or not attendance[0]['is_billed'] or len(settled) != 1 or len(charges) != 1):
            return None
        fee = charges[0]
        if (not fee['is_deleted'] or fee['is_reversed'] or fee['course_id'] != cid
                or fee['enrollment_id'] not in (None, eid) or parse_project_date(fee['date']) != session_day):
            return None
        delta = wallet_delta(fee)
        if delta is None:
            return None
        fees.append((fee['id'], delta, settled[0]))
        charged_sessions.add(session_id)
    if not fees or any(row['type'] == 'session_charge' and row['enrollment_id'] == eid
                       and row['session_id'] not in charged_sessions for row in live):
        return None
    total = tuple(-sum(fee[1][i] for fee in fees) for i in range(2))
    if total != received:
        return None  # Not a fully documented and fully covered case.
    return {'student_id': sid, 'enrollment_id': eid, 'transaction_ids': sorted(fee[0] for fee in fees),
            'settlement_ids': sorted({fee[2] for fee in fees}), 'covered': list(total), 'wallet_before': list(wallets),
            'wallet_after': [wallets[i] - total[i] for i in range(2)]}


def apply_repair(db, plan, actor_name: str = "maintenance"):
    """Called only after planning under the same SQLite writer lock."""
    eid, sid = plan['enrollment_id'], plan['student_id']
    teacher, institute = plan['covered']
    updated = db.executemany('UPDATE transactions SET enrollment_id=?, is_deleted=0 WHERE id=? AND is_deleted=1',
                             [(eid, txid) for txid in plan['transaction_ids']]).rowcount
    if updated != len(plan['transaction_ids']):
        raise RuntimeError('Fee rows changed; no repair committed')
    basis = json.dumps({'teacher': teacher, 'institute': institute, 'retained_teacher': teacher, 'retained_institute': institute})
    db.execute('UPDATE enrollments SET withdrawal_session_basis=? WHERE id=?', (basis, eid))
    new_t, new_i = plan['wallet_after']
    db.execute('UPDATE students SET wallet_teacher=?,wallet_institute=?,wallet_balance=? WHERE id=?',
               (new_t, new_i, new_t + new_i, sid))
    db.execute("INSERT INTO activity_logs(admin_username,action,target_id,details,timestamp) "
               "VALUES (?,'repair_legacy_withdrawal',?,?,CURRENT_TIMESTAMP)",
               (actor_name, sid, json.dumps(plan, sort_keys=True)))
