"""Whole-session removals and the teacher-to-admin approval workflow."""

import datetime
from typing import cast

from fastapi import HTTPException
from sqlalchemy import exists, or_
from sqlalchemy.orm import Session, joinedload

from dependencies import display_name, get_logged_in_teacher, resolve_actor_user_id, reverse_session_financial_impacts
from models import Attendance, Course, SessionDeletionRequest, SessionLog, Teacher
from today_summary import parse_project_date

NOT_FOUND = "جلسه مورد نظر یافت نشد"
SETTLED = "این جلسه قبلاً با معلم تسویه شده و قابل حذف نیست؛ برای اصلاح، ابتدا با بخش مالی/تسویه هماهنگ کنید"
DELETED = "جلسه حذف شد. دریافت‌های قبلی حفظ و هزینهٔ جلسه به تفکیک در کیف پول اصلاح شد."
NO_PERMISSION = "فقط مدیر یا معلمِ مالک کلاس به این عملیات دسترسی دارد"


def _course_for_actor(db: Session, course_id: int, role: str, authorization: str | None):
    if role not in ("admin", "teacher"):
        raise HTTPException(403, NO_PERMISSION)
    course = db.query(Course).filter(Course.id == course_id, Course.is_deleted.is_(False)).first()
    if course is None:
        raise HTTPException(404, "کلاس یافت نشد")
    teacher = get_logged_in_teacher(db, authorization) if role == "teacher" else None
    if role == "teacher" and (
        teacher is None or teacher.is_deleted or teacher.is_suspended or teacher.id != course.teacher_id
    ):
        raise HTTPException(403, NO_PERMISSION)
    return teacher


def _billed_attendance(session_id):
    return exists().where(Attendance.session_id == session_id, Attendance.is_billed.is_(True),
                          Attendance.is_deleted.is_(False))


def _pending(session_id):
    return SessionDeletionRequest.session_id == session_id, SessionDeletionRequest.status == "pending"


def list_options(db: Session, course_id: int, role: str, authorization: str | None):
    _course_for_actor(db, course_id, role, authorization)
    rows = db.query(
        SessionLog,
        or_(SessionLog.is_penalty_settled.is_(True), _billed_attendance(SessionLog.id)).label("settled"),
        exists().where(*_pending(SessionLog.id)).label("pending"),
    ).filter(SessionLog.course_id == course_id, SessionLog.is_deleted.is_(False)).all()
    rows.sort(key=lambda row: (parse_project_date(cast(str | None, row[0].date)) or datetime.date.min,
                              cast(int, row[0].id)), reverse=True)
    return {"can_delete_directly": role == "admin", "sessions": [
        {"session_id": session.id, "session_code": session.session_code, "date": session.date,
         "settled": settled, "pending": pending} for session, settled, pending in rows
    ]}


def _lock_session(db: Session, *filters):
    # Lock before reading settlement or charges; this is also the lock order used by
    # rate correction. Request creation and approval use the same order as direct deletion.
    active = db.query(SessionLog).filter(SessionLog.is_deleted.is_(False), *filters)
    active.update({SessionLog.is_deleted: SessionLog.is_deleted}, synchronize_session=False)
    session = active.populate_existing().first()
    if session is None:
        raise HTTPException(404, NOT_FOUND)
    return session


def _check_unsettled(db: Session, session: SessionLog) -> None:
    if session.is_penalty_settled or db.query(_billed_attendance(session.id)).scalar():
        raise HTTPException(409, SETTLED)


def _remove_whole_session(db: Session, session: SessionLog, admin_id: int | None) -> None:
    _check_unsettled(db, session)
    # Unlike payouts already settled with the teacher, student deposits never block
    # removal. Reverse only session charges, leaving receipts and payments intact.
    # Archive the session, all attendance and session charges together; wallet balances
    # are restored atomically. Retain rows so audit and foreign-key history stay valid.
    reverse_session_financial_impacts(cast(int, session.id), db, commit=False)
    session.is_deleted = True  # type: ignore[assignment]  # Legacy Column declaration.
    db.query(SessionDeletionRequest).filter(*_pending(session.id)).update(
        {SessionDeletionRequest.status: "approved", SessionDeletionRequest.decided_by_user_id: admin_id,
         SessionDeletionRequest.decided_at: datetime.datetime.now()}, synchronize_session=False,
    )


