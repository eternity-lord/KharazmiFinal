"""Branch-scoped publication for advisory classroom rates, never billing."""
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dependencies import (
    check_admin_access, check_user_login, get_current_user, get_db,
    resolve_creation_branch, resolve_session_teacher,
)
from models import Branch, RateAdvice, User

router = APIRouter(tags=["rate advice"])


class RateAdviceRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attendees: Annotated[int, Field(strict=True, ge=1, le=1000)]
    amount_toman: Annotated[int, Field(strict=True, ge=1, le=1_000_000_000)]


class RateAdviceDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    branch_id: Annotated[int, Field(strict=True, ge=1)]
    expected_revision: Annotated[str, StringConstraints(max_length=36)] | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    rows: Annotated[list[RateAdviceRow], Field(min_length=1, max_length=20)]

    @field_validator("rows")
    @classmethod
    def distinct_attendance(cls, rows):
        if len({row.attendees for row in rows}) != len(rows):
            raise ValueError("شمار حاضرین باید در هر ردیف یکتا باشد")
        return sorted(rows, key=lambda row: row.attendees)


class RateAdviceNotice(BaseModel):
    revision: str
    description: str
    rows: list[RateAdviceRow]


class RateAdviceBranch(BaseModel):
    id: int
    name: str


class RateAdviceView(BaseModel):
    branch_id: int | None = None
    branch_name: str | None = None
    available_branches: list[RateAdviceBranch] = Field(default_factory=list)
    notice: RateAdviceNotice | None = None


def _branch_name(db: Session, branch_id: int) -> str:
    return db.get(Branch, branch_id).name


@router.get("/rate_advice", response_model=RateAdviceView)
def get_rate_advice(
    role: str = Depends(check_user_login), user: User = Depends(get_current_user),
    branch_id: int | None = None, authorization: str | None = Header(None), db: Session = Depends(get_db),
):
    if role == "teacher":
        if branch_id is not None:
            raise HTTPException(403, "معلم تنها می‌تواند پیشنهاد شعبهٔ خودش را مشاهده کند")
        teacher = resolve_session_teacher(db, authorization)
        if not teacher or teacher.is_suspended or not teacher.is_approved:
            raise HTTPException(403, "پروندهٔ معلم در دسترس نیست")
        branch_id = resolve_creation_branch(db, teacher=teacher)
    elif role == "admin":
        if branch_id is None and user.branch_id is None:
            available = db.query(Branch).filter(Branch.active.is_(True)).order_by(Branch.name, Branch.id).all()
            if len(available) > 1:
                return RateAdviceView(available_branches=[RateAdviceBranch(id=b.id, name=b.name) for b in available])
        branch_id = resolve_creation_branch(db, user=user, requested_branch_id=branch_id)
    else:
        raise HTTPException(403, "دسترسی به نرخ پیشنهادی مجاز نیست")

    row = db.get(RateAdvice, branch_id)
    notice = RateAdviceNotice(revision=row.revision, description=row.description, rows=row.rows) if row else None
    return RateAdviceView(branch_id=branch_id, branch_name=_branch_name(db, branch_id), notice=notice)


@router.put("/rate_advice", response_model=RateAdviceView)
def publish_rate_advice(
    draft: RateAdviceDraft, _: str = Depends(check_admin_access),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    branch_id = resolve_creation_branch(db, user=user, requested_branch_id=draft.branch_id)
    branch_name = _branch_name(db, branch_id)
    conflict = HTTPException(409, "نسخهٔ منتشرشده تغییر کرده است؛ ابتدا پیشنهاد تازه را بارگیری کنید")
    revision = str(uuid4())
    values = dict(revision=revision, description=draft.description, rows=[row.model_dump() for row in draft.rows])
    if draft.expected_revision is None:
        db.add(RateAdvice(branch_id=branch_id, **values))
    else:
        statement = update(RateAdvice).where(
            RateAdvice.branch_id == branch_id, RateAdvice.revision == draft.expected_revision,
        ).values(**values)
        if db.execute(statement).rowcount != 1:
            db.rollback()
            raise conflict
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # Another admin may have published the first revision during review.
        if draft.expected_revision is None and db.get(RateAdvice, branch_id) is not None:
            raise conflict from exc
        raise
    return RateAdviceView(branch_id=branch_id, branch_name=branch_name, notice=RateAdviceNotice(**values))
