"""Review backdated attendance before posting any session or financial entries."""

import datetime
import json
from collections.abc import Sequence
from typing import cast

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dependencies import (
    display_name,
    get_logged_in_teacher,
    resolve_actor_user_id,
    resolve_effective_sub_role,
    validate_session_items_membership,
)
from financial_calculations import calculate_enrollment_debt_breakdown
from models import (
    ActivityLog,
    Course,
    Enrollment,
    MissedSessionRequest,
    Notification,
    SessionLog,
    Student,
    Teacher,
    Transaction,
    User,
)
from schemas import AttendanceSubmitData
from services import session_deletions, session_submission
from services.class_teacher_rates import teacher_rate_for_session
from services.jalali_time import now_tehran
from today_summary import jalali_date_string, parse_project_date


class DateCorrection(BaseModel):
    date: str
    original_date: str


class RequestBody(AttendanceSubmitData):
    enrollment_ids: list[int] = Field(min_length=1)


class Charge(BaseModel):
    student_id: int
    teacher: int
    institute: int
    teacher_credit: int
    institute_credit: int


class Decision(BaseModel):
    approve: bool
    confirm_tariffs: bool = False
    charges: list[Charge] | None = None


DUPLICATE = "جلسهٔ فعال این کلاس در این تاریخ قبلاً ثبت شده است؛ از تاریخچه، جلسهٔ موجود را باز کنید."


def _day(raw: str, *, past: bool = False) -> datetime.date:
    day = parse_project_date(raw)
    today = now_tehran().date()
    if day is None or day > today or (past and day == today):
        raise HTTPException(422, "تاریخ شمسی معتبرِ گذشته را انتخاب کنید" if past else "تاریخ جلسه نباید نامعتبر یا در آینده باشد")
    return day


def _course(db: Session, course_id: int, role: str, auth: str | None) -> Course:
    session_deletions._course_for_actor(db, course_id, role, auth)
    course = db.get(Course, course_id)
    assert course is not None
    if course.is_suspended or course.is_paused:
        raise HTTPException(409, "کلاس متوقف یا معلق است؛ تغییر جلسه ممکن نیست")
    return course


def _actor(db: Session, auth: str | None) -> int:
    actor = resolve_actor_user_id(db, auth)
    if actor is None:
        raise HTTPException(401, "حساب کاربر یافت نشد")
    return actor


def _assert_free(db: Session, course_id: int, day: datetime.date, *, exclude: int | None = None) -> None:
    filters = [SessionLog.course_id == course_id, SessionLog.is_deleted.is_(False)]
    if exclude is not None:
        filters.append(SessionLog.id != exclude)
    dates: Sequence[str | None] = db.scalars(select(SessionLog.date).where(*filters)).all()
    if any(parse_project_date(raw) == day for raw in dates):
        raise HTTPException(409, DUPLICATE)


def classes(db: Session, role: str, auth: str | None) -> list[dict]:
    query = db.query(Course).filter(Course.is_deleted.is_(False), Course.is_suspended.is_(False), Course.is_paused.is_(False))
    if role == "teacher":
        teacher = get_logged_in_teacher(db, auth)
        if not teacher or teacher.is_deleted or teacher.is_suspended:
            raise HTTPException(403, "دسترسی معلم معتبر نیست")
        query = query.filter(Course.teacher_id == teacher.id)
    elif role != "admin":
        raise HTTPException(403, "فقط مدیر یا معلم کلاس می‌تواند درخواست ثبت کند")
    return [{"id": c.id, "title": c.title, "code": c.code} for c in query.order_by(Course.title, Course.id).all()]


def _roster(db: Session, course_id: int, day: datetime.date) -> list[dict]:
    pairs = (db.query(Enrollment, Student).join(Student, Student.id == Enrollment.student_id)
             .filter(Enrollment.course_id == course_id)
             .order_by(Enrollment.is_deleted, Student.last_name, Student.first_name, Enrollment.id.desc()).all())
    roster = []
    seen = set()
    for enrollment, student in pairs:
        if student.id in seen:
            continue
        seen.add(student.id)
        registered = parse_project_date(enrollment.register_date)
        if enrollment.is_deleted or enrollment.is_suspended or student.is_deleted or student.is_suspended:
            eligibility = "archived"
        elif registered is None:
            eligibility = "unverified"
        elif registered > day:
            eligibility = "later"
        else:
            eligibility = "eligible"
        roster.append({"enrollment_id": enrollment.id, "student_id": student.id,
                       "name": display_name(student, "دانش‌آموز"), "student_code": student.student_code,
                       "eligibility": eligibility, "register_date": enrollment.register_date})
    return roster


def roster_for_actor(db: Session, course_id: int, raw: str, role: str, auth: str | None) -> dict:
    course = _course(db, course_id, role, auth)
    day = _day(raw, past=True)
    _assert_free(db, course_id, day)
    return {"date": jalali_date_string(day), "students": _roster(db, course_id, day),
            "fixed_teacher": teacher_rate_for_session(course, day).fixed_total is not None}


