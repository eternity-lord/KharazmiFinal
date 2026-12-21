"""Retain covered attendance costs when a student voluntarily withdraws."""
from datetime import date
from typing import cast

from fastapi import HTTPException
from sqlalchemy.orm import Session

from models import Attendance, ClassCreditRefund, Enrollment, Transaction
from services.class_collections import _receipt_shares
from services.class_credit import allocation_totals
from today_summary import parse_project_date


def _coverage(db: Session, enrollment: Enrollment) -> tuple[int, int]:
    # No assumed global wallet credit and no fallback to an enrollment counter.
    # Only identifiable active receipts (and actual approved allocations) can
    # prove that a share of a historical attendance fee has already been paid.
    paid_t = paid_i = 0
    for tx in db.query(Transaction).filter(
        Transaction.student_id == enrollment.student_id, Transaction.enrollment_id == enrollment.id,
        Transaction.is_deleted.is_(False), Transaction.is_reversed.is_(False),
        Transaction.type.in_(("deposit", "enrollment_payment", "tuition")), Transaction.amount > 0,
    ):
        shares = _receipt_shares(tx, int(tx.amount))
        if shares is not None:
            paid_t += shares[0]
            paid_i += shares[1]
    out, incoming = allocation_totals(db, cast(int, enrollment.id))
    return paid_t - out["teacher"] + incoming["teacher"], paid_i - out["institute"] + incoming["institute"]


def retained_charges(db: Session, enrollment: Enrollment) -> tuple[dict[int, tuple[int, int]], set[int]]:
    from financial_calculations import enrollment_charge_rows

    rows = enrollment_charge_rows(db, enrollment)
    paid_t, paid_i = _coverage(db, enrollment)
    present: set[int] = {sid for (sid,) in db.query(Attendance.session_id).filter(
        Attendance.student_id == enrollment.student_id,
        Attendance.session_id.in_([row.session_id for row in rows if row.session_id is not None]),
        Attendance.status.in_(("Present", "Late")), Attendance.is_deleted.is_(False),
    ).all()}
    retained: dict[int, tuple[int, int]] = {}
    for row in sorted(rows, key=lambda x: parse_project_date(x.date) or date.min):
        used_t = min(max(0, int(row.share_teacher or 0)), max(0, paid_t))
        used_i = min(max(0, int(row.share_institute or 0)), max(0, paid_i))
        paid_t -= used_t
        paid_i -= used_i
        if row.session_id in present and used_t + used_i:
            retained[int(row.id)] = used_t, used_i
    return retained, {int(row.id) for row in rows}


def protect_covered_withdrawal(db: Session, enrollment_id: int | None) -> None:
    if enrollment_id is None:
        return
    en = db.get(Enrollment, enrollment_id)
    if en is None or not en.is_deleted or en.withdrawal_session_basis is None:
        return
    # Run after the receipt claim. Only determine what's still on the active
    # ledger, so an official correction can release a previously retained share.
    rows = db.query(Transaction).filter(
        Transaction.enrollment_id == en.id, Transaction.type == "session_charge",
        Transaction.is_deleted.is_(False), Transaction.is_reversed.is_(False),
    ).all()
    need_t = sum(int(x.share_teacher or 0) for x in rows)
    need_i = sum(int(x.share_institute or 0) for x in rows)
    if not (need_t or need_i):
        return
    paid_t, paid_i = _coverage(db, en)
    if paid_t < need_t or paid_i < need_i:
        db.rollback()
        raise HTTPException(409, "استرداد کامل این حواله، هزینهٔ پوشش‌یافتهٔ جلسهٔ پیش از انصراف را برمی‌گرداند؛ فقط اعتبار مصرف‌نشده از مسیر استرداد اعتبار قابل برگشت است")


def archived_credit_rows(db: Session, student_id: int, branch_id: int | None) -> list[dict]:
    from dependencies import display_name
    from models import Course, Teacher

    audited_rows: list[tuple[int]] = db.query(Transaction.enrollment_id).join(
        ClassCreditRefund, ClassCreditRefund.receipt_id == Transaction.id,
    ).filter(Transaction.student_id == student_id).distinct().all()
    audited_enrollments = {eid for (eid,) in audited_rows}
    rows: list[dict] = []
    for en, course in db.query(Enrollment, Course).join(Course, Course.id == Enrollment.course_id).filter(
        Enrollment.student_id == student_id, Enrollment.is_deleted.is_(True),
    ):
        basis = en.withdrawal_session_basis
        if basis is None or (en.total_tuition or 0) > 0:
            continue
        if branch_id is not None and any(branch not in (None, branch_id) for branch in (en.branch_id, course.branch_id)):
            continue
        paid_t, paid_i = _coverage(db, en)
        credits = {
            "teacher": max(0, paid_t - int(basis.get("retained_teacher", basis.get("teacher", 0)))),
            "institute": max(0, paid_i - int(basis.get("retained_institute", basis.get("institute", 0)))),
        }
        if any(credits.values()) or en.id in audited_enrollments:
            teacher = db.get(Teacher, course.teacher_id) if course.teacher_id else None
            rows.append({"enrollment_id": en.id, "course_title": course.title,
                         "teacher_name": display_name(teacher, "نامشخص"), **credits})
    return rows
