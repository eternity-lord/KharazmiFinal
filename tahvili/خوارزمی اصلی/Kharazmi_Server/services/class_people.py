"""Shared criteria for finding classes by staff and current pupil names."""
from sqlalchemy import and_, func
from sqlalchemy.sql.elements import ColumnElement

from models import Course, Enrollment, Student

NAME_LETTERS = (("ي", "ی"), ("ى", "ی"), ("ك", "ک"), ("\u200c", " "))
_NAME_TRANSLATION = str.maketrans(dict(NAME_LETTERS))
ACTIVE_CLASSES = (Course.is_deleted.is_(False), Course.is_suspended.is_not(True), Course.is_paused.is_not(True))
ACTIVE_MEMBERS: tuple[ColumnElement[bool], ...] = (Enrollment.is_deleted.is_(False), Student.is_deleted.is_(False), Student.is_suspended.is_not(True))


def normalize_name(value: str) -> str:
    return value.translate(_NAME_TRANSLATION).strip()


def normalized_column(column):
    for legacy, canonical in NAME_LETTERS:
        column = func.replace(column, legacy, canonical)
    return column


def name_matches(first, last, value: str):
    name = normalized_column(func.coalesce(first, "") + " " + func.coalesce(last, ""))
    # Every word must match the same person; SQL wildcard characters are literal.
    return and_(*(name.icontains(word, autoescape=True) for word in normalize_name(value).split()))