def _selection(db: Session, data: RequestBody, day: datetime.date) -> dict:
    wanted = {item.student_id for item in data.items}
    rows = {row["student_id"]: row for row in _roster(db, data.course_id, day) if row["student_id"] in wanted}
    if (len(wanted) != len(data.items) or wanted != rows.keys()
            or len(data.enrollment_ids) != len(wanted)
            or set(data.enrollment_ids) != {row["enrollment_id"] for row in rows.values()}
            or any(row["eligibility"] not in ("eligible", "unverified") for row in rows.values())):
        raise HTTPException(422, "فهرست عضویت در تاریخ جلسه معتبر نیست؛ ثبت‌نام‌های بعدی یا بایگانی‌شده قابل شارژ خودکار نیستند")
    validate_session_items_membership(db, data.course_id, data.items)
    return rows


def _notice(db: Session, user_id: int, role: str, kind: str, title: str, body: str, request_id: int) -> None:
    # In-app notifications are part of the same transaction. No old absence SMS or pre-commit push.
    db.add(Notification(recipient_user_id=user_id, recipient_role=role, type=kind, title=title,
                        body=body, data=str(request_id), priority=2))


def request_session(db: Session, data: RequestBody, role: str, auth: str | None) -> dict:
    course = _course(db, data.course_id, role, auth)
    day = _day(data.date, past=True)
    _assert_free(db, data.course_id, day)
    _selection(db, data, day)
    teacher = get_logged_in_teacher(db, auth) if role == "teacher" else None
    data.date = jalali_date_string(day)
    request = MissedSessionRequest(course_id=data.course_id, date=data.date, requester_user_id=_actor(db, auth),
                                   requester_teacher_id=teacher.id if teacher else None, payload=data.model_dump_json())
    try:
        db.add(request)
        db.flush()
        name = display_name(teacher, "مدیر")
        for user in db.query(User).all():
            if resolve_effective_sub_role(user) == "admin":
                _notice(db, cast(int, user.id), "admin", "missed_session_request", "درخواست جلسهٔ جاافتاده",
                        f"{name} — {course.title} — {data.date}؛ برای بررسی لمس کنید.", request.id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "برای این کلاس و تاریخ یک درخواست در انتظار بررسی است") from exc
    return {"request_id": request.id, "message": "درخواست برای بررسی مدیر ثبت شد؛ هنوز جلسه یا بدهی ایجاد نشده است."}


def _quote(db: Session, course: Course, data: RequestBody, day: datetime.date, roster: dict) -> tuple[list[Charge], str]:
    rate = teacher_rate_for_session(course, day)
    present = [item for item in data.items if item.status in ("Present", "Late")]
    unexcused = sum(item.status == "Absent" and not item.excused and bool(course.rule_calc_absent) for item in data.items)
    shares = session_submission._quote_session(db, course, data, len(present), unexcused, rate)
    charges = []
    index = 0
    for item in data.items:
        teacher, institute = session_submission._allocated_shares(shares, item, index, bool(course.rule_calc_absent))
        if item.status in ("Present", "Late"):
            index += 1
        enrollment = db.get(Enrollment, roster[item.student_id]["enrollment_id"])
        balances = calculate_enrollment_debt_breakdown(db, enrollment)
        charges.append(Charge(student_id=item.student_id, teacher=teacher, institute=institute,
                              teacher_credit=min(teacher, balances["credit_teacher"]),
                              institute_credit=min(institute, balances["credit_institute"])))
    return charges, "historical" if course.teacher_rate_history else "unverified"


def _review(db: Session, request: MissedSessionRequest, course: Course, data: RequestBody):
    day = _day(data.date, past=True)
    if request.requester_teacher_id is not None:
        teacher = db.get(Teacher, request.requester_teacher_id)
        if request.requester_teacher_id != course.teacher_id or not teacher or teacher.is_deleted or teacher.is_suspended:
            raise HTTPException(409, "مالکیت یا وضعیت معلم تغییر کرده؛ درخواست را رد کنید")
    _assert_free(db, data.course_id, day)
    roster = _selection(db, data, day)
    charges, rate_source = _quote(db, course, data, day, roster)
    return roster, charges, rate_source, day


def _get_request(db: Session, request_id: int) -> MissedSessionRequest:
    request = db.get(MissedSessionRequest, request_id)
    if request is None:
        raise HTTPException(404, "درخواست یافت نشد")
    return request


