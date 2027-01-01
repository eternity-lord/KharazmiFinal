import datetime
import io
import json
import os
import secrets
import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, File, Header, HTTPException, Path, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_, update
from sqlalchemy.orm import Session

import models
from dependencies import (
    check_admin_access,
    check_admin_or_secretary_access,
    check_user_login,
    get_current_user,
    get_db,
    get_logged_in_teacher,
    hash_password,
    limiter,
    normalize_mobile,
    resolve_session_teacher,
    validate_image_upload,
)
from financial_calculations import calculate_enrollment_debt_breakdown, class_balance_fields, unpaid_linked_session_ids
from services import teacher_weekly_schedule, today_attendance
from services.class_people import ACTIVE_MEMBERS, name_matches, normalize_name
from models import (
    Attendance,
    Course,
    Enrollment,
    SessionLog,
    Settlement,
    Student,
    Teacher,
    Transaction,
    User,
    UserSession,
)
from schemas import (
    FullTeacherProfile,
    SettleRequest,
    TeacherCreate,
    TeacherListItem,
    TeacherProfileInfo,
    TeacherUpdate,
)
from services.teacher_avatars import MAX_UPLOAD_BYTES, avatar_path, replace_avatar
from storage import resolve_existing, storage_dir

router = APIRouter()

# FIX: Bug 22 - reuse the same checksum as schemas and online registration.
from validation import is_valid_iranian_national_code


@router.post("/teachers/register")
@limiter.limit("5/hour")
def register_teacher(request: Request, teacher: TeacherCreate, db: Session = Depends(get_db),
                     authorization: str | None = Header(None)):
    if not is_valid_iranian_national_code(teacher.national_code):
        raise HTTPException(status_code=400, detail="کد ملی وارد شده معتبر نیست")

    if db.query(Teacher).filter(Teacher.national_code == teacher.national_code).first():
        raise HTTPException(status_code=400, detail="این معلم قبلاً ثبت شده است")

    # FIX(security): یکتایی موبایل
    # FIX H20: نرمال‌سازی قبل از چک یکتایی و ذخیره (خالی مجاز و دست‌نخورده می‌ماند).
    _raw_mob = (teacher.mobile or "").strip()
    teacher_mobile = normalize_mobile(_raw_mob) if _raw_mob else ""
    if _raw_mob and not teacher_mobile:
        raise HTTPException(status_code=400, detail="فرمت شماره موبایل صحیح نیست")
    if db.query(Teacher).filter(Teacher.mobile == teacher_mobile).first():
        raise HTTPException(status_code=409, detail="این شماره موبایل قبلاً ثبت شده است")

    from dependencies import get_next_sequence_value
    next_code = get_next_sequence_value(db, "teacher", 101)

    # FIX(security): پسورد اولیه تصادفی و مستقل از کد ترتیبی حدس‌زدنی؛ فقط همین یک‌بار در پاسخ برمی‌گردد.
    _READABLE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"  # بدون 0/O/1/l/I
    initial_password = "".join(secrets.choice(_READABLE_ALPHABET) for _ in range(8))

    # FIX(teacher-approval/branch): شعبه‌ی معلم با سیاست مرکزی پروژه تعیین می‌شود تا رکورد
    # تازه «بدون شعبه» (NULL) رها نشود و صف تایید قابل scope شدن باشد.
    # - branch_id صریح در بدنه: نامعتبر/غیرمجاز → خطای همان سیاست (400/403).
    # - بدون ارسال صریح: از هویت فراخوان (توکن ادمین/منشی اپ) حل می‌شود؛ اگر قابل‌تعیین نبود
    #   (چند شعبه‌ی فعال و کاربر بدون شعبه) مقدار NULL می‌ماند — تخمین کورکورانه و رد ثبت‌نام ممنوع.
    from dependencies import get_session_from_token, resolve_creation_branch  # lazy، مثل بقیه‌ی مسیرها
    _caller_user = None
    if authorization:
        try:
            _parts = authorization.split()
            _token = _parts[1] if len(_parts) == 2 and _parts[0].lower() == "bearer" else None
            if _token:
                _sess, _ = get_session_from_token(db, _token)
                if _sess is not None:
                    _caller_user = db.query(User).filter(User.id == _sess.user_id).first()
        except Exception:
            _caller_user = None
    _requested_branch_id = teacher.branch_id
    try:
        _resolved_branch_id = resolve_creation_branch(
            db, user=_caller_user, requested_branch_id=_requested_branch_id
        )
    except HTTPException:
        if _requested_branch_id is not None:
            raise  # درخواست صریح نامعتبر باید خطا بدهد
        _resolved_branch_id = None  # بدون منبع قابل‌اعتماد ⇒ همان رفتار قبلی (بدون شعبه)

    teacher_data = teacher.model_dump()
    teacher_data["teacher_code"] = next_code
    teacher_data["mobile"] = teacher_mobile
    teacher_data["password"] = hash_password(initial_password) # رمز عبور به صورت هش شده ذخیره می‌شود
    teacher_data["branch_id"] = _resolved_branch_id

    new_teacher = Teacher(**teacher_data, is_approved=False)
    db.add(new_teacher)
    db.commit()
    return {
        "message": f"درخواست ثبت‌نام ارسال شد. کد معلم شما: {next_code}. منتظر تایید مدیر باشید.",
        "id": new_teacher.id,
        "teacher_code": next_code,
        "initial_password": initial_password
    }


@router.get("/teachers/list", response_model=list[TeacherListItem])
def get_all_teachers(
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    sub_role: str = Depends(check_user_login),
    # FIX L8: پیجینیشن اختیاری (پاسخ همچنان آرایه‌ی خام است تا اپ قدیمی نشکند؛
    # پیش‌فرضِ بدون‌پارامتر = همه مثل قبل، برای مهاجرت تدریجی اپ به skip/limit).
    skip: int = Query(0, ge=0),
    limit: int | None = Query(None, ge=1, le=200),
):
    # FIX L14: موبایل در response_model هست (schemas.py) پس مشکل دسترسی است نه فیلد —
    # ادمین/منشی لیست کامل، معلم فقط خودش، بقیه (شاگرد/والد) 403.
    # FIX(security): هرگز ORM خام برنگردان — فقط فیلدهای غیرحساس (بدون password/card_number/national_code).
    if sub_role not in ("admin", "secretary", "teacher"):
        raise HTTPException(status_code=403, detail="شما دسترسی لازم برای مشاهده‌ی لیست معلم‌ها را ندارید")
    q = db.query(Teacher).filter(Teacher.is_deleted == False)
    if sub_role == "teacher":
        me = get_logged_in_teacher(db, authorization)
        if me is None or me.is_deleted:
            raise HTTPException(status_code=403, detail="نشست معلم معتبر نیست")
        q = q.filter(Teacher.id == me.id)
    # FIX L8: ترتیب قطعی برای پیجینیشن پایدار (قبلاً .all() بدون order بود).
    q = q.order_by(Teacher.id)
    if skip:
        q = q.offset(skip)
    if limit is not None:
        q = q.limit(limit)
    teachers = q.all()
    return [
        TeacherListItem(
            id=t.id,
            first_name=t.first_name or "",
            last_name=t.last_name or "",
            mobile=t.mobile,
            teacher_code=t.teacher_code,
            profile_image=t.profile_image,
            is_approved=bool(t.is_approved),
            is_suspended=bool(t.is_suspended),
        )
        for t in teachers
    ]


# ==========================================
# 4. API های کلاس
# ==========================================


@router.get("/teachers/{teacher_id}/communication_history")
def get_teacher_communication_history(
    teacher_id: int,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    sub_role: str = Depends(check_user_login),
):
    """Combined SMS and internal-message history for an authorized profile view."""
    if sub_role not in ("admin", "secretary", "teacher"):
        raise HTTPException(
            status_code=403,
            detail="شما دسترسی لازم برای مشاهده تاریخچه ارتباطات را ندارید",
        )

    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")

    if sub_role == "teacher":

        logged_teacher = get_logged_in_teacher(db, authorization)
        if not logged_teacher or logged_teacher.id != teacher_id:
            raise HTTPException(
                status_code=403,
                detail="شما فقط مجاز به مشاهده تاریخچه ارتباطات خودتان هستید",
            )

    from communication_history import build_teacher_communication_history

    return build_teacher_communication_history(db=db, teacher=teacher)


@router.get("/teachers/{teacher_id}/collaboration_summary")
def get_teacher_collaboration_summary(
    teacher_id: int,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    _: str = Depends(check_admin_access),
):
    """Informational collaboration summary, admin only, read-only."""
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")
    from collaboration_summary import build_teacher_collaboration_summary
    return build_teacher_collaboration_summary(db=db, teacher_id=teacher_id)


@router.get("/teachers/{id}/today_summary")
def get_teacher_today_summary(
    id: int,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    sub_role: str = Depends(check_user_login),
    include_events: bool = False,
):
    """Real-time read-only summary for the logged-in teacher's dashboard."""
    if sub_role != "teacher":
        raise HTTPException(
            status_code=403,
            detail="این خلاصه فقط برای پنل معلم در دسترس است",
        )


    logged_teacher = get_logged_in_teacher(db, authorization)
    if not logged_teacher or logged_teacher.id != id:
        raise HTTPException(
            status_code=403,
            detail="شما فقط مجاز به مشاهده وضعیت امروز خودتان هستید",
        )

    from today_summary import build_teacher_today_summary

    summary = build_teacher_today_summary(db=db, teacher_id=id, include_events=include_events)
    if not summary:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")
    return summary


class TeacherStudentDirectorySearch(BaseModel):
    q: str = Field(min_length=2, max_length=100)


