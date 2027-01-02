"""لایهٔ service — منطق زمان‌بندی کلاس (REFAC P3a).

چرا این ماژول: `parse_time_to_minutes`/`days_overlap`/`check_scheduling_conflicts` قواعد
خالصِ «تداخل نوبت هفتگی» هستند و هیچ وابستگی‌ای به HTTP ندارند، ولی وسط `routers/classes.py`
تعریف شده بودند و `routers/admin.py` هم برای استفاده از آن‌ها مجبور بود از **روترِ دیگر**
import کند (`from routers.classes import check_scheduling_conflicts`). حالا قاعدهٔ زمان‌بندی
یک منبع یگانه دارد و روترها فقط مصرف‌کننده‌اند.

ساختار import مسیرهای قبلی حفظ شده و تحلیل روزها برای برنامهٔ چندروزه و
نام‌های قدیمی با منطق «وضعیت امروز» همسان است.
"""

from collections import defaultdict
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Course, CourseWeeklySlot


def parse_time_to_minutes(time_str):
    # E.g. "16:00-17:30" or "16:00" or "16"
    try:
        time_str = time_str.strip().replace(" ", "").translate(str.maketrans(
            "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩–—", "01234567890123456789--"))
        if "-" in time_str:
            start_str, end_str = time_str.split("-")
        else:
            start_str = time_str
            end_str = None

        def to_min(t_s):
            if ":" in t_s:
                h, m = t_s.split(":")
                hour, minute = int(h), int(m)
                if hour < 0 or not 0 <= minute < 60:
                    raise ValueError("Invalid clock time")
                return hour * 60 + minute
            return int(t_s) * 60

        start_m = to_min(start_str)
        # پیش‌فرض ۹۰ دقیقه برای جلسه کلاسی تک‌ساعته
        end_m = to_min(end_str) if end_str else start_m + 90
        return (start_m, end_m) if 0 <= start_m < end_m <= 1440 else None
    except Exception:
        return None


WEEKDAY_NAMES = ("شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه")


PERSIAN_DAY_NAMES = {weekday: WEEKDAY_NAMES[(weekday + 2) % 7] for weekday in range(7)}
# Preserve the label previously returned by the Today API.
PERSIAN_DAY_NAMES[3] = "پنجشنبه"


def weekly_days(value: str | None) -> list[int]:
    """Parse Persian names and زوج/فرد into Saturday-based indices."""
    schedule = (value or "").strip().replace("ي", "ی").replace("ك", "ک")
    for prefix in ("سه", "پنج"):
        for separator in (" ", "\t", "\u200c"):
            schedule = schedule.replace(prefix + separator + "شنبه", prefix + "شنبه")
    days = set()
    names = tuple(day.replace("\u200c", "") for day in WEEKDAY_NAMES)
    # Longer names first: «شنبه» is also a substring of other weekday names.
    for index in sorted(range(7), key=lambda i: len(names[i]), reverse=True):
        if names[index] in schedule:
            days.add(index)
            schedule = schedule.replace(names[index], " ")
    if "زوج" in schedule:
        days.update((0, 2, 4))
    if "فرد" in schedule:
        days.update((1, 3, 5))
    return sorted(days)


def schedule_matches_date(days_of_week: str | None, date_value: date) -> bool:
    return (date_value.weekday() + 2) % 7 in weekly_days(days_of_week)


def days_overlap(day1, day2):
    return bool(set(weekly_days(day1)).intersection(weekly_days(day2)))


def extra_weekly_slots(db: Session, course_ids) -> dict[int, list[tuple[int, int, int]]]:
    slots = defaultdict(list)
    if course_ids:
        for row in db.scalars(select(CourseWeeklySlot).where(CourseWeeklySlot.course_id.in_(course_ids))
                              .order_by(CourseWeeklySlot.day, CourseWeeklySlot.start_minute)):
            slots[row.course_id].append((row.day, row.start_minute, row.end_minute))
    return slots


def primary_weekly_slots(course: Course) -> list[tuple[int, int, int]]:
    span = parse_time_to_minutes(course.class_time or "")
    return [(day, *span) for day in weekly_days(course.days_of_week)] if span else []


def overlaps_weekly_slot(slot, days, start, end):
    return slot[0] in days and start < slot[2] and slot[1] < end


def check_scheduling_conflicts(db: Session, teacher_id: int, days_of_week: str,
                               class_time: str, exclude_course_id: int | None = None, *,
                               exclude_occurrence: tuple[int, int, int, int] | None = None):
    """Return active classes which overlap the proposed weekly slot, including extra occurrences."""
    proposed = parse_time_to_minutes(class_time)
    if not proposed:
        raise HTTPException(status_code=400, detail="ساعت کلاس معتبر نیست")
    courses = db.query(Course).filter(
        Course.teacher_id == teacher_id, Course.is_deleted == False,
        Course.is_suspended.is_not(True), Course.is_paused.is_not(True)
    ).all()
    extra = extra_weekly_slots(db, [course.id for course in courses])
    days = set(weekly_days(days_of_week))
    return [course for course in courses if course.id != exclude_course_id and any(
        (course.id, *slot) != exclude_occurrence and overlaps_weekly_slot(slot, days, *proposed)
        for slot in primary_weekly_slots(course) + extra.get(course.id, [])
    )]


def class_schedule_is_missing(course):
    """Only intentionally unspecified fields can be explicitly approved without a check."""
    missing = {"", "نامشخص"}
    return (course.class_time or "").strip() in missing or (course.days_of_week or "").strip() in missing


def approval_schedule_conflicts(db, course, allow_unscheduled=False):
    """Keep known conflicts blocking; unknown schedules need explicit confirmation."""
    time = (course.class_time or "").strip()
    if time not in ("", "نامشخص") and parse_time_to_minutes(time) is None:
        raise HTTPException(status_code=400, detail="ساعت کلاس معتبر نیست")
    if class_schedule_is_missing(course):
        if not allow_unscheduled:
            raise HTTPException(status_code=400, detail="برنامه کلاس مشخص نیست؛ تأیید بدون بررسی تداخل نیاز به تأیید صریح دارد")
        return None
    return check_scheduling_conflicts(db, course.teacher_id, course.days_of_week or "", time, course.id)
