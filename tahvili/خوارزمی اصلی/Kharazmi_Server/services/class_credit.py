"""FIN-10: an admin records/revokes a non-cash allocation between enrollments."""
from datetime import datetime, timezone
from typing import Any, cast

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from models import (
    ClassCreditTransfer,
    Course,
    Enrollment,
    Installment,
    Student,
    Transaction,
    TransactionInstallmentAllocation,
    User,
)


class RevokeRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    reason: str = Field(min_length=1, max_length=300)


class TransferRequest(RevokeRequest):
    receipt_id: int = Field(gt=0)
    destination_enrollment_id: int = Field(gt=0)
    amount: int = Field(gt=0, le=2**63 - 1, strict=True)
    operation_key: str = Field(min_length=8, max_length=100)


def allocation_totals(db: Session, enrollment_id: int) -> tuple[dict[str, int], dict[str, int]]:
    outgoing = {"teacher": 0, "institute": 0}
    incoming = outgoing.copy()
    scope = ClassCreditTransfer
    for source, wallet, amount in db.query(
        scope.source_enrollment_id, scope.wallet, func.sum(scope.amount),
    ).filter(scope.revoked_at.is_(None), or_(
        scope.source_enrollment_id == enrollment_id, scope.destination_enrollment_id == enrollment_id,
    )).group_by(scope.source_enrollment_id, scope.wallet).all():
        (outgoing if source == enrollment_id else incoming)[wallet] += int(amount or 0)
    return outgoing, incoming


def lock_live_receipt(db: Session, receipt_id: int) -> None:
    """Acquire the write lock before allocation/refund/edit validation."""
    count = db.query(Transaction).filter(
        Transaction.id == receipt_id, Transaction.is_deleted.is_(False), Transaction.is_reversed.is_(False),
    ).update({Transaction.is_reversed: Transaction.is_reversed}, synchronize_session=False)
    if count != 1:
        db.rollback()
        raise HTTPException(409, "حواله فعال نیست یا قبلاً مسترد شده است")


def protect_backing_receipt(db: Session, receipt_id: int) -> None:
    # Call AFTER the existing receipt claim: rollback also undoes that claim.
    if db.query(ClassCreditTransfer.id).filter_by(receipt_id=receipt_id, revoked_at=None).first():
        db.rollback()
        raise HTTPException(409, "اعتبار این حواله منتقل شده است؛ ابتدا تخصیص اعتبار را در مسیر اختصاصی برگردانید")


def _scope(user: User, student: Student, rows: list[tuple[Enrollment, Course]], receipt: Transaction) -> None:
    branches = {value for value in (student.branch_id, receipt.branch_id,
                *(en.branch_id for en, _ in rows), *(course.branch_id for _, course in rows)) if value is not None}
    if len(branches) > 1 or (user.branch_id is not None and branches - {user.branch_id}):
        raise HTTPException(403, "انتقال اعتبار بین شعبه‌ها مجاز نیست")


def _registration(db: Session, enrollment_id: int | None):
    return db.query(Enrollment, Course).join(Course, Course.id == Enrollment.course_id).filter(
        Enrollment.id == enrollment_id,
    ).first()


def _read(row: ClassCreditTransfer) -> dict:
    return {"id": row.id, "receipt_id": row.receipt_id, "amount": row.amount, "wallet": row.wallet,
            "source_enrollment_id": row.source_enrollment_id, "destination_enrollment_id": row.destination_enrollment_id,
            "student_id": row.student_id, "teacher_id": row.teacher_id, "approved_by": row.approved_by,
            "approved_at": row.approved_at, "reason": row.reason,
            "revoked_by": row.revoked_by, "revoked_at": row.revoked_at, "revocation_reason": row.revocation_reason}


def _credit_limit(db: Session, en: Enrollment, receipt: Transaction, balance: dict) -> int:
    wallet = cast(str, receipt.target_wallet)
    if wallet not in ("teacher", "institute") or receipt.type not in ("deposit", "enrollment_payment"):
        return 0
    if db.query(TransactionInstallmentAllocation.id).filter_by(transaction_id=receipt.id).first():
        return 0
    reserved = db.query(func.sum(ClassCreditTransfer.amount)).filter_by(receipt_id=receipt.id, revoked_at=None).scalar() or 0
    # Do not transfer an incoming allocation onward or reuse it as the receipt's own cash.
    billed = balance[f"billed_{wallet}"]
    if en.is_deleted:
        if en.withdrawal_session_basis is None:
            return 0  # Archived without a reliable charge snapshot.
        billed = int(en.withdrawal_session_basis.get(f"retained_{wallet}", en.withdrawal_session_basis.get(wallet, 0)))
    direct_available = balance[f"paid_{wallet}"] - billed - balance["credit_sent"][wallet]
    return max(0, min(int(receipt.amount or 0) - reserved, direct_available))