@router.post("/teachers/student-directory/search")
@limiter.limit("30/minute")
def teacher_student_directory(
    request: Request, search: TeacherStudentDirectorySearch,
    authorization: str | None = Header(None), db: Session = Depends(get_db),
    role: str = Depends(check_user_login),
):
    teacher = _active_dashboard_teacher(db, role, authorization)
    branch_id = teacher.branch_id
    if branch_id is None:
        branches = db.query(models.Branch.id).filter(models.Branch.active.is_(True)).limit(2).all()
        if len(branches) != 1:
            return []
        branch_id = branches[0][0]
    term = normalize_name(search.q)
    if len(term) < 2:
        return []
    digits = term.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    if digits.isdecimal():
        if len(digits) != 10 or not digits.isascii():
            return []
        match = Student.national_code == digits
    else:
        match = name_matches(Student.first_name, Student.last_name, term)
    rows = db.query(Student.first_name, Student.last_name, Student.father_name, Student.parent_mobile).filter(
        Student.is_deleted.is_(False), Student.branch_id == branch_id, match,
    ).order_by(Student.last_name, Student.first_name, Student.id).limit(25).all()
    return [dict(full_name=" ".join(part for part in (first, last) if part), guardian_name=guardian, phone=phone)
            for first, last, guardian, phone in rows]


@router.get("/teachers/me/class-debtors")
def teacher_class_debtors(
    side: str = Query(pattern="^(teacher|institute)$"),
    authorization: str | None = Header(None), db: Session = Depends(get_db),
    role: str = Depends(check_user_login),
):
    teacher = _active_dashboard_teacher(db, role, authorization)
    scope = db.query(Enrollment, Student, Course).join(Student, Enrollment.student_id == Student.id).join(
        Course, Enrollment.course_id == Course.id,
    ).filter(Course.teacher_id == teacher.id, Course.is_deleted.is_(False), Enrollment.is_deleted.is_(False),
             Student.is_deleted.is_(False))
    if teacher.branch_id is not None:
        scope = scope.filter(or_(Course.branch_id.is_(None), Course.branch_id == teacher.branch_id))
    result = []
    for enrollment, student, course in scope.order_by(Student.last_name, Student.id, Course.id):
        amount = class_balance_fields(calculate_enrollment_debt_breakdown(db, enrollment))[f"payable_{side}"]
        if amount > 0:
            result.append(dict(student_name=" ".join(part for part in (student.first_name, student.last_name) if part),
                               class_name=course.title, amount=amount))
    return result


class TeacherRemittanceCreate(BaseModel):
    enrollment_id: int = Field(gt=0)
    amount: int = Field(gt=0, le=1_000_000_000)
    payment_method: str = Field(pattern="^(card|cash)$")
    description: str = Field(default="", max_length=300)
    operation_id: uuid.UUID


class TeacherRemittanceEdit(BaseModel):
    description: str = Field(max_length=300)
    amount: int | None = Field(default=None, gt=0, le=1_000_000_000, strict=True)
    expected_amount: int | None = Field(default=None, gt=0, strict=True)


def _active_dashboard_teacher(db: Session, role: str, authorization: str | None) -> Teacher:
    teacher = get_logged_in_teacher(db, authorization) if role == "teacher" else None
    if not teacher or teacher.is_deleted or teacher.is_suspended:
        raise HTTPException(403, "این عملیات فقط برای معلم فعال مجاز است")
    return teacher


@router.get("/teachers/me/attendance/today")
def get_own_today_attendance(
    authorization: str | None = Header(None), db: Session = Depends(get_db),
    role: str = Depends(check_user_login),
):
    teacher = _active_dashboard_teacher(db, role, authorization)
    return today_attendance.list_today(db, teacher.branch_id, teacher_id=teacher.id)


@router.get("/teachers/me/weekly-schedule")
def get_own_weekly_schedule(
    authorization: str | None = Header(None), db: Session = Depends(get_db),
    role: str = Depends(check_user_login),
):
    return teacher_weekly_schedule.list_classes(db, _active_dashboard_teacher(db, role, authorization))


@router.put("/teachers/me/weekly-schedule/{course_id}")
def set_own_weekly_schedule(
    course_id: int, body: teacher_weekly_schedule.ScheduleSelection, authorization: str | None = Header(None),
    db: Session = Depends(get_db), role: str = Depends(check_user_login),
):
    return teacher_weekly_schedule.save(db, _active_dashboard_teacher(db, role, authorization), course_id, body)


@router.get("/teachers/me/weekly-schedule/slot-choices")
def get_own_weekly_slot_choices(
    day: Annotated[int, Query(ge=0, le=6)],
    start_minute: Annotated[int, Query(ge=teacher_weekly_schedule.FIRST_START, le=teacher_weekly_schedule.LAST_START)],
    q: Annotated[str, Query(max_length=100)] = "", previous_course_id: Annotated[int | None, Query(gt=0)] = None,
    authorization: str | None = Header(None), db: Session = Depends(get_db), role: str = Depends(check_user_login),
):
    return teacher_weekly_schedule.slot_choices(db, _active_dashboard_teacher(db, role, authorization),
                                               day, start_minute, previous_course_id, q)


@router.put("/teachers/me/weekly-schedule/slots/{day}")
def set_own_weekly_schedule_slot(
    day: Annotated[int, Path(ge=0, le=6)], body: teacher_weekly_schedule.SlotSelection,
    authorization: str | None = Header(None), db: Session = Depends(get_db), role: str = Depends(check_user_login),
):
    return teacher_weekly_schedule.save_slot(db, _active_dashboard_teacher(db, role, authorization), day, body)


@router.delete("/teachers/me/weekly-schedule/slots/{day}/{course_id}")
def remove_own_weekly_schedule_slot(
    day: Annotated[int, Path(ge=0, le=6)], course_id: Annotated[int, Path(gt=0)],
    start_minute: Annotated[int, Query(ge=0, lt=1440)], end_minute: Annotated[int, Query(gt=0, le=1440)],
    authorization: str | None = Header(None), db: Session = Depends(get_db), role: str = Depends(check_user_login),
):
    return teacher_weekly_schedule.remove_slot(db, _active_dashboard_teacher(db, role, authorization),
                                               course_id, day, start_minute, end_minute)


@router.get("/teachers/me/weekly-schedule/{course_id}/roster")
def get_own_weekly_schedule_roster(
    course_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db),
    role: str = Depends(check_user_login),
):
    return teacher_weekly_schedule.roster(db, _active_dashboard_teacher(db, role, authorization), course_id)


@router.post("/teachers/me/remittances")
def register_own_remittance(
    data: TeacherRemittanceCreate, authorization: str | None = Header(None), db: Session = Depends(get_db),
    role: str = Depends(check_user_login),
):
    from schemas import FinanceSubmitData
    from services.jalali_time import now_tehran
    from services.payments import submit_payment
    from today_summary import jalali_date_string

    teacher = _active_dashboard_teacher(db, role, authorization)
    conditions = [Course.teacher_id == teacher.id, Course.is_deleted.is_(False),
                  Course.is_suspended.is_not(True), Course.is_admin_approved.is_(True)]
    if teacher.branch_id is not None:
        conditions.append(or_(Course.branch_id.is_(None), Course.branch_id == teacher.branch_id))
        conditions.append(or_(Student.branch_id.is_(None), Student.branch_id == teacher.branch_id))
    owned = db.query(Enrollment.id).join(Course).join(Student).filter(
        Enrollment.id == data.enrollment_id, Enrollment.is_deleted.is_(False), Student.is_deleted.is_(False),
        Student.is_suspended.is_not(True), *conditions,
    )
    # Take the database write lock with the ownership check before touching the ledger.
    claimed = db.execute(update(Enrollment).where(Enrollment.id.in_(owned.statement)).values(id=Enrollment.id))
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(404, "ثبت‌نام فعال در کلاس خودتان یافت نشد")
    enrollment = db.get(Enrollment, data.enrollment_id)
    if enrollment is None:
        db.rollback()
        raise HTTPException(404, "ثبت‌نام یافت نشد")
    result = submit_payment(FinanceSubmitData(
        student_id=enrollment.student_id, enrollment_id=enrollment.id, amount=data.amount,
        target_wallet="teacher", description=data.description.strip(), payment_method=data.payment_method,
        date=jalali_date_string(now_tehran().date()), idempotency_key=f"teacher:{teacher.id}:{data.operation_id}",
    ), db, role, None, authorization)
    db.commit()  # Release the write lock even if the payment was an idempotent replay.
    return {"message": result["message"]}


@router.get("/teachers/me/remittances")
def own_class_remittances(
    course_id: int = Query(gt=0), authorization: str | None = Header(None), db: Session = Depends(get_db),
    role: str = Depends(check_user_login),
):
    from services.remittance_management import _teacher_scope
    teacher = _active_dashboard_teacher(db, role, authorization)
    rows = db.query(Transaction, Student).join(Student).filter(
        Transaction.course_id == course_id, Transaction.is_deleted.is_(False), Transaction.is_reversed.is_(False),
        *_teacher_scope(teacher),
    ).order_by(Transaction.id.desc()).limit(100).all()
    return [dict(id=row.id, student_name=" ".join(part for part in (student.first_name, student.last_name) if part),
                 amount=row.amount, description=row.description,
                 amount_editable=(row.idempotency_key or "").startswith(f"teacher:{teacher.id}:")) for row, student in rows]


