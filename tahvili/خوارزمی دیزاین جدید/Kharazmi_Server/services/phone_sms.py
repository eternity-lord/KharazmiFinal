"""Resolve contacts for explicit, on-device SMS drafts. This module never sends or logs SMS."""
from fastapi import HTTPException
from sqlalchemy import exists, or_, select

from dependencies import display_name, get_logged_in_teacher, normalize_mobile
from models import Attendance, Course, Enrollment, SessionLog, Student, Teacher
from services.jalali_time import now_tehran
from services.today_attendance import _prefixes
from today_summary import jalali_date_string, parse_project_date


def phone_sms_recipients(db, role, actor, authorization, group, search, date):
    if role not in {'admin', 'teacher'}:
        raise HTTPException(403, 'دسترسی به گیرندگان پیامک مجاز نیست')
    branch = actor.branch_id
    teacher_id = None
    if role == 'teacher':
        teacher = get_logged_in_teacher(db, authorization)
        if not teacher or teacher.is_deleted or teacher.is_suspended or not teacher.is_approved or group == 'teachers':
            raise HTTPException(403, 'دسترسی به این گروه مجاز نیست')
        teacher_id = teacher.id

    day = None
    if group == 'absences':
        day = parse_project_date(date) if date else now_tehran().date()
        if day is None:
            raise HTTPException(422, 'تاریخ غیبت نامعتبر است')

    def active_course(query):
        query = query.where(Course.is_deleted.is_not(True), Course.is_suspended.is_not(True), Course.is_admin_approved.is_(True))
        if teacher_id is not None:
            query = query.where(Course.teacher_id == teacher_id)
        if branch is not None:
            query = query.where(Course.branch_id == branch)
        return query

    def students(query):
        query = query.where(Student.is_deleted.is_not(True), Student.is_suspended.is_not(True))
        if branch is not None:
            query = query.where(Student.branch_id == branch)
        if teacher_id is not None:
            query = query.where(exists(active_course(select(Enrollment.id).join(Course, Course.id == Enrollment.course_id).where(
                Enrollment.student_id == Student.id, Enrollment.is_deleted.is_not(True)))))
        return query

    result = []
    term = (search or '').strip().casefold()

    def add(key, person, raw, detail=None):
        phone = normalize_mobile(raw)
        name = display_name(person, 'بدون نام')
        if phone and (not term or term in name.casefold() or term in phone or (detail and term in detail.casefold())):
            result.append({'key': key, 'name': name, 'phone': phone, 'detail': detail})
            if len(result) > 500:
                raise HTTPException(422, 'برای نتیجهٔ بیش از ۵۰۰ گیرنده، نام یا شماره را جست‌وجو کنید')

    if group == 'teachers':
        query = select(Teacher).where(Teacher.is_deleted.is_not(True), Teacher.is_suspended.is_not(True), Teacher.is_approved.is_(True))
        if branch is not None:
            query = query.where(Teacher.branch_id == branch)
        for person in db.scalars(query.order_by(Teacher.id)):
            add(f'teacher:{person.id}', person, person.mobile)
    elif day is not None:
        query = active_course(students(
            select(Attendance, Student, SessionLog, Course).select_from(Attendance)
            .join(Student, Student.id == Attendance.student_id).join(SessionLog, SessionLog.id == Attendance.session_id)
            .join(Course, Course.id == SessionLog.course_id)
        )).where(Attendance.status == 'Absent', Attendance.excused.is_not(True), Attendance.is_deleted.is_(False),
                 SessionLog.is_deleted.is_(False),
                 exists(select(Enrollment.id).where(Enrollment.student_id == Student.id,
                     Enrollment.course_id == Course.id, Enrollment.is_deleted.is_not(True))), or_(*(SessionLog.date.like(f'{p}%') for p in sorted(_prefixes(day)))))
        for row, person, session, course in db.execute(query.order_by(Attendance.id)):
            if parse_project_date(session.date) == day:
                add(f'absence:{row.id}', person, person.parent_mobile, f'{course.title or "کلاس"} — {jalali_date_string(day)}')
    else:
        for person in db.scalars(students(select(Student)).order_by(Student.id)):
            phone = person.parent_mobile if group == 'parents' else person.student_mobile
            add(f'{group}:{person.id}', person, phone)
    return result
