"""Read-only search for classes eligible to open the attendance screen."""
from typing import cast

from fastapi import HTTPException
from sqlalchemy import exists, func, literal, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from dependencies import get_logged_in_teacher, safe_person_name
from models import Attendance, Course, Enrollment, SessionLog, Student, Teacher, User
from services.class_people import ACTIVE_CLASSES, ACTIVE_MEMBERS, name_matches, normalize_name, normalized_column
from services.jalali_time import now_tehran
from services.today_attendance import session_date_candidates
from today_summary import parse_project_date


def _attach_teacher_attendance(db: Session, entries: dict[int, dict]) -> None:
    """Two batched reads for the visible page, never per student or per card."""
    today = now_tehran().date()
    sessions = (SessionLog.course_id.in_(entries), SessionLog.is_deleted.is_(False), SessionLog.status == "Finished")
    by_course = select(SessionLog.course_id, func.count(SessionLog.id)).where(*sessions).group_by(SessionLog.course_id)
    counts = {course_id: count for course_id, count in db.execute(by_course)}
    dated = select(SessionLog.course_id, SessionLog.date).where(
        *sessions, session_date_candidates(today),
        exists().where(Attendance.session_id == SessionLog.id, Attendance.is_deleted.is_(False)),
    )
    posted_classes = {course_id for course_id, stored_date in db.execute(dated) if parse_project_date(stored_date) == today}
    for course_id, row in entries.items():
        row["session_count"] = counts.get(course_id, 0)
        row["attendance_taken_today"] = course_id in posted_classes


def search(db: Session, actor: User, role: str, authorization: str | None, *,
           teacher: str, student: str, grade: str, offset: int, limit: int, active_only: bool = False) -> dict:
    scope = list(ACTIVE_CLASSES)
    if active_only:
        scope.append(Course.is_admin_approved.is_(True))
    can_filter_teacher = role in {"admin", "secretary"}
    if role == "teacher":
        owner = get_logged_in_teacher(db, authorization)
        if owner is None or owner.is_deleted or owner.is_suspended:
            raise HTTPException(403, "دسترسی معلم معتبر نیست")
        scope.extend((Course.teacher_id == owner.id, Course.is_admin_approved.is_(True)))
        if teacher.strip():
            raise HTTPException(403, "فیلتر معلم برای این حساب مجاز نیست")
    elif can_filter_teacher:
        branch = cast(int | None, actor.branch_id)
        if branch is not None:
            scope.append(Course.branch_id == branch)
        elif role == "secretary":
            raise HTTPException(403, "شعبهٔ حساب مشخص نیست")
    else:
        raise HTTPException(403, "دسترسی به انتخاب کلاس مجاز نیست")

    grade_key = normalize_name(grade)
    teacher = normalize_name(teacher)
    student = normalize_name(student)
    show_rosters = role == "teacher" or bool(teacher or student or grade_key)
    scoped_grades: Select = select(func.trim(normalized_column(Course.grade_level))).where(*scope).distinct()
    grades = sorted(value for value in db.scalars(scoped_grades) if value)
    classes: Select = (
        select(Course.id, Course.title, Course.code, func.trim(normalized_column(Course.grade_level)).label("grade"),
               Teacher.first_name, Teacher.last_name)
        .outerjoin(Teacher, Course.teacher_id == Teacher.id)
        .where(*scope)
    )
    if grade_key:
        classes = classes.where(func.trim(normalized_column(Course.grade_level)) == grade_key)
    if teacher:
        classes = classes.where(name_matches(Teacher.first_name, Teacher.last_name, teacher))
    matched = name_matches(Student.first_name, Student.last_name, student) if student else literal(False)
    if student:
        hits = (select(1).select_from(Enrollment).join(Student, Student.id == Enrollment.student_id)
                .where(Enrollment.course_id == Course.id, Enrollment.is_suspended.is_(False), *ACTIVE_MEMBERS, matched).correlate(Course))
        classes = classes.where(hits.exists())
    total = db.scalar(select(func.count()).select_from(classes.subquery())) or 0
    rows = db.execute(classes.order_by(Course.id.desc()).offset(offset).limit(limit)).all()
    entries = {row.id: {"id": row.id, "title": (row.title or "").strip(), "code": (row.code or "").strip(),
                        "grade": row.grade or "", "teacher_name": safe_person_name(row.first_name, row.last_name, "نامشخص"),
                        "student_count": 0, "students": [] if show_rosters else None} for row in rows}
    if entries:
        members: Select = (select(Enrollment.course_id).join(Student, Student.id == Enrollment.student_id)
                           .where(Enrollment.course_id.in_(list(entries)), Enrollment.is_suspended.is_(False), *ACTIVE_MEMBERS))
        if show_rosters:
            roster = (members.add_columns(Student.id, Student.first_name, Student.last_name, matched.label("matches"))
                      .distinct().order_by(Student.last_name, Student.first_name, Student.id))
            for course_id, _, first, last, matches in db.execute(roster):
                entry = entries[course_id]
                entry["students"].append({"name": safe_person_name(first, last, "دانش‌آموز بی‌نام"), "matches": bool(matches)})
                entry["student_count"] += 1
        else:
            counts = members.add_columns(func.count(Student.id.distinct())).group_by(Enrollment.course_id)
            for course_id, count in db.execute(counts):
                entries[course_id]["student_count"] = count
        if role == "teacher":
            _attach_teacher_attendance(db, entries)
    return {"grades": grades, "can_filter_teacher": can_filter_teacher, "classes": list(entries.values()), "total": total}
