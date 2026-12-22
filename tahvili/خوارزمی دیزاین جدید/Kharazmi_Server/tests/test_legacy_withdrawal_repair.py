import sqlite3
from contextlib import closing

import pytest
from fastapi import HTTPException
from scripts.repair_legacy_withdrawal import apply_repair, plan_repair
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from financial_calculations import calculate_enrollment_debt_breakdown, class_balance_fields
from models import Attendance, Base, Course, Enrollment, SessionLog, Settlement, Student, Teacher, Transaction
from services.class_collections import class_collection_summary
from services.transaction_admin import delete_transaction


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / 'test.sqlite3'
    engine = create_engine(f'sqlite:///{path}')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            Teacher(id=1), Course(id=1, teacher_id=1), Course(id=2, teacher_id=1),
            Student(id=1, wallet_teacher=-100, wallet_institute=20),
            Enrollment(id=1, student_id=1, course_id=1, register_date='1405/09/17', is_deleted=True, total_paid=740),
            Enrollment(id=2, student_id=1, course_id=1, register_date='1405/09/26', total_paid=1040),
            Enrollment(id=3, student_id=1, course_id=2, register_date='1405/10/01'),
            Settlement(id=1, teacher_id=1, session_ids_json='[1, 2]', total_amount=700),
        ])
        for i, cid, day, fee, share in [(1, 1, '09/17', 200, 20), (2, 1, '09/22', 500, 20),
                                         (3, 1, '09/30', 1000, 40), (4, 2, '10/01', 800, 20)]:
            db.add_all([SessionLog(id=i, course_id=cid, date=f'1405/{day}'),
                        Attendance(session_id=i, student_id=1, status='Present', is_billed=(i <= 2)),
                        Transaction(id=i, student_id=1, course_id=cid, session_id=i, type='session_charge',
                                    amount=-fee-share, share_teacher=fee, share_institute=share,
                                    date=f'1405/{day}', is_deleted=(i <= 2))])
        for eid, t, i, day in [(1, 700, 40, '09/22'), (2, 1000, 40, '09/30')]:
            for wallet, amount in [('teacher', t), ('institute', i)]:
                db.add(Transaction(student_id=1, enrollment_id=eid, course_id=1, type='deposit',
                                   target_wallet=wallet, amount=amount, date=f'1405/{day}'))
        db.commit()
    with closing(sqlite3.connect(path)) as sql:
        sql.row_factory = sqlite3.Row
        yield sql, engine
    engine.dispose()


def test_repair_keeps_settlement_and_class_balances_and_cannot_apply_twice(ledger):
    sql, engine = ledger
    with sql:
        sql.execute('BEGIN IMMEDIATE')
        old = sql.execute('SELECT * FROM enrollments WHERE id=1').fetchone()
        plan = plan_repair(sql, old)
        assert plan['transaction_ids'] == [1, 2]
        assert plan['wallet_after'] == [-800, -20]
        apply_repair(sql, plan)
    assert tuple(sql.execute('SELECT total_amount,is_reversed FROM settlements').fetchone()) == (700, 0)
    assert plan_repair(sql, sql.execute('SELECT * FROM enrollments WHERE id=1').fetchone()) is None
    assert sql.execute("SELECT COUNT(*) FROM activity_logs WHERE action='repair_legacy_withdrawal'").fetchone()[0] == 1
    with Session(engine) as db:
        for eid, expected in [(2, 0), (3, 820)]:
            info = calculate_enrollment_debt_breakdown(db, db.get(Enrollment, eid))
            assert class_balance_fields(info)['payable_balance'] == expected
        collections = class_collection_summary(db, 1, {2: (1000, 40)})
        assert collections['received'] == collections['applied_to_sessions'] == 1780
        assert collections['unclassified'] == collections['unused_credit'] == 0


@pytest.mark.parametrize('change', [
    "UPDATE settlements SET is_reversed=1",
    "UPDATE students SET wallet_teacher=42",
    "UPDATE transactions SET amount=-1 WHERE id=1",
    "UPDATE transactions SET type='tuition' WHERE id=5",
    "UPDATE attendances SET status='Absent' WHERE session_id=2",
    "UPDATE enrollments SET register_date='1405/09/22' WHERE id=2",
])
def test_ambiguous_legacy_evidence_never_plans_a_repair(ledger, change):
    sql, _ = ledger
    sql.execute(change)
    assert plan_repair(sql, sql.execute('SELECT * FROM enrollments WHERE id=1').fetchone()) is None


def test_settled_session_charge_cannot_be_deleted_from_transaction_list(ledger):
    sql, engine = ledger
    with sql:
        sql.execute('UPDATE transactions SET is_deleted=0 WHERE id=1')
    with Session(engine) as db, pytest.raises(HTTPException) as result:
        delete_transaction(1, db, 'admin')
    assert result.value.status_code == 409


def test_legacy_finance_admin_search_preview_and_repair_with_backup(ledger, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from dependencies import check_admin_access, get_current_user, get_db
    from models import User
    from routers.people_archive import router

    sql, engine = ledger
    with sql:
        sql.execute("UPDATE students SET first_name='دانش',last_name='آزمایشی',branch_id=1 WHERE id=1")
        sql.execute("UPDATE courses SET title='ریاضی تکمیلی',code='100001',branch_id=1 WHERE id=1")
        sql.execute("UPDATE teachers SET first_name='معلم',last_name='نمونه' WHERE id=1")
    app = FastAPI()
    app.include_router(router)
    actor = User(username='fixture', branch_id=1)

    def session():
        with Session(engine) as db:
            yield db

    app.dependency_overrides.update({check_admin_access: lambda: 'admin', get_current_user: lambda: actor, get_db: session})
    path = '/admin/people_archive/legacy_finance'
    with TestClient(app) as client:
        for term in ('ریاضی', '۱۰۰۰۰۱', 'معلم نمونه', 'دانش آزمایشی', 'معلم ۱۰۰۰۰۱'):
            items = client.get(f'{path}/cases', params={'q': term}).json()['items']
            assert len(items) == 1 and items[0]['plan']['wallet_after'] == [-800, -20]
        plan = items[0]['plan']
        body = {'confirmation': 'repair_one_legacy_case', 'plan': plan}
        assert client.get(f'{path}/cases', params={'q': '%'}).json()['items'] == []
        assert tuple(sql.execute('SELECT wallet_teacher,wallet_institute FROM students').fetchone()) == (-100, 20)
        actor.branch_id = 2
        assert client.get(f'{path}/cases').json()['items'] == []
        assert client.post(f'{path}/1/apply', json=body).status_code == 404
        actor.branch_id = 1
        assert client.post(f'{path}/1/apply', json={'plan': plan}).status_code == 422
        assert client.post(f'{path}/1/apply', json={**body, 'plan': {**plan, 'wallet_after': [0, 0]}}).status_code == 409
        assert not (tmp_path / 'backups').exists()
        applied = client.post(f'{path}/1/apply', json=body)
        assert applied.status_code == 200, applied.text
        assert client.post(f'{path}/1/apply', json=body).status_code == 404
    backups = list((tmp_path / 'backups').glob('*.sqlite3'))
    assert len(backups) == 1
    with closing(sqlite3.connect(backups[0])) as backup:
        assert backup.execute('SELECT wallet_teacher,wallet_institute FROM students').fetchone() == (-100, 20)
    assert tuple(sql.execute('SELECT wallet_teacher,wallet_institute FROM students').fetchone()) == (-800, -20)
