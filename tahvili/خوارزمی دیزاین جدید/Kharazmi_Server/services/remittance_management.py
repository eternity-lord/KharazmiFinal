"""Scoped access to individual remittance records, without changing other finance permissions."""

from fastapi import HTTPException
from sqlalchemy import exists, func, or_
from sqlalchemy.orm import Session, joinedload

from dependencies import display_name, get_logged_in_teacher
from models import Course, Enrollment, Student, Teacher, Transaction
from services import payments
from services.remittance_context import remittance_list_context
from services.student_search import normalize_search, student_identity_matches


def _teacher(db: Session, authorization: str | None) -> Teacher:
    teacher = get_logged_in_teacher(db, authorization)
    if teacher is None or teacher.is_deleted or teacher.is_suspended:
        raise HTTPException(403, "فقط معلم فعال مجاز به مدیریت حواله‌های خودش است")
    return teacher


def _teacher_scope(teacher: Teacher):
    # An enrollment of the same student in a different class is not proof of ownership.
    owned = exists().where(
        Enrollment.id == Transaction.enrollment_id,
        Enrollment.student_id == Transaction.student_id,
        Enrollment.is_deleted.is_(False),
        Course.id == Enrollment.course_id,
        Course.id == Transaction.course_id,
        Course.teacher_id == teacher.id,
        Course.is_deleted.is_(False),
        Student.id == Transaction.student_id,
        Student.is_deleted.is_(False),
    ).correlate(Transaction)
    branch = teacher.branch_id
    branch_scope = ()
    if branch is not None:
        owned = owned.where(or_(Course.branch_id.is_(None), Course.branch_id == branch))
        branch_scope = (or_(Transaction.branch_id.is_(None), Transaction.branch_id == branch),)
    return (
        Transaction.type == "deposit", Transaction.target_wallet == "teacher", Transaction.amount > 0,
        func.lower(func.coalesce(Transaction.payment_method, "")) != "online", owned, *branch_scope,
    )


def list_teacher_remittances(db: Session, role: str, authorization: str | None, search: str | None):
    if role != "teacher":
        raise HTTPException(403, "این فهرست فقط برای معلم است")
    teacher = _teacher(db, authorization)
    term = normalize_search(search or "")
    if not term:
        return []
    rows = db.query(Transaction).options(joinedload(Transaction.student), joinedload(Transaction.course).joinedload(Course.teacher)).join(Student).filter(
        Transaction.is_deleted.is_(False), Transaction.is_reversed.is_(False),
        *_teacher_scope(teacher), student_identity_matches(term),
    ).order_by(Transaction.id.desc()).all()
    contexts = remittance_list_context(db, rows)
    return [
        {"id": t.id, "student_id": t.student_id, "student_name": display_name(t.student, "نامشخص"),
         "course_id": t.course_id, **contexts[t.id],
         "amount": t.amount, "date": t.date, "description": t.description, "type": t.type,
         "remittance_number": t.remittance_number, "payment_method": t.payment_method, "target_wallet": t.target_wallet}
        for t in rows
    ]


def remove_remittance(db: Session, transaction_id: int, role: str, authorization: str | None):
    if role not in ("admin", "teacher"):
        raise HTTPException(403, "شما اجازه حذف حواله را ندارید")
    criteria = (Transaction.amount > 0, Transaction.type.in_(("deposit", "enrollment_payment")))
    if role == "teacher":
        criteria = (*criteria, *_teacher_scope(_teacher(db, authorization)))
    try:
        # Lock before reading the amount to reverse. This preserves the payment/operation
        # history and allocations; institute shares in split payments are separate rows.
        claimed = db.query(Transaction).filter(
            Transaction.id == transaction_id, Transaction.is_deleted.is_(False),
            Transaction.is_reversed.is_(False), *criteria,
        ).update({Transaction.is_reversed: Transaction.is_reversed}, synchronize_session=False)
        if claimed != 1:
            raise HTTPException(404, "حوالهٔ قابل حذف یافت نشد")
        return payments.refund_transaction(transaction_id, db, authorization, role)
    except Exception:
        db.rollback()
        raise
