"""Read-only attendance guidance; the submission route remains the billing authority."""
from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from dependencies import get_logged_in_teacher
from models import Attendance, Course, SessionLog
from services.jalali_time import now_tehran
from today_summary import jalali_date_string, parse_project_date


def get_status(db: Session, course_id: int, role: str, authorization: str | None,
               requested_date: str | None, session_code: int | None) -> dict:
    teacher = get_logged_in_teacher(db, authorization) if role == "teacher" else None
    if not teacher or teacher.is_deleted or teacher.is_suspended:
        raise HTTPException(403, "وضعیت جلسه فقط برای معلمِ مالک کلاس در دسترس است")
    course = db.scalar(select(Course).where(Course.id == course_id, Course.teacher_id == teacher.id,
                                           Course.is_deleted.is_(False)))
    if course is None:
        raise HTTPException(404, "کلاس در فهرست شما یافت نشد")

    today = now_tehran().date()
    day = parse_project_date(requested_date) if requested_date is not None else today
    if day is None:
        raise HTTPException(422, "تاریخ جلسه معتبر نیست")

    has_attendance = exists().where(Attendance.session_id == SessionLog.id, Attendance.is_deleted.is_(False))
    sessions = db.execute(select(SessionLog.session_code, SessionLog.date, SessionLog.status, has_attendance)
                          .where(SessionLog.course_id == course_id, SessionLog.is_deleted.is_(False))
                          .order_by(SessionLog.id))
    number = 0
    edit_found = False
    edit_number = None
    same_day = False
    registered = None
    for code, stored_date, status, recorded in sessions:
        held = status == "Finished"
        number += int(held)
        if session_code is not None and code == session_code:
            edit_found = True
            edit_number = number if held else None
            stored_day = parse_project_date(stored_date)
            if stored_day is None:
                raise HTTPException(422, "تاریخ ذخیره‌شدهٔ جلسه معتبر نیست")
            day = stored_day
        elif session_code is None and parse_project_date(stored_date) == day:
            same_day = True
            if held and recorded:
                registered = (number, code)

    if session_code is not None:
        if not edit_found:
            raise HTTPException(404, "جلسه در این کلاس یافت نشد")
        kind, next_number, exact_code = "edit", edit_number, None
    elif registered is not None:
        kind, next_number, exact_code = "registered", registered[0], registered[1]
    elif same_day or course.is_suspended or course.is_paused or not course.is_admin_approved:
        kind, next_number, exact_code = "blocked", None, None
    elif day != today:
        kind, next_number, exact_code = "past", None, None
    else:
        kind, next_number, exact_code = "new", number + 1, None
    return {"kind": kind, "date": jalali_date_string(day), "is_today": day == today,
            "number": next_number, "session_code": exact_code}
