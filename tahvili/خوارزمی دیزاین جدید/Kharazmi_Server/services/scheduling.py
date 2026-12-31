"""لایهٔ service — منطق زمان‌بندی کلاس (REFAC P3a).

چرا این ماژول: `parse_time_to_minutes`/`days_overlap`/`check_scheduling_conflicts` قواعد
خالصِ «تداخل نوبت هفتگی» هستند و هیچ وابستگی‌ای به HTTP ندارند، ولی وسط `routers/classes.py`
تعریف شده بودند و `routers/admin.py` هم برای استفاده از آن‌ها مجبور بود از **روترِ دیگر**
import کند (`from routers.classes import check_scheduling_conflicts`). حالا قاعدهٔ زمان‌بندی
یک منبع یگانه دارد و روترها فقط مصرف‌کننده‌اند.

ساختار import مسیرهای قبلی حفظ شده و تحلیل روزها برای برنامهٔ چندروزه و
نام‌های قدیمی با منطق «وضعیت امروز» همسان است.
"""

from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from models import Course


def parse_time_to_minutes(time_str):
    # E.g. "16:00-17:30" or "16:00" or "16"
    try:
        time_str = time_str.strip().replace(" ", "").translate(str.maketrans(
            "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩–—", "01234567890123456789--"))
        if "-" in time_str:
            parts = time_str.split("-")
            start_str = parts[0]
            end_str = parts[1]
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


def weekly_days(value: str | None) -> list[int]:
    """Saturday-based indices using the same weekday parsing as Today."""
    from today_summary import schedule_matches_date

    saturday = date(2026, 1, 3)
    return [index for index in range(7) if schedule_matches_date(value, saturday + timedelta(days=index))]


def days_overlap(day1, day2):
    days1, days2 = weekly_days(day1), weekly_days(day2)
    return bool(set(days1).intersection(days2))


def check_scheduling_conflicts(db: Session, teacher_id: int, days_of_week: str,
                               class_time: str, exclude_course_id: int | None = None):
    """Return active classes which overlap the proposed weekly slot."""
    proposed = parse_time_to_minutes(class_time)
    if not proposed:
        raise HTTPException(status_code=400, detail="ساعت کلاس معتبر نیست")
    result = []
    for other in db.query(Course).filter(
        Course.teacher_id == teacher_id, Course.is_deleted == False,
        Course.is_suspended == False, Course.is_paused == False
    ).all():
        if exclude_course_id and other.id == exclude_course_id:
            continue
        if not days_overlap(other.days_of_week or "", days_of_week or ""):
            continue
        other_time = parse_time_to_minutes(other.class_time or "")
        if other_time and proposed[0] < other_time[1] and other_time[0] < proposed[1]:
            result.append(other)
    return result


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