def _transfer(db: Session, user: User, data: TransferRequest) -> dict:
    from financial_calculations import calculate_enrollment_debt_breakdown

    # All deployed startup/restore tooling uses SQLite. On other dialects the
    # row lock alone cannot serialize fees posted concurrently to another receipt.
    if db.get_bind().dialect.name != "sqlite":
        raise HTTPException(409, "انتقال اعتبار روی این پایگاه داده پشتیبانی نمی‌شود")
    prior = db.query(ClassCreditTransfer).filter_by(operation_key=data.operation_key).first()
    if prior is not None:
        if prior.approved_by != user.id or (prior.receipt_id, prior.destination_enrollment_id, prior.amount, prior.reason) != (
            data.receipt_id, data.destination_enrollment_id, data.amount, data.reason,
        ):
            raise HTTPException(409, "این کلید قبلاً برای درخواست دیگری استفاده شده است")
    else:
        lock_live_receipt(db, data.receipt_id)
    receipt = db.get(Transaction, data.receipt_id, populate_existing=True)
    assert receipt is not None
    source = _registration(db, receipt.enrollment_id)
    target = _registration(db, data.destination_enrollment_id)
    student = db.get(Student, receipt.student_id) if receipt.student_id else None
    if not source or not target or not student or student.is_deleted:
        raise HTTPException(404, "حواله یا ثبت‌نام معتبر یافت نشد")
    origin, course_a = source
    dest, course_b = target
    _scope(user, student, [(origin, course_a), (dest, course_b)], receipt)
    if prior is not None:
        return _read(prior)
    if (origin.student_id != student.id or dest.student_id != student.id
            or receipt.course_id != course_a.id or course_a.id == course_b.id
            or dest.is_deleted or course_b.is_deleted or not course_a.teacher_id
            or course_a.teacher_id != course_b.teacher_id):
        raise HTTPException(409, "مقصد باید کلاس فعال دیگری از همین شاگرد با همان معلم باشد")
    if any((en.total_tuition or 0) > 0 for en in (origin, dest)) or db.query(Installment.id).filter(
        Installment.is_deleted.is_(False), Installment.enrollment_id.in_((origin.id, dest.id)),
    ).first():
        raise HTTPException(409, "این مسیر فقط برای ثبت‌نام جلسه‌ای بدون اقساط فعال است")
    prior = db.query(ClassCreditTransfer).filter_by(operation_key=data.operation_key).first()
    if prior is not None:
        if prior.approved_by != user.id or (prior.receipt_id, prior.destination_enrollment_id, prior.amount, prior.reason) != (
            data.receipt_id, data.destination_enrollment_id, data.amount, data.reason,
        ):
            raise HTTPException(409, "این کلید قبلاً برای درخواست دیگری استفاده شده است")
        return _read(prior)
    origin_balance = calculate_enrollment_debt_breakdown(db, origin)
    target_balance = calculate_enrollment_debt_breakdown(db, dest)
    available = _credit_limit(db, origin, receipt, origin_balance)
    if data.amount > min(available, target_balance.get(f"debt_{receipt.target_wallet}", 0)):
        raise HTTPException(409, "مبلغ از اعتبار آزادِ حواله یا بدهی همان سهم در مقصد بیشتر است")
    row = ClassCreditTransfer(operation_key=data.operation_key, receipt_id=data.receipt_id,
                              source_enrollment_id=origin.id, destination_enrollment_id=dest.id,
                              student_id=student.id, teacher_id=course_a.teacher_id, wallet=receipt.target_wallet,
                              amount=data.amount, approved_by=user.id, reason=data.reason,
                              approved_at=datetime.now(timezone.utc).replace(tzinfo=None))
    db.add(row)
    db.flush()
    result = _read(row)
    db.commit()
    return result


def transfer(db: Session, user: User, data: TransferRequest) -> dict:
    try:
        return _transfer(db, user, data)
    finally:
        # Also release any lock on an exact replay or a rejected decision.
        if db.in_transaction():
            db.rollback()


def revoke(db: Session, user: User, transfer_id: int, data: RevokeRequest) -> dict:
    try:
        row = db.get(ClassCreditTransfer, transfer_id)
        if row is None:
            raise HTTPException(404, "تخصیص اعتبار یافت نشد")
        receipt = db.get(Transaction, row.receipt_id)
        student = db.get(Student, row.student_id)
        source = _registration(db, row.source_enrollment_id)
        target = _registration(db, row.destination_enrollment_id)
        if not receipt or not student or not source or not target:
            raise HTTPException(409, "سوابق تخصیص کامل نیست")
        _scope(user, student, [source, target], receipt)
        if row.revoked_at is None:
            lock_live_receipt(db, row.receipt_id)
            db.refresh(row)
            if row.revoked_at is None:
                row.revoked_at = datetime.now(timezone.utc).replace(tzinfo=None)
                row.revoked_by = user.id
                row.revocation_reason = data.reason
                db.flush()
                from services.withdrawal_coverage import protect_covered_withdrawal

                protect_covered_withdrawal(db, row.destination_enrollment_id)
                result = _read(row)
                db.commit()
                return result
        return _read(row)
    finally:
        if db.in_transaction():
            db.rollback()


