"""A teacher plans their existing classes; Course stays the single schedule source."""
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session

from dependencies import safe_person_name
from models import ActivityLog, Attendance, Course, Enrollment, SessionLog, Student, Teacher
from services.scheduling import WEEKDAY_NAMES, check_scheduling_conflicts, parse_time_to_minutes, weekly_days


class ScheduleSelection(BaseModel):
    days: list[Annotated[int, Field(strict=True, ge=0, le=6)]] = Field(min_length=1, max_length=7)
    start_minute: int = Field(strict=True, ge=480, le=1230)

    @field_validator("days")
    @classmethod
    def distinct_days(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("روز تکراری است")
        return sorted(value)


def _scope(teacher: Teacher):
    predicates = [Course.teacher_id == teacher.id, Course.is_deleted.is_(False),
                  Course.is_suspended.is_not(True), Course.is_paused.is_not(True)]
    if teacher.branch_id is not None:
        predicates.append(or_(Course.branch_id == teacher.branch_id, Course.branch_id.is_(None)))
    return predicates


def _time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def list_classes(db: Session, teacher: Teacher) -> dict:
    courses = db.scalars(select(Course).where(*_scope(teacher)).order_by(Course.title, Course.id)).all()
    rows = []
    for course in courses:
        span = parse_time_to_minutes(course.class_time or "")
        rows.append({"id": course.id, "name": (course.title or "").strip() or "کلاس بدون نام",
                     "code": (course.code or "").strip(),
                     "days": weekly_days(course.days_of_week), "start_minute": span[0] if span else None,
                     "end_minute": span[1] if span else None})
    return {"classes": rows}


def save(db: Session, teacher: Teacher, course_id: int, body: ScheduleSelection) -> dict:
    start, end = body.start_minute, body.start_minute + 90
    if start % 30 or not (480 <= start < end <= 840 or 900 <= start < end <= 1320):
        raise HTTPException(422, "زمان شروع باید نیم‌ساعتی باشد و ۹۰ دقیقهٔ کلاس در بازهٔ مجاز جا شود")
    days = ",".join(WEEKDAY_NAMES[index] for index in body.days)
    time = f"{_time(start)}-{_time(end)}"
    try:
        # Claim the SQLite writer lock before inspecting conflicts. A conflict rolls back the update.
        result = db.execute(update(Course).where(Course.id == course_id, *_scope(teacher))
                            .values(days_of_week=days, class_time=time))
        if result.rowcount != 1:
            raise HTTPException(404, "کلاس قابل زمان‌بندی در فهرست شما یافت نشد")
        conflicts = check_scheduling_conflicts(db, teacher.id, days, time, course_id)
        if conflicts:
            names = "، ".join((course.title or course.code or "کلاس بدون نام") for course in conflicts
                               if teacher.branch_id is None or course.branch_id in (None, teacher.branch_id))
            raise HTTPException(409, f"تداخل با کلاس: {names}" if names else "این نوبت با کلاس دیگری تداخل دارد")
        db.add(ActivityLog(admin_username=f"teacher:{teacher.id}", action="teacher_weekly_schedule",
                           target_id=course_id, details=f"{days} | {time}"))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"message": "زمان کلاس در برنامهٔ هفتگی ذخیره شد"}


def roster(db: Session, teacher: Teacher, course_id: int) -> dict:
    if not db.scalar(select(Course.id).where(Course.id == course_id, *_scope(teacher))):
        raise HTTPException(404, "کلاس در فهرست شما یافت نشد")
    held = (SessionLog.course_id == course_id, SessionLog.is_deleted.is_(False), SessionLog.status == "Finished")
    total = db.scalar(select(func.count(SessionLog.id)).where(*held)) or 0
    attended = (select(Attendance.student_id.label("student_id"),
                       func.count(Attendance.id).label("recorded"),
                       func.sum(case((Attendance.status.in_(("Present", "Late")), 1), else_=0)).label("present"))
                .join(SessionLog, SessionLog.id == Attendance.session_id)
                .where(Attendance.is_deleted.is_(False), *held).group_by(Attendance.student_id).subquery())
    student_scope = [Student.is_deleted.is_(False)]
    if teacher.branch_id is not None:
        student_scope.append(or_(Student.branch_id == teacher.branch_id, Student.branch_id.is_(None)))
    rows = db.execute(select(Student.id, Student.first_name, Student.last_name, Student.student_code,
                             attended.c.recorded, attended.c.present)
                      .join(Enrollment, Enrollment.student_id == Student.id)
                      .outerjoin(attended, attended.c.student_id == Student.id)
                      .where(Enrollment.course_id == course_id, Enrollment.is_deleted.is_(False),
                             *student_scope).distinct()
                      .order_by(Student.last_name, Student.first_name, Student.id))
    return {"sessions_held": total, "students": [
        {"name": safe_person_name(first, last, "دانش‌آموز بی‌نام"), "code": str(code) if code is not None else "", "sessions_recorded": recorded or 0,
         "sessions_present": present or 0} for _, first, last, code, recorded, present in rows
    ]}
