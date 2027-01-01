"""Read-only daily register of completed attendance, grouped by teacher."""
from datetime import date

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from dependencies import display_name
from models import Attendance, Course, Enrollment, SessionLog, Student, Teacher
from services.jalali_time import now_tehran
from today_summary import jalali_date_string, parse_project_date


def _prefixes(day: date) -> set[str]:
    gregorian = (day.year, day.month, day.day)
    jalali = tuple(map(int, jalali_date_string(day).split('/')))
    scripts = ('0123456789', '۰۱۲۳۴۵۶۷۸۹', '٠١٢٣٤٥٦٧٨٩')
    return {
        sep.join((str(year), m, n)).translate(str.maketrans('0123456789', digits))
        for year, month, number in (gregorian, jalali)
        for m in {str(month), f'{month:02d}'}
        for n in {str(number), f'{number:02d}'}
        for sep in ('/', '-')
        for digits in scripts
    }


def session_date_candidates(day: date):
    """Prefilter stored date formats; callers still verify the parsed calendar day."""
    return or_(*(SessionLog.date.like(f'{prefix}%') for prefix in sorted(_prefixes(day))))


def _class_gender(raw: str | None) -> str | None:
    value = ''.join((raw or '').translate(str.maketrans('يىك', 'ییک')).replace('\u200c', '').split()).casefold()
    if value in {'خانم', 'خانمها', 'زن', 'دختر', 'دخترانه', 'بانوان', 'female'}:
        return 'female'
    if value in {'آقا', 'آقایان', 'مرد', 'پسر', 'پسرانه', 'male'}:
        return 'male'
    return None


def _attach_student_counts(db: Session, classes: dict[int, dict]) -> None:
    ids = list(classes)
    # Count only visible courses, in batches below SQLite's older parameter limit.
    for start in range(0, len(ids), 400):
        counts: Select = (
            select(Enrollment.course_id, func.count(Enrollment.student_id.distinct()))
            .join(Student, Student.id == Enrollment.student_id)
            .where(
                Enrollment.course_id.in_(ids[start:start + 400]),
                Enrollment.is_deleted.is_(False),
                Enrollment.is_suspended.is_(False),
                Student.is_deleted.is_(False),
                Student.is_suspended.is_not(True),
            )
            .group_by(Enrollment.course_id)
        )
        for course_id, count in db.execute(counts):
            classes[course_id]['student_count'] = count


def list_today(db: Session, branch_id: int | None, *, teacher_id: int | None = None) -> dict:
    today = now_tehran().date()
    query: Select = (
        select(SessionLog.date, Course, Teacher)
        .select_from(SessionLog)
        .join(Course, Course.id == SessionLog.course_id)
        .outerjoin(Teacher, Teacher.id == Course.teacher_id)
        .where(
            SessionLog.is_deleted.is_(False),
            Course.is_deleted.is_not(True),
            session_date_candidates(today),
            exists().where(Attendance.session_id == SessionLog.id, Attendance.is_deleted.is_(False)),
        )
    )
    if teacher_id is not None:
        query = query.where(Course.teacher_id == teacher_id)
    if branch_id is not None:
        branch_scope = Course.branch_id == branch_id
        if teacher_id is not None:
            # Match the other teacher-owned class lists for older, unassigned courses.
            branch_scope = or_(branch_scope, Course.branch_id.is_(None))
        query = query.where(branch_scope)

    # Session IDs are assigned at first posting. An edit keeps its place, and a
    # scheduled time or a late submission cannot silently reorder the list.
    groups: dict = {}
    classes: dict[int, dict] = {}
    for stored_date, course, teacher in db.execute(query.order_by(SessionLog.id.desc())):
        if course.id in classes or parse_project_date(stored_date) != today:
            continue
        group = groups.setdefault(course.teacher_id, {
            'teacher_id': course.teacher_id,
            'teacher_name': display_name(teacher, 'نامشخص'),
            'classes': [],
        })
        entry = {'course_id': course.id, 'course_title': (course.title or '').strip(),
                 'course_code': (course.code or '').strip(), 'class_gender': _class_gender(course.gender_type),
                 'student_count': 0}
        classes[course.id] = entry
        group['classes'].append(entry)
    _attach_student_counts(db, classes)
    return {'date': jalali_date_string(today), 'teachers': list(groups.values())}
