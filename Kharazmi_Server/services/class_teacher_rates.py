"""Immutable teacher rates and their effective dates (amounts are whole toman)."""
import json
from dataclasses import dataclass
from datetime import date
from itertools import pairwise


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
