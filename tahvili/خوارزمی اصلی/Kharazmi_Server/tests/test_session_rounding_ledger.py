"""The posted amounts, enrollment debt and settlement agree on rounded shares."""

from sqlalchemy.orm import Session
from test_wallet_finance_audit import TODAY_JALALI, make_engine, seed_world

import models
from financial_calculations import calculate_enrollment_debt_breakdown, class_balance_fields
from routers import attendance, finance, teachers
from schemas import AttendanceItem, AttendanceSubmitData, FinanceSubmitData
from services.class_teacher_rates import RateTimeline, TeacherRate


def test_fixed_amount_rounds_each_share_and_preserves_the_input_tariff(tmp_path, monkeypatch):
    monkeypatch.setenv("KHARAZMI_SESSION_ROUNDING", "nearest_1000")
    engine = make_engine(f'sqlite:///{tmp_path / "rounding.db"}')
    auth = 'Bearer wallet-admin-token'
    with Session(engine) as db:
        world = seed_world(db)
        world.course.teacher_rate_history = RateTimeline(TeacherRate(fixed_total=200_000)).serialize()
        db.query(models.InstituteShare).one().count_3 = 179_000
        db.add_all([models.Student(id=sid, branch_id=1) for sid in (102, 103)])
        db.flush()
        db.add_all([models.Enrollment(student_id=sid, course_id=1, branch_id=1,
                                     total_tuition=0, register_date=TODAY_JALALI) for sid in (102, 103)])
        db.commit()
        payload = AttendanceSubmitData(course_id=1, date=TODAY_JALALI, items=[
            AttendanceItem(student_id=sid, status='Present') for sid in (101, 102, 103)
        ])
        result = attendance.submit_session_and_calculate(payload, db=db, authorization=auth, sub_role='admin')
        assert result['details']['total_session_cost'] == 381_000
        session = db.get(models.SessionLog, result['session_id'])
        assert (session.final_teacher_cost, session.final_institute_share) == (201_000, 180_000)
        assert db.get(models.Course, 1).teacher_rate_history == RateTimeline(TeacherRate(fixed_total=200_000)).serialize()
        rows = db.query(models.Transaction).filter_by(type='session_charge').order_by(models.Transaction.student_id).all()
        assert [(r.share_teacher, r.share_institute, r.amount) for r in rows] == [(67_000, 60_000, -127_000)] * 3
        for enrollment in db.query(models.Enrollment):
            student = db.get(models.Student, enrollment.student_id)
            assert (student.wallet_teacher, student.wallet_institute, student.wallet_balance) == (-67_000, -60_000, -127_000)
            fields = class_balance_fields(calculate_enrollment_debt_breakdown(db, enrollment))
            assert fields['payable_balance'] == 127_000
        pending = teachers.get_pending_settlement(1, db=db, authorization=auth, sub_role='admin')
        assert pending['total_amount'] == 201_000

        full = FinanceSubmitData(student_id=101, amount=127_000, amount_teacher=67_000, amount_institute=60_000,
                                 target_wallet='both', description='تسویه بدهی جلسه', payment_method='نقدی',
                                 date=TODAY_JALALI, enrollment_id=world.enrollment.id)
        finance.submit_payment(full, db=db, _='admin', authorization=auth)
        assert db.get(models.Student, 101).wallet_balance == 0
        receipts = db.query(models.Transaction).filter_by(type='deposit', student_id=101).all()
        assert sorted(t.amount for t in receipts) == [60_000, 67_000]

        partial = FinanceSubmitData(student_id=102, amount=16_500, target_wallet='teacher',
                                    description='پرداخت بخشی از بدهی', payment_method='نقدی', date=TODAY_JALALI)
        finance.submit_payment(partial, db=db, _='admin', authorization=auth)
        assert db.query(models.Transaction).filter_by(type='deposit', student_id=102).one().amount == 16_500
        assert db.get(models.Student, 102).wallet_balance == -110_500
    engine.dispose()
