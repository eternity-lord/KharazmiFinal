"""Print-only enrollment detail; financial allocations come from the existing ledger."""
from collections import Counter
from datetime import date
from html import escape
from typing import cast

from sqlalchemy import Row, and_, or_
from sqlalchemy.orm import Session

from dependencies import display_name
from models import Attendance, Enrollment, SessionLog
from today_summary import jalali_date_string, parse_project_date


def _text(value, fallback: str = "ثبت نشده") -> str:
    return escape(str(value).strip() if value is not None and str(value).strip() else fallback)


def _date(value: date | None) -> str:
    return f'<bdi dir="ltr">{jalali_date_string(value)}</bdi>' if value is not None else "ثبت نشده"


def _money(amount: int) -> str:
    return f'<span class="money"><bdi dir="ltr">{amount:,}</bdi> تومان</span>'


def _field(label: str, value: str) -> str:
    return f'<div><dt>{label}</dt><dd>{value}</dd></div>'


def _attendance_name(status: str | None, excused: bool | None) -> str:
    if status == "Absent":
        return "غیبت موجه" if excused else "غیبت غیرموجه"
    return {"Present": "حاضر", "Late": "با تأخیر"}.get(status or "", "ثبت نشده")


def _session_details(db: Session, enrollment: Enrollment, breakdown: dict, payable: dict) -> str:
    # Group FIFO remainders (not original charges) by the real session ID. Old
    # unlinked charges remain amounts only; a date or a fee is not a session ID.
    linked: dict[int, list[int]] = {}
    legacy = 0
    for item in breakdown["unpaid_session_items"]:
        sid = item["session_id"]
        if sid is None:
            legacy += item["remaining_total"]
            continue
        shares = linked.setdefault(sid, [0, 0])
        shares[0] += item["remaining_teacher"]
        shares[1] += item["remaining_institute"]

    rows: list[Row] = db.query(
        SessionLog.id, SessionLog.session_code, SessionLog.date, Attendance.id, Attendance.status, Attendance.excused,
    ).outerjoin(
        Attendance, and_(Attendance.session_id == SessionLog.id, Attendance.student_id == enrollment.student_id,
                         Attendance.is_deleted.is_(False)),
    ).filter(
        SessionLog.course_id == enrollment.course_id, SessionLog.is_deleted.is_(False),
        or_(Attendance.id.is_not(None), SessionLog.id.in_(linked)),
    ).all()
    attendance: Counter[str] = Counter()
    last: date | None = None
    lines: list[tuple[date, int, str]] = []
    for sid, code, day, attendance_id, status, excused in rows:
        when = parse_project_date(day)
        label = _attendance_name(status, excused)
        if attendance_id is not None:
            attendance[label] += 1
            if when is not None and (last is None or last < when):
                last = when
        if sid in linked:
            teacher, institute = linked[sid]
            lines.append((when or date.max, sid,
                          f'<tr><td>{_date(when)}</td><td><bdi>{_text(code, "—")}</bdi></td><td>{label}</td>'
                          f'<td>{_money(teacher)}</td><td>{_money(institute)}</td><td>{_money(teacher + institute)}</td></tr>'))
    table = ""
    if lines:
        body = "".join(value for _, _, value in sorted(lines))
        table = ('<table><caption>ریز جلسات دارای مانده</caption><thead><tr><th scope="col">تاریخ</th>'
                 '<th scope="col">کد جلسه</th><th scope="col">وضعیت</th><th scope="col">معلم</th>'
                 '<th scope="col">آموزشگاه</th><th scope="col">مانده</th></tr></thead>'
                 f'<tbody>{body}</tbody></table>')
    notes = ""
    if legacy:
        notes += f'<li>ماندهٔ ردیف‌های قدیمی بدون شناسهٔ جلسه: {_money(legacy)} (در تعداد جلسات نیامده است)</li>'
    outside_sessions = payable["payable_balance"] - payable["session_balance_due"]
    if outside_sessions > 0:
        notes += f'<li>بخش قراردادیِ مانده، خارج از ریز جلسات: {_money(outside_sessions)}</li>'
    counts = [
        _field("جلسات برگزارشدهٔ کلاس", str(breakdown["sessions_held"])),
        _field("جلسات دارای مانده با شناسهٔ ثبت‌شده", str(len(linked))),
    ]
    if attendance:
        summary = " · ".join(f"{label}: {attendance[label]}" for label in
                             ("حاضر", "با تأخیر", "غیبت موجه", "غیبت غیرموجه", "ثبت نشده") if attendance[label])
        counts.append(_field("حضور و غیاب این دانش‌آموز در کلاس", summary))
        if last is not None:
            counts.append(_field("تاریخ آخرین رکورد حضور و غیاب", _date(last)))
    else:
        counts.append(_field("حضور و غیاب این دانش‌آموز در کلاس", "ثبت نشده"))
    return f'<dl class="class-meta session-counts">{"".join(counts)}</dl>{table}' + (f'<ul class="class-notes">{notes}</ul>' if notes else "")


def enrollment_print_card(db: Session, enrollment: Enrollment, breakdown: dict, payable: dict, *, detailed: bool) -> str:
    course = enrollment.course
    teacher = course.teacher
    heading = f'<h3>{_text(course.title, "کلاس بدون نام")}</h3>'
    fields = [_field("معلم", _text(display_name(teacher, "نامشخص") if teacher else "بدون معلم"))]
    if detailed:
        fields.extend([
            _field("کد کلاس", f'<bdi>{_text(course.code)}</bdi>'),
            _field("تاریخ ثبت‌نام", _date(parse_project_date(cast(str | None, enrollment.register_date)))),
        ])
        if teacher and teacher.teacher_code is not None:
            fields.append(_field("کد معلم", f'<bdi>{_text(teacher.teacher_code)}</bdi>'))
        if course.grade_level:
            fields.append(_field("پایه", _text(course.grade_level)))
        if course.days_of_week or course.class_time:
            schedule = " · ".join(f'<bdi>{_text(value)}</bdi>' for value in (course.days_of_week, course.class_time) if value)
            fields.append(_field("برنامهٔ فعلی کلاس", schedule))
        fields.extend([
            _field("پرداخت ثبت‌شده به معلم", _money(breakdown["paid_teacher"])),
            _field("پرداخت ثبت‌شده به آموزشگاه", _money(breakdown["paid_institute"])),
        ])
        if breakdown["has_contract"]:
            fields.append(_field("شهریهٔ قراردادی پس از تخفیف", _money(breakdown["tuition"])))
    fields.extend([
        _field("ماندهٔ معلم", _money(payable["payable_teacher"])),
        _field("ماندهٔ آموزشگاه", _money(payable["payable_institute"])),
        _field("جمع قابل پرداخت کلاس", _money(payable["payable_balance"])),
    ])
    details = _session_details(db, enrollment, breakdown, payable) if detailed else ""
    return f'<section class="class-card">{heading}<dl class="class-meta">{"".join(fields)}</dl>{details}</section>'
