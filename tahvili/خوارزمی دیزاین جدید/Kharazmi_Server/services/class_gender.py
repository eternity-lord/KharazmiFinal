"""Set an unspecified class gender from the first eligible enrollment, without guessing."""
from sqlalchemy import case, func, or_, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from models import Course, Enrollment, Student

FEMALE = ("خانم", "خانمها", "دختر", "دخترانه", "زن", "بانوان", "female")
MALE = ("آقا", "آقایان", "پسر", "پسرانه", "مرد", "male")
_REPLACEMENTS = (("ي", "ی"), ("ى", "ی"), ("ك", "ک"), (" ", ""), ("\u200c", ""))
_TRANSLATION = str.maketrans(dict(_REPLACEMENTS))


def normalize_class_gender(value: str | None) -> str | None:
    key = (value or "").strip().lower().translate(_TRANSLATION)
    if key in FEMALE:
        return "دخترانه"
    if key in MALE:
        return "پسرانه"
    return None


def backfill_class_gender(connection: Connection, course_ids: list[int] | None = None) -> int:
    courses, enrollments, students = (model.__table__ for model in (Course, Enrollment, Student))
    raw = func.lower(func.trim(students.c.gender))
    stored = func.lower(func.trim(courses.c.gender_type))
    for legacy, canonical in _REPLACEMENTS:
        raw = func.replace(raw, legacy, canonical)
        stored = func.replace(stored, legacy, canonical)
    known = FEMALE + MALE
    from_roster = (
        select(case((raw.in_(FEMALE), "دخترانه"), else_="پسرانه"))
        .select_from(enrollments.join(students, students.c.id == enrollments.c.student_id))
        .where(enrollments.c.course_id == courses.c.id, enrollments.c.is_deleted.is_(False),
               enrollments.c.is_suspended.is_not(True), students.c.is_deleted.is_not(True),
               students.c.is_suspended.is_not(True), raw.in_(known))
        .order_by(enrollments.c.id)
        .limit(1)
        .scalar_subquery()
    )
    stmt = update(courses).where(
        courses.c.is_deleted.is_not(True),
        or_(stored.is_(None), stored.in_(("", "mixed", "مختلط", "نامشخص"))),
        or_(courses.c.gender_type.is_not(None), from_roster.is_not(None)),
    ).values(gender_type=from_roster)
    if course_ids is not None:
        stmt = stmt.where(courses.c.id.in_(course_ids))
    return connection.execute(stmt).rowcount


def assign_enrolled_class_gender(db: Session, course_id: int) -> None:
    # Call after flushing the new enrollment, inside the registration transaction.
    backfill_class_gender(db.connection(), [course_id])
