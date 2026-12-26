"""Read-only, branch-scoped counts of completed class sessions."""
from collections import Counter
from datetime import date
from typing import Any, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Query as OrmQuery
from sqlalchemy.orm import Session

from dependencies import (
    check_admin_or_secretary_access,
    get_current_user,
    get_db,
    resolve_effective_sub_role,
    safe_person_name,
)
from models import Attendance, Branch, Course, SessionLog, Student, Teacher, User
from services.jalali_time import now_tehran
from today_summary import jalali_date_string, jalali_to_gregorian, parse_project_date

router = APIRouter(prefix="/reports/session-counts", tags=["Session counts"],
                   dependencies=[Depends(check_admin_or_secretary_access)])
Period = Literal["today", "month", "year"]
Group = Literal["student", "teacher", "class"]
Sort = Literal["count", "name"]
MONTHS = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")
_CHUNK = 400  # Keep IN parameters below SQLite's lower supported limits.


def _scope(db: Session, user: User, branch_id: int | None) -> tuple[int | None, bool]:
    role = resolve_effective_sub_role(user)
    # Legacy SQLAlchemy Column annotations describe the class attribute, not the row value.
    user_branch = cast(int | None, user.branch_id)
    if role not in {"admin", "secretary"} or (role == "secretary" and user_branch is None):
        raise HTTPException(403, "دسترسی به آمار جلسات مجاز نیست")
    if user_branch is not None:
        if branch_id is not None and branch_id != user_branch:
            raise HTTPException(403, "دسترسی به این شعبه مجاز نیست")
        return user_branch, False
    if branch_id is not None and db.get(Branch, branch_id) is None:
        raise HTTPException(404, "شعبه یافت نشد")
    return branch_id, True


def _ranges(today: date) -> tuple[dict[Period, date], dict[Period, str]]:
    key = jalali_date_string(today)
    year, month, _ = map(int, key.split("/"))
    return (
        {"today": today, "month": jalali_to_gregorian(year, month, 1), "year": jalali_to_gregorian(year, 1, 1)},
        {"today": key, "month": f"{MONTHS[month-1]} {year}", "year": str(year)},
    )


def _sessions(db: Session, branch: int | None, start: date, end: date,
              group: Group | None = None, entity_id: int | None = None):
    query: OrmQuery[Any] = (db.query(SessionLog.id, SessionLog.session_code, SessionLog.date, Course.id.label("course_id"),
                      Course.title, Course.code, Course.teacher_id, Teacher.first_name, Teacher.last_name)
             .join(Course, Course.id == SessionLog.course_id)
             .outerjoin(Teacher, Teacher.id == Course.teacher_id)
             .filter(SessionLog.is_deleted.is_(False), SessionLog.status.in_(("Finished", "Reopened"))))
    if branch is not None:
        query = query.filter(Course.branch_id == branch)
    if group == "class":
        query = query.filter(Course.id == entity_id)
    elif group == "teacher":
        query = query.filter(Course.teacher_id == entity_id)
    elif group == "student":
        query = query.filter(db.query(Attendance.id).filter(
            Attendance.session_id == SessionLog.id, Attendance.student_id == entity_id,
            Attendance.is_deleted.is_(False)).exists())
    # The database stores legacy Jalali/Gregorian strings, sometimes with non-ASCII
    # digits. A lexical SQL date filter would silently lose valid historical records.
    for row in query.yield_per(500):
        day = parse_project_date(row.date)
        if day is not None and start <= day <= end:
            yield row, day


