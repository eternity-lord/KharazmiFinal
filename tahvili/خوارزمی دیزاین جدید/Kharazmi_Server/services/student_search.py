"""Shared literal identity search for the invoice form and remittance management."""

from sqlalchemy import func, or_

from models import Student

_LETTERS = (("ي", "ی"), ("ى", "ی"), ("ك", "ک"), ("\u200c", " "))
_NAME_TRANSLATION = {ord(old): new for old, new in _LETTERS}
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize_search(value: str) -> str:
    return " ".join(value.translate(_NAME_TRANSLATION).translate(_DIGITS).split())


def normalized_name(column):
    for old, new in _LETTERS:
        column = func.replace(column, old, new)
    return column


def student_identity_matches(term: str):
    """An already-normalized term, including an optional full name or national ID."""
    first = normalized_name(func.trim(func.coalesce(Student.first_name, "")))
    last = normalized_name(func.trim(func.coalesce(Student.last_name, "")))
    return or_(
        first.icontains(term, autoescape=True),
        last.icontains(term, autoescape=True),
        (first + " " + last).icontains(term, autoescape=True),
        Student.national_code.icontains(term, autoescape=True),
    )