@router.patch("/teachers/me/remittances/{transaction_id}")
def edit_own_remittance(
    transaction_id: int, data: TeacherRemittanceEdit, authorization: str | None = Header(None),
    db: Session = Depends(get_db), role: str = Depends(check_user_login),
):
    from schemas import TransactionUpdate
    from services.remittance_management import _teacher_scope
    from services.transaction_admin import apply_transaction_edit

    teacher = _active_dashboard_teacher(db, role, authorization)
    try:
        changed = db.execute(update(Transaction).where(
            Transaction.id == transaction_id, Transaction.is_deleted.is_(False), Transaction.is_reversed.is_(False),
            *_teacher_scope(teacher),
        ).values(id=Transaction.id))
        if changed.rowcount != 1:
            raise HTTPException(404, "حواله‌ای برای ویرایش یافت نشد")
        receipt = db.get(Transaction, transaction_id, populate_existing=True)
        if receipt is None:
            raise HTTPException(404, "حواله‌ای برای ویرایش یافت نشد")
        description = data.description.strip()
        if data.amount is None or data.amount == receipt.amount:
            receipt.description = description
            db.commit()
            return {"message": "توضیح حواله به‌روزرسانی شد"}
        if not (receipt.idempotency_key or "").startswith(f"teacher:{teacher.id}:"):
            raise HTTPException(403, "فقط مبلغ حواله‌ای که خودتان ثبت کرده‌اید قابل تغییر است")
        if data.expected_amount != receipt.amount:
            raise HTTPException(409, "مبلغ حواله قبلاً تغییر کرده است؛ فهرست حواله‌ها را دوباره باز کنید")
        if db.query(models.Installment.id).filter(
            models.Installment.enrollment_id == receipt.enrollment_id, models.Installment.is_deleted.is_(False),
        ).first():
            raise HTTPException(409, "برای اصلاح مبلغ حوالهٔ مرتبط با اقساط، از حذف و ثبت مجدد حواله استفاده کنید")
        db.add(models.ActivityLog(admin_username=f"teacher:{teacher.id}", action="teacher_remittance_amount_edit",
                                  target_id=transaction_id, details=f"{receipt.amount} -> {data.amount}"))
        return apply_transaction_edit(transaction_id, TransactionUpdate(
            amount=data.amount, description=description, date=receipt.date or "",
        ), db, teacher_receipt=True)
    except Exception:
        db.rollback()
        raise


@router.get("/teachers/{teacher_id}/classes")
def get_my_classes(
    teacher_id: int,
    student_name: str | None = None,
    course_name: str | None = None,
    grade_level: str | None = None,
    start_year: str | None = None,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    sub_role: str = Depends(check_user_login),
    student_last_name: Annotated[str | None, Query(max_length=100)] = None,
    card_summary: bool = False,
):
    # FIX (L14/Y2): تکمیل تله‌ی گارد نصفه — شاگرد/ولی (و نقش ناشناخته) 403؛ فقط کارکنان عبور می‌کنند.
    if sub_role not in ("admin", "secretary", "teacher"):
        raise HTTPException(status_code=403, detail="شما دسترسی لازم برای مشاهده‌ی اطلاعات معلمان را ندارید")
    # بررسی مالکیت اطلاعات توسط مربی
    if sub_role == "teacher":
        logged_teacher = get_logged_in_teacher(db, authorization)
        if not logged_teacher or logged_teacher.id != teacher_id:
            raise HTTPException(status_code=403, detail="شما فقط مجاز به دیدن کلاس‌های خودتان هستید")

    # Only non-deleted classes belonging to this teacher!
    q = db.query(Course).filter(Course.teacher_id == teacher_id, Course.is_deleted == False)

    surname = normalize_name(student_last_name or "")
    if surname or (student_name and normalize_name(student_name)):
        match = (name_matches(None, Student.last_name, surname) if surname
                 else name_matches(Student.first_name, Student.last_name, student_name or ""))
        members = db.query(Enrollment.course_id).join(Student).filter(
            Enrollment.is_deleted.is_(False), Student.is_deleted.is_(False), match,
        )
        q = q.filter(Course.id.in_(members))

    if course_name:
        q = q.filter(Course.title.ilike(f"%{course_name}%"))

    if grade_level:
        q = q.filter(Course.grade_level.ilike(f"%{grade_level}%"))

    if start_year:
        q = q.join(Enrollment).filter(Enrollment.register_date.like(f"{start_year}%"))

    # Use the same full active-roster count for dashboard and summary cards.
    count_rows = (db.query(Enrollment.course_id, func.count(Enrollment.student_id.distinct()))
                  .join(Student, Student.id == Enrollment.student_id)
                  .filter(Enrollment.course_id.in_(q.with_entities(Course.id)),
                          Enrollment.is_suspended.is_(False), *ACTIVE_MEMBERS)
                  .group_by(Enrollment.course_id).all())
    active_counts = {course_id: count for course_id, count in count_rows}
    if card_summary:
        # The dedicated class list needs no roster names or financial calculations.
        return [
            {"id": row.id, "title": row.title, "code": row.code, "gender_type": row.gender_type,
             "student_count": active_counts.get(row.id, 0), "is_admin_approved": bool(row.is_admin_approved),
             "is_suspended": bool(row.is_suspended)}
            for row in q.with_entities(Course.id, Course.title, Course.code, Course.gender_type,
                                       Course.is_admin_approved, Course.is_suspended).distinct()
            .order_by(desc(Course.id)).all()
        ]

    courses = q.order_by(desc(Course.id)).all()
    active_session_counts: dict[int, int] = {}
    if courses:
        count_rows = cast(list[tuple[int, int]], (
            db.query(SessionLog.course_id, func.count(SessionLog.id))
            .filter(SessionLog.is_deleted == False, SessionLog.course_id.in_(q.with_entities(Course.id)))
            .group_by(SessionLog.course_id)
            .all()
        ))
        active_session_counts.update(count_rows)
    result = []

    for c in courses:
        # Use the same preview limit as the admin class card.
        enrollments = (
            # FIX: Bug 13 - exclude archived Enrollment rows from this active view.
            db.query(Enrollment).filter(Enrollment.is_deleted == False).filter(Enrollment.course_id == c.id).limit(10).all()
        )
        student_names = []

        for en in enrollments:
            st = db.query(Student).filter(Student.id == en.student_id, Student.is_deleted == False).first()
            if st:
                student_names.append(f"{st.first_name} {st.last_name}")

        # 3. همان منبع بدهیِ endpoint لیست کلاس‌های ادمین، برای بنر پنل معلم.
        # همهٔ اعداد از breakdown همان enrollment می‌آیند؛ wallet کلی دانش‌آموز
        # برای کلاس‌های دیگر این دانش‌آموز هرگز در بنر تکرار نمی‌شود.
        total_debt = 0
        debt_to_teacher = 0
        debt_to_institute = 0
        unpaid_sessions_total = 0   # فقط اطلاع‌رسانی بنر؛ روی محاسبهٔ مالی اثری ندارد
        sessions_billed_total = 0
        unpaid_class_session_ids: set[int] = set()
        all_enrollments = (
            db.query(Enrollment)
            .filter(Enrollment.is_deleted == False)
            .filter(Enrollment.course_id == c.id)
            .all()
        )
        for en in all_enrollments:
            st = db.query(Student).filter(Student.id == en.student_id, Student.is_deleted == False).first()
            if not st:
                continue
            # FIX(class-debt): کیف کل دانش‌آموز را برای هر کلاس تکرار نکن؛
            # در دانش‌آموز چندکلاسه این کار بدهی را چندبرابر نشان می‌داد. breakdown
            # فقط خواندنی است و بر اساس paymentهای لینک‌شده و charge همان کلاس است.
            breakdown = calculate_enrollment_debt_breakdown(db, en)
            debt_to_teacher += breakdown["debt_teacher"]
            debt_to_institute += breakdown["debt_institute"]
            total_debt += breakdown["debt"]
            unpaid_sessions_total += int(breakdown.get("unpaid_sessions", 0) or 0)
            sessions_billed_total += int(breakdown.get("sessions_billed", 0) or 0)
            unpaid_class_session_ids.update(unpaid_linked_session_ids(breakdown))

        # 4. Build Result Dictionary
        class_teacher = c.teacher
        class_teacher_name = (
            f"{class_teacher.first_name} {class_teacher.last_name}".strip()
            if class_teacher else "بدون معلم"
        )
        result.append(
            {
                "id": c.id,
                "title": c.title,
                "code": c.code,
                "grade_level": c.grade_level,
                "is_admin_approved": c.is_admin_approved,
                "is_suspended": c.is_suspended if c.is_suspended is not None else False,
                "students_preview": student_names,
                "session_count": active_session_counts.get(cast(int, c.id), 0),
                "student_count": active_counts.get(c.id, 0),
                "gender_type": c.gender_type,
                "bg_color": c.bg_color or "#FFFFFF",
                "total_debt": total_debt,
                "debt_to_teacher": debt_to_teacher,
                "debt_to_institute": debt_to_institute,
                "unpaid_sessions": unpaid_sessions_total,
                "sessions_billed": sessions_billed_total,
                # Old totals count per enrollment; the banner needs real class meetings.
                "unpaid_class_sessions": len(unpaid_class_session_ids),
                "enrollment_id": None,
                "course_id": c.id,
                "course_title": c.title,
                "teacher_id": c.teacher_id,
                "teacher_name": class_teacher_name,
                "is_unassigned": False,
            }
        )

    return result

