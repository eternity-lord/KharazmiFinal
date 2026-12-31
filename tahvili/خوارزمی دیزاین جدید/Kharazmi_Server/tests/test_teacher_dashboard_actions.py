from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import models
from routers import classes, teachers


@pytest.fixture
def school(monkeypatch):
    engine = create_engine('sqlite://')
    models.Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([models.Branch(id=1, name='School', active=True), models.Teacher(id=1, branch_id=1),
                    models.Teacher(id=2, branch_id=1), models.Student(id=1, branch_id=1, first_name='Pupil'),
                    models.Student(id=2, branch_id=1, first_name='New pupil')])
        db.add_all([models.Course(id=1, code='C1', branch_id=1, teacher_id=1, is_admin_approved=True),
                    models.Course(id=2, code='C2', branch_id=1, teacher_id=2, is_admin_approved=True)])
        db.add_all([models.Enrollment(id=1, course_id=1, student_id=1, branch_id=1),
                    models.Enrollment(id=2, course_id=2, student_id=1, branch_id=1),
                    models.Enrollment(id=3, course_id=1, student_id=2, branch_id=1)])
        db.commit()
        owner = lambda session, authorization: session.get(models.Teacher, 1)
        monkeypatch.setattr(teachers, 'get_logged_in_teacher', owner)
        monkeypatch.setattr(classes, 'get_logged_in_teacher', owner)
        yield db
    engine.dispose()


def test_teacher_payment_is_idempotent_and_scoped_edits_keep_ledger_in_sync(school):
    db = school
    args = dict(db=db, role='teacher')
    data = teachers.TeacherRemittanceCreate(enrollment_id=1, amount=5000, payment_method='cash', operation_id=uuid4())
    for _ in range(2):
        assert teachers.register_own_remittance(data, **args)['message']
    student = db.get(models.Student, 1)
    assert (student.wallet_teacher, student.wallet_institute) == (5000, 0)
    receipt = db.query(models.Transaction).one()
    assert (receipt.course_id, receipt.enrollment_id, receipt.target_wallet) == (1, 1, 'teacher')
    assert teachers.own_class_remittances(course_id=2, **args) == []
    teachers.edit_own_remittance(receipt.id, teachers.TeacherRemittanceEdit(description='New note'), **args)
    assert receipt.description == 'New note'
    assert receipt.amount == student.wallet_teacher == 5000
    edit = teachers.TeacherRemittanceEdit(description='Corrected', amount=6500, expected_amount=5000)
    for _ in range(2):
        teachers.edit_own_remittance(receipt.id, edit, **args)
    assert teachers.register_own_remittance(data, **args)['message']
    assert (receipt.amount, receipt.share_teacher, student.wallet_teacher, student.wallet_balance) == (6500,) * 4
    assert student.wallet_institute == 0
    assert db.get(models.Enrollment, 1).total_paid == 6500
    assert db.query(models.ActivityLog).filter_by(action='teacher_remittance_amount_edit').count() == 1
    db.add(models.Installment(enrollment_id=1, amount=9000, due_date='1405/07/01'))
    db.commit()
    with pytest.raises(HTTPException) as blocked:
        teachers.edit_own_remittance(receipt.id, edit.model_copy(update={'amount': 7000, 'expected_amount': 6500}), **args)
    assert blocked.value.status_code == 409
    assert receipt.amount == 6500
    with pytest.raises(HTTPException) as error:
        teachers.register_own_remittance(data.model_copy(update={'enrollment_id': 2, 'operation_id': uuid4()}), **args)
    assert error.value.status_code == 404


def test_teacher_can_remove_only_own_enrollment_without_history(school):
    db = school
    args = dict(db=db, role='teacher')
    db.add(models.Transaction(student_id=1, course_id=1, enrollment_id=1, amount=5000))
    db.commit()
    for enrollment in (1, 2):
        with pytest.raises(HTTPException) as error:
            classes.remove_own_class_member(enrollment, **args)
        assert error.value.status_code == 409
        assert not db.get(models.Enrollment, enrollment).is_deleted
    classes.remove_own_class_member(3, **args)
    assert db.get(models.Enrollment, 3).is_deleted
    assert not db.get(models.Student, 2).is_deleted


def test_suspension_is_class_local_and_new_sessions_do_not_charge(school):
    from dependencies import validate_session_items_membership
    from schemas import AttendanceItem, AttendanceSubmitData
    from services.session_submission import submit_session_and_calculate

    db = school
    args = dict(db=db, role='teacher')
    db.get(models.Course, 1).teacher_session_price = 5000
    db.commit()
    item = AttendanceItem(student_id=1, status='Present')
    transaction = models.Transaction(student_id=1, course_id=1, enrollment_id=1, amount=1000)
    db.add(transaction)
    db.commit()
    with pytest.raises(HTTPException) as error:
        classes.set_own_member_suspension(2, classes.MembershipSuspension(suspended=True), **args)
    assert error.value.status_code == 404
    classes.set_own_member_suspension(1, classes.MembershipSuspension(suspended=True), **args)
    assert db.get(models.Enrollment, 1).is_suspended
    assert not db.get(models.Student, 1).is_suspended
    validate_session_items_membership(db, 2, [item])
    validate_session_items_membership(db, 1, [item], historical_members={1})
    with pytest.raises(HTTPException) as error:
        submit_session_and_calculate(AttendanceSubmitData(course_id=1, date='1405/06/22', items=[item]),
                                     db=db, _system_caller='live_system')
    assert error.value.status_code == 422
    assert db.query(models.SessionLog).count() == 0
    assert db.query(models.Transaction).one().amount == 1000
    classes.set_own_member_suspension(1, classes.MembershipSuspension(suspended=False), **args)
    validate_session_items_membership(db, 1, [item])


def test_class_search_uses_full_owned_roster_and_literal_surname(school):
    db = school
    db.add_all([models.Student(id=i, first_name='Test', last_name='Later' if i == 14 else 'Other') for i in range(3, 15)])
    db.flush()
    db.add_all([models.Enrollment(course_id=1, student_id=i) for i in range(3, 15)])
    db.get(models.Student, 1).last_name = 'كريمي'
    db.commit()
    args = dict(db=db, sub_role='teacher')
    assert [row['id'] for row in teachers.get_my_classes(1, student_name='کریمی', **args)] == [1]
    assert [row['id'] for row in teachers.get_my_classes(1, student_last_name='Later', **args)] == [1]
    assert [row['id'] for row in teachers.get_my_classes(1, student_name='Test', **args)] == [1]
    assert teachers.get_my_classes(1, student_last_name='Test', **args) == []
    assert teachers.get_my_classes(1, student_last_name='%', **args) == []
    with pytest.raises(HTTPException) as error:
        teachers.get_my_classes(2, student_last_name='کریمی', **args)
    assert error.value.status_code == 403
