"""Read-only student timeline, ordered globally by normalized event date."""
import datetime
import heapq
import re
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from dependencies import check_student_access, check_user_login, get_db
from models import Attendance, Course, Enrollment, Grade, Installment, SessionLog, Student, Transaction
from today_summary import parse_project_date

router = APIRouter()
EventType = Literal["payment", "absence", "grade", "installment"]
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

class TimelineEvent(BaseModel):
    timestamp: str       # Sorted key (ISO or Jalali normalized)
    type: str            # 'payment', 'absence', 'grade', 'installment'
    title: str           # e.g., "پرداخت ۲,۰۰۰,۰۰۰ تومان"
    subtitle: str        # e.g., "کلاس: ریاضی - آقای رضایی"
    icon_name: str       # e.g., "ic_payment", "ic_absent", "ic_grade"
    color_hex: str       # e.g., "#4CAF50" (Green), "#F44336" (Red)

def _format_amount(amount: int) -> str:
    try:
        return f"{int(amount):,}"
    except Exception:
        return str(amount)

def _normalize_timestamp(raw: str | None) -> str:
    day = parse_project_date(raw)
    if day is None:
        return ""
    match = re.search(r"(?:[ T])(\d{1,2}):(\d{2})(?::(\d{2}))?", (raw or "").translate(_DIGITS))
    if match:
        try:
            hour, minute, second = match.groups()
            clock = datetime.time(int(hour), int(minute), int(second or 0))
            return f"{day.isoformat()} {clock.isoformat(timespec='seconds' if second else 'minutes')}"
        except ValueError:
            pass
    return day.isoformat()


@router.get("/students/{student_id}/timeline", response_model=list[TimelineEvent])
def get_student_timeline(
    student_id: int,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    sub_role: str = Depends(check_user_login),
    event_type: EventType | None = None,
):
    check_student_access(student_id, authorization, db, sub_role)
    if not db.query(Student.id).filter(Student.id == student_id, Student.is_deleted == False).first():
        raise HTTPException(status_code=404, detail="دانش‌آموز یافت نشد")

    # Stream each relevant source; keep only the newest 50 after normalization.
    # ID is only a tie-breaker and never decides which rows enter the date window.
    latest = heapq.nlargest(50, _events(db, student_id, event_type), key=lambda entry: entry[0])
    return [event for _, event in latest]


def _events(db: Session, student_id: int, event_type: EventType | None):
    def event(kind, row_id, rank, date, title, subtitle, icon, color):
        stamp = _normalize_timestamp(date)
        key = (stamp or "", rank, row_id)
        return key, TimelineEvent(timestamp=stamp, type=kind, title=title, subtitle=subtitle,
                                  icon_name=icon, color_hex=color)

    if event_type in (None, "payment"):
        rows = db.query(Transaction).outerjoin(Course, Course.id == Transaction.course_id).outerjoin(
            Enrollment, Enrollment.id == Transaction.enrollment_id).outerjoin(
            SessionLog, SessionLog.id == Transaction.session_id).options(joinedload(Transaction.course)).filter(
                Transaction.student_id == student_id, Transaction.is_deleted.is_not(True),
                Transaction.is_reversed.is_not(True), Course.is_deleted.is_not(True),
                Enrollment.is_deleted.is_not(True), SessionLog.is_deleted.is_not(True)).yield_per(128)
        for row in rows:
            amount = row.amount or 0
            title = f"{'بازگشت' if amount < 0 else 'پرداخت'} {_format_amount(amount)} تومان"
            subtitle = f"کلاس: {row.course.title if row.course else 'نامشخص'}"
            if row.description:
                subtitle += f" — {str(row.description)[:60]}"
            elif row.payment_method:
                subtitle += f" — روش: {row.payment_method}"
            if row.target_wallet:
                subtitle += f" ({row.target_wallet})"
            yield event("payment", row.id, 4, row.date, title, subtitle, "ic_payment", "#4CAF50")

    if event_type in (None, "absence"):
        rows = db.query(Attendance).join(SessionLog, SessionLog.id == Attendance.session_id).join(
            Course, Course.id == SessionLog.course_id).options(joinedload(Attendance.session).joinedload(SessionLog.course)).filter(
                Attendance.student_id == student_id, Attendance.status == "Absent", Attendance.is_deleted.is_not(True),
                SessionLog.is_deleted.is_not(True), Course.is_deleted.is_not(True)).yield_per(128)
        for row in rows:
            session = row.session
            date = session.date or ""
            clock = session.time or session.start_time or ""
            subtitle = f"کلاس: {session.course.title}"
            if date:
                subtitle += f" — تاریخ: {date}"
            if session.session_code:
                subtitle += f" (کد: {session.session_code})"
            yield event("absence", row.id, 3, f"{date} {clock}", "غیبت موجه" if row.excused else "غیبت در جلسه",
                        subtitle, "ic_absent", "#F44336")

    if event_type in (None, "grade"):
        rows = db.query(Grade).outerjoin(Course, Course.id == Grade.course_id).options(joinedload(Grade.course)).filter(
            Grade.student_id == student_id, Course.is_deleted.is_not(True)).yield_per(128)
        for row in rows:
            title = f"نمره {row.score:g}" if row.score is not None else "نمره"
            if row.max_score:
                title += f" از {row.max_score:g}"
            if row.exam_title:
                title += f" — {row.exam_title}"
            subtitle = f"کلاس: {row.course.title if row.course else 'نامشخص'}"
            if row.description:
                subtitle += f" — {str(row.description)[:50]}"
            ratio = float(row.score or 0) / row.max_score if row.max_score and row.max_score > 0 else 1
            color = "#F44336" if ratio < 0.5 else "#FF9800" if ratio < 0.75 else "#4CAF50"
            yield event("grade", row.id, 2, row.date, title, subtitle, "ic_grade", color)

    if event_type in (None, "installment"):
        today = datetime.date.today()
        rows = db.query(Installment).join(Enrollment, Enrollment.id == Installment.enrollment_id).join(
            Course, Course.id == Enrollment.course_id).options(joinedload(Installment.enrollment).joinedload(Enrollment.course)).filter(
                Enrollment.student_id == student_id, Enrollment.is_deleted.is_not(True),
                Installment.is_deleted.is_not(True), Course.is_deleted.is_not(True)).yield_per(128)
        for row in rows:
            amount = _format_amount(row.amount or 0)
            due = parse_project_date(row.due_date)
            if row.is_paid:
                title, color, icon = f"قسط پرداخت شده {amount} تومان", "#4CAF50", "ic_paid"
            elif due and due < today:
                title, color, icon = f"قسط معوق {amount} تومان", "#F44336", "ic_overdue"
            else:
                title, color, icon = f"قسط {amount} تومان — سررسید {row.due_date or 'نامشخص'}", "#FF9800", "ic_installment"
            subtitle = f"کلاس: {row.enrollment.course.title} — سررسید: {row.due_date or 'نامشخص'}"
            if row.paid_at:
                subtitle += f" — پرداخت: {row.paid_at}"
            yield event("installment", row.id, 1, row.due_date, title, subtitle, icon, color)
