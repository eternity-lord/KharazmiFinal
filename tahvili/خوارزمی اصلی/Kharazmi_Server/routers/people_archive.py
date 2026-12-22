"""Admin-only access to archived student and teacher records."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import String, and_, delete, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

import models
from dependencies import check_admin_access, display_name, get_current_user, get_db
from services.legacy_finance_admin import repair_case, search_cases
from services.student_retirement import retire_student_identity, revoke_student_access

router = APIRouter(prefix="/admin/people_archive", tags=["People archive"],
                   dependencies=[Depends(check_admin_access)])
Kind = Literal["students", "teachers"]
PersonModel = type[models.Student] | type[models.Teacher]
_BLOCKED = "این پرونده سابقه یا ماندهٔ مرتبط دارد و برای حفظ اطلاعات قابل حذف دائمی نیست؛ می‌توانید آن را بازگردانید."


class ArchivedPerson(BaseModel):
    id: int
    name: str
    code: int | None
    branch_name: str | None
    can_purge: bool


class ArchivePage(BaseModel):
    items: list[ArchivedPerson]
    next_cursor: int | None


class ArchiveTarget(BaseModel):
    expected_code: int = Field(ge=0)


class PurgeConfirmation(ArchiveTarget):
    confirmation: Literal["permanent_delete", "remove_student_identity_keep_history"]


def _scope(person: PersonModel, actor: models.User):
    filters = [person.is_deleted.is_(True)]
    if person is models.Student:
        filters.append(person.archive_identity_removed.is_(False))
    if actor.branch_id is not None:
        filters.append(person.branch_id == actor.branch_id)
    return filters


def _no_history(person: PersonModel):
    target = person.__table__.c.id
    # Use Core so archived child rows also count, and future model FKs are covered.
    conditions = [
        ~exists(select(1).where(fk.parent == target)).correlate(person.__table__)
        for table in models.Base.metadata.tables.values()
        for fk in table.foreign_keys
        if fk.column is target
    ]
    if person is models.Student:
        conditions.extend([
            person.user_id.is_(None), person.parent_user_id.is_(None),
            func.coalesce(person.wallet_teacher, 0) == 0,
            func.coalesce(person.wallet_institute, 0) == 0,
            func.coalesce(person.wallet_balance, 0) == 0,
            ~exists(select(1).where(or_(
                models.User.username == ("student:" + person.id.cast(String)),
                models.User.username == ("parent:" + person.id.cast(String)),
            ))),
        ])
    else:
        conditions.extend([
            ~exists(select(1).where(models.ClassDeletionRequest.requested_by_teacher_id == person.id)),
            ~exists(select(1).where(models.User.username == person.mobile, models.User.role == "teacher")),
        ])
    return conditions


def _person(kind: Kind) -> PersonModel:
    return models.Student if kind == "students" else models.Teacher


def _code(kind: Kind):
    return models.Student.student_code if kind == "students" else models.Teacher.teacher_code


class LegacyRepairPlan(BaseModel):
    student_id: int
    enrollment_id: int
    transaction_ids: list[int]
    settlement_ids: list[int]
    covered: list[int]
    wallet_before: list[int]
    wallet_after: list[int]


class LegacyRepairConfirmation(BaseModel):
    confirmation: Literal["repair_one_legacy_case"]
    plan: LegacyRepairPlan


@router.get("/legacy_finance/cases")
def search_legacy_finance(db: Annotated[Session, Depends(get_db)],
                          actor: Annotated[models.User, Depends(get_current_user)],
                          q: Annotated[str, Query(max_length=100)] = "",
                          before_id: Annotated[int | None, Query(gt=0)] = None):
    return search_cases(db, actor, q, before_id)


@router.post("/legacy_finance/{enrollment_id}/apply")
def apply_legacy_finance(enrollment_id: int, request: LegacyRepairConfirmation,
                         db: Annotated[Session, Depends(get_db)],
                         actor: Annotated[models.User, Depends(get_current_user)]):
    return repair_case(db, actor, enrollment_id, request.plan.model_dump())


@router.get("/{kind}", response_model=ArchivePage)
def list_archived_people(
    kind: Kind,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[models.User, Depends(get_current_user)],
    q: Annotated[str, Query(max_length=100)] = "",
    before_id: Annotated[int | None, Query(gt=0)] = None,
) -> ArchivePage:
    person = _person(kind)
    code = _code(kind)
    filters = _scope(person, actor)
    if before_id is not None:
        filters.append(person.id < before_id)
    term = q.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    if term:
        name: ColumnElement[str] = func.coalesce(person.first_name, "") + " " + func.coalesce(person.last_name, "")
        matches = [name.contains(term, autoescape=True), person.national_code == term]
        if term.isascii() and term.isdigit() and len(term) <= 9:
            matches.append(code == int(term))
        filters.append(or_(*matches))
    # Conditional DELETE re-checks the same predicate under a DB write lock.
    eligible = and_(*_no_history(person))
    rows = db.execute(select(person, code, models.Branch.name, eligible)
                      .outerjoin(models.Branch, models.Branch.id == person.branch_id)
                      .where(*filters).order_by(person.id.desc()).limit(51)).all()
    return ArchivePage(items=[ArchivedPerson(id=row.id, name=display_name(row, "—"), code=row_code,
                                             branch_name=branch, can_purge=bool(can_purge))
                              for row, row_code, branch, can_purge in rows[:50]],
                       next_cursor=rows[49][0].id if len(rows) > 50 else None)


@router.post("/{kind}/{person_id}/restore")
def restore_archived_person(kind: Kind, person_id: int, target: ArchiveTarget,
                            db: Annotated[Session, Depends(get_db)],
                            actor: Annotated[models.User, Depends(get_current_user)]) -> dict[str, str]:
    person = _person(kind)
    # Do not reset suspension, approval, history or finances. Login handles its own shadow accounts.
    identity = db.execute(update(person).where(person.id == person_id, *_scope(person, actor),
                                               func.coalesce(_code(kind), 0) == target.expected_code)
                          .values(is_deleted=False).returning(person.id)).scalar_one_or_none()
    if identity is None:
        raise HTTPException(404, "پرونده در آرشیو یافت نشد")
    if kind == "teachers":
        # Some legacy archive/rejection paths left teacher sessions behind. Never
        # let restoring the record reactivate a token issued before archiving.
        db.execute(delete(models.UserSession).where(models.UserSession.teacher_id == person_id))
    else:
        revoke_student_access(db, person_id, strict=False)
    db.add(models.ActivityLog(admin_username=actor.username, action=f"restore_archived_{kind}", target_id=person_id,
                              details=str(target.expected_code)))
    db.commit()
    return {"message": "همان پرونده از آرشیو بازگردانده شد."}


@router.post("/{kind}/{person_id}/purge")
def purge_archived_person(kind: Kind, person_id: int, confirmation: PurgeConfirmation,
                          db: Annotated[Session, Depends(get_db)],
                          actor: Annotated[models.User, Depends(get_current_user)]) -> dict[str, str]:
    person = _person(kind)
    filters = [person.id == person_id, *_scope(person, actor),
               func.coalesce(_code(kind), 0) == confirmation.expected_code]
    if confirmation.confirmation == "remove_student_identity_keep_history":
        if kind != "students":
            raise HTTPException(422, "این تأیید فقط برای پروندهٔ دانش‌آموز است.")
        try:
            retire_student_identity(db, actor, person_id, filters)
            db.commit()
        except HTTPException:
            db.rollback()
            raise
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, _BLOCKED) from exc
        return {"message": "پرونده از آرشیو حذف شد؛ سوابق حسابداری بدون تغییر باقی ماند."}
    try:
        # A single write with correlated predicates prevents stale UI checks and ORM cascades.
        identity = db.execute(delete(person).where(*filters, *_no_history(person))
                              .returning(person.id)).scalar_one_or_none()
        if identity is None:
            if db.scalar(select(person.id).where(*filters)) is None:
                raise HTTPException(404, "پرونده در آرشیو یافت نشد")
            raise HTTPException(409, _BLOCKED)
        db.add(models.ActivityLog(admin_username=actor.username, action=f"purge_archived_{kind}", target_id=person_id,
                                  details=str(confirmation.expected_code)))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, _BLOCKED) from exc
    return {"message": "پرونده بدون سابقه به‌طور دائمی حذف شد."}
