"""Preview and correct one unpaid session without rebilling the institute side."""
import hashlib
import json
from types import SimpleNamespace
from typing import Any, cast

from fastapi import HTTPException
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from financial_calculations import compute_session_shares
from models import ActivityLog, Attendance, Course, Enrollment, SessionLog, Student, Transaction
from services.class_teacher_rates import current_teacher_rate


def correct_session_teacher_share(
    db: Session, course_id: int, session_code: int, owner_id: int | None,
    selected_absences: list[int] | None, *, confirmation: str | None = None, admin_user_id: int | None = None,
) -> dict[str, Any]:
    """A confirmation applies only to the exact unpaid snapshot that was previewed."""
    if (owner_id is None) == (admin_user_id is None):
        raise HTTPException(403, 'اصلاح مبلغ جلسه فقط برای مدیر یا معلمِ مالک کلاس مجاز است')
    actor = f'admin:{admin_user_id}' if admin_user_id is not None else f'teacher:{owner_id}'
    if confirmation is not None:
        if db.get_bind().dialect.name != 'sqlite':
            raise HTTPException(409, 'اصلاح تراکنش قبلی در این نوع پایگاه‌داده فعال نیست')
        # Claim a write lock *before* checking any receipt, settlement or wallet. SQLite
        # serializes this with deposits and payouts, without changing session data.
        permitted_course: Select[tuple[Any]] = select(Course.id).where(
            Course.id == course_id, Course.is_deleted.is_(False), Course.is_suspended.is_(False),
        )
        if owner_id is not None:
            permitted_course = permitted_course.where(Course.teacher_id == owner_id)
        db.query(SessionLog).filter(SessionLog.session_code == session_code, SessionLog.course_id.in_(permitted_course),
                                    SessionLog.is_deleted.is_(False)).update(
            {SessionLog.teacher_rate_snapshot: SessionLog.teacher_rate_snapshot}, synchronize_session=False)
    course = db.query(Course).filter(Course.id == course_id, Course.is_deleted.is_(False)).populate_existing().first()
    if course is None or course.is_suspended or (owner_id is not None and course.teacher_id != owner_id):
        raise HTTPException(403, 'اصلاح مبلغ جلسه فقط برای مدیر یا معلمِ مالک کلاس فعال مجاز است')
    session = db.query(SessionLog).filter(SessionLog.course_id == course_id, SessionLog.session_code == session_code,
                                          SessionLog.is_deleted.is_(False)).populate_existing().first()
    if session is None:
        raise HTTPException(404, 'جلسهٔ این کلاس پیدا نشد')
    rows = db.query(Attendance).filter(Attendance.session_id == session.id, Attendance.is_deleted.is_(False))\
        .order_by(Attendance.student_id).populate_existing().all()
    if not rows or session.is_penalty_settled or any(row.is_billed for row in rows):
        raise HTTPException(409, 'جلسهٔ بدون حضور و غیاب یا تسویه‌شده قابل اصلاح نیست')
    student_ids = [cast(int, row.student_id) for row in rows]
    students = {cast(int, st.id): st for st in db.query(Student).filter(
        Student.id.in_(student_ids), Student.is_deleted.is_(False),
    ).populate_existing().all()}
    if len(students) != len(student_ids):
        raise HTTPException(409, 'فهرست دانش‌آموزان این جلسه تغییر کرده است')
    enrollments = db.query(Enrollment).filter(Enrollment.course_id == course_id,
                                               Enrollment.student_id.in_(student_ids)).all()
    # Prepayments and unattributed receipts can cover a historical session. Without
    # a precise receipt-to-session link, refuse rather than guessing the allocation.
    paid = any((enrollment.total_paid or 0) > 0 for enrollment in enrollments)
    receipt = db.query(Transaction.id).filter(
        Transaction.is_deleted.is_not(True), Transaction.is_reversed.is_not(True), Transaction.amount > 0,
        or_(Transaction.enrollment_id.in_([en.id for en in enrollments]),
            Transaction.session_id == session.id,
            (Transaction.student_id.in_(student_ids) &
             or_(Transaction.course_id == course_id, Transaction.course_id.is_(None)))),
    ).first()
    if paid or receipt is not None:
        raise HTTPException(409, 'برای این جلسه یا دانش‌آموزان آن پرداخت ثبت شده است؛ اصلاح از این مسیر مجاز نیست')

    rate = current_teacher_rate(course)
    present = [cast(int, row.student_id) for row in rows if row.status in ('Present', 'Late')]
    absences = [cast(int, row.student_id) for row in rows if row.status == 'Absent']
    if len(present) + len(absences) != len(rows):
        raise HTTPException(409, 'وضعیت حضور و غیاب جلسه قابل اصلاح نیست')
    unexcused = {cast(int, row.student_id) for row in rows if row.status == 'Absent' and not row.excused and course.rule_calc_absent}
    if rate.fixed_total is None and selected_absences:
        raise HTTPException(422, 'انتخاب غایب فقط برای مبلغ ثابت جلسه است')
    teacher_pricing = SimpleNamespace(
        teacher_session_price=rate.per_student or 0, grade_level=course.grade_level,
        rule_prepay_teacher=course.rule_prepay_teacher, rule_prepay_institute=True,
    )
    try:
        quote = compute_session_shares(
            db, teacher_pricing, len(present), len(unexcused), f'{course_id}:{session.date}',
            fixed_teacher_total=rate.fixed_total, teacher_unit_price=rate.per_student,
            present_ids=present, absent_ids=absences, selected_absence_ids=selected_absences,
        )
    except ValueError as exc:
        raise HTTPException(422, 'غایبان مشمول سهم معلم را مشخص کنید') from exc
    if rate.fixed_total is None:
        new_by_student = dict(zip(present, quote['teacher_share_distribution'], strict=True))
        new_by_student.update(dict.fromkeys(unexcused, quote['teacher_share_per_student']))
    else:
        new_by_student = quote['fixed_teacher_by_student']

    charges = db.query(Transaction).filter(
        Transaction.session_id == session.id, Transaction.type == 'session_charge',
        Transaction.is_deleted.is_not(True), Transaction.is_reversed.is_not(True),
    ).order_by(Transaction.id).populate_existing().all()
    active_charges = {cast(int, txn.student_id): txn for txn in charges}
    old_by_student = {sid: int(row.share_teacher or 0) for sid, row in active_charges.items()}
    old_institute = {sid: int(row.share_institute or 0) for sid, row in active_charges.items()}
    old_total = int(session.final_teacher_cost or 0) + int(session.absent_penalty_teacher or 0)
    if (len(active_charges) != len(charges) or not active_charges.keys() <= students.keys()
            or sum(old_by_student.values()) != old_total
            or sum(old_institute.values()) != int(session.final_institute_share or 0) + int(session.absent_penalty_institute or 0)
            or any(t.course_id != course_id or t.amount != -(int(t.share_teacher or 0) + int(t.share_institute or 0)) for t in charges)):
        raise HTTPException(409, 'ریز تراکنش‌های جلسه با صورت‌حساب تطابق ندارد؛ با امور مالی تماس بگیرید')
    new_total = int(quote['T_total']) + int(quote['penalty_teacher_total'])
    changes = [{
        'student_id': sid, 'old_amount': old_by_student.get(sid, 0), 'new_amount': new_by_student.get(sid, 0),
    } for sid in student_ids]
    state = [course_id, session_code, actor, session.date, session.teacher_rate_snapshot, course.teacher_rate_history,
             rate.serialize(), sorted(selected_absences or []), [(r.student_id, r.status, r.excused) for r in rows],
             [(t.id, t.amount, t.share_teacher, t.share_institute) for t in charges], changes]
    digest = hashlib.sha256(json.dumps(state, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    response = {'old_total': old_total, 'new_total': new_total, 'charges': changes, 'confirmation': digest, 'applied': False}
    if confirmation is None:
        return response
    if confirmation != digest:
        raise HTTPException(409, 'مبلغ یا وضعیت جلسه تغییر کرده است؛ پیش‌نمایش را دوباره دریافت کنید')
    if (session.teacher_rate_snapshot == rate.serialize()
            and all(change['old_amount'] == change['new_amount'] for change in changes)
            and set(selected_absences or []) == {row.student_id for row in rows if row.fixed_teacher_selected}):
        raise HTTPException(409, 'جلسه از قبل با همین مبلغ و همین غایبان ثبت شده است')

    for change in changes:
        sid = change['student_id']
        difference = change['new_amount'] - change['old_amount']
        if not difference:
            continue
        student = students[sid]
        # The write lock covers wallet read, charge update and the final commit.
        student.wallet_teacher = (student.wallet_teacher or 0) - difference
        student.sync_wallet_balance()
        transaction = active_charges.get(sid)
        updated_amount = change['new_amount']
        institute_amount = old_institute.get(sid, 0)
        if updated_amount == 0 and institute_amount == 0:
            # Keep the original entry for audit, but don't count it as an active
            # billed session or mask the enrollment's contractual institute debt.
            if transaction is not None:
                transaction.is_deleted = True
            continue
        if transaction is None:
            branch = student.branch_id if student.branch_id is not None else course.branch_id
            if branch is None:
                raise HTTPException(409, 'شعبهٔ دانش‌آموز یا کلاس مشخص نیست')
            transaction = Transaction(student_id=sid, course_id=course_id, session_id=session.id,
                                      branch_id=branch, date=session.date, type='session_charge',
                                      payment_method='System', share_institute=0)
            db.add(transaction)
        transaction.share_teacher = updated_amount
        transaction.amount = -(updated_amount + institute_amount)
        transaction.description = f'اصلاح سهم معلم جلسه: {updated_amount:,} تومان'

    selected = set(selected_absences or [])
    for row in rows:
        if row.status == 'Absent':
            row.fixed_teacher_selected = row.student_id in selected if rate.fixed_total is not None else None
    session.final_teacher_cost = quote['T_total']
    session.absent_penalty_teacher = quote['penalty_teacher_total']
    institute_unit = (int(session.final_institute_share or 0) // len(present) if present
                      else int(session.absent_penalty_institute or 0) // max(1, len(unexcused)))
    session.cost_per_student = quote['teacher_share_per_student'] + institute_unit
    session.teacher_rate_snapshot = rate.serialize()
    db.add(ActivityLog(admin_username=actor, action='teacher_session_rate_correction',
                       target_id=session.id, details=json.dumps({'changes': changes, 'preview': digest})))
    db.commit()
    response['applied'] = True
    return response
