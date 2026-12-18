"""Read-only student and past-session lookup for the attendance editor."""
import datetime
from typing import cast

from fastapi import HTTPException
from sqlalchemy import exists, or_
from sqlalchemy.orm import Session

from dependencies import display_name, get_logged_in_teacher
from models import Attendance, Course, SessionLog, Student, Teacher
from services.branch_scope import get_user_branch_filter
from services.session_deletions import _billed_attendance, _pending
from services.student_search import normalize_search, student_identity_matches
from today_summary import parse_project_date


def _lookup_filters(db: Session, role: str, authorization: str | None) -> tuple:
    if role not in ("admin", "secretary", "teacher"):
        raise HTTPException(403, "دسترسی به جست‌وجوی جلسات مجاز نیست")
    filters = (Attendance.is_deleted.is_(False), SessionLog.is_deleted.is_(False),
               Course.is_deleted.is_(False), Student.is_deleted.is_(False))
    if role == "teacher":
        teacher = get_logged_in_teacher(db, authorization)
        if teacher is None or teacher.is_deleted or teacher.is_suspended:
            raise HTTPException(403, "فقط معلم فعال به جلسات کلاس خودش دسترسی دارد")
        filters += (Course.teacher_id == teacher.id,)
    branch = get_user_branch_filter(db, authorization, None)
    if branch is not None:
        # Legacy records may omit the branch but must still belong to this session/course.
        filters += (or_(Course.branch_id.is_(None), Course.branch_id == branch),
                    or_(Student.branch_id.is_(None), Student.branch_id == branch))
    return filters


def find_students(db: Session, query: str, role: str, authorization: str | None):
    filters = _lookup_filters(db, role, authorization)
    term = normalize_search(query)
    if not term:
        return []
    has_session = exists().where(Attendance.student_id == Student.id, SessionLog.id == Attendance.session_id,
                                 Course.id == SessionLog.course_id, *filters).correlate(Student)
    students = db.query(Student).filter(student_identity_matches(term), has_session).order_by(
        Student.last_name, Student.first_name, Student.id,
    ).limit(50).all()
    return [{"id": row.id, "name": display_name(row, "نامشخص"), "student_code": row.student_code} for row in students]


def sessions_for_student(db: Session, student_id: int, role: str, authorization: str | None):
    filters = _lookup_filters(db, role, authorization)
    rows = db.query(
        SessionLog, Course, Teacher,
        or_(SessionLog.is_penalty_settled.is_(True), _billed_attendance(SessionLog.id).correlate(SessionLog)).label("settled"),
        exists().where(*_pending(SessionLog.id)).label("pending"),
    ).select_from(SessionLog).join(Course, Course.id == SessionLog.course_id).join(
        Attendance, Attendance.session_id == SessionLog.id,
    ).join(Student, Student.id == Attendance.student_id).outerjoin(Teacher, Teacher.id == Course.teacher_id).filter(
        Student.id == student_id, *filters,
    ).all()
    rows.sort(key=lambda row: (parse_project_date(cast(str | None, row[0].date)) or datetime.date.min,
                              cast(int, row[0].id)), reverse=True)
    return {"can_delete_directly": role == "admin", "sessions": [
        {"session_id": session.id, "course_id": course.id, "session_code": session.session_code,
         "date": session.date, "course_title": course.title, "course_code": course.code,
         "teacher_name": display_name(teacher, ""), "settled": settled, "pending": pending,
         "can_edit": session.session_code is not None and not settled and not course.is_suspended,
         "can_delete": not settled and (role == "admin" or (role == "teacher" and not pending))}
        for session, course, teacher, settled, pending in rows
    ]}
