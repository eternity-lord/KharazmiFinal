"""Refund only the verified, unused cash share of a class receipt."""
from datetime import datetime, timezone
from typing import Any, cast

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from models import ActivityLog, ClassCreditRefund, Enrollment, Installment, Student, Transaction, User
from services.class_credit import (
    RevokeRequest,
    _credit_limit,
    _registration,
    _scope,
    allocation_totals,
    lock_live_receipt,
)


class CreditRefundRequest(RevokeRequest):
    receipt_id: int = Field(gt=0)
    amount: int = Field(gt=0, le=2**63 - 1, strict=True)
    operation_key: str = Field(min_length=8, max_length=100)


def protect_refund_documents(db: Session, tx: Transaction) -> None:
    if tx.original_receipt_amount is not None or (tx.type == "reversal" and db.query(ClassCreditRefund.id).filter_by(
        refund_transaction_id=tx.id,
    ).first() is not None):
        db.rollback()
        raise HTTPException(409, "حوالهٔ دارای استرداد جزئی و سند برگشت آن قابل ویرایش یا حذف نیستند")


def max_refundable(db: Session, en: Enrollment, tx: Transaction, balance: dict, student: Student) -> int:
    from services.withdrawal_coverage import _coverage

    if (en.total_tuition or 0) > 0 or tx.enrollment_id != en.id or tx.student_id != en.student_id or tx.course_id != en.course_id:
        return 0
    if tx.settlement_id is not None or tx.session_id is not None or not tx.remittance_number:
        return 0
    if db.query(Installment.id).filter_by(enrollment_id=en.id, is_deleted=False).first():
        return 0
    limit = _credit_limit(db, en, tx, balance)
    if not limit:
        return 0
    # Never manufacture refundable cash out of contractual counters, course-only
    # legacy rows or credit approved from another class.
    wallet = cast(str, tx.target_wallet)
    t, i = _coverage(db, en)
    _, incoming = allocation_totals(db, cast(int, en.id))
    covered = balance[f"billed_{wallet}"]
    if en.is_deleted and en.withdrawal_session_basis is not None:
        basis = en.withdrawal_session_basis
        covered = int(basis.get(f"retained_{wallet}", basis.get(wallet, 0)))
    available_wallet = student.wallet_teacher if wallet == "teacher" else student.wallet_institute
    return max(0, min(limit, int(available_wallet or 0), int(en.total_paid or 0),
                      (t if wallet == "teacher" else i) - incoming[wallet] - covered))


def protect_mixed_receipt(db: Session, tx: Transaction) -> None:
    """Called after a full-refund claim; coverage now excludes the claimed row."""
    from financial_calculations import calculate_enrollment_debt_breakdown
    from services.withdrawal_coverage import _coverage

    if tx.original_receipt_amount is not None:
        db.rollback()
        raise HTTPException(409, "ماندهٔ این حواله فقط از مسیر استرداد اعتبار قابل برگشت است")
    if tx.target_wallet not in ("teacher", "institute") or not tx.enrollment_id:
        return
    en = db.get(Enrollment, tx.enrollment_id)
    if en is None or en.is_deleted or (en.total_tuition or 0) > 0 or en.student_id != tx.student_id or en.course_id != tx.course_id:
        return
    balance = calculate_enrollment_debt_breakdown(db, en)
    teacher, institute = _coverage(db, en)
    covered_without = teacher if tx.target_wallet == "teacher" else institute
    needed = balance[f"billed_{tx.target_wallet}"] - covered_without
    if 0 < needed < int(tx.amount or 0):
        db.rollback()
        raise HTTPException(409, "بخشی از این حواله هزینهٔ جلسه است؛ فقط مازاد آن از مسیر استرداد اعتبار قابل برگشت است")


def refund_view(row: ClassCreditRefund) -> dict:
    return {"receipt_id": row.receipt_id, "refund_transaction_id": row.refund_transaction_id,
            "amount": row.amount, "remaining_amount": row.remaining_amount, "reason": row.reason,
            "approved_by": row.approved_by, "approved_at": row.approved_at.isoformat() + "Z"}


