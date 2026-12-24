"""Read-only, administrator-scoped reports; shared payload for detail/export."""
import hashlib
import io
import json
import re
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from sqlalchemy.orm import Session

from dependencies import check_admin_access, get_current_user, get_db
from models import Branch, Course, Teacher, User
from services.analytical_reports import TEHRAN, Scope, jalali, person, report_cards
from today_summary import parse_project_date

router = APIRouter(prefix="/analytics/reports", tags=["analytical reports"])
Tab = Literal["class", "teacher", "finance"]
TITLES = {"class": "کلاس", "teacher": "معلم", "finance": "مالی"}
HEADERS = ("شناسه", "عنوان", "زمینه", "تاریخ شمسی", "مقدار", "مخرج", "توضیح")
MAX_EXPORT_ROWS = 5000
_DATE_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _within_branch(value, user, db):
    if user.branch_id is not None:
        if value is not None and value != user.branch_id:
            raise HTTPException(403, "گزارش فقط در دامنهٔ شعبهٔ حساب در دسترس است")
        return user.branch_id
    if value is not None and db.get(Branch, value) is None:
        raise HTTPException(422, "شعبه معتبر نیست")
    return value


@router.get("/filters")
def get_analytics_filters(
    branch_id: int | None = Query(None, gt=0), db: Session = Depends(get_db),
    _: str = Depends(check_admin_access), user: User = Depends(get_current_user),
):
    branch_id = _within_branch(branch_id, user, db)
    branch = db.query(Branch).order_by(Branch.name, Branch.id)
    courses = db.query(Course).filter(Course.is_deleted.is_(False)).order_by(Course.title, Course.id)
    teachers = db.query(Teacher).filter(Teacher.is_deleted.is_(False)).order_by(Teacher.first_name, Teacher.last_name, Teacher.id)
    if user.branch_id is not None:
        branch = branch.filter(Branch.id == user.branch_id)
    if branch_id is not None:
        courses = courses.filter(Course.branch_id == branch_id)
        # Include older teachers routed by a course in the scoped branch; never disclose staff elsewhere.
        class_teachers = courses.with_entities(Course.teacher_id).order_by(None)
        teachers = teachers.filter(Teacher.id.in_(class_teachers))
    return {
        "branch_id": branch_id,
        "branch_locked": user.branch_id is not None,
        "branches": [{"id": row.id, "label": row.name or "شعبهٔ بی‌نام"} for row in branch],
        "courses": [{"id": row.id, "label": row.title or "کلاس بدون عنوان"} for row in courses],
        "teachers": [{"id": row.id, "label": person({"first_name": row.first_name, "last_name": row.last_name})} for row in teachers],
    }


class AnalyticsFilters:
    def __init__(
        self, start: str = Query(..., max_length=10), end: str = Query(..., max_length=10),
        branch_id: int | None = Query(None, gt=0), course_id: int | None = Query(None, gt=0),
        teacher_id: int | None = Query(None, gt=0),
    ):
        self.start, self.end, self.branch, self.course, self.teacher = start, end, branch_id, course_id, teacher_id


def _day(value):
    normalized = value.translate(_DATE_DIGITS)
    if not re.fullmatch(r"[0-9]{4}/[0-9]{1,2}/[0-9]{1,2}", normalized) or not 1200 <= int(normalized[:4]) < 1700:
        return None
    return parse_project_date(normalized)


def _build(db, user, tab, filters, expected):
    now = datetime.now(TEHRAN)
    start, end = _day(filters.start), _day(filters.end)
    if not start or not end or not start <= end <= now.date() or end - start >= timedelta(days=366):
        raise HTTPException(422, "بازهٔ شمسی معتبر، حداکثر ۳۶۶ روز و بدون روز آینده لازم است")
    conn = db.connection()
    # pysqlite does not begin a real snapshot for SELECT by default.
    if not conn.connection.driver_connection.in_transaction:
        conn.exec_driver_sql("BEGIN")
    branch = _within_branch(filters.branch, user, db)
    course = teacher = None
    if filters.course is not None:
        course = db.get(Course, filters.course)
        if not course or (branch is not None and course.branch_id != branch):
            raise HTTPException(404, "کلاس در این دامنه در دسترس نیست")
    if filters.teacher is not None:
        teacher = db.get(Teacher, filters.teacher)
        assigned = (branch is None or db.query(Course.id).filter(
            Course.teacher_id == filters.teacher, Course.branch_id == branch,
        ).first() is not None)
        if not teacher or not assigned:
            raise HTTPException(404, "معلم در این دامنه در دسترس نیست")
    cards = report_cards(conn, Scope(start, end, branch, filters.course, filters.teacher), tab, now.date())
    branch_entity = db.get(Branch, branch) if branch is not None else None
    scope = {"start": jalali(start), "end": jalali(end), "branch_id": branch,
             "branch_name": (branch_entity.name or "شعبهٔ بی‌نام") if branch_entity else "همهٔ شعب مجاز",
             "course_id": filters.course, "teacher_id": filters.teacher,
             "course_name": (course.title or "کلاس بدون عنوان") if course else None,
             "teacher_name": person({"first_name": teacher.first_name, "last_name": teacher.last_name}) if teacher else None}
    content = {"tab": tab, "title": TITLES[tab], "scope": scope, "metrics": cards}
    revision = hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if expected is not None and expected != revision:
        raise HTTPException(409, "داده‌های گزارش تغییر کرده‌اند؛ ابتدا گزارش را تازه کنید")
    content.update(revision=revision, generated_at=now.isoformat(timespec="seconds"), generated_date=jalali(now.date()))
    return content


