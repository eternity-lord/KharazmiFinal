"""A teacher plans their existing classes; Course stays the single schedule source."""
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session

from dependencies import safe_person_name
from models import ActivityLog, Attendance, Course, CourseWeeklySlot, Enrollment, SessionLog, Student, Teacher
from services.class_gender import normalize_class_gender
from services.class_people import ACTIVE_MEMBERS, name_matches, normalize_name
from services.scheduling import (
    WEEKDAY_NAMES, check_scheduling_conflicts, extra_weekly_slots, overlaps_weekly_slot,
    parse_time_to_minutes, primary_weekly_slots, weekly_days,
)


FIRST_START = 8 * 60
MORNING_END = 14 * 60
AFTERNOON_START = 15 * 60
LAST_END = 22 * 60 + 30
SLOT_LENGTH = 90
LAST_START = LAST_END - SLOT_LENGTH


def _valid_start(start: int) -> bool:
    end = start + SLOT_LENGTH
    return start % 30 == 0 and (FIRST_START <= start < end <= MORNING_END or AFTERNOON_START <= start < end <= LAST_END)


class ScheduleSelection(BaseModel):
    days: list[Annotated[int, Field(strict=True, ge=0, le=6)]] = Field(min_length=1, max_length=7)
    start_minute: int = Field(strict=True, ge=FIRST_START, le=LAST_START)

    @field_validator("days")
    @classmethod
    def distinct_days(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("روز تکراری است")
        return sorted(value)


class SlotSelection(BaseModel):
    start_minute: int = Field(strict=True, ge=FIRST_START, le=LAST_START)
    course_id: int = Field(strict=True, gt=0)
    previous_course_id: int | None = Field(default=None, strict=True, gt=0)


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
    extra = extra_weekly_slots(db, [course.id for course in courses])
    rows = []
    for course in courses:
        span = parse_time_to_minutes(course.class_time or "")
        rows.append({"id": course.id, "name": (course.title or "").strip() or "کلاس بدون نام",
                     "code": (course.code or "").strip(),
                     "days": weekly_days(course.days_of_week), "start_minute": span[0] if span else None,
                     "end_minute": span[1] if span else None,
                     "extra_slots": [{"day": day, "start_minute": start, "end_minute": end}
                                     for day, start, end in extra.get(course.id, [])]})
    return {"classes": rows}


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _picker_text(value: str) -> str:
    return " ".join(normalize_name(value).translate(_DIGITS).casefold().split())


def slot_choices(db: Session, teacher: Teacher, day: int, start: int, previous_id: int | None, query: str) -> dict:
    end = start + SLOT_LENGTH
    if not _valid_start(start):
        raise HTTPException(422, "این بازه برای یک کلاس ۹۰ دقیقه‌ای معتبر نیست")
    scope = _scope(teacher)
    scoped_ids = select(Course.id).where(*scope)
    courses = db.scalars(select(Course).where(*scope).order_by(Course.title, Course.id)).all()
    extra = extra_weekly_slots(db, [course.id for course in courses])
    if previous_id is not None:
        previous = next((course for course in courses if course.id == previous_id), None)
        if previous is None:
            raise HTTPException(404, "کلاس قبلی در فهرست شما یافت نشد")
        if (day, start, end) not in primary_weekly_slots(previous) + extra.get(previous.id, []):
            raise HTTPException(409, "نوبت تغییر کرده است؛ جدول را تازه‌سازی کنید")
    active_members = [Enrollment.course_id.in_(scoped_ids), Enrollment.is_suspended.is_not(True), *ACTIVE_MEMBERS]
    if teacher.branch_id is not None:
        active_members.append(or_(Student.branch_id == teacher.branch_id, Student.branch_id.is_(None)))
    counts = dict(db.execute(select(Enrollment.course_id, func.count(Enrollment.student_id.distinct()))
                             .join(Student, Student.id == Enrollment.student_id)
                             .where(*active_members).group_by(Enrollment.course_id)).all())
    terms = _picker_text(query).split()
    matched: dict[int, list[str]] = {}
    if terms:
        names = (select(Enrollment.course_id, Student.id, Student.first_name, Student.last_name)
                 .join(Student, Student.id == Enrollment.student_id)
                 .where(*active_members, name_matches(Student.first_name, Student.last_name, normalize_name(query)))
                 .distinct().order_by(Student.last_name, Student.first_name, Student.id))
        for course_id, _, first, last in db.execute(names):
            matched.setdefault(course_id, []).append(safe_person_name(first, last, "دانش‌آموز بی‌نام"))

    blocked = bool(check_scheduling_conflicts(
        db, teacher.id, WEEKDAY_NAMES[day], f"{_time(start)}-{_time(end)}",
        exclude_occurrence=(previous_id, day, start, end) if previous_id is not None else None,
    ))
    choices = []
    for course in courses:
        title = (course.title or "").strip() or "کلاس بدون نام"
        code = (course.code or "").strip()
        matches = matched.get(course.id, [])
        if terms and not matches and not all(term in _picker_text(f"{title} {code}") for term in terms):
            continue
        scheduled = bool(weekly_days(course.days_of_week) or extra.get(course.id))
        reason = "current" if course.id == previous_id else "overlap" if blocked else None
        choices.append({"id": course.id, "name": title, "code": code, "student_count": counts.get(course.id, 0),
                        "gender_type": normalize_class_gender(course.gender_type), "scheduled": scheduled,
                        "unavailable_reason": reason, "matched_students": matches[:5],
                        "match_count": len(matches)})
    return {"classes": sorted(choices, key=lambda row: row["unavailable_reason"] is not None)}


def save(db: Session, teacher: Teacher, course_id: int, body: ScheduleSelection) -> dict:
    start, end = body.start_minute, body.start_minute + SLOT_LENGTH
    if not _valid_start(start):
        raise HTTPException(422, "زمان شروع باید نیم‌ساعتی باشد و ۹۰ دقیقهٔ کلاس در بازهٔ مجاز جا شود")
    days = ",".join(WEEKDAY_NAMES[index] for index in body.days)
    time = f"{_time(start)}-{_time(end)}"
    try:
        _lock_teacher(db, teacher)
        # A conflict rolls back the update, including the legacy primary fields.
        result = db.execute(update(Course).where(Course.id == course_id, *_scope(teacher))
                            .values(days_of_week=days, class_time=time))
        if result.rowcount != 1:
            raise HTTPException(404, "کلاس قابل زمان‌بندی در فهرست شما یافت نشد")
        if any(overlaps_weekly_slot(slot, body.days, start, end)
               for slot in extra_weekly_slots(db, [course_id]).get(course_id, [])):
            raise HTTPException(409, "این ساعت با نوبت دیگر همین کلاس تداخل دارد")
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


def save_slot(db: Session, teacher: Teacher, day: int, body: SlotSelection) -> dict:
    start, end = body.start_minute, body.start_minute + SLOT_LENGTH
    if not _valid_start(start):
        raise HTTPException(422, "این بازه برای یک کلاس ۹۰ دقیقه‌ای معتبر نیست")
    if body.course_id == body.previous_course_id:
        raise HTTPException(422, "کلاس دیگری انتخاب کنید")
    try:
        _lock_teacher(db, teacher)
        locked = db.execute(update(Course).where(Course.id == body.course_id, *_scope(teacher))
                            .values(class_time=Course.class_time))
        if locked.rowcount != 1:
            raise HTTPException(404, "کلاس در فهرست شما یافت نشد")
        selected = db.get(Course, body.course_id, populate_existing=True)
        if selected is None:
            raise HTTPException(404, "کلاس در فهرست شما یافت نشد")
        selected_days = weekly_days(selected.days_of_week)
        if body.previous_course_id is not None:
            _remove_day(db, teacher, body.previous_course_id, day, start, end)
            db.flush()
        day_name = WEEKDAY_NAMES[day]
        time = f"{_time(start)}-{_time(end)}"
        if check_scheduling_conflicts(db, teacher.id, day_name, time):
            raise HTTPException(409, "این نوبت با برنامهٔ فعلی تداخل دارد")
        if not selected_days or parse_time_to_minutes(selected.class_time or "") == (start, end):
            selected.days_of_week = ",".join(WEEKDAY_NAMES[index] for index in sorted(set(selected_days) | {day}))
            selected.class_time = time
        else:
            db.add(CourseWeeklySlot(course_id=selected.id, day=day, start_minute=start, end_minute=end))
        db.add(ActivityLog(admin_username=f"teacher:{teacher.id}", action="teacher_weekly_schedule",
                           target_id=body.course_id, details=f"{day_name} | {time} | replaced={body.previous_course_id}"))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"message": "کلاس این نوبت ذخیره شد"}


