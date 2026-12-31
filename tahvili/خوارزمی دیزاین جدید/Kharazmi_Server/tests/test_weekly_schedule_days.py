from datetime import date

from services.scheduling import days_overlap, parse_time_to_minutes, weekly_days
from today_summary import schedule_matches_date


def test_multiday_and_legacy_patterns_share_one_parser():
    assert weekly_days('پنج شنبه،دوشنبه،سه شنبه') == [2, 3, 5]
    assert weekly_days('زوج') == [0, 2, 4]
    assert weekly_days('فرد و جمعه') == [1, 3, 5, 6]
    assert days_overlap('روزهای زوج', 'جمعه،چهارشنبه')
    assert not days_overlap('روزهای فرد', 'شنبه،جمعه')
    assert not days_overlap('جمعه', 'نامشخص')
    assert schedule_matches_date('سه‌شنبه،پنج‌شنبه', date(2026, 12, 3))
    assert not schedule_matches_date('دوشنبه،یکشنبه', date(2026, 12, 5))


def test_legacy_times_allow_local_digits_but_not_invalid_clock_times():
    assert parse_time_to_minutes('۲۰:۳۰–۲۲:۰۰') == (1230, 1320)
    assert parse_time_to_minutes('۱۶') == (960, 1050)
    assert parse_time_to_minutes('16:60') is None
    assert parse_time_to_minutes('16:00-14:00') is None