def refund(db: Session, user: User, data: CreditRefundRequest) -> dict:
    from dependencies import display_name, get_next_sequence_value
    from financial_calculations import calculate_enrollment_debt_breakdown
    from services.payments import _jalali_now_str
    from services.withdrawal_coverage import protect_covered_withdrawal

    try:
        if db.get_bind().dialect.name != "sqlite":
            raise HTTPException(409, "استرداد اعتبار در این پایگاه داده پشتیبانی نمی‌شود")
        prior = db.query(ClassCreditRefund).filter_by(operation_key=data.operation_key).first()
        if prior is None:
            try:
                lock_live_receipt(db, data.receipt_id)
            except HTTPException:
                # A concurrent successful retry may have exhausted the receipt.
                prior = db.query(ClassCreditRefund).filter_by(operation_key=data.operation_key).first()
                if prior is None:
                    raise
            else:
                prior = db.query(ClassCreditRefund).filter_by(operation_key=data.operation_key).first()
        if prior is not None and (prior.approved_by, prior.receipt_id, prior.amount, prior.reason) != (
            user.id, data.receipt_id, data.amount, data.reason,
        ):
            raise HTTPException(409, "این کلید قبلاً برای درخواست دیگری استفاده شده است")
        tx = db.get(Transaction, data.receipt_id, populate_existing=True)
        source = _registration(db, cast(int | None, tx.enrollment_id)) if tx is not None else None
        student = db.get(Student, tx.student_id) if tx is not None and tx.student_id else None
        if tx is None or source is None or student is None:
            raise HTTPException(404, "حواله یا ثبت‌نام معتبر یافت نشد")
        en, _ = source
        _scope(user, student, [source], tx)
        if prior is not None:
            return refund_view(prior)
        balance = calculate_enrollment_debt_breakdown(db, en)
        if student.is_deleted or data.amount > max_refundable(db, en, tx, balance, student):
            raise HTTPException(409, "مبلغ استرداد از اعتبار مصرف‌نشدهٔ قابل برگشت بیشتر است")
        before = int(tx.amount or 0)
        remaining = before - data.amount
        if tx.original_receipt_amount is None:
            tx.original_receipt_amount = before
        ledger_tx: Any = tx  # Legacy SQLAlchemy Column annotations describe the class, not an instance.
        ledger_tx.amount = remaining
        ledger_tx.is_reversed = remaining == 0
        db.flush()
        protect_covered_withdrawal(db, cast(int, en.id))

        t = data.amount if tx.target_wallet == "teacher" else 0
        i = data.amount - t
        db.query(Student).filter(Student.id == student.id).update({
            Student.wallet_teacher: func.coalesce(Student.wallet_teacher, 0) - t,
            Student.wallet_institute: func.coalesce(Student.wallet_institute, 0) - i,
        }, synchronize_session=False)
        db.refresh(student)
        student.sync_wallet_balance()
        paid: Any = func.coalesce(Enrollment.total_paid, 0)
        db.query(Enrollment).filter(Enrollment.id == en.id).update({
            Enrollment.total_paid: paid - data.amount,
        }, synchronize_session=False)
        reversal = Transaction(student_id=student.id, enrollment_id=en.id, course_id=tx.course_id,
                               branch_id=tx.branch_id, amount=-data.amount, type="reversal",
                               target_wallet=tx.target_wallet, payment_method=tx.payment_method,
                               receipt_class_snapshot=tx.receipt_class_snapshot,
                               share_teacher=-t, share_institute=-i, date=_jalali_now_str(),
                               remittance_number=get_next_sequence_value(db, "remittance_institute", 100001),
                               description=f"استرداد اعتبار مصرف‌نشدهٔ رسید #{tx.id} — {data.reason}")
        db.add(reversal)
        db.flush()
        row = ClassCreditRefund(operation_key=data.operation_key, receipt_id=data.receipt_id,
                                refund_transaction_id=reversal.id, amount=data.amount, remaining_amount=remaining,
                                approved_by=user.id, reason=data.reason,
                                approved_at=datetime.now(timezone.utc).replace(tzinfo=None))
        db.add(row)
        db.add(ActivityLog(admin_username=user.username, action="class_credit_refund", target_id=student.id,
                           target_name=display_name(student, "نامشخص"),
                           details=f"رسید #{tx.id}؛ استرداد {data.amount:,} تومان؛ {data.reason}"))
        result = refund_view(row)
        db.commit()
        return result
    finally:
        if db.in_transaction():
            db.rollback()
