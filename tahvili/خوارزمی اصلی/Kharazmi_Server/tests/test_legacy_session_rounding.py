"""Backed, explicit upgrades of proved historical session charges on disposable SQLite files."""

import sqlite3
from contextlib import closing

import pytest
from sqlalchemy.orm import Session
from test_wallet_finance_audit import TODAY_JALALI, make_engine, seed_world

import models
from services import legacy_session_rounding as rounding


@pytest.fixture
def database(tmp_path):
    location = tmp_path / 'rounding.db'
    engine = make_engine(f'sqlite:///{location}')
    with Session(engine) as db:
        w = seed_world(db)
        w.student.wallet_teacher, w.student.wallet_institute, w.student.wallet_balance = -313_500, -399, -313_899
        w.enrollment.total_paid = 20_500
        w.enrollment.register_date = '2025-11-30'
        db.add_all([models.SessionLog(id=i, course_id=1, date=f'2025-12-0{i}', session_code=100_000 + i,
                                     final_teacher_cost=teacher, final_institute_share=institute,
                                     cost_per_student=teacher + institute, attendee_count=1)
                    for i, teacher, institute in [(1, 216_500, 0), (2, 117_500, 399)]])
        db.flush()
        db.add_all([models.Attendance(session_id=i, student_id=101, status='Present') for i in (1, 2)])
        db.add_all([models.Transaction(id=i, session_id=i, student_id=101, branch_id=1, course_id=1,
                                       enrollment_id=w.enrollment.id, type='session_charge',
                                       amount=-(teacher + institute), share_teacher=teacher, share_institute=institute,
                                       description='هزینه قبلی')
                    for i, teacher, institute in [(1, 216_500, 0), (2, 117_500, 399)]])
        db.add(models.Transaction(id=3, student_id=101, branch_id=1, course_id=1, enrollment_id=w.enrollment.id,
                                  type='deposit', amount=20_500, target_wallet='teacher', share_teacher=20_500,
                                  remittance_number=100001, date=TODAY_JALALI))
        db.commit()
    engine.dispose()
    return location


def _values(path):
    with closing(sqlite3.connect(path)) as db:
        return {
            'charges': db.execute("SELECT amount,share_teacher,share_institute FROM transactions WHERE type='session_charge' ORDER BY id").fetchall(),
            'totals': db.execute('SELECT final_teacher_cost,final_institute_share,cost_per_student FROM session_logs ORDER BY id').fetchall(),
            'wallet': db.execute('SELECT wallet_teacher,wallet_institute,wallet_balance FROM students WHERE id=101').fetchone(),
            'receipt': db.execute("SELECT * FROM transactions WHERE type='deposit'").fetchall(),
            'settlements': db.execute('SELECT * FROM settlements').fetchall(),
            'audit_count': db.execute("SELECT count(*) FROM activity_logs WHERE action='legacy_session_rounding'").fetchone()[0],
        }


def test_preview_backup_apply_wallet_difference_only_and_retry(database):
    before = _values(database)
    original_bytes = database.read_bytes()
    preview = rounding.run(database)
    assert database.read_bytes() == original_bytes
    assert [item['difference'] for item in preview['sessions']] == [500, 101]
    assert preview['wallets'] == [{'student_id': 101, 'before': [-313_500, -399], 'after': [-314_500, 0]}]
    result = rounding.run(database, confirmation=preview['confirmation'])
    assert result['students_updated'] == 1
    assert _values(database.parent / 'backups' / result['backup']) == before
    after = _values(database)
    assert after['charges'] == [(-217_000, 217_000, 0), (-118_000, 118_000, 0)]
    assert after['totals'] == [(217_000, 0, 217_000), (118_000, 0, 118_000)]
    assert after['wallet'] == (-314_500, 0, -314_500)
    assert after['receipt'] == before['receipt']
    assert after['audit_count'] == 2
    assert rounding.run(database)['sessions'] == []
    with pytest.raises(ValueError, match='preview changed'):
        rounding.run(database, confirmation=preview['confirmation'])
    assert _values(database) == after


def test_skip_existing_teacher_payout_even_without_the_attendance_flag(database):
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("INSERT INTO settlements (teacher_id, total_amount, session_ids_json,is_reversed) VALUES (1,216500,'[1]',0)")
    before = _values(database)
    preview = rounding.run(database)
    assert preview['sessions'][0] == {'session_id': 1, 'status': 'manual_review', 'reason': 'teacher_already_settled',
                                       'before': [216_500, 0, 0, 0], 'after': [217_000, 0, 0, 0], 'difference': 500}
    rounding.run(database, confirmation=preview['confirmation'])
    after = _values(database)
    assert after['totals'][0] == before['totals'][0]
    assert after['settlements'] == before['settlements']
    assert after['receipt'] == before['receipt']


def test_stale_preview_and_failed_backup_are_non_destructive(database, monkeypatch):
    preview = rounding.run(database)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute('UPDATE students SET wallet_balance=wallet_balance+1 WHERE id=101')
    before = _values(database)
    with pytest.raises(ValueError, match='preview changed'):
        rounding.run(database, confirmation=preview['confirmation'])
    assert _values(database) == before
    with closing(sqlite3.connect(database)) as db, db:
        db.execute('UPDATE students SET wallet_balance=wallet_balance-1 WHERE id=101')

    def fail(*_args):
        raise OSError('disk full')

    monkeypatch.setattr(rounding, 'backup_database', fail)
    before = _values(database)
    with pytest.raises(OSError, match='disk full'):
        rounding.run(database, confirmation=preview['confirmation'])
    assert _values(database) == before