def detail(db: Session, request_id: int) -> dict:
    request = _get_request(db, request_id)
    data = RequestBody.model_validate_json(request.payload)
    course = db.get(Course, request.course_id)
    roster = {row["student_id"]: row for row in _roster(db, data.course_id, _day(data.date, past=True))}
    result = {"request_id": request.id, "course_id": request.course_id, "status": request.status, "date": request.date,
              "course_title": course.title if course else "—", "session_id": request.session_id,
              "requester_name": display_name(db.get(Teacher, request.requester_teacher_id), "معلم") if request.requester_teacher_id else "مدیر",
              "submitted_at": jalali_date_string(request.created_at.date()) + request.created_at.strftime(" %H:%M UTC"),
              "items": [{**item.model_dump(), "name": roster.get(item.student_id, {}).get("name", "—"),
                         "eligibility": roster.get(item.student_id, {}).get("eligibility", "archived")} for item in data.items],
              "charges": [], "quote_error": None, "rate_source": None}
    if request.status == "pending":
        try:
            course = _course(db, data.course_id, "admin", None)
            _, charges, rate_source, _ = _review(db, request, course, data)
            result.update(charges=charges, rate_source=rate_source)
        except HTTPException as exc:
            result["quote_error"] = exc.detail
    return result


def decide(db: Session, request_id: int, decision: Decision, auth: str | None) -> dict:
    request = _get_request(db, request_id)
    actor = _actor(db, auth)
    pending = db.query(MissedSessionRequest).filter(MissedSessionRequest.id == request_id, MissedSessionRequest.status == "pending")
    try:
        if pending.update({MissedSessionRequest.status: "approved" if decision.approve else "rejected",
                           MissedSessionRequest.decided_by_user_id: actor, MissedSessionRequest.decided_at: datetime.datetime.utcnow()},
                          synchronize_session="fetch") != 1:
            raise HTTPException(409, "این درخواست قبلاً تعیین تکلیف شده است")
        if decision.approve:
            db.query(Course).filter(Course.id == request.course_id).update({Course.id: Course.id}, synchronize_session=False)
            course = _course(db, request.course_id, "admin", auth)
            data = RequestBody.model_validate_json(request.payload)
            db.execute(select(Student.id).where(Student.id.in_([item.student_id for item in data.items]))
                       .order_by(Student.id).with_for_update()).all()
            _, charges, _, day = _review(db, request, course, data)
            if not decision.confirm_tariffs or decision.charges != charges:
                raise HTTPException(409, "پیش‌نمایش مالی تغییر کرده یا تعرفه‌ها تأیید نشده‌اند؛ درخواست را دوباره باز کنید")
            result = session_submission.submit_session_and_calculate(
                data, db, auth, "admin", _teacher_rate=teacher_rate_for_session(course, day), _approval=True,
            )
            request.session_id = result["session_id"]
        message = "جلسهٔ جاافتاده ثبت شد." if decision.approve else "درخواست رد شد؛ هیچ جلسه یا بدهی‌ای ثبت نشد."
        if request.requester_teacher_id is not None:
            _notice(db, request.requester_user_id, "teacher", "missed_session_result", "نتیجهٔ درخواست جلسهٔ جاافتاده",
                    f"{request.date} — {message}", request.id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"message": message, "session_id": request.session_id}


def correct_date(db: Session, code: int, data: DateCorrection, role: str, auth: str | None) -> dict:
    try:
        existing = db.query(SessionLog).filter(SessionLog.session_code == code, SessionLog.is_deleted.is_(False)).first()
        if existing is None:
            raise HTTPException(404, "جلسه یافت نشد")
        _course(db, cast(int, existing.course_id), role, auth)
        session = session_deletions._lock_session(db, SessionLog.id == existing.id)
        if session.is_penalty_settled or db.query(session_deletions._billed_attendance(session.id)).scalar():
            raise HTTPException(409, "این جلسه تسویه شده است؛ اصلاح تاریخ باید از طریق بخش مالی بررسی شود")
        old = cast(str | None, session.date)
        if old != data.original_date:
            raise HTTPException(409, "تاریخ جلسه تغییر کرده؛ صفحه را دوباره باز کنید")
        day = _day(data.date)
        _assert_free(db, cast(int, session.course_id), day, exclude=cast(int, session.id))
        new = jalali_date_string(day)
        if new != old:
            actor = _actor(db, auth)
            session.date = new
            # Move only the system-generated charge date, never a receipt, refund or payout date.
            db.query(Transaction).filter(Transaction.session_id == session.id, Transaction.type == "session_charge",
                                         Transaction.is_deleted.is_(False), Transaction.is_reversed.is_not(True)).update({Transaction.date: new}, synchronize_session="fetch")
            db.add(ActivityLog(action="session_date_correction", admin_username=f"{role}:{actor}", target_id=session.id,
                               details=json.dumps({"before": old, "after": new})))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, DUPLICATE) from exc
    except Exception:
        db.rollback()
        raise
    return {"date": new, "message": "تاریخ برگزاری اصلاح شد؛ مبالغ و پرداخت‌ها تغییر نکردند."}
