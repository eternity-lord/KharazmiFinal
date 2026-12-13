"""Rate history uses synthetic amounts and never touches the real database."""
from datetime import date

import pytest

from services.class_teacher_rates import RateTimeline, TeacherRate


def test_rate_change_keeps_historical_price_and_switches_future_mode():
    old = TeacherRate(per_student=700_000)
    new = TeacherRate(fixed_total=900_000)
    original = RateTimeline(initial=old)
    updated = original.schedule(date(2026, 12, 2), new)
    assert updated.on(date(2026, 12, 1)) == old
    assert updated.on(date(2026, 12, 2)) == new
    assert updated.on(date(2026, 12, 3)) == new
    assert original.current == old
    assert RateTimeline.deserialize(updated.serialize()) == updated


def test_same_day_change_uses_latest_for_new_sessions_and_preserves_earlier_days():
    before = TeacherRate(per_student=700_000)
    change_day = date(2026, 12, 2)
    timeline = RateTimeline(initial=before).schedule(change_day, TeacherRate(fixed_total=900_000))
    later = timeline.schedule(change_day, TeacherRate(per_student=800_000))
    assert later.on(change_day) == TeacherRate(per_student=800_000)
    assert later.on(date(2026, 12, 1)) == before
    assert timeline.on(change_day) == TeacherRate(fixed_total=900_000)
    with pytest.raises(ValueError):
        later.schedule(date(2026, 12, 1), before)


@pytest.mark.parametrize('per_student,fixed_total', [(1, 2), (-1, None), (None, -1), (None, None)])
def test_rate_rejects_invalid_and_ambiguous_modes(per_student, fixed_total):
    with pytest.raises(ValueError):
        TeacherRate(per_student=per_student, fixed_total=fixed_total)


def test_free_fixed_session_is_not_legacy_default_tariff():
    assert TeacherRate(fixed_total=0) != TeacherRate(per_student=0)