@router.get("/teachers/{teacher_id}/incomplete_classes")
def get_teacher_incomplete_classes(
    teacher_id: int,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    sub_role: str = Depends(check_user_login)
):
    # FIX (L14/Y2): تکمیل تله‌ی گارد نصفه — شاگرد/ولی (و نقش ناشناخته) 403؛ فقط کارکنان عبور می‌کنند.
    if sub_role not in ("admin", "secretary", "teacher"):
        raise HTTPException(status_code=403, detail="شما دسترسی لازم برای مشاهده‌ی اطلاعات معلمان را ندارید")
    # بررسی مالکیت اطلاعات توسط مربی
    if sub_role == "teacher":
        logged_teacher = get_logged_in_teacher(db, authorization)
        if not logged_teacher or logged_teacher.id != teacher_id:
            raise HTTPException(status_code=403, detail="شما فقط مجاز به دیدن کلاس‌های خودتان هستید")

    # کلاس‌هایی که هنوز ثبت‌نامی ندارند و تایید هم نشده‌اند (ناقص)
    courses = db.query(Course).filter(Course.teacher_id == teacher_id, Course.is_admin_approved == False, Course.is_deleted == False).all()
    result = []
    for c in courses:
        # FIX: Bug 13 - exclude archived Enrollment rows from this active view.
        enroll_count = db.query(Enrollment).filter(Enrollment.is_deleted == False).filter(Enrollment.course_id == c.id).count()
        if enroll_count == 0:
            result.append({
                "id": c.id,
                "title": c.title,
                "code": c.code,
                "grade_level": c.grade_level,
                "bg_color": c.bg_color or "#FFFFFF",
                "students_preview": [],
            })
    return result


# ==========================================
# 11. API تغییر رمز عبور
# ==========================================


@router.get("/teachers/{id}/full_profile")
def get_teacher_full_profile(
    id: int,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    sub_role: str = Depends(check_user_login)
):
    # FIX (L14/Y2): تکمیل تله‌ی گارد نصفه — شاگرد/ولی (و نقش ناشناخته) 403؛ فقط کارکنان عبور می‌کنند.
    if sub_role not in ("admin", "secretary", "teacher"):
        raise HTTPException(status_code=403, detail="شما دسترسی لازم برای مشاهده‌ی اطلاعات معلمان را ندارید")
    # بررسی مالکیت اطلاعات توسط مربی
    if sub_role == "teacher":
        logged_teacher = get_logged_in_teacher(db, authorization)
        if not logged_teacher or logged_teacher.id != id:
            raise HTTPException(status_code=403, detail="شما فقط مجاز به دیدن اطلاعات خودتان هستید")

    # 1. اطلاعات پایه
    teacher = db.query(Teacher).filter(Teacher.id == id, Teacher.is_deleted == False).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")

    # 2. پیدا کردن کلاس‌ها
    courses = db.query(Course).filter(Course.teacher_id == id).all()

    # 3. محاسبه آمار
    total_students = 0
    total_revenue = 0
    class_names = []

    for c in courses:
        # FIX(null-data): فیلدهای legacy ممکن است NULL باشند — نمایش امن به‌جای «None» و شکست.
        class_names.append(f"{c.title or 'کلاس بدون عنوان'} ({c.code or ''}) - {c.grade_level or ''}")

        # تعداد شاگردان و درآمد این کلاس
        # FIX: Bug 13 - exclude archived Enrollment rows from this active view.
        enrollments = db.query(Enrollment).filter(Enrollment.is_deleted == False).filter(Enrollment.course_id == c.id).all()
        total_students += len(enrollments)

        # جمع مبالغ پرداختی شاگردان این کلاس
        # FIX(null-data): total_paid legacy ممکن است NULL باشد — مثل صفر حساب می‌شود (بدون تغییر مقدار واقعی).
        for en in enrollments:
            total_revenue += (en.total_paid or 0)

    # 4. خلاصه همکاری (فقط برای admin، بدون تغییر منطق مالی - فقط اطلاعات خام)
    collaboration = None
    if sub_role == "admin":
        try:
            from collaboration_summary import build_teacher_collaboration_summary
            collaboration = build_teacher_collaboration_summary(db=db, teacher_id=id)
        except Exception:
            collaboration = None

    return FullTeacherProfile(
        info=TeacherProfileInfo(
            # FIX(null-data): mobile/national_code/نام‌های legacy ممکن است NULL باشند —
            # پاسخ با مقدار امن برمی‌گردد تا ValidationError/500 نشود (کنتراکت API بدون تغییر).
            name=f"{teacher.first_name or ''} {teacher.last_name or ''}".strip() or "نامشخص",
            mobile=teacher.mobile or "",
            national_code=teacher.national_code or "",
            status="فعال" if teacher.is_approved else "در انتظار تایید",
            profile_image=teacher.profile_image,
            teacher_code=teacher.teacher_code,
        ),
        total_students=total_students,
        total_revenue=total_revenue,
        active_classes_count=len(courses),
        classes=class_names,
        collaboration_summary=collaboration,
    )


# ==========================================
# 14. API های مدیریت نمرات (Grading System)
# ==========================================


# ثبت نمره توسط معلم


class TeacherSelfProfile(BaseModel):
    teacher_id: int
    name: str
    mobile: str | None
    national_code: str | None
    birth_date: str | None


def _active_self_teacher(db: Session, role: str, authorization: str | None) -> Teacher:
    teacher = resolve_session_teacher(db, authorization) if role == "teacher" else None
    if not teacher or not teacher.is_approved or teacher.is_suspended:
        raise HTTPException(403, "پروفایل شخصی فقط برای صاحب حساب فعال معلم در دسترس است")
    return teacher


@router.get("/teachers/me/profile", response_model=TeacherSelfProfile)
def get_teacher_self_profile(
    db: Session = Depends(get_db), role: str = Depends(check_user_login), authorization: str | None = Header(None),
):
    teacher = _active_self_teacher(db, role, authorization)
    return TeacherSelfProfile(teacher_id=teacher.id,
                              name=" ".join(s.strip() for s in (teacher.first_name, teacher.last_name) if s),
                              mobile=teacher.mobile, national_code=teacher.national_code, birth_date=teacher.birth_date)


@router.post("/teachers/me/photo")
def upload_teacher_self_photo(
    file: UploadFile = File(...), db: Session = Depends(get_db),
    role: str = Depends(check_user_login), authorization: str | None = Header(None),
):
    teacher = _active_self_teacher(db, role, authorization)
    replace_avatar(db, teacher, file.file.read(MAX_UPLOAD_BYTES + 1))
    return {"message": "عکس پروفایل ذخیره شد"}


@router.get("/teachers/{teacher_id}/photo")
def get_teacher_avatar(
    teacher_id: int, db: Session = Depends(get_db), role: str = Depends(check_user_login),
    user: User = Depends(get_current_user), authorization: str | None = Header(None),
):
    if role == "teacher":
        teacher = _active_self_teacher(db, role, authorization)
        if teacher.id != teacher_id:
            raise HTTPException(403, "این عکس متعلق به حساب دیگری است")
    elif role in ("admin", "secretary"):
        query = db.query(Teacher).filter(Teacher.id == teacher_id, Teacher.is_deleted.is_(False))
        if user.branch_id is not None:
            query = query.filter(Teacher.branch_id == user.branch_id)
        teacher = query.first()
    else:
        raise HTTPException(403, "شما مجاز به مشاهدهٔ این تصویر نیستید")
    path = avatar_path(teacher.profile_image) if teacher else None
    if path is None:
        raise HTTPException(404, "عکس پروفایل موجود نیست")
    return FileResponse(path, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/teachers/{teacher_id}")
def get_teacher_profile(teacher_id: int, db: Session = Depends(get_db), authorization: str | None = Header(None), sub_role: str = Depends(check_user_login)):
    # FIX (L14/Y2): پروفایل کامل معلم (شامل شماره‌کارت!) — فقط ادمین/منشی + خودِ معلم. شاگرد/ولی 403.
    if sub_role not in ("admin", "secretary", "teacher"):
        raise HTTPException(status_code=403, detail="شما دسترسی لازم برای مشاهده‌ی اطلاعات معلمان را ندارید")
    if sub_role == "teacher":
        logged_teacher = get_logged_in_teacher(db, authorization)
        if not logged_teacher or logged_teacher.id != teacher_id:
            raise HTTPException(status_code=403, detail="شما فقط مجاز به دیدن اطلاعات خودتان هستید")
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id, Teacher.is_deleted == False).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")
    return {
        "id": teacher.id,
        # FIX(null-data): رکوردهای legacy ممکن است NULL باشند و مدل اپ (TeacherRawProfile) این چهار
        # فیلد را non-null می‌داند؛ مقدار امن (رشتهٔ خالی) برمی‌گردد تا یک رکورد ناقص پروفایل/لیست را
        # نشکند. کلیدها و بقیهٔ فیلدها بدون تغییر می‌مانند (قرارداد API حفظ می‌شود).
        "first_name": teacher.first_name or "",
        "last_name": teacher.last_name or "",
        "father_name": teacher.father_name,
        "national_code": teacher.national_code or "",
        "birth_date": teacher.birth_date,
        "mobile": teacher.mobile or "",
        "home_phone": teacher.home_phone,
        "marital_status": teacher.marital_status,
        "gender": teacher.gender,
        "employment_type": teacher.employment_type,
        "card_number": teacher.card_number,
        "version": teacher.version if teacher.version is not None else 1
    }