def _lock_teacher(db: Session, teacher: Teacher) -> None:
    # Serialize edits across different courses for the same teacher, not just the selected row.
    db.execute(update(Teacher).where(Teacher.id == teacher.id).values(id=Teacher.id))


def _remove_day(db: Session, teacher: Teacher, course_id: int, day: int, start: int, end: int) -> None:
    # Lock the scoped row before checking the client's snapshot and editing its days.
    locked = db.execute(update(Course).where(Course.id == course_id, *_scope(teacher))
                        .values(class_time=Course.class_time))
    if locked.rowcount != 1:
        raise HTTPException(404, "کلاس در فهرست شما یافت نشد")
    course = db.get(Course, course_id, populate_existing=True)
    extra_slot = db.get(CourseWeeklySlot, (course_id, day, start))
    if extra_slot is not None and extra_slot.end_minute == end:
        db.delete(extra_slot)
        return
    if (day, start, end) not in primary_weekly_slots(course):
        raise HTTPException(409, "نوبت تغییر کرده است؛ جدول را تازه‌سازی کنید")
    remaining = [index for index in weekly_days(course.days_of_week) if index != day]
    if remaining:
        course.days_of_week = ",".join(WEEKDAY_NAMES[index] for index in remaining)
        return
    # Keep old readers useful after deleting the last primary occurrence.
    extras = db.scalars(select(CourseWeeklySlot).where(CourseWeeklySlot.course_id == course_id)
                        .order_by(CourseWeeklySlot.day, CourseWeeklySlot.start_minute)).all()
    if not extras:
        course.days_of_week = course.class_time = "نامشخص"
        return
    first = extras[0]
    promoted = [slot for slot in extras if (slot.start_minute, slot.end_minute) == (first.start_minute, first.end_minute)]
    course.days_of_week = ",".join(WEEKDAY_NAMES[slot.day] for slot in promoted)
    course.class_time = f"{_time(first.start_minute)}-{_time(first.end_minute)}"
    for slot in promoted:
        db.delete(slot)