def protect_course_teacher(db: Session, course_id: int) -> None:
    # Run under the same SQLite writer fence as transfer. Do not reattribute
    # an approved transfer to a different teacher by moving either class.
    db.query(Course).filter(Course.id == course_id).update(
        {Course.teacher_id: Course.teacher_id}, synchronize_session=False,
    )
    enrollment_ids: Any = db.query(Enrollment.id).filter(Enrollment.course_id == course_id)
    if db.query(ClassCreditTransfer.id).filter(ClassCreditTransfer.revoked_at.is_(None), or_(
        ClassCreditTransfer.source_enrollment_id.in_(enrollment_ids),
        ClassCreditTransfer.destination_enrollment_id.in_(enrollment_ids),
    )).first():
        db.rollback()
        raise HTTPException(409, "پیش از تغییر معلم، تخصیص فعال اعتبار این کلاس را در مسیر اختصاصی برگردانید")


def options(db: Session, user: User, enrollment_id: int) -> dict:
    from dependencies import display_name
    from financial_calculations import calculate_enrollment_debt_breakdown
    from models import ClassCreditRefund, Teacher
    from services.credit_refunds import max_refundable, refund_view

    source = _registration(db, enrollment_id)
    if not source:
        raise HTTPException(404, "ثبت‌نام یافت نشد")
    en, course = source
    student = db.get(Student, en.student_id)
    if student is None or student.is_deleted:
        raise HTTPException(404, "شاگرد یافت نشد")
    _scope(user, student, [source], Transaction(branch_id=en.branch_id))
    history = db.query(ClassCreditTransfer).filter_by(source_enrollment_id=enrollment_id).order_by(ClassCreditTransfer.id.desc()).all()
    transfers = []
    for row in history:
        dest = _registration(db, row.destination_enrollment_id)
        cash = db.get(Transaction, row.receipt_id)
        if not dest or not cash:
            continue
        try:
            _scope(user, student, [source, dest], cash)
        except HTTPException:
            continue
        transfers.append({**_read(row), "destination_title": dest[1].title})
    refunds = []
    for row, cash in db.query(ClassCreditRefund, Transaction).join(Transaction, Transaction.id == ClassCreditRefund.receipt_id).filter(
        Transaction.enrollment_id == enrollment_id, Transaction.student_id == student.id,
    ).order_by(ClassCreditRefund.id.desc()):
        try:
            _scope(user, student, [source], cash)
        except HTTPException:
            continue
        refunds.append({**refund_view(row), "wallet": cash.target_wallet, "remittance_number": cash.remittance_number})

    offers: list[dict] = []
    refund_offers: list[dict] = []
    teacher = db.get(Teacher, course.teacher_id) if course.teacher_id else None
    response = {"source_title": course.title, "teacher_name": display_name(teacher, "نامشخص"),
                "offers": offers, "transfers": transfers, "refund_offers": refund_offers, "refunds": refunds}
    if (en.total_tuition or 0) > 0 or db.get_bind().dialect.name != "sqlite":
        return response
    installments: Any = db.query(Installment.enrollment_id).filter(Installment.is_deleted.is_(False))
    if installments.filter(Installment.enrollment_id == enrollment_id).first():
        return response
    destinations = db.query(Enrollment, Course).join(Course, Course.id == Enrollment.course_id).filter(
        Enrollment.student_id == student.id, Enrollment.is_deleted.is_(False),
        or_(Enrollment.total_tuition.is_(None), Enrollment.total_tuition == 0),
        ~Enrollment.id.in_(installments), Course.id != course.id,
        Course.teacher_id == course.teacher_id, Course.is_deleted.is_(False),
    ).all()
    balances = [(dest, dest_course, calculate_enrollment_debt_breakdown(db, dest)) for dest, dest_course in destinations]
    receipts = db.query(Transaction).filter_by(enrollment_id=en.id, student_id=student.id, course_id=course.id,
                                              is_deleted=False, is_reversed=False).filter(
        Transaction.amount > 0, Transaction.target_wallet.in_(("teacher", "institute")),
        Transaction.type.in_(("deposit", "enrollment_payment")),
    ).order_by(Transaction.id.desc()).all()
    balance = calculate_enrollment_debt_breakdown(db, en)
    for receipt in receipts:
        try:
            _scope(user, student, [source], receipt)
        except HTTPException:
            continue
        cash_limit = max_refundable(db, en, receipt, balance, student)
        if cash_limit:
            refund_offers.append({"receipt_id": receipt.id, "remittance_number": receipt.remittance_number,
                                  "wallet": receipt.target_wallet, "max_amount": cash_limit})
        if teacher is None:
            continue
        limit = _credit_limit(db, en, receipt, balance)
        if not limit:
            continue
        for dest, dest_course, due in balances:
            try:
                _scope(user, student, [source, (dest, dest_course)], receipt)
            except HTTPException:
                continue
            amount = min(limit, due[f"debt_{receipt.target_wallet}"])
            if amount > 0:
                offers.append({"receipt_id": receipt.id, "remittance_number": receipt.remittance_number,
                               "destination_enrollment_id": dest.id, "destination_title": dest_course.title,
                               "wallet": receipt.target_wallet, "max_amount": amount})
    return response