@router.put("/teachers/update/{teacher_id}")
def update_teacher(teacher_id: int, data: TeacherUpdate, db: Session = Depends(get_db), current_username_or_role: str = Depends(check_admin_or_secretary_access)):
    # استفاده از قفل ردیف دیتابیسی برای امنیت نسخه و تداخل
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id, Teacher.is_deleted == False).with_for_update().first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")

    # تایید مجوزها: اگر مربی تایید شده باشد، خودش دیگر نمی‌تواند مشخصات خود را ویرایش کند
    if current_username_or_role == "teacher" and teacher.is_approved:
        raise HTTPException(status_code=403, detail="مشخصات شما تایید نهایی شده است و دیگر قابل تغییر نیست. برای اصلاح به ادمین مراجعه کنید.")

    # بررسی قفل خوش‌بینانه (Optimistic Locking) برای جلوگیری از هم‌پوشانی ویرایش‌ها
    # FIX L11: version اجباری است — حذف آن از درخواست، گارد را دور می‌زد (اپ می‌فرستد، پس سازگار است).
    if data.version is None:
        raise HTTPException(status_code=400, detail="نسخه‌ی رکورد (version) اجباری است؛ ابتدا رکورد را مجدد بخوانید و دوباره تلاش کنید")
    if data.version is not None:
        current_ver = teacher.version if teacher.version is not None else 1
        if data.version != current_ver:
            raise HTTPException(
                status_code=409,
                detail="این اطلاعات توسط شخص دیگری تغییر یافته است. لطفاً صفحه را مجدداً بارگذاری کنید."
            )

    # Validation
    if data.first_name is not None and not data.first_name.strip():
        raise HTTPException(status_code=400, detail="نام نمی‌تواند خالی باشد")
    if data.last_name is not None and not data.last_name.strip():
        raise HTTPException(status_code=400, detail="نام خانوادگی نمی‌تواند خالی باشد")

    if data.national_code is not None:
        nc = data.national_code.strip()
        # FIX: Bug 22 - edits must pass the checksum too, not just a length check.
        if not is_valid_iranian_national_code(nc):
            raise HTTPException(status_code=400, detail="کد ملی وارد شده معتبر نیست")
        exists = db.query(Teacher).filter(Teacher.national_code == nc, Teacher.id != teacher_id).first()
        if exists:
            raise HTTPException(status_code=400, detail="کد ملی وارد شده قبلاً ثبت شده است")

    norm_teacher_mobile = None
    if data.mobile is not None:
        # FIX H20: نرمال‌سازی جایگزین رد خام H1؛ clash و ذخیره با مقدار canonical (خالی مثل قبل 400).
        mob = normalize_mobile(data.mobile)
        if not mob:
            raise HTTPException(status_code=400, detail="شماره موبایل باید ۱۰ یا ۱۱ رقم باشد")
        norm_teacher_mobile = mob
        exists = db.query(Teacher).filter(Teacher.mobile == mob, Teacher.id != teacher_id).first()
        if exists:
            raise HTTPException(status_code=400, detail="شماره موبایل وارد شده قبلاً ثبت شده است")

    _old_mob = teacher.mobile  # FIX H20-B3: برای سینک سایه (قبل از بازنویسی حلقه)

    # Update only provided fields
    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        if key == "version":
            continue
        if key == "password":
            # FIX(security): هرگز plaintext ذخیره نکن؛ None/خالی = فیلد دست‌نخورده می‌ماند.
            if value and str(value).strip():
                setattr(teacher, key, hash_password(str(value).strip()))
            continue
        if value is not None and isinstance(value, str):
            setattr(teacher, key, value.strip())
        else:
            setattr(teacher, key, value)

    # FIX H20: حلقه‌ی بالا خام-strip ذخیره می‌کند؛ بازنویسی با مقدار نرمال.
    if norm_teacher_mobile is not None:
        teacher.mobile = norm_teacher_mobile

    # FIX H20-B3: سینک username سایه با موبایل جدید (الگوی change_mobile/admin-creds) — قبلاً واگرا می‌ماند و ریزالورها می‌شکستند.
    if norm_teacher_mobile is not None and norm_teacher_mobile != _old_mob:
        _shadow = db.query(User).filter(User.username == _old_mob, User.role == "teacher").first()
        if _shadow is None:
            _sess = db.query(UserSession).filter(UserSession.teacher_id == teacher_id).order_by(UserSession.id.desc()).first()
            if _sess is not None:
                _shadow = db.query(User).filter(User.id == _sess.user_id, User.role == "teacher").first()
        if _shadow is not None:
            _uclash = db.query(User).filter(User.username == norm_teacher_mobile, User.id != _shadow.id).first()
            if _uclash is not None:
                raise HTTPException(status_code=409, detail="این شماره موبایل قبلاً در سیستم ثبت شده است")
            _shadow.username = norm_teacher_mobile

    # FIX O-20: سینک سایه هنگام تغییر رمز (همان الگوی change_password / reset_teacher_password).
    # بدون این، `User.password` سایه با هش قدیمی می‌ماند ⇒ «رمز قدیمی» بی‌اعتبار نمی‌شود و
    # مسیرهایی که رمز را از سایه می‌سنجند (مثل /auth/change-mobile) با رمز واقعیِ کاربر ۴۰۰ می‌دهند.
    if update_data.get("password") and str(update_data["password"]).strip():
        _shadow_pw = db.query(User).filter(User.username == teacher.mobile, User.role == "teacher").first()
        if _shadow_pw is None:
            # fallback ناهماهنگی‌های قدیمی (username سایه با موبایل فعلی فرق دارد): حل از طریق سشن
            _sess_pw = db.query(UserSession).filter(UserSession.teacher_id == teacher_id).order_by(UserSession.id.desc()).first()
            if _sess_pw is not None:
                _cand_pw = db.query(User).filter(User.id == _sess_pw.user_id, User.role == "teacher").first()
                if _cand_pw is not None:
                    _shadow_pw = _cand_pw
        if _shadow_pw is not None:
            _shadow_pw.password = teacher.password

    # افزایش نسخه به ازای ویرایش موفق
    if teacher.version is None:
        teacher.version = 1
    teacher.version += 1

    db.commit()
    return {"message": "اطلاعات معلم با موفقیت بروزرسانی شد"}


# ==========================================
# Profile Image Upload Endpoints
# ==========================================


@router.post("/teachers/{id}/upload_photo")
async def upload_teacher_photo(id: int, file: UploadFile = File(...), db: Session = Depends(get_db), authorization: str | None = Header(None), sub_role: str = Depends(check_user_login)):
    teacher = db.query(Teacher).filter(Teacher.id == id, Teacher.is_deleted == False).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")
    # FIX M25-IDOR: فقط ادمین/منشی یا خودِ معلم.
    if sub_role not in ("admin", "secretary"):
        if sub_role != "teacher":
            raise HTTPException(status_code=403, detail="شما مجاز به تغییر عکس این معلم نیستید")
        _t = get_logged_in_teacher(db, authorization)
        if _t is None or _t.id != id:
            raise HTTPException(status_code=403, detail="شما مجاز به تغییر عکس این معلم نیستید")

    # Read file and validate size
    MAX_SIZE = 5 * 1024 * 1024 # 5 MB
    contents = await file.read()
    if len(contents) > MAX_SIZE:
        raise HTTPException(status_code=400, detail="حجم فایل نباید بیشتر از ۵ مگابایت باشد")

    # FIX M25: پسوند + magic bytes (فایل غیرعکس با پسوند جعلی رد می‌شود).
    file_ext = validate_image_upload(file.filename, contents)

    # Generate unique filename
    unique_filename = f"{uuid.uuid4().hex}{file_ext}"
    filepath = os.path.join(storage_dir("profiles"), unique_filename)

    # Write to disk
    with open(filepath, "wb") as f_out:
        f_out.write(contents)

    # Delete old file
    if teacher.profile_image:
        # پاک‌کردن فایل قبلی — حتی اگر در مسیر قدیمی (نسبت به cwd) مانده باشد
        old_path = resolve_existing("profiles", teacher.profile_image)
        if old_path:
            try:
                os.remove(old_path)
            except Exception:
                pass

    teacher.profile_image = unique_filename
    db.commit()

    return {
        "message": "عکس پروفایل معلم با موفقیت آپلود شد",
        "profile_image": unique_filename,
        "url": f"uploads/profiles/{unique_filename}"
    }


# ==========================================
# Parent Contacts Directory Endpoint
# ==========================================


@router.get("/teachers/list/excel")
def get_teachers_excel(db: Session = Depends(get_db), _: str = Depends(check_admin_or_secretary_access)):
    teachers = db.query(Teacher).filter(Teacher.is_deleted == False).all()

    wb = Workbook()
    ws = wb.active
    ws.title = "لیست معلمان"
    ws.views.sheetView[0].rightToLeft = True

    headers = ["شناسه", "نام و نام خانوادگی", "کد ملی", "شماره همراه", "تلفن ثابت", "شماره کارت", "نوع استخدام", "کلاس‌های تدریسی", "کل درآمد (تومان)"]
    ws.append(headers)

    header_fill = PatternFill(start_color="00695C", end_color="00695C", fill_type="solid")
    header_font = Font(name="Tahoma", size=11, bold=True, color="FFFFFF")
    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    row_num = 2
    for t in teachers:
        courses = db.query(Course).filter(Course.teacher_id == t.id).all()
        # FIX(null-data): عنوان legacy ممکن است NULL باشد — join روی None قبلاً TypeError/500 می‌داد.
        course_titles = ", ".join([(c.title or "کلاس بدون عنوان") for c in courses]) if courses else "ندارد"

        course_ids = [c.id for c in courses]
        total_rev = 0
        if course_ids:
            # FIX: Bug 14 - exclude archived SessionLog rows from this active view.
            sessions = db.query(SessionLog).filter(SessionLog.is_deleted == False).filter(SessionLog.course_id.in_(course_ids)).all()
            # FIX: H6(A2) - درآمد معلم از جلسه = مبلغ قراردادی + جریمه‌ی غایبین غیرموجه.
            total_rev = sum((s.final_teacher_cost or 0) + (s.absent_penalty_teacher or 0) for s in sessions)

        row_data = [
            t.id,
            # FIX(null-data): نام legacy ممکن است NULL باشد — «None None» در خروجی اکسل حذف شد.
            f"{t.first_name or ''} {t.last_name or ''}".strip() or "نامشخص",
            t.national_code,
            t.mobile,
            t.home_phone or "",
            t.card_number or "",
            t.employment_type or "",
            course_titles,
            total_rev
        ]
        ws.append(row_data)

        ws.cell(row=row_num, column=9).number_format = '#,##0'

        for col_num in range(1, len(headers) + 1):
            cell = ws.cell(row=row_num, column=col_num)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.font = Font(name="Tahoma", size=10)

        row_num += 1

    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = col[0].column_letter
        ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)

    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=teachers_list.xlsx"}
    )


