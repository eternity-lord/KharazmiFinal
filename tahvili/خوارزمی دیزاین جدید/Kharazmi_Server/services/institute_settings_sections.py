"""Narrow, conflict-checked edits to one institute settings section."""
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr
from sqlalchemy import update

from models import InstituteSettings
from validation import statement_card_for_display, validate_statement_card

Section = Literal["identity", "print", "classes", "alerts"]
_SECTIONS = {
    "identity": {"name", "phone", "address", "official_email", "manager_contact_name", "manager_contact_phone"},
    "print": {"card_number", "footer_text"},
    "classes": {"live_session_max_minutes", "teachers_active"},
    "alerts": {"teacher_settlement_alert_days"},
}
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_MANDATORY = {"name": 120, "address": 600, "phone": 40}
_NUMERIC = {"live_session_max_minutes": 1440, "teacher_settlement_alert_days": 3650}


class InstituteSectionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, StrictStr | StrictInt | StrictBool]
    expected: dict[str, StrictStr | StrictInt | StrictBool | None]


def _validate(field: str, value):
    if field in _NUMERIC:
        if type(value) is not int or not 1 <= value <= _NUMERIC[field]:
            raise ValueError(f"عدد باید بین ۱ و {_NUMERIC[field]} باشد")
        return value
    if field == "teachers_active":
        if type(value) is not bool:
            raise ValueError("وضعیت دسترسی باید روشن یا خاموش باشد")
        return value
    if not isinstance(value, str):
        raise ValueError("مقدار متنی لازم است")
    value = value.strip()
    if field in _MANDATORY and not 1 <= len(value) <= _MANDATORY[field]:
        raise ValueError("فیلد الزامی است یا طول متن بیش از حد مجاز است")
    if field == "manager_contact_name" and len(value) > 120:
        raise ValueError("نام مدیر حداکثر ۱۲۰ نویسه است")
    if field in {"phone", "manager_contact_phone"}:
        if field == "manager_contact_phone" and not value:
            return ""
        value = value.translate(_DIGITS)
        if len(value) > 40:
            raise ValueError("شماره تماس معتبر نیست")
        if not re.fullmatch(r"[0-9+()\- ]+", value) or not 7 <= sum(c.isdigit() for c in value) <= 20:
            raise ValueError("شماره تماس معتبر نیست")
    if field == "official_email" and value:
        if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("نشانی ایمیل معتبر نیست")
    if field == "footer_text" and len(value) > 300:
        raise ValueError("متن پایین چاپ حداکثر ۳۰۰ نویسه است")
    if field == "card_number":
        return validate_statement_card(value)
    return value


def save_section(db, section: Section, patch: InstituteSectionPatch):
    keys = set(patch.changes)
    if not keys or not keys <= _SECTIONS[section] or keys != set(patch.expected):
        raise HTTPException(422, "فقط فیلدهای تغییرکردهٔ همین بخش و مقدار قبلی آن‌ها را بفرستید")
    values = {}
    for key, value in patch.changes.items():
        try:
            values[key] = _validate(key, value)
        except ValueError as exc:
            raise HTTPException(422, detail={"field": key, "message": str(exc)}) from None

    settings = db.query(InstituteSettings).order_by(InstituteSettings.id).first()
    if settings is None:
        raise HTTPException(409, "ابتدا تنظیمات آموزشگاه را بارگیری کنید")
    statement = update(InstituteSettings).where(InstituteSettings.id == settings.id)
    for key in keys:
        original = getattr(settings, key)
        display = statement_card_for_display(original) if key == "card_number" else original
        expected = patch.expected[key]
        if type(display) is not type(expected) or display != expected:
            raise HTTPException(409, "این بخش پس از بارگیری تغییر کرده است")
        # Compare the exact stored snapshot as well, to close the read/write race.
        statement = statement.where(getattr(InstituteSettings, key) == original)
    if db.execute(statement.values(**values)).rowcount != 1:
        db.rollback()
        raise HTTPException(409, "این بخش هم‌زمان تغییر کرده است")
    db.commit()
    return {"message": "تنظیمات این بخش ذخیره شد", "values": values}