def remove_slot(db: Session, teacher: Teacher, course_id: int, day: int, start: int, end: int) -> dict:
    if start >= end:
        raise HTTPException(422, "بازهٔ زمانی نوبت معتبر نیست")
    try:
        _lock_teacher(db, teacher)
        _remove_day(db, teacher, course_id, day, start, end)
        db.add(ActivityLog(admin_username=f"teacher:{teacher.id}", action="teacher_weekly_slot_removed",
                           target_id=course_id, details=f"{WEEKDAY_NAMES[day]} | {_time(start)}-{_time(end)}"))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"message": "کلاس از این نوبت حذف شد"}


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
    student_scope = [Student.is_deleted.is_(False), Student.is_suspended.is_not(True)]
    if teacher.branch_id is not None:
        student_scope.append(or_(Student.branch_id == teacher.branch_id, Student.branch_id.is_(None)))
    rows = db.execute(select(Student.id, Student.first_name, Student.last_name, Student.student_code,
                             attended.c.recorded, attended.c.present)
                      .join(Enrollment, Enrollment.student_id == Student.id)
                      .outerjoin(attended, attended.c.student_id == Student.id)
                      .where(Enrollment.course_id == course_id, Enrollment.is_deleted.is_(False),
                             Enrollment.is_suspended.is_not(True), *student_scope).distinct()
                      .order_by(Student.last_name, Student.first_name, Student.id))
    return {"sessions_held": total, "students": [
        {"name": safe_person_name(first, last, "دانش‌آموز بی‌نام"), "code": str(code) if code is not None else "", "sessions_recorded": recorded or 0,
         "sessions_present": present or 0} for _, first, last, code, recorded, present in rows
    ]}