@router.get("/teachers/{teacher_id}/pending_settlement")
def get_pending_settlement(
    teacher_id: int,
    start_date: str | None = None,
    end_date: str | None = None,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    sub_role: str = Depends(check_user_login)
):
    # FIX (L14/Y2): طلب/تسویه‌ی معلم — فقط ادمین/منشی + خودِ معلم. شاگرد/ولی 403.
    if sub_role not in ("admin", "secretary", "teacher"):
        raise HTTPException(status_code=403, detail="شما دسترسی لازم برای مشاهده‌ی اطلاعات معلمان را ندارید")
    if sub_role == "teacher":
        logged_teacher = get_logged_in_teacher(db, authorization)
        if not logged_teacher or logged_teacher.id != teacher_id:
            raise HTTPException(status_code=403, detail="شما فقط مجاز به دیدن اطلاعات خودتان هستید")
    # 1. پیدا کردن معلم
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")
    # FIX(null-data): نام‌های legacy ممکن است NULL باشند — نمایش امن «نامشخص» به‌جای «None None».
    teacher_name = f"{teacher.first_name or ''} {teacher.last_name or ''}".strip() or "نامشخص"

    # کیف پول واحد معلم: جمع مبالغ تسویه‌شده (برای نمایش در کنار طلب فعلی)
    # Reversed payouts remain in history, but are no longer settled earnings.
    # NULL on pre-reversal legacy rows is equivalent to not reversed.
    settled_total = db.query(func.coalesce(func.sum(Settlement.total_amount), 0)).filter(
        Settlement.teacher_id == teacher_id, Settlement.is_reversed.is_not(True),
    ).scalar()

    # 2. پیدا کردن تمام کلاس‌های این معلم
    courses = db.query(Course).filter(Course.teacher_id == teacher_id).all()
    course_ids = [c.id for c in courses]

    if not course_ids:
        return {"teacher_id": teacher_id, "teacher_name": teacher_name, "total_amount": 0, "session_count": 0, "settled_total_amount": settled_total, "earned_total_amount": settled_total, "pending_sessions": []}

    # 3. پیدا کردن تمام جلسات برگزار شده در این کلاس‌ها
    # FIX H3-B3: boundaries may be Jalali or Gregorian — parse and filter in Python
    # (identical behavior for Gregorian input, fixes Jalali input).
    from today_summary import parse_project_date  # lazy, same pattern as routers/analytics.py
    start_day = parse_project_date(start_date) if start_date else None
    end_day = parse_project_date(end_date) if end_date else None

    def _parsed(value):
        try:
            return parse_project_date(value)
        except Exception:
            return None

    def _in_range(value):
        # FIX(undated-sessions): قبلاً این تابع برای هر مقدارِ غیرقابل‌parse — از جمله date=NULL —
        # `return False` می‌داد و جلسه بی‌صدا حذف می‌شد؛ حتی وقتی کاربر هیچ بازه‌ای درخواست نکرده
        # بود (start/end هر دو None). نتیجه: طلب و تعداد جلسات معلم کمتر از واقع نمایش داده می‌شد.
        # این endpoint فهرست «طلبِ تسویه‌نشده» است، نه گزارش تقویمی؛ تاریخِ نامعلوم دلیلِ حذف یک
        # طلب باز نیست. پس:
        #   • بدون بازه ⇒ همه‌ی جلسه‌ها (با تاریخ و بی‌تاریخ) می‌آیند.
        #   • با بازه ⇒ فقط جلسه‌های دارای تاریخِ معتبر با بازه محدود می‌شوند؛ بی‌تاریخ/نامعتبر
        #     می‌ماند (نمی‌توان اثبات کرد بیرون بازه است) و هیچ تاریخ جعلی تولید نمی‌شود.
        parsed = _parsed(value)
        if parsed is None:
            return True
        if start_day is not None and parsed < start_day:
            return False
        return not (end_day is not None and parsed > end_day)

    def _api_date(value):
        """تاریخِ قابل‌نمایش در API: تاریخ معتبر ⇒ همان مقدار ذخیره‌شده؛ بدون تاریخ/نامعتبر ⇒ \"\".

        هرگز تاریخ جعلی (امروز/پیش‌فرض) ساخته نمی‌شود و مقدار ذخیره‌شده هم دست‌کاری نمی‌شود.
        """
        return value if _parsed(value) is not None else ""

    # FIX: Bug 14 - exclude archived SessionLog rows from this active view.
    q_sessions = db.query(SessionLog).filter(SessionLog.is_deleted == False).filter(SessionLog.course_id.in_(course_ids))

    sessions = [s for s in q_sessions.all() if _in_range(s.date)]
    session_map = {s.id: s for s in sessions}
    session_ids = list(session_map.keys())

    if not session_ids:
        # FIX(null-data): مثل شاخهٔ بالا از teacher_name امن استفاده می‌شود — قبلاً f-string خام
        # با نام NULL نتیجهٔ «None None» می‌داد (ناهم‌خوانی دو مسیر خروج زودهنگام).
        return {"teacher_id": teacher_id, "teacher_name": teacher_name, "total_amount": 0, "session_count": 0, "settled_total_amount": settled_total, "earned_total_amount": settled_total, "pending_sessions": []}

    # 4. پیدا کردن تمام حضور و غیاب‌های تسویه نشده دانش‌آموزان حاضر/تاخیر در این جلسات
    attendances = (
        db.query(Attendance)
        .filter(
            Attendance.session_id.in_(session_ids),
            Attendance.is_billed == False,
            Attendance.is_deleted == False,   # FIX (F-S2)
            or_(Attendance.status.in_(["Present", "Late"]), Attendance.fixed_teacher_selected == True)
        )
        .all()
    )

    # 5. محاسبه سهم معلم برای هر حضور غیاب
    course_map = {c.id: c for c in courses}
    pending_sessions = {}  # session_id -> {"date", "class_title", "amount", "present_count"}

    for att in attendances:
        sess = session_map[att.session_id]
        cls = course_map[sess.course_id]

        if sess.id not in pending_sessions:
            pending_sessions[sess.id] = {
                "session_id": sess.id,
                # FIX(undated-sessions): تاریخ نامعتبر/NULL به "" نگاشت می‌شود (بدون تاریخ جعلی)
                # تا کلاینت بتواند «تاریخ نامشخص» نشان دهد و ردیف از لیست حذف نشود.
                "date": _api_date(sess.date),
                # FIX(null-data): Course.title legacy ممکن است NULL باشد — فال‌بک مناسب به‌جای null.
                "class_title": cls.title or "کلاس بدون عنوان",
                # FIX: H6(A2) - طلب معلم از جلسه = مبلغ قراردادی + جریمه‌ی غایبین غیرموجه.
                "amount": (sess.final_teacher_cost or 0) + (sess.absent_penalty_teacher or 0),
                "present_count": 0,
                "penalty_only": False
            }
        if att.status in ("Present", "Late"):
            pending_sessions[sess.id]["present_count"] += 1

    # FIX H8-gap/follow-up: جلسات تماماً-غایب با جریمه‌ی باز هم طلب‌اند (همان منطق دوشاخه‌ی settle) —
    # با پرچم penalty_only تا در UI با شهریه‌ی عادی اشتباه نشود (حاضر صفر، مبلغ فقط جریمه).
    for _sid, _sess in session_map.items():
        if _sid not in pending_sessions and (_sess.absent_penalty_teacher or 0) > 0 and not _sess.is_penalty_settled:
            _cls = course_map[_sess.course_id]
            pending_sessions[_sid] = {
                "session_id": _sid,
                # FIX(undated-sessions): همان قرارداد تاریخ (معتبر ⇒ همان مقدار، نامعلوم ⇒ "")
                "date": _api_date(_sess.date),
                # FIX(null-data): Course.title legacy ممکن است NULL باشد — فال‌بک مناسب به‌جای null.
                "class_title": _cls.title or "کلاس بدون عنوان",
                "amount": (_sess.final_teacher_cost or 0) + (_sess.absent_penalty_teacher or 0),
                "present_count": 0,
                "penalty_only": True,
            }

    session_list = list(pending_sessions.values())
    total_amount = sum(item["amount"] for item in session_list)

    return {
        "teacher_id": teacher_id,
        "teacher_name": teacher_name,
        "total_amount": total_amount,
        "session_count": len(session_list),
        "settled_total_amount": settled_total,
        "earned_total_amount": settled_total + total_amount,
        # FIX(undated-sessions): ترتیب قطعی (deterministic) — تاریخ نزولی و در تاریخِ یکسان،
        # session_id نزولی به‌عنوان tie-breaker؛ قبلاً ترتیبِ ردیف‌های هم‌تاریخ به ترتیب
        # بازگشتی دیتابیس وابسته بود. ردیف‌های بی‌تاریخ (date="") در انتهای لیست می‌آیند.
        "pending_sessions": sorted(session_list, key=lambda x: (x["date"], x["session_id"]), reverse=True)
    }


