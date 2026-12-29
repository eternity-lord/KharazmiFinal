"""Teacher recovery requires an administrator to verify the in-person receipt."""
import datetime
import re
import secrets
from hashlib import sha256
from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import or_
from sqlalchemy.orm import Session

from dependencies import (
    check_admin_access,
    get_current_user,
    get_db,
    hash_password,
    limiter,
    normalize_mobile,
    safe_person_name,
)
from models import ActivityLog, LoginAttempt, Teacher, TeacherPasswordRecovery, User, UserSession

router = APIRouter()
LIFETIME = datetime.timedelta(hours=24)
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


class RecoveryRequest(BaseModel):
    mobile: str = Field(max_length=32)
    national_code: str = Field(max_length=20)
    password: SecretStr
    confirmation: SecretStr


class RecoveryDecision(BaseModel):
    approve: bool
    reference: SecretStr | None = None


def _digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def _active_teacher():
    return (Teacher.is_approved.is_(True), Teacher.is_deleted.is_(False), Teacher.is_suspended.is_not(True))


def _expired_or_changed():
    return HTTPException(status_code=409, detail="درخواست منقضی شده یا اطلاعات حساب تغییر کرده است. فهرست را تازه کنید.")


@router.post("/auth/teacher-password-recovery", status_code=202)
@limiter.limit("12/10minutes")
def request_recovery(request: Request, response: Response, req: RecoveryRequest, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    mobile = normalize_mobile(req.mobile)
    national_code = req.national_code.translate(DIGITS).strip()
    password = req.password.get_secret_value()
    if not mobile or not re.fullmatch(r"[0-9]{10}", national_code):
        raise HTTPException(status_code=400, detail="شماره موبایل و کد ملی ۱۰ رقمی را بررسی کنید.")
    if not 4 <= len(password) <= 128 or not any(char.isalnum() for char in password) or password != req.confirmation.get_secret_value():
        raise HTTPException(status_code=400, detail="رمز باید ۴ تا ۱۲۸ نویسه، شامل حرف یا رقم باشد و با تکرار آن مطابقت داشته باشد.")

    now = datetime.datetime.utcnow()
    reference = secrets.token_hex(8).upper()
    candidate_hash = hash_password(password)
    # Same response for unknown, inactive and rate-limited identities. A receipt is not proof that the account exists.
    teacher = db.query(Teacher).filter(Teacher.national_code == national_code, *_active_teacher()).with_for_update().one_or_none()
    if teacher is not None and normalize_mobile(teacher.mobile) == mobile and teacher.password:
        recent = db.query(TeacherPasswordRecovery).filter(
            TeacherPasswordRecovery.teacher_id == teacher.id, TeacherPasswordRecovery.created_at > now - LIFETIME,
        )
        if recent.count() < 5:
            db.add(TeacherPasswordRecovery(
                teacher_id=teacher.id, reference_digest=_digest(reference), pending_password=candidate_hash,
                original_password_digest=_digest(cast(str, teacher.password)), mobile_snapshot=mobile,
                created_at=now, expires_at=now + LIFETIME,
            ))
    # Expired credentials need not be retained. The explicit review audit is stored separately.
    db.query(TeacherPasswordRecovery).filter(TeacherPasswordRecovery.expires_at <= now).delete(synchronize_session=False)
    db.commit()
    return {"reference": reference}


def _queue(db: Session, admin: User, now: datetime.datetime):
    query = db.query(TeacherPasswordRecovery, Teacher).join(Teacher).filter(
        TeacherPasswordRecovery.pending_password.is_not(None), TeacherPasswordRecovery.expires_at > now,
        *_active_teacher(),
    )
    if admin.branch_id is not None:
        query = query.filter(Teacher.branch_id == admin.branch_id)
    return query


@router.get("/admin/teacher-password-recovery", dependencies=[Depends(check_admin_access)])
def list_recovery_requests(
    response: Response, before: int | None = Query(None, ge=1),
    admin: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    now = datetime.datetime.utcnow()
    query = _queue(db, admin, now)
    if before is not None:
        query = query.filter(TeacherPasswordRecovery.id < before)
    rows = query.order_by(TeacherPasswordRecovery.id.desc()).limit(51).all()
    return {
        "items": [{
            "id": row.id, "teacher_name": safe_person_name(teacher.first_name, teacher.last_name, "معلم"),
            "mobile_suffix": row.mobile_snapshot[-4:], "requested_at": row.created_at.isoformat() + "Z",
        } for row, teacher in rows[:50]],
        "next_before": rows[49][0].id if len(rows) > 50 else None,
    }


@router.post("/admin/teacher-password-recovery/{request_id}", dependencies=[Depends(check_admin_access)])
@limiter.limit("30/5minutes")
def decide_recovery_request(
    request: Request, request_id: int, req: RecoveryDecision,
    admin: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    now = datetime.datetime.utcnow()
    # Lock the teacher first, so parallel approvals use a consistent lock order.
    teacher_id = db.query(TeacherPasswordRecovery.teacher_id).filter_by(id=request_id).scalar()
    if teacher_id is not None:
        db.query(Teacher.id).filter(Teacher.id == teacher_id).with_for_update().first()
    entry = _queue(db, admin, now).filter(TeacherPasswordRecovery.id == request_id).one_or_none()
    if entry is None:
        raise _expired_or_changed()
    row, teacher = entry
    chosen_hash = row.pending_password
    if req.approve:
        supplied = req.reference.get_secret_value().translate(DIGITS).replace("-", "").strip().upper() if req.reference else ""
        if not re.fullmatch(r"[0-9A-F]{16}", supplied) or not secrets.compare_digest(_digest(supplied), row.reference_digest):
            raise HTTPException(status_code=400, detail="شماره پیگیری با این درخواست مطابقت ندارد.")
        if (not teacher.password or _digest(cast(str, teacher.password)) != row.original_password_digest
                or normalize_mobile(teacher.mobile) != row.mobile_snapshot):
            raise _expired_or_changed()

    # Atomic one-time claim, including on SQLite (which ignores FOR UPDATE).
    claimed = db.query(TeacherPasswordRecovery).filter(
        TeacherPasswordRecovery.id == request_id, TeacherPasswordRecovery.pending_password == chosen_hash,
        TeacherPasswordRecovery.expires_at > now,
    ).update({TeacherPasswordRecovery.pending_password: None}, synchronize_session=False)
    if claimed != 1:
        db.rollback()
        raise _expired_or_changed()

    if req.approve:
        query = db.query(Teacher).filter(
            Teacher.id == teacher.id, Teacher.password == teacher.password, Teacher.mobile == teacher.mobile,
            *_active_teacher(),
        )
        if admin.branch_id is not None:
            query = query.filter(Teacher.branch_id == admin.branch_id)
        if query.update({Teacher.password: chosen_hash}, synchronize_session=False) != 1:
            db.rollback()
            raise _expired_or_changed()
        # Update only a matching teacher shadow; never touch a real admin/secretary account.
        shadow_ids: list[int] = []
        for shadow in db.query(User).filter(User.username.in_({teacher.mobile, row.mobile_snapshot}), User.role == "teacher"):
            if shadow.sub_role in (None, "teacher") and not db.query(Teacher.id).filter(
                Teacher.id != teacher.id, Teacher.mobile == shadow.username,
            ).first():
                shadow.password = chosen_hash
                shadow_ids.append(shadow.id)
        db.query(UserSession).filter(or_(
            UserSession.teacher_id == teacher.id,
            (UserSession.teacher_id.is_(None) & (UserSession.sub_role == "teacher") & UserSession.user_id.in_(shadow_ids)),
        )).delete(synchronize_session=False)
        db.query(LoginAttempt).filter(LoginAttempt.mobile == row.mobile_snapshot).delete()
        # Other pending proposals cannot replace the newly approved password.
        db.query(TeacherPasswordRecovery).filter(TeacherPasswordRecovery.teacher_id == teacher.id).update(
            {TeacherPasswordRecovery.pending_password: None}, synchronize_session=False,
        )
    db.add(ActivityLog(
        admin_username=admin.username, action="teacher_password_recovery_approved" if req.approve else "teacher_password_recovery_rejected",
        target_id=teacher.id,
    ))
    db.commit()
    return {"status": "approved" if req.approve else "rejected"}