def _search_key(value: str) -> str:
    digits = str.maketrans("يىك۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "ییک01234567890123456789")
    return " ".join(value.translate(digits).replace("\u200c", " ").casefold().split())


def _attendance_bucket(status: str | None, excused: bool | None) -> str:
    if status in {"Present", "Late"}:
        return "present"
    if status == "Absent":
        return "excused" if excused else "absent"
    return "other"


def _attendance_counts(db: Session, session_ids: list[int], *, by_student: bool, student_id: int | None = None):
    rows: dict[int, dict] = {}
    for i in range(0, len(session_ids), _CHUNK):
        query = db.query(Attendance).filter(Attendance.session_id.in_(session_ids[i:i + _CHUNK]),
                                            Attendance.is_deleted.is_(False))
        if by_student:
            query = query.join(Student, Student.id == Attendance.student_id).with_entities(
                Attendance.student_id, Student.first_name, Student.last_name, Attendance.status, Attendance.excused,
                func.count(func.distinct(Attendance.session_id))).group_by(
                Attendance.student_id, Student.first_name, Student.last_name, Attendance.status, Attendance.excused)
            for ident, first, last, status, excused, count in query:
                row = rows.setdefault(ident, {"id": ident, "name": safe_person_name(first, last, "دانش‌آموز بی‌نام"),
                                               "count": 0, "present": 0, "absent": 0, "excused": 0, "other": 0})
                row["count"] += count
                row[_attendance_bucket(status, excused)] += count
        else:
            if student_id is not None:
                query = query.filter(Attendance.student_id == student_id)
            query = query.with_entities(Attendance.session_id, Attendance.status, Attendance.excused,
                                        func.count(func.distinct(Attendance.student_id))).group_by(
                Attendance.session_id, Attendance.status, Attendance.excused)
            for ident, status, excused, count in query:
                row = rows.setdefault(ident, {"present": 0, "absent": 0, "excused": 0, "other": 0})
                row[_attendance_bucket(status, excused)] += count
                if student_id is not None and status == "Late":
                    row["late"] = count
    return rows


@router.get("")
def session_counts(
    period: Period = "today", group: Group = "student", sort: Sort = "count",
    q: str = Query("", max_length=120), branch_id: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    branch, can_choose = _scope(db, user, branch_id)
    today = now_tehran().date()
    starts, labels = _ranges(today)
    counts: Counter = Counter()
    buckets: dict[int, dict] = {}
    student_sessions: list[int] = []
    teacher_courses: dict[int, set[int]] = {}
    for row, day in _sessions(db, branch, starts["year"], today):
        for key, start in starts.items():
            if day >= start:
                counts[key] += 1
        if day < starts[period]:
            continue
        if group == "student":
            student_sessions.append(row.id)
        elif group == "class":
            card = buckets.setdefault(row.course_id, {"id": row.course_id, "name": row.title or "کلاس بی‌نام",
                                                       "code": row.code, "count": 0, "last_date": ""})
            card["count"] += 1
            card["last_date"] = max(card["last_date"], jalali_date_string(day))
        elif row.teacher_id is not None:
            card = buckets.setdefault(row.teacher_id, {"id": row.teacher_id,
                "name": safe_person_name(row.first_name, row.last_name, "معلم بی‌نام"), "count": 0})
            card["count"] += 1
            teacher_courses.setdefault(row.teacher_id, set()).add(row.course_id)
    if group == "student":
        buckets = _attendance_counts(db, student_sessions, by_student=True)
    for ident, courses in teacher_courses.items():
        buckets[ident]["class_count"] = len(courses)
    search = _search_key(q)
    rows = [row for row in buckets.values() if search in _search_key(f"{row['name']} {row.get('code') or ''}")]
    rows.sort(key=lambda row: (-row["count"] if sort == "count" else 0, _search_key(row["name"]), row["id"]))
    choices: list[Any] = db.query(Branch.id, Branch.name).order_by(Branch.name, Branch.id).all() if can_choose else []
    fixed = db.get(Branch, branch) if branch is not None and not can_choose else None
    return {"periods": {key: {"label": labels[key], "count": counts[key], "start_date": jalali_date_string(start),
                              "end_date": jalali_date_string(today)} for key, start in starts.items()},
            "branch_id": branch, "branch_name": fixed.name if fixed else None,
            "branches": [{"id": item.id, "name": item.name or "شعبه بی‌نام"} for item in choices],
            "items": rows[offset:offset+limit], "total": len(rows)}


@router.get("/details/{group}/{entity_id}")
def session_count_details(
    group: Group, entity_id: int, period: Period = "today", branch_id: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    branch, _ = _scope(db, user, branch_id)
    today = now_tehran().date()
    starts, labels = _ranges(today)
    sessions = sorted(_sessions(db, branch, starts[period], today, group, entity_id),
                      key=lambda entry: (entry[1], entry[0].id), reverse=True)
    page = sessions[offset:offset+limit]
    attendance = _attendance_counts(db, [row.id for row, _ in page], by_student=False,
                                    student_id=entity_id if group == "student" else None)
    items = []
    for row, day in page:
        counts = attendance.get(row.id, {})
        status = (("late" if counts.get("late") else next((key for key, count in counts.items() if count), "other"))
                  if group == "student" else None)
        items.append({"id": row.id, "code": row.session_code, "date": jalali_date_string(day),
                      "class_name": row.title or "کلاس بی‌نام",
                      "teacher_name": safe_person_name(row.first_name, row.last_name, "بدون معلم مشخص"),
                      "present": counts.get("present", 0), "absent": counts.get("absent", 0),
                      "excused": counts.get("excused", 0),
                      "attendance_status": status})
    return {"label": labels[period], "items": items, "total": len(sessions)}
