"""Class identification on a receipt, captured when the payment is posted."""
from sqlalchemy import func
from sqlalchemy.orm import Session

from dependencies import display_name
from models import Course, Enrollment, Student, Teacher, Transaction


def class_receipt_context(db: Session, course: Course) -> dict:
    teacher = db.get(Teacher, course.teacher_id) if course.teacher_id else None
    size = db.query(func.count(func.distinct(Enrollment.student_id))).join(
        Student, Student.id == Enrollment.student_id,
    ).filter(
        Enrollment.course_id == course.id,
        Enrollment.is_deleted.is_(False),
        Student.is_deleted.is_(False),
    ).scalar()
    return {
        'course_name': course.title or '---',
        'course_code': course.code or '',
        'teacher_id': course.teacher_id,
        'teacher_name': display_name(teacher, '') if teacher is not None else '',
        'class_student_count': size,
    }


def remittance_list_context(db: Session, entries: list[Transaction]) -> dict[int, dict]:
    """Use receipt-time identity when known; resolve only explicitly linked legacy classes."""
    enrollment_ids = {row.enrollment_id for row in entries
                      if row.course_id is None and row.enrollment_id is not None and row.receipt_class_snapshot is None}
    legacy = {}
    if enrollment_ids:
        legacy = {(en.id, en.student_id): (course, teacher) for en, course, teacher in
                  db.query(Enrollment, Course, Teacher).join(Course, Course.id == Enrollment.course_id)
                  .outerjoin(Teacher, Teacher.id == Course.teacher_id).filter(Enrollment.id.in_(enrollment_ids)).all()}
    contexts = {}
    for row in entries:
        snapshot = row.receipt_class_snapshot
        if snapshot is not None:
            contexts[int(row.id)] = {key: snapshot.get(key) or fallback for key, fallback in
                                (("course_name", "---"), ("course_code", ""), ("teacher_name", ""))}
            continue
        course = row.course
        teacher = course.teacher if course is not None else None
        if row.course_id is None and row.enrollment_id is not None:
            course, teacher = legacy.get((row.enrollment_id, row.student_id), (None, None))
        contexts[int(row.id)] = {
            "course_name": course.title or "---" if course is not None else "---",
            "course_code": course.code or "" if course is not None else "",
            "teacher_name": display_name(teacher, "") if teacher is not None else "",
        }
    return contexts