@router.post("/teachers/{teacher_id}/settle")
def settle_teacher_sessions(
    teacher_id: int,
    req: SettleRequest,
    db: Session = Depends(get_db),
    admin_sub_role: str = Depends(check_admin_access),
    authorization: str | None = Header(None)
):
    # این عملیات فقط برای ادمین مجاز است (dependency بررسی می‌کند)
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")

    if not req.session_ids:
        raise HTTPException(status_code=400, detail="لیست جلسات برای تسویه نمی‌تواند خالی باشد")

    # 1. واکشی اطلاعات حضور و غیاب‌های تسویه نشده این جلسات برای مربی
    courses = db.query(Course).filter(Course.teacher_id == teacher_id).all()
    course_ids = [c.id for c in courses]

    if not course_ids:
        raise HTTPException(status_code=400, detail="این معلم هیچ کلاسی ندارد")

    # FIX: Bug 14 - exclude archived SessionLog rows from this active view.
    sessions = db.query(SessionLog).filter(SessionLog.is_deleted == False).filter(SessionLog.id.in_(req.session_ids), SessionLog.course_id.in_(course_ids)).all()
    session_ids = [s.id for s in sessions]

    if not session_ids:
        raise HTTPException(status_code=400, detail="جلسه معتبری برای تسویه یافت نشد")

    # FIX H8-P1 (strict): حتی یک جلسه‌ی از قبل تسویه‌شده در لیست ⇒ کل درخواست 400، قبل از هر محاسبه.
    # جلسه «کاملاً تسویه‌شده» = نه حضور بازی دارد (ردیف Present/Late تسویه‌نشده) نه جریمه‌ی بازی
    # (absent_penalty_teacher>0 با is_penalty_settled=False)؛ جلسه با حداقل یک بخشِ باز قابل انتخاب است.
    # (FIX H8-gap: شاخه‌ی جریمه، جلسه‌ی تماماً-غایب را هم قابل تسویه می‌کند — قبلاً با همین گیت 400 می‌گرفت.)
    unbilled_session_ids = {
        r[0] for r in db.query(Attendance.session_id).filter(
            Attendance.session_id.in_(session_ids),
            Attendance.is_billed == False,
            Attendance.is_deleted == False,   # FIX (F-S2)
            or_(Attendance.status.in_(["Present", "Late"]), Attendance.fixed_teacher_selected == True)
        ).distinct().all()
    }
    penalty_open_ids = {
        s.id for s in sessions
        if (s.absent_penalty_teacher or 0) > 0 and not s.is_penalty_settled
    }
    settled_in_list = sorted(set(session_ids) - unbilled_session_ids - penalty_open_ids)
    if settled_in_list:
        raise HTTPException(status_code=400, detail=f"جلسه(های) {settled_in_list} قبلاً تسویه شده‌اند؛ لطفاً آن‌ها را از لیست حذف کنید")

    attendances = (
        db.query(Attendance)
        .filter(
            Attendance.session_id.in_(session_ids),
            Attendance.is_billed == False,
            Attendance.is_deleted == False,   # FIX (F-S2)
            or_(Attendance.status.in_(["Present", "Late"]), Attendance.fixed_teacher_selected == True)
        )
        .all()
    )

    # (FIX H8-gap: خالی‌بودن attendances به‌تنهایی دیگر به معنی «چیزی برای تسویه نیست» نیست —
    # جلسه‌ی تماماً-غایب فقط جریمه دارد؛ چون گیت بالا پاس شده، این شاخه عملاً unreachable است.)
    if not attendances and not penalty_open_ids:
        raise HTTPException(status_code=400, detail="هیچ جلسه تسویه نشده‌ای برای این معلم یافت نشد")

    # 2. محاسبه مبلغ تسویه بر اساس فیلد کلاس
    # FIX: H6(A2) - مبلغ تسویه = مبالغ قراردادی + جریمه‌ی غایبین غیرموجه (سطح-جلسه؛ برای
    # تماماً-غایب همان absent_penalty_teacher است چون final_teacher_cost صفر دارد).
    # (FIX H8-P1: چون گیت بالا پاس شده، هر جلسه حداقل یک بخشِ باز (حضور یا جریمه) دارد.)
    total_amount = sum((s.final_teacher_cost or 0) + (s.absent_penalty_teacher or 0) for s in sessions)

    # FIX H8-P4 (anti-double-click): آپدیت مشروط به‌جای with_for_update (که روی SQLite بی‌اثر است).
    # فقط سطرهای هنوز-تسویه‌نشده فلیپ می‌خورند؛ مغایرت rowcount یعنی ریکوئست موازی همین‌الان تسویه‌شان کرد.
    # Rate corrections can change the payout after this request read the sessions.
    # Claim each quoted share before touching billed flags or committing the payout.
    for session in sorted(sessions, key=lambda item: item.id):
        confirmed = db.query(SessionLog).filter(
            SessionLog.id == session.id, SessionLog.is_deleted.is_(False),
            SessionLog.teacher_rate_snapshot == session.teacher_rate_snapshot,
            SessionLog.final_teacher_cost == session.final_teacher_cost,
            SessionLog.absent_penalty_teacher == session.absent_penalty_teacher,
        ).update({SessionLog.teacher_rate_snapshot: SessionLog.teacher_rate_snapshot}, synchronize_session=False)
        if confirmed != 1:
            db.rollback()
            raise HTTPException(409, "مبلغ جلسه هم‌زمان تغییر کرده است؛ صفحه را دوباره بارگیری کنید")
    expected_rows = len(attendances)
    updated_rows = (
        db.query(Attendance)
        .filter(
            Attendance.session_id.in_(session_ids),
            Attendance.is_billed == False,
            Attendance.is_deleted == False,   # FIX (F-S2)
            or_(Attendance.status.in_(["Present", "Late"]), Attendance.fixed_teacher_selected == True)
        )
        .update({Attendance.is_billed: True}, synchronize_session=False)
    )
    if updated_rows != expected_rows:
        db.rollback()
        raise HTTPException(status_code=409, detail="تسویه هم‌زمان انجام شد؛ لطفاً صفحه را رفرش کنید")

    # FIX H8-gap/P4b: فلیپ مشروط فلگ جریمه با همان فلسفه‌ی P4 — روی مسیر تماماً-غایب،
    # گارد rowcount بالا خلأ است (۰=۰) پس بدون این چک، دو ریکوئست موازی جریمه را دوباره می‌پرداختند.
    if penalty_open_ids:
        updated_pen = (
            db.query(SessionLog)
            .filter(SessionLog.id.in_(sorted(penalty_open_ids)), SessionLog.is_penalty_settled == False)
            .update({SessionLog.is_penalty_settled: True}, synchronize_session=False)
        )
        if updated_pen != len(penalty_open_ids):
            db.rollback()
            raise HTTPException(status_code=409, detail="تسویه هم‌زمان انجام شد؛ لطفاً صفحه را رفرش کنید")

    # FIX H8-P2: settled_by باید ادمینِ همین درخواست باشد، نه هاردکد ۱.
    # همان الگوی get_logged_in_teacher در routers/reports.py؛ چون check_admin_access بالا توکن خراب را
    # از قبل رد کرده، fallback به ۱ عملاً نباید هیچ‌وقت اجرا شود (فقط safety net).
    from dependencies import get_session_from_token  # lazy، مثل reports.py
    settled_by = 1
    if authorization:
        try:
            _parts = authorization.split()
            _token = _parts[1] if len(_parts) == 2 and _parts[0].lower() == "bearer" else None
            _sess, _ = get_session_from_token(db, _token) if _token else (None, None)
            if _sess is not None and getattr(_sess, "user_id", None):
                settled_by = _sess.user_id
        except Exception:
            pass

    # FIX H8-P3: پایه‌ی مالی تسویه — مبلغ منفی (خروجی صندوق)، تایپ جدید که در گزارش‌های درآمد شمرده نمی‌شود.
    from dependencies import get_next_sequence_value  # lazy، مثل finance.py
    from today_summary import jalali_date_string  # lazy، مثل routers/analytics.py
    payout = Transaction(
        course_id=None,
        amount=-total_amount,
        type="settlement_payout",
        target_wallet="teacher",
        date=jalali_date_string(datetime.date.today()),
        description=f"تسویه معلم {teacher.first_name} {teacher.last_name}",
        remittance_number=get_next_sequence_value(db, "remittance_settlement", 100001)
    )
    db.add(payout)

    # 3. ثبت رکورد تسویه نهایی
    new_settlement = Settlement(
        teacher_id=teacher_id,
        total_amount=total_amount,
        session_count=len(session_ids),
        session_ids_json=json.dumps(sorted(session_ids)),
        settled_by_user_id=settled_by
    )
    db.add(new_settlement)
    # شناسهٔ settlement و payout هر دو در همان تراکنش به هم لینک می‌شوند.
    db.flush()
    payout.settlement_id = new_settlement.id
    new_settlement.payout_transaction_id = payout.id
    db.commit()

    return {
        "message": "تسویه‌حساب با موفقیت انجام و مبالغ پرداخت شد",
        "settlement_id": new_settlement.id,
        "total_amount": total_amount,
        "session_count": len(session_ids)
    }


