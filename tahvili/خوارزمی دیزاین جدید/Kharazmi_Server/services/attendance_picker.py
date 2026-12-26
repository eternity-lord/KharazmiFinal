"""Read-only search for classes eligible to open the attendance screen."""
from typing import cast

from fastapi import HTTPException
from sqlalchemy import and_, func, literal, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from dependencies import get_logged_in_teacher, safe_person_name
from models import Course, Enrollment, Student, Teacher, User

_LETTERS = (("ي", "ی"), ("ى", "ی"), ("ك", "ک"), ("\u200c", " "))
_TRANSLATION = str.maketrans(dict(_LETTERS))
_MEMBERS = (Enrollment.is_deleted.is_(False), Student.is_deleted.is_(False), Student.is_suspended.is_not(True))


def _normalized(column):
    for source, target in _LETTERS:
        column = func.replace(column, source, target)
    return func.trim(column)


def _name_filter(first, last, value: str):
    name = _normalized(func.coalesce(first, "") + " " + func.coalesce(last, ""))
    # Put every token on the same person's name. '%' and '_' are literal characters.
    return and_(*(name.icontains(word, autoescape=True) for word in value.translate(_TRANSLATION).split()))


def search(db: Session, actor: User, role: str, authorization: str | None, *,
           teacher: str, student: str, grade: str, offset: int, limit: int) -> dict:
    scope = [Course.is_deleted.is_(False), Course.is_suspended.is_not(True), Course.is_paused.is_not(True)]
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

    grade_key = grade.translate(_TRANSLATION).strip()
    teacher = teacher.translate(_TRANSLATION).strip()
    student = student.translate(_TRANSLATION).strip()
    show_rosters = bool(teacher or student or grade_key)
    scoped_grades: Select = select(_normalized(Course.grade_level)).where(*scope).distinct()
    grades = sorted(value for value in db.scalars(scoped_grades) if value)
    classes: Select = (
        select(Course.id, Course.title, Course.code, _normalized(Course.grade_level).label("grade"),
               Teacher.first_name, Teacher.last_name)
        .outerjoin(Teacher, Course.teacher_id == Teacher.id)
        .where(*scope)
    )
    if grade_key:
        classes = classes.where(_normalized(Course.grade_level) == grade_key)
    if teacher:
        classes = classes.where(_name_filter(Teacher.first_name, Teacher.last_name, teacher))
    matched = _name_filter(Student.first_name, Student.last_name, student) if student else literal(False)
    if student:
        hits = (select(1).select_from(Enrollment).join(Student, Student.id == Enrollment.student_id)
                .where(Enrollment.course_id == Course.id, *_MEMBERS, matched).correlate(Course))
        classes = classes.where(hits.exists())
    total = db.scalar(select(func.count()).select_from(classes.subquery())) or 0
    rows = db.execute(classes.order_by(Course.id.desc()).offset(offset).limit(limit)).all()
    entries = {row.id: {"id": row.id, "title": (row.title or "").strip(), "code": (row.code or "").strip(),
                        "grade": row.grade or "", "teacher_name": safe_person_name(row.first_name, row.last_name, "نامشخص"),
                        "student_count": 0, "students": [] if show_rosters else None} for row in rows}
    if entries:
        members: Select = (select(Enrollment.course_id).join(Student, Student.id == Enrollment.student_id)
                           .where(Enrollment.course_id.in_(list(entries)), *_MEMBERS))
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
    return {"grades": grades, "can_filter_teacher": can_filter_teacher, "classes": list(entries.values()), "total": total}
