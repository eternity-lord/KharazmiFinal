"""Read-only cash history for one class, separate from active roster balances."""
from collections import Counter, defaultdict
from typing import cast

from sqlalchemy import ColumnElement, and_, func, or_
from sqlalchemy.orm import Session

from models import Enrollment, Transaction
from today_summary import gregorian_to_jalali, parse_project_date


def _receipt_shares(tx: Transaction, amount: int) -> tuple[int, int] | None:
    if tx.target_wallet == "teacher":
        return amount, 0
    if tx.target_wallet == "institute" or (tx.type == "enrollment_payment" and not tx.target_wallet):
        return 0, amount
    if tx.target_wallet == "both":
        teacher, institute = int(tx.share_teacher or 0), int(tx.share_institute or 0)
        if teacher >= 0 and institute >= 0 and teacher + institute == amount:
            return teacher, institute
    return None


def class_collection_summary(db: Session, course_id: int, active_billed: dict[int, tuple[int, int]]) -> dict:
    enrollments = db.query(Enrollment).filter(Enrollment.course_id == course_id).all()
    by_id = {cast(int, e.id): e for e in enrollments}
    by_student: dict[int, list[int]] = defaultdict(list)
    active_count = Counter(cast(int, e.student_id) for e in enrollments if not e.is_deleted)
    for enrollment in enrollments:
        by_student[cast(int, enrollment.student_id)].append(cast(int, enrollment.id))

    # A real enrollment link overrides a stale course tag. Unassigned wallet money is excluded.
    signed_amount = cast(ColumnElement[int], Transaction.amount)
    gross = func.coalesce(Transaction.original_receipt_amount, signed_amount)
    receipts = db.query(Transaction).filter(
        or_(
            Transaction.enrollment_id.in_(db.query(Enrollment.id).filter(Enrollment.course_id == course_id)),
            and_(Transaction.enrollment_id.is_(None), Transaction.course_id == course_id),
        ),
        Transaction.is_deleted.is_(False),
        Transaction.settlement_id.is_(None),
        or_(
            and_(Transaction.type.in_(("deposit", "enrollment_payment", "tuition")), gross > 0),
            and_(Transaction.type == "reversal", signed_amount < 0, Transaction.student_id.is_not(None)),
        ),
    ).all()
    months: dict[str | None, list[int]] = defaultdict(lambda: [0, 0])
    received = refunded = unknown = 0
    outstanding: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for tx in receipts:
        amount = int(tx.amount)
        day = parse_project_date(tx.date)
        month = None
        if day is not None:
            year, number, _ = gregorian_to_jalali(day)
            month = f"{year:04d}/{number:02d}"
        if amount < 0:
            refunded -= amount
            months[month][1] -= amount
            continue
        face = tx.original_receipt_amount if tx.original_receipt_amount is not None else amount
        received += face  # Show the actual inflow in its original month.
        months[month][0] += face
        if tx.is_reversed:
            continue
        if tx.enrollment_id is not None:
            enrollment_id = tx.enrollment_id
            if by_id[enrollment_id].student_id != tx.student_id:
                unknown += amount
                continue
        else:
            possible = by_student.get(tx.student_id, [])
            if len(possible) != 1:
                unknown += amount
                continue
            enrollment_id = possible[0]
        shares = _receipt_shares(tx, amount)
        if shares is None:
            unknown += amount
            continue
        outstanding[enrollment_id][0] += shares[0]
        outstanding[enrollment_id][1] += shares[1]

    from services.class_credit import allocation_totals

    applied = unused = sent = applied_incoming = 0
    for enrollment_id, enrollment in by_id.items():
        paid_t, paid_i = outstanding.get(enrollment_id, (0, 0))
        outgoing, incoming = allocation_totals(db, enrollment_id)
        sent += sum(outgoing.values())
        paid_t -= outgoing["teacher"]
        paid_i -= outgoing["institute"]
        if not (paid_t or paid_i or any(incoming.values())):
            continue
        basis = active_billed.get(enrollment_id) if active_count[enrollment.student_id] == 1 else None
        if enrollment.is_deleted:
            snapshot = enrollment.withdrawal_session_basis
            if isinstance(snapshot, dict):
                teacher, institute = snapshot.get("teacher"), snapshot.get("institute")
                if isinstance(teacher, int) and isinstance(institute, int):
                    basis = (teacher, institute)
        if basis is None:
            unknown += paid_t + paid_i
            continue
        covered_teacher = min(paid_t, max(0, basis[0]))
        covered_institute = min(paid_i, max(0, basis[1]))
        covered = covered_teacher + covered_institute
        applied_incoming += (min(incoming["teacher"], max(0, basis[0] - covered_teacher))
                             + min(incoming["institute"], max(0, basis[1] - covered_institute)))
        applied += covered
        remaining = paid_t + paid_i - covered
        if (enrollment.total_tuition or 0) > 0:
            # An old contractual balance may account for the remainder. Don't call it credit.
            unknown += remaining
        else:
            unused += remaining

    return {
        "received": received,
        "refunded": refunded,
        "net_received": received - refunded,
        "applied_to_sessions": applied,
        "unused_credit": unused,
        "credit_transferred_out": sent,
        "credit_applied_from_other_classes": applied_incoming,
        "unclassified": unknown,
        "months": [
            {"month": month, "received": amounts[0], "refunded": amounts[1]}
            for month, amounts in sorted(months.items(), key=lambda item: item[0] or "")
        ],
    }
