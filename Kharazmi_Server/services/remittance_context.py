"""Class identification on a receipt, captured when the payment is posted."""
from sqlalchemy import func
from sqlalchemy.orm import Session

from dependencies import display_name
from models import Course, Enrollment, Student, Teacher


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