@router.get("/teachers/{teacher_id}/settlement_history")
def get_settlement_history(
    teacher_id: int,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    sub_role: str = Depends(check_user_login)
):
    # FIX (L14/Y2): تاریخچه‌ی تسویه‌ی معلم — فقط ادمین/منشی + خودِ معلم. شاگرد/ولی 403.
    if sub_role not in ("admin", "secretary", "teacher"):
        raise HTTPException(status_code=403, detail="شما دسترسی لازم برای مشاهده‌ی اطلاعات معلمان را ندارید")
    if sub_role == "teacher":
        logged_teacher = get_logged_in_teacher(db, authorization)
        if not logged_teacher or logged_teacher.id != teacher_id:
            raise HTTPException(status_code=403, detail="شما فقط مجاز به دیدن اطلاعات خودتان هستید")
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")

    history = (
        db.query(Settlement)
        .filter(Settlement.teacher_id == teacher_id)
        .order_by(desc(Settlement.id))
        .all()
    )

    result = []
    for h in history:
        result.append({
            # `id` is retained for older clients; `settlement_id` is the canonical
            # operation key used by the reverse/edit endpoints.  Both values come
            # from the same Settlement row, so a history row cannot expose a
            # display-only or payout-transaction id by mistake.
            "id": h.id,
            "settlement_id": h.id,
            "total_amount": h.total_amount,
            "session_count": h.session_count,
            "settled_at": h.settled_at.strftime("%Y/%m/%d %H:%M") if h.settled_at else "---",
            "is_reversed": bool(h.is_reversed),
            "reversal_reason": h.reversal_reason,
            "session_ids": _settlement_session_ids(h)
        })
    return result


class SettlementEditRequest(BaseModel):
    total_amount: int | None = None
    reason: str


def _settlement_session_ids(settlement: Settlement) -> list[int]:
    """Decode the immutable scope snapshot; malformed legacy rows have empty scope."""
    try:
        value = json.loads(settlement.session_ids_json or "[]")
        return sorted({int(item) for item in value})
    except (TypeError, ValueError, json.JSONDecodeError):
        return []


def _settlement_actor_id(db: Session, authorization: str | None) -> int:
    from dependencies import get_session_from_token
    try:
        parts = (authorization or "").split()
        token = parts[1] if len(parts) == 2 and parts[0].lower() == "bearer" else None
        session, _ = get_session_from_token(db, token) if token else (None, None)
        return int(session.user_id) if session and session.user_id else 1
    except Exception:
        return 1


def _write_settlement_reversal(db: Session, settlement: Settlement, reason: str, actor_id: int):
    """Reverse payout and reopen only this settlement's billing scope, atomically."""
    if settlement.is_reversed:
        raise HTTPException(status_code=409, detail="این تسویه قبلاً برگشت خورده است")
    if not reason or not reason.strip():
        raise HTTPException(status_code=400, detail="علت برگشت تسویه الزامی است")
    session_ids = _settlement_session_ids(settlement)
    if not session_ids:
        raise HTTPException(status_code=409, detail="این تسویه دامنهٔ جلسهٔ قابل ردیابی ندارد")
    active_other = db.query(Settlement).filter(
        Settlement.teacher_id == settlement.teacher_id,
        Settlement.id != settlement.id,
        Settlement.is_reversed == False,
    ).all()
    for other in active_other:
        if set(session_ids).intersection(_settlement_session_ids(other)):
            raise HTTPException(status_code=409, detail="دامنهٔ این تسویه در تسویهٔ فعال دیگری استفاده شده است")
    payout = db.query(Transaction).filter(Transaction.id == settlement.payout_transaction_id).first()
    if not payout:
        payout = db.query(Transaction).filter(
            Transaction.settlement_id == settlement.id, Transaction.type == "settlement_payout"
        ).first()
    from dependencies import get_next_sequence_value
    from today_summary import jalali_date_string
    reversal = Transaction(
        course_id=None,
        amount=abs(int((payout.amount if payout else -settlement.total_amount) or 0)),
        type="reversal",
        target_wallet="teacher",
        settlement_id=settlement.id,
        date=jalali_date_string(datetime.date.today()),
        description=f"برگشت تسویه {settlement.id}: {reason.strip()}",
        remittance_number=get_next_sequence_value(db, "remittance_settlement_reversal", 100001),
    )
    db.add(reversal)
    settlement.is_reversed = True
    settlement.reversal_reason = reason.strip()
    settlement.reversed_at = datetime.datetime.utcnow()
    # Explicit scope only: never touch Student.wallet_teacher in this payout correction.
    db.query(Attendance).filter(
        Attendance.session_id.in_(session_ids), Attendance.is_deleted == False
    ).update({Attendance.is_billed: False}, synchronize_session=False)
    db.query(SessionLog).filter(SessionLog.id.in_(session_ids)).update(
        {SessionLog.is_penalty_settled: False}, synchronize_session=False
    )
    db.add(models.ActivityLog(
        admin_username=str(actor_id), action="settlement_reversal", target_id=settlement.id,
        target_name=f"teacher:{settlement.teacher_id}", details=reason.strip()
    ))
    return session_ids, reversal


def _get_settlement_for_teacher(db: Session, teacher_id: int, settlement_id: int) -> Settlement:
    """Resolve the exact history document, never a payout or another teacher's row."""
    settlement = db.query(Settlement).filter(
        Settlement.id == settlement_id,
        Settlement.teacher_id == teacher_id,
    ).first()
    if not settlement:
        # Keep the not-found contract deliberately distinct from route-not-found:
        # clients can show a useful error while still getting a 404 for an invalid
        # teacher/settlement pair (without leaking another teacher's data).
        raise HTTPException(status_code=404, detail="تسویه یافت نشد")
    return settlement


@router.post("/teachers/{teacher_id}/settlements/{settlement_id}/reverse")
def reverse_teacher_settlement(
    teacher_id: int, settlement_id: int, reason: str,
    db: Session = Depends(get_db), authorization: str | None = Header(None),
    _: str = Depends(check_admin_access)
):
    settlement = _get_settlement_for_teacher(db, teacher_id, settlement_id)
    session_ids, reversal = _write_settlement_reversal(
        db, settlement, reason, _settlement_actor_id(db, authorization)
    )
    db.commit()
    return {"message": "تسویه با ثبت سند برگشت اصلاح شد", "settlement_id": settlement.id,
            "reversal_transaction_id": reversal.id, "session_ids": session_ids}


@router.put("/teachers/{teacher_id}/settlements/{settlement_id}/edit")
def edit_teacher_settlement(
    teacher_id: int, settlement_id: int, req: SettlementEditRequest,
    db: Session = Depends(get_db), authorization: str | None = Header(None),
    _: str = Depends(check_admin_access)
):
    settlement = _get_settlement_for_teacher(db, teacher_id, settlement_id)
    if req.total_amount is not None and req.total_amount < 0:
        raise HTTPException(status_code=400, detail="مبلغ تسویه نمی‌تواند منفی باشد")
    actor_id = _settlement_actor_id(db, authorization)
    session_ids, reversal = _write_settlement_reversal(db, settlement, req.reason, actor_id)
    new_amount = int(req.total_amount if req.total_amount is not None else settlement.total_amount)
    from dependencies import get_next_sequence_value
    from today_summary import jalali_date_string
    payout = Transaction(
        course_id=None, amount=-new_amount, type="settlement_payout", target_wallet="teacher",
        date=jalali_date_string(datetime.date.today()), settlement_id=None,
        description=f"تعدیل تسویه {settlement.id}: {req.reason.strip()}",
        remittance_number=get_next_sequence_value(db, "remittance_settlement_adjustment", 100001)
    )
    db.add(payout)
    db.flush()
    adjustment = Settlement(
        teacher_id=teacher_id, total_amount=new_amount, session_count=len(session_ids),
        session_ids_json=json.dumps(session_ids), payout_transaction_id=payout.id,
        settled_by_user_id=actor_id
    )
    db.add(adjustment)
    db.flush()
    payout.settlement_id = adjustment.id
    # The replacement settlement owns the same scope, so its billing flags remain settled.
    db.query(Attendance).filter(
        Attendance.session_id.in_(session_ids), Attendance.is_deleted == False
    ).update({Attendance.is_billed: True}, synchronize_session=False)
    db.query(SessionLog).filter(SessionLog.id.in_(session_ids)).update(
        {SessionLog.is_penalty_settled: True}, synchronize_session=False
    )
    db.add(models.ActivityLog(
        admin_username=str(actor_id), action="settlement_adjustment", target_id=adjustment.id,
        target_name=f"replaces:{settlement.id}", details=req.reason.strip()
    ))
    db.commit()
    return {"message": "تسویه با سند برگشت و تعدیل جدید ثبت شد", "settlement_id": adjustment.id,
            "reversed_settlement_id": settlement.id, "reversal_transaction_id": reversal.id,
            "session_ids": session_ids, "total_amount": new_amount}


@router.get("/teachers/{teacher_id}/pending_classes")
def get_teacher_pending_classes(
    teacher_id: int, db: Session = Depends(get_db),
    authorization: str | None = Header(None), sub_role: str = Depends(check_user_login)
):
    if sub_role not in ("admin", "secretary", "teacher"):
        raise HTTPException(status_code=403, detail="دسترسی به صف کلاس‌ها مجاز نیست")
    if sub_role == "teacher":
        me = get_logged_in_teacher(db, authorization)
        if not me or me.id != teacher_id:
            raise HTTPException(status_code=403, detail="فقط صف کلاس‌های خودتان قابل مشاهده است")
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id, Teacher.is_deleted == False).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="معلم یافت نشد")
    rows = db.query(Course).filter(
        Course.teacher_id == teacher_id, Course.is_deleted == False,
        Course.is_admin_approved == False
    ).order_by(desc(Course.pending_since), desc(Course.id)).all()
    return [{
        "id": c.id, "title": c.title, "code": c.code,
        "days_of_week": c.days_of_week, "class_time": c.class_time,
        "capacity": c.capacity, "rejection_reason": c.rejection_reason,
        "status": "rejected" if c.rejection_reason else "pending",
        "pending_since": c.pending_since.isoformat() if c.pending_since else None,
    } for c in rows]