@router.get("/{tab}")
def read_analytical_report(
    tab: Tab, query: AnalyticsFilters = Depends(), metric: str | None = Query(None, max_length=40),
    offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100), revision: str | None = Query(None, max_length=64),
    db: Session = Depends(get_db), _: str = Depends(check_admin_access), user: User = Depends(get_current_user),
):
    content = _build(db, user, tab, query, revision)
    if metric is not None:
        selected = next((value for value in content["metrics"] if value["key"] == metric), None)
        if selected is None:
            raise HTTPException(404, "شاخص معتبر نیست")
        content["detail"] = {**selected, "rows": selected["rows"][offset:offset+limit], "offset": offset}
    content["metrics"] = [{k: v for k, v in value.items() if k != "rows"} for value in content["metrics"]]
    return content


def _cells(sheet, values):
    """Force untrusted strings to text (including leading formula characters)."""
    sheet.append([ILLEGAL_CHARACTERS_RE.sub("", value)[:32767] if isinstance(value, str) else value for value in values])
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def _xlsx(content):
    book = Workbook()
    summary = book.active
    summary.title = "خلاصهٔ گزارش"
    summary.sheet_view.rightToLeft = True
    summary.column_dimensions["A"].width = 47
    summary.column_dimensions["B"].width = 20
    summary.column_dimensions["D"].width = 72
    scope = content["scope"]
    for values in (["گزارش تحلیلی", content["title"]], ["شعبه", scope["branch_name"]],
                   ["بازهٔ شمسی", scope["start"], scope["end"]], ["کلاس/معلم", scope["course_name"], scope["teacher_name"]],
                   ["زمان تهیه", content["generated_date"], content["generated_at"]],
                   ["شاخص", "جمع / صورت", "مخرج", "یادداشت", "واحد"]):
        _cells(summary, values)
    units = {"count": "تعداد", "toman": "تومان", "percent": "نرخ حضور؛ صورت و مخرج"}
    for idx, metric in enumerate(content["metrics"], 1):
        _cells(summary, [metric["title"], metric["total"], metric["denominator"], metric["note"], units[metric["unit"]]])
        tab = book.create_sheet(f"ردیف‌های شاخص {idx}")
        tab.sheet_view.rightToLeft = True
        tab.freeze_panes = "B3"
        for column, width in {"A": 15, "B": 38, "C": 42, "D": 17, "E": 20, "F": 13, "G": 55}.items():
            tab.column_dimensions[column].width = width
        _cells(tab, [metric["title"], units[metric["unit"]], metric["note"]])
        _cells(tab, HEADERS)
        for row in metric["rows"]:
            _cells(tab, [row[k] for k in ("id", "label", "context", "date", "amount", "denominator", "detail")])
        tab.auto_filter.ref = tab.dimensions.replace("A1", "A2", 1)
    buf = io.BytesIO()
    book.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="analytics-{content["tab"]}.xlsx"',
                                      "Cache-Control": "no-store"})


@router.get("/{tab}/export")
def export_analytical_report(
    tab: Tab, query: AnalyticsFilters = Depends(), format: Literal["xlsx", "pdf_data"] = "xlsx",
    revision: str = Query(..., min_length=64, max_length=64), db: Session = Depends(get_db),
    _: str = Depends(check_admin_access), user: User = Depends(get_current_user),
):
    content = _build(db, user, tab, query, revision)
    if sum(value["row_count"] for value in content["metrics"]) > MAX_EXPORT_ROWS:
        raise HTTPException(413, "خروجی بیش از ۵۰۰۰ ردیف دارد؛ بازه یا دامنه را محدود کنید")
    if format == "pdf_data":
        # Android uses its native Persian layout engine; the canonical data and revision stay server-owned.
        return content
    return _xlsx(content)
