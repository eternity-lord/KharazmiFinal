"""Admin search, preview, and explicit repair of proven old withdrawal cases."""
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, cast

from fastapi import HTTPException
from sqlalchemy import String, or_, select
from sqlalchemy import cast as sql_cast
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from dependencies import display_name
from models import Course, Enrollment, Student, Teacher, User
from services.legacy_withdrawal_repair import apply_repair, plan_repair
from services.sqlite_backup import backup_database
from services.student_search import normalize_search, normalized_name


@contextmanager
def _rows(connection):
    raw = connection.connection.driver_connection
    previous = raw.row_factory
    raw.row_factory = sqlite3.Row
    try:
        yield raw
    finally:
        raw.row_factory = previous


def _candidates(actor: User):
    query: Any = (select(Enrollment.id, Student, Course, Teacher).join(Student, Enrollment.student_id == Student.id)
             .join(Course, Course.id == Enrollment.course_id).outerjoin(Teacher, Teacher.id == Course.teacher_id)
             .where(Enrollment.is_deleted.is_(True), Enrollment.__table__.c.total_paid > 0, Student.is_deleted.is_(False),
                    or_(Enrollment.withdrawal_session_basis.is_(None), sql_cast(Enrollment.withdrawal_session_basis, String) == 'null')))
    if actor.branch_id is not None:
        query = query.where(Student.branch_id == actor.branch_id, Course.branch_id == actor.branch_id,
                            or_(Enrollment.branch_id == actor.branch_id, Enrollment.branch_id.is_(None)))
    return query


def _plan(raw, eid):
    old = raw.execute('SELECT * FROM enrollments WHERE id=?', (eid,)).fetchone()
    return plan_repair(raw, old) if old else None


def search_cases(db: Session, actor: User, q: str, before_id: int | None):
    query = _candidates(actor)
    if before_id is not None:
        query = query.where(Enrollment.id < before_id)
    terms = normalize_search(q).split()
    name_columns = (Student.__table__.c.first_name, Student.__table__.c.last_name, Course.__table__.c.title,
                    Teacher.__table__.c.first_name, Teacher.__table__.c.last_name)
    names = [normalized_name(column) for column in name_columns]
    for term in terms:
        query = query.where(or_(Course.code.icontains(term, autoescape=True),
                                *(name.icontains(term, autoescape=True) for name in names)))
    rows = db.execute(query.order_by(Enrollment.id.desc()).limit(21)).all()
    with _rows(db.connection()) as raw:
        items = [{'enrollment_id': eid, 'student_name': display_name(student), 'course_name': course.title or '—',
                  'course_code': course.code or '—', 'teacher_name': display_name(teacher) if teacher else '—',
                  'plan': _plan(raw, eid)} for eid, student, course, teacher in rows[:20]]
    return {'items': items, 'next_cursor': rows[19][0] if len(rows) > 20 else None}


def repair_case(db: Session, actor: User, eid: int, expected: dict):
    connection = db.connection()
    path = connection.engine.url.database
    if not path or path == ':memory:':
        raise HTTPException(409, 'اصلاح فقط روی فایل پایگاه دادهٔ سرور امکان‌پذیر است.')
    try:
        connection.exec_driver_sql('BEGIN IMMEDIATE')
        if db.execute(_candidates(actor).where(Enrollment.id == eid)).first() is None:
            raise HTTPException(404, 'این پرونده یافت نشد یا قبلاً بررسی شده است.')
        with _rows(connection) as raw:
            current = _plan(raw, eid)
            if current is None or current != expected:
                raise HTTPException(409, 'وضعیت مالی تغییر کرده یا مدارک کافی نیست؛ دوباره جست‌وجو کنید.')
            location = Path(path).resolve(strict=True)
            with closing(sqlite3.connect(location.as_uri() + '?mode=ro', uri=True, timeout=2)) as reader:
                backup_database(reader, location)
            apply_repair(raw, current, actor_name=cast(str | None, actor.username) or 'admin')
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except (OSError, sqlite3.Error, RuntimeError, SQLAlchemyError) as exc:
        db.rollback()
        raise HTTPException(503, 'بکاپ یا اصلاح انجام نشد؛ هیچ تغییری ثبت نشد.') from exc
    return {'message': 'بکاپ ثبت شد و هزینه‌های تاریخی پرونده اصلاح شد.'}
