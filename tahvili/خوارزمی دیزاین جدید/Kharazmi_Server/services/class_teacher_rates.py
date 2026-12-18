"""Immutable teacher rates and their effective dates (amounts are whole toman)."""
import json
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from typing import cast

from fastapi import HTTPException
from sqlalchemy.orm import Session

from models import ActivityLog, Course, LiveSession, SessionLog
from services.live_session import PENDING_TEACHER_SHARE


@dataclass(frozen=True)
class TeacherRate:
    per_student: int | None = None
    fixed_total: int | None = None

    def __post_init__(self) -> None:
        if (self.per_student is None) == (self.fixed_total is None):
            raise ValueError('Exactly one teacher rate must be specified')
        amount = self.fixed_total if self.fixed_total is not None else self.per_student
        if type(amount) is not int or not 0 <= amount <= 2**63 - 1:
            raise ValueError('Invalid whole-toman teacher rate')

    def serialize(self) -> str:
        return json.dumps([self.per_student, self.fixed_total], separators=(',', ':'))

    @classmethod
    def deserialize(cls, data: str) -> 'TeacherRate':
        values = json.loads(data)
        if not isinstance(values, list) or len(values) != 2:
            raise ValueError('Invalid teacher rate snapshot')
        return cls(*values)


@dataclass(frozen=True)
class RateTimeline:
    initial: TeacherRate
    entries: tuple[tuple[date, TeacherRate], ...] = ()

    @property
    def current(self) -> TeacherRate:
        return self.entries[-1][1] if self.entries else self.initial

    def on(self, day: date) -> TeacherRate:
        for effective, rate in reversed(self.entries):
            if effective <= day:
                return rate
        return self.initial

    def schedule(self, day: date, rate: TeacherRate) -> 'RateTimeline':
        if self.entries and day < self.entries[-1][0]:
            raise ValueError('Cannot insert a rate before the last change')
        if rate == self.current:
            return self
        entries = self.entries[:-1] if self.entries and self.entries[-1][0] == day else self.entries
        return RateTimeline(self.initial, (*entries, (day, rate)))

    def serialize(self) -> str:
        return json.dumps([self.initial.serialize(), [[d.isoformat(), r.serialize()] for d, r in self.entries]],
                          separators=(',', ':'))

    @classmethod
    def deserialize(cls, data: str) -> 'RateTimeline':
        values = json.loads(data)
        if not isinstance(values, list) or len(values) != 2 or not isinstance(values[1], list):
            raise ValueError('Invalid teacher rate history')
        initial = TeacherRate.deserialize(values[0])
        entries = tuple((date.fromisoformat(day), TeacherRate.deserialize(rate)) for day, rate in values[1])
        if any(previous[0] >= current[0] for previous, current in pairwise(entries)):
            raise ValueError('Invalid teacher rate history order')
        return cls(initial, entries)


def current_teacher_rate(course: Course) -> TeacherRate:
    if course.teacher_session_total is not None:
        return TeacherRate(fixed_total=course.teacher_session_total)
    return TeacherRate(per_student=cast(int | None, course.teacher_session_price) or 0)


def teacher_rate_for_session(course: Course, day: date, snapshot: str | None = None) -> TeacherRate:
    if snapshot is not None:
        return TeacherRate.deserialize(snapshot)
    if course.teacher_rate_history is None:
        return current_teacher_rate(course)
    return RateTimeline.deserialize(course.teacher_rate_history).on(day)


def change_course_teacher_rate(db: Session, course_id: int, expected: TeacherRate, new: TeacherRate,
                               today: date, *, owner_id: int | None = None, admin_user_id: int | None = None) -> None:
    """Update a course and snapshot already registered/in-progress sessions in one transaction."""
    course = db.query(Course).filter(Course.id == course_id, Course.is_deleted.is_(False)).first()
    if course is None:
        raise HTTPException(404, 'کلاس یافت نشد')
    if owner_id is not None and course.teacher_id != owner_id:
        raise HTTPException(403, 'فقط معلمِ مالک کلاس می‌تواند نرخ را تغییر دهد')
    current = current_teacher_rate(course)
    if current != expected:
        raise HTTPException(409, 'نرخ کلاس تغییر کرده است؛ صفحه را دوباره باز کنید')
    if new == current:
        return
    history = course.teacher_rate_history
    timeline = RateTimeline.deserialize(history) if history is not None else RateTimeline(initial=current)
    next_timeline = timeline.schedule(today, new)
    changed = db.query(Course).filter(
        Course.id == course_id, Course.is_deleted.is_(False), Course.is_suspended.is_(False),
        Course.teacher_rate_history == history, Course.teacher_id == course.teacher_id,
    ).update({Course.teacher_rate_history: next_timeline.serialize(),
              Course.teacher_session_price: new.per_student or 0, Course.teacher_session_total: new.fixed_total},
             synchronize_session='fetch')
    if changed != 1:
        raise HTTPException(409, 'نرخ کلاس هم‌زمان تغییر کرده است؛ دوباره تلاش کنید')
    db.query(SessionLog).filter(SessionLog.course_id == course_id, SessionLog.is_deleted.is_(False),
                                SessionLog.teacher_rate_snapshot.is_(None)).update(
        {SessionLog.teacher_rate_snapshot: current.serialize()}, synchronize_session='fetch')
    db.query(LiveSession).filter(LiveSession.course_id == course_id,
                                 LiveSession.status.in_(('LIVE', PENDING_TEACHER_SHARE)),
                                 LiveSession.teacher_rate_snapshot.is_(None)).update(
        {LiveSession.teacher_rate_snapshot: current.serialize()}, synchronize_session='fetch')
    actor = f'admin:{admin_user_id}' if admin_user_id is not None else f'teacher:{owner_id}' if owner_id is not None else 'system'
    db.add(ActivityLog(action='teacher_course_rate_change', admin_username=actor, target_id=course_id,
                       details=json.dumps({'before': current.serialize(), 'after': new.serialize(), 'effective': today.isoformat()})))