def delete_by_code(db: Session, session_code: int, authorization: str | None):
    try:
        session = _lock_session(db, SessionLog.session_code == session_code)
        _remove_whole_session(db, session, resolve_actor_user_id(db, authorization))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"message": DELETED}


def delete_or_request(db: Session, course_id: int, session_id: int, role: str, authorization: str | None):
    try:
        teacher = _course_for_actor(db, course_id, role, authorization)
        session = _lock_session(db, SessionLog.id == session_id, SessionLog.course_id == course_id)
        actor_id = resolve_actor_user_id(db, authorization)
        if role == "admin":
            _remove_whole_session(db, session, actor_id)
            db.commit()
            return {"status": "deleted", "message": DELETED}
        _check_unsettled(db, session)
        if db.query(SessionDeletionRequest.id).filter(*_pending(session_id)).first() is not None:
            raise HTTPException(409, "برای این جلسه یک درخواست حذف در انتظار تأیید است")
        assert teacher is not None  # _course_for_actor already enforced ownership.
        db.add(SessionDeletionRequest(session_id=session_id, requester_teacher_id=cast(int, teacher.id),
                                      requester_user_id=actor_id))
        db.commit()
        return {"status": "pending", "message": "درخواست ثبت شد؛ جلسه فقط پس از تأیید مدیر حذف می‌شود."}
    except Exception:
        db.rollback()
        raise


def list_pending(db: Session):
    rows = db.query(SessionDeletionRequest, SessionLog, Teacher).join(
        SessionLog, SessionDeletionRequest.session_id == SessionLog.id,
    ).join(Teacher, SessionDeletionRequest.requester_teacher_id == Teacher.id).options(
        joinedload(SessionLog.course),
    ).filter(SessionDeletionRequest.status == "pending").order_by(SessionDeletionRequest.id.desc()).all()
    return [{"request_id": request.id, "session_id": session.id, "session_code": session.session_code,
             "date": session.date, "course_title": session.course.title if session.course else "—",
             "requester_name": display_name(teacher, "نامشخص")}
            for request, session, teacher in rows]


def decide(db: Session, request_id: int, approve: bool, authorization: str | None):
    try:
        request = db.get(SessionDeletionRequest, request_id)
        if request is None:
            raise HTTPException(404, "درخواست یافت نشد")
        pending = db.query(SessionDeletionRequest).filter(SessionDeletionRequest.id == request_id,
                                                         SessionDeletionRequest.status == "pending")
        if request.status != "pending":
            raise HTTPException(409, "این درخواست قبلاً تعیین تکلیف شده است")
        # Acquire the session lock before claiming a request (same order as direct delete).
        session = _lock_session(db, SessionLog.id == request.session_id) if approve else None
        if session is not None:
            course = db.query(Course).filter(Course.id == session.course_id, Course.is_deleted.is_(False)).first()
            if course is None or course.teacher_id != request.requester_teacher_id:
                raise HTTPException(409, "کلاس یا مالک آن تغییر کرده است؛ این درخواست را رد کنید")
        admin_id = resolve_actor_user_id(db, authorization)
        if pending.update({SessionDeletionRequest.status: "approved" if approve else "rejected",
                           SessionDeletionRequest.decided_by_user_id: admin_id,
                           SessionDeletionRequest.decided_at: datetime.datetime.now()}, synchronize_session=False) != 1:
            raise HTTPException(409, "این درخواست قبلاً تعیین تکلیف شده است")
        if session is not None:
            _remove_whole_session(db, session, admin_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"message": DELETED if approve else "درخواست رد شد و جلسه دست‌نخورده باقی ماند."}
