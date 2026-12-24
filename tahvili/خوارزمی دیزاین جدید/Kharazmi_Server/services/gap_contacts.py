"""Minimal staff directory for Kharazmi Gap. Never exposes a phone or login name."""
from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from dependencies import display_name, resolve_effective_sub_role
from models import Teacher, User


def gap_contacts(db: Session, actor: User, role: str) -> list[dict]:
    result: list[dict] = []
    if role not in ('admin', 'teacher'):
        raise HTTPException(403, 'خوارزمی‌گپ برای مدیر و معلم است')
    admins = select(User).where(
        User.id != actor.id,
        or_(User.sub_role == 'admin', User.sub_role.is_(None), User.sub_role == ''),
    )
    if actor.branch_id is not None or role == 'teacher':
        admins = admins.where(or_(User.branch_id.is_(None), User.branch_id == actor.branch_id))
    for account in db.scalars(admins.order_by(User.id)):
        if resolve_effective_sub_role(account) == 'admin':
            result.append({'id': account.id, 'role': 'admin', 'name': (account.full_name or '').strip() or 'مدیریت آموزشگاه'})
    if role == 'admin':
        teachers = select(Teacher).where(Teacher.is_deleted.is_not(True), Teacher.is_suspended.is_not(True),
                                         Teacher.is_approved.is_(True))
        if actor.branch_id is not None:
            teachers = teachers.where(Teacher.branch_id == actor.branch_id)
        for teacher in db.scalars(teachers.order_by(Teacher.id)):
            result.append({'id': teacher.id, 'role': 'teacher', 'name': display_name(teacher, 'معلم')})
    return result
