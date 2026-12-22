"""Remove a student identity without deleting records from the financial ledger."""
from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from financial_calculations import calculate_enrollment_debt_breakdown, class_balance_fields
from models import ActivityLog, DeviceToken, Installment, Student, Transaction, User, UserSession
from services.withdrawal_coverage import archived_credit_rows

_OPEN = "حساب این پرونده باز است. ابتدا پرونده را بازگردانید و بدهی، اعتبار یا اقساط آن را بررسی و تسویه کنید."
_LEGACY = "این پرونده حوالهٔ قدیمی بدون وضعیت مالی قطعی دارد؛ قبل از حذف باید تطبیق داده شود."


def retire_student_identity(db: Session, actor: User, student_id: int, filters: list) -> None:
    # Acquire the writer lock before checking balances. No ORM cascades and no financial writes.
    locked_id = db.execute(update(Student).where(*filters).values(version=Student.version)
                           .returning(Student.id)).scalar_one_or_none()
    if locked_id is None:
        raise HTTPException(404, "پرونده در آرشیو یافت نشد")
    student = db.get(Student, student_id)
    assert student is not None
    if any((student.wallet_teacher, student.wallet_institute, student.wallet_balance)):
        raise HTTPException(409, _OPEN)
    # Net wallet zero is insufficient: different registrations can offset each other.
    for enrollment in student.enrollments:
        if enrollment.is_deleted:
            if enrollment.withdrawal_session_basis is None and db.scalar(select(Transaction.id).where(
                Transaction.enrollment_id == enrollment.id, Transaction.amount > 0,
                Transaction.is_deleted.is_(False), Transaction.is_reversed.is_(False),
            ).limit(1)) is not None:
                raise HTTPException(409, _LEGACY)
            continue
        balances = class_balance_fields(calculate_enrollment_debt_breakdown(db, enrollment))
        if balances["payable_balance"] or balances["credit_balance"]:
            raise HTTPException(409, _OPEN)
        if db.scalar(select(Installment.id).where(
            Installment.enrollment_id == enrollment.id, Installment.is_deleted.is_(False),
            Installment.is_paid.is_not(True), Installment.amount > func.coalesce(Installment.paid_amount, 0),
        ).limit(1)) is not None:
            raise HTTPException(409, _OPEN)
    if any(row["teacher"] or row["institute"] for row in archived_credit_rows(db, student_id, None)):
        raise HTTPException(409, _OPEN)

    revoke_student_access(db, student_id, strict=True)

    student.archive_identity_removed = True
    student.user_id = student.parent_user_id = None
    student.first_name = "دانش‌آموز حذف‌شده"
    for key in ("last_name", "father_name", "national_code", "birth_date", "student_mobile", "parent_mobile",
                "home_phone", "address", "study_status", "gender", "profile_image"):
        setattr(student, key, None)
    db.add(ActivityLog(admin_username=actor.username, action="retire_archived_student_identity",
                       target_id=student_id, details="history_preserved"))


def revoke_student_access(db: Session, student_id: int, *, strict: bool) -> None:
    # Touch only this student's own managed accounts. Shared/legacy links are never
    # used as authority to delete a user that could belong to a sibling or an admin.
    for role in ("student", "parent"):
        user = db.scalar(select(User).where(User.username == f"{role}:{student_id}", User.role == role))
        if user is None:
            continue
        shared = db.scalar(select(Student.id).where(Student.id != student_id,
                           or_(Student.user_id == user.id, Student.parent_user_id == user.id)).limit(1))
        if shared is not None:
            if strict:
                raise HTTPException(409, "پیوند حساب ورود مشترک است؛ قبل از حذف پرونده آن را بررسی کنید.")
            continue
        db.execute(delete(UserSession).where(UserSession.user_id == user.id))
        db.execute(delete(DeviceToken).where(DeviceToken.user_id == user.id, DeviceToken.role == role))
        # Preserve the internal user key for any existing audit references.
        if strict:
            user.username = user.password = user.full_name = None
            user.role = user.sub_role = "retired"



def protect_retired_ledger(db: Session, student_id: int | None) -> None:
    if student_id is not None and db.scalar(select(Student.archive_identity_removed).where(Student.id == student_id)):
        raise HTTPException(409, "اسناد مالی پروندهٔ حذف‌شده برای حسابرسی نگه داشته شده‌اند و از این مسیر قابل تغییر نیستند.")
