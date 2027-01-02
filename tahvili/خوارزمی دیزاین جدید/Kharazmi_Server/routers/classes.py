import datetime
import json
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import desc, exists, func, or_, update
from sqlalchemy.orm import Session

import models
from services.class_gender import normalize_class_gender
from dependencies import (
    check_admin_access,
    check_admin_or_secretary_access,
    check_admin_secretary_or_teacher_access,
    check_user_login,
    display_name,
    get_current_user,
    get_db,
    get_enrollment_tuition_and_discount,
    get_logged_in_teacher,
)

# FIX: Bug 16 - share the tuition-minus-payment debt calculation across financial views.
from financial_calculations import (
    MAX_TEACHER_SESSION_PRICE,
    calculate_enrollment_debt_breakdown,
    compute_session_shares,
)
from models import (
    ActivityLog,
    Attendance,
    Course,
    Enrollment,
    SessionLog,
    Student,
    Teacher,
    User,
)
from schemas import (
    BulkEnrollmentCreate,
    CourseCreate,
    EnrollmentCreate,
)
from services import class_reports, enrollment

# REFAC(P3a): منطق زمان‌بندی و چرخهٔ حذف/بازیابی کلاس به لایهٔ service رفت
# (services/scheduling.py و services/class_lifecycle.py). این importها **بازصادرات** هم
# هستند: `routers/admin.py` پیش‌تر این نام‌ها را از همین ماژول import می‌کرد
# (`from routers.classes import check_scheduling_conflicts` و `_apply_class_deletion,
# _build_class_deletion_snapshot`) و چند تست ساختاری هم همین نام‌ها را در متنِ این فایل
# جست‌وجو می‌کنند. پس مسیرهای import قبلی دست‌نخورده کار می‌کنند و رفتار یکسان می‌ماند.
from services.class_lifecycle import (
    _apply_class_deletion,
    _build_class_deletion_snapshot,
    _record_class_decision,
)
from services.class_teacher_rates import TeacherRate, change_course_teacher_rate, current_teacher_rate
from services.scheduling import (
    approval_schedule_conflicts,
    check_scheduling_conflicts,
    days_overlap,
    extra_weekly_slots,
    overlaps_weekly_slot,
    parse_time_to_minutes,
    primary_weekly_slots,
    weekly_days,
    WEEKDAY_NAMES,
)

# FIX (F-T1): اعتبارسنجی مرکزی اقساط — همان قاعده‌ی مسیر مستقل قسط، برای مسیر ثبت‌نام همراه اقساط.

router = APIRouter()


@router.post("/classes/create")
def create_class(course: CourseCreate, override: bool = False, db: Session = Depends(get_db), authorization: str | None = Header(None), sub_role: str = Depends(check_user_login)):
    # FIX (audit-v2/blind-approve-2a): ساخت کلاس فقط ادمین/منشی/معلم — شاگرد/ولی 403.
    # معلم فقط برای خودش (teacher_id اجباری، ورودی کلاینت نادیده) و با سقف نرخ؛ ادمین/منشی
    # معاف از سقف‌اند چون آگاهانه ثبت می‌کنند (approve بالای سقف جداگانه هشدار می‌دهد).
    if sub_role not in ("admin", "secretary"):
        me = get_logged_in_teacher(db, authorization)
        if not me:
            raise HTTPException(status_code=403, detail="فقط ادمین، منشی یا معلم می‌تواند کلاس تعریف کند")
        course.teacher_id = me.id
        if course.teacher_session_total is not None and course.teacher_session_total > MAX_TEACHER_SESSION_PRICE:
            raise HTTPException(status_code=400, detail=f"سهم کل معلم در هر جلسه نمی‌تواند بیشتر از {MAX_TEACHER_SESSION_PRICE:,} تومان باشد؛ برای نرخ بالاتر با ادمین هماهنگ کنید")
        if (course.teacher_session_price or 0) > MAX_TEACHER_SESSION_PRICE:
            raise HTTPException(status_code=400, detail=f"نرخ هر جلسه برای هر شاگرد نمی‌تواند بیشتر از {MAX_TEACHER_SESSION_PRICE:,} تومان باشد؛ برای نرخ بالاتر با ادمین هماهنگ کنید")
    from dependencies import get_next_sequence_value, resolve_creation_branch
    next_code = str(get_next_sequence_value(db, "class", 100001))

    # FIX(branch): کلاس جدید باید branch معتبر داشته باشد — سیاست مرکزی resolve_creation_branch:
    # معلم → فقط branch خودش (ارزش ارسالی کلاینت برای معلم هرگز کورکورانه قبول نمی‌شود)؛
    # ادمین/منشی → branch خودشان یا branch صریحِ مجاز؛ حالت مبهم → 400 واضح.
    if sub_role not in ("admin", "secretary"):
        branch_id = resolve_creation_branch(db, teacher=me, requested_branch_id=course.branch_id)
    else:
        current_user = get_current_user(authorization, db)
        branch_id = resolve_creation_branch(db, user=current_user, requested_branch_id=course.branch_id)

    course_data = course.model_dump()
    course_data["gender_type"] = normalize_class_gender(course.gender_type)
    course_data["teacher_session_price"] = course.teacher_session_price or 0
    course_data["code"] = next_code
    course_data["branch_id"] = branch_id
    # قرارداد legacy حفظ می‌شود: هر کلاس تازه تا تصمیم صریح approve در صف می‌ماند؛
    # تفاوت جدید فقط metadata صف و علت رد است، نه تغییر وضعیت مالی/تأیید قبلی.
    course_data["is_admin_approved"] = False
    course_data["pending_since"] = datetime.datetime.utcnow()
    course_data["rejection_reason"] = None

    proposed = parse_time_to_minutes(course.class_time)
    if not override and proposed:
        teacher_courses = db.query(Course).filter(Course.teacher_id == course.teacher_id, Course.is_suspended == False).all()
        extras = extra_weekly_slots(db, [tc.id for tc in teacher_courses])
        days = weekly_days(course.days_of_week)
        for tc in teacher_courses:
            primary = primary_weekly_slots(tc)
            for slot in primary + extras.get(tc.id, []):
                if overlaps_weekly_slot(slot, days, *proposed):
                    if slot in primary:
                        clash_days, clash_time = tc.days_of_week, tc.class_time
                    else:
                        day, start, end = slot
                        clash_days = WEEKDAY_NAMES[day]
                        clash_time = f"{start // 60:02d}:{start % 60:02d}-{end // 60:02d}:{end % 60:02d}"
                    return {
                        "status": "warning",
                        "message": f"⚠️ تداخل زمانی با کلاس '{tc.title}' در روز '{clash_days}' ساعت '{clash_time}' شناسایی شد.",
                        "clash_course": {"title": tc.title, "days": clash_days, "time": clash_time},
                    }

    new_course = Course(**course_data)
    db.add(new_course)
    db.commit()
    return {
        "status": "success",
        "message": "کلاس تعریف شد",
        "id": new_course.id,
        "code": next_code
    }


@router.get("/classes/list")
def get_all_classes(
    teacher_name: Annotated[str | None, Query(max_length=100)] = None,
    student_name: Annotated[str | None, Query(max_length=100)] = None,
    course_name: str | None = None,
    grade_level: str | None = None,
    start_year: str | None = None,
    db: Session = Depends(get_db),
    _: str = Depends(check_admin_or_secretary_access),  # Class catalog and balances: staff only.
    q: Annotated[str | None, Query(max_length=100)] = None,
    active_only: bool = False,
    actor: User = Depends(get_current_user),
):
    # REFAC(P3b): بدنهٔ دامنه به `services/class_reports.py` رفت؛ این پوسته فقط لایهٔ HTTP است
    # (همان امضا، همان تزریق‌ها، همان پاسخ JSON). نام تابع عمداً این‌جا می‌ماند:
    # تست‌ها و اسکریپت‌ها این handler را مستقیم — گاهی با آرگومان پوزیشنال —
    # صدا می‌زنند، پس `routers.classes.get_all_classes` باید همان قرارداد قبلی را داشته باشد.
    branch_id = None
    if active_only or (teacher_name or "").strip() or (student_name or "").strip():
        branch_id = cast(int | None, actor.branch_id)
        if _ == "secretary" and branch_id is None:
            raise HTTPException(403, "شعبهٔ حساب مشخص نیست")
    return class_reports.get_all_classes(teacher_name, student_name, course_name, grade_level, start_year,
                                        db, _, q=q, active_only=active_only, branch_id=branch_id)


@router.get("/classes/{course_id}/details")
def get_class_details(course_id: int, db: Session = Depends(get_db), authorization: str | None = Header(None),
                      sub_role: str = Depends(check_user_login), include_setup_preview: bool = False):
    # FIX (E2E-B5): کلاس آرشیوی مثل ناموجود است — 404 به‌جای برگرداندن دیتای آرشیوشده (الگوی add_enrollment).
    course = db.query(Course).filter(Course.id == course_id, Course.is_deleted == False).first()
    if not course:
        raise HTTPException(status_code=404, detail="کلاس یافت نشد")
    # FIX (L14/Y3): گزارش کلاس — ادمین/منشی + معلمِ مالک کلاس (الگوی audit-v2/#11). شاگرد/ولی 403.
    if sub_role not in ("admin", "secretary"):
        if sub_role != "teacher":
            raise HTTPException(status_code=403, detail="شما مجاز به مشاهده اطلاعات این کلاس نیستید")
        _me = get_logged_in_teacher(db, authorization)
        if not _me or course.teacher_id != _me.id:
            raise HTTPException(status_code=403, detail="شما مجاز به مشاهده اطلاعات این کلاس نیستید")
    class_teacher = db.query(Teacher).filter(Teacher.id == course.teacher_id).first()
    class_teacher_name = display_name(class_teacher, "نامشخص")
    # FIX: Bug 13 - exclude archived Enrollment rows from this active view.
    enrollments = db.query(Enrollment).filter(Enrollment.is_deleted == False).filter(Enrollment.course_id == course_id).all()
    students_list = []
    setup_student_ids: set[int] = set()
    for enroll in enrollments:
        st = db.query(Student).filter(Student.id == enroll.student_id, Student.is_deleted == False).first()
        if not st:
            continue
        if include_setup_preview and not (st.is_suspended or enroll.is_suspended):
            setup_student_ids.add(cast(int, st.id))
        final_tuition, discount_amt = get_enrollment_tuition_and_discount(enroll)
        breakdown = calculate_enrollment_debt_breakdown(db, enroll)
        students_list.append(
            {
                # FIX(null-data): نام‌های legacy NULL → فال‌بک نمایشی امن (نه «None None»).
                "student_name": f"{st.first_name or ''} {st.last_name or ''}".strip() or "نامشخص",
                "student_id": st.id,
                "student_code": st.student_code,
                "total_tuition": final_tuition,
                "paid": breakdown["paid_teacher"] + breakdown["paid_institute"],
                "paid_teacher": breakdown["paid_teacher"],
                "paid_institute": breakdown["paid_institute"],
                "debt": breakdown["debt"],
                "debt_teacher": breakdown["debt_teacher"],
                "debt_institute": breakdown["debt_institute"],
                "enrollment_id": enroll.id,
                "course_id": course.id,
                "course_title": course.title,
                "teacher_id": course.teacher_id,
                "teacher_name": class_teacher_name,
                "is_unassigned": False,
                "is_suspended": bool(st.is_suspended or enroll.is_suspended),
                "membership_suspended": enroll.is_suspended,
                "profile_suspended": bool(st.is_suspended),
                "discount_type": getattr(enroll, "discount_type", "none") or "none",
                "discount_value": getattr(enroll, "discount_value", 0) or 0,
                "discount_amount": discount_amt
            }
        )
    result = {"course_info": course, "students": students_list, "teacher_name": class_teacher_name,
              "teacher_rate_editor_available": sub_role in ("admin", "teacher") and not course.is_suspended,
              "class_gender_editable": sub_role in ("admin", "secretary")}
    if include_setup_preview:
        # Quote one session assuming all current, distinct pupils attend. No ledger writes.
        rate = current_teacher_rate(course)
        shares = compute_session_shares(
            db, course, len(setup_student_ids), 0, fixed_teacher_total=rate.fixed_total,
            teacher_unit_price=rate.per_student, present_ids=sorted(setup_student_ids), absent_ids=[],
        )
        result["setup_preview"] = {"student_count": len(setup_student_ids),
                                   "teacher_share": shares["T_total"], "institute_share": shares["I_total"]}
    return result


@router.post("/classes/{course_id}/suspend")
def suspend_class(course_id: int, db: Session = Depends(get_db), _: str = Depends(check_admin_or_secretary_access)):  # FIX H10-S: تعلیق فقط ادمین/منشی (الگوی C1)
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="کلاس یافت نشد")

    # تغییر وضعیت تعلیق (اگر True بود False میشه و برعکس)
    course.is_suspended = not course.is_suspended
    db.commit()

    status_text = "معلق (غیرفعال)" if course.is_suspended else "فعال"
    return {
        "message": f"وضعیت کلاس به {status_text} تغییر کرد.",
        "is_suspended": course.is_suspended,
    }


@router.post("/admin/classes/{course_id}/suspend_s")
def suspend_class_admin(course_id: int, db: Session = Depends(get_db), _: str = Depends(check_admin_or_secretary_access)):  # FIX H10-S: تعلیق فقط ادمین/منشی (الگوی C1)
    """
    endpoint مخصوص ادمین برای تعلیق/فعال‌سازی کلاس (دکمه S)
    کلاس را معلق می‌کند یا فعال می‌سازد و برای معلم غیرفعال/فعال می‌شود
    """
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="کلاس یافت نشد")

    # تغییر وضعیت تعلیق (toggle)
    course.is_suspended = not course.is_suspended
    db.commit()

    status_text = "معلق (غیرفعال)" if course.is_suspended else "فعال"
    return {
        "message": f"وضعیت کلاس به {status_text} تغییر کرد.",
        "is_suspended": course.is_suspended,
    }


@router.post("/enrollments/add")
def add_enrollment(
    data: EnrollmentCreate,
    db: Session = Depends(get_db),
    sub_role: str = Depends(check_admin_secretary_or_teacher_access),
    authorization: str | None = Header(None),
):
    # REFAC(P3b): بدنهٔ دامنه به `services/enrollment.py` رفت؛ این پوسته فقط لایهٔ HTTP است
    # (همان امضا، همان تزریق‌ها، همان پاسخ JSON). نام تابع عمداً این‌جا می‌ماند:
    # تست‌ها و اسکریپت‌ها این handler را مستقیم — گاهی با آرگومان پوزیشنال —
    # صدا می‌زنند، پس `routers.classes.add_enrollment` باید همان قرارداد قبلی را داشته باشد.
    return enrollment.add_enrollment(data, db, sub_role, authorization)


@router.post("/enrollments/add_bulk")
def add_enrollments_bulk(
    data: BulkEnrollmentCreate,
    db: Session = Depends(get_db),
    sub_role: str = Depends(check_admin_secretary_or_teacher_access),
    authorization: str | None = Header(None),
):
    """افزودن چندتایی با reuse کامل مسیر تکی و گزارش موفق/ردشده برای هر شناسه."""
    added_student_ids = []
    rejected = []
    for student_id in data.student_ids:
        try:
            # ساخت schema تکی عمداً validationهای مسیر /enrollments/add را حفظ می‌کند.
            single_data = EnrollmentCreate(
                student_id=student_id,
                course_id=data.course_id,
                register_date=data.register_date,
                shift=data.shift,
                total_tuition=data.total_tuition,
                without_base_tuition=data.without_base_tuition,
                paid_amount=data.paid_amount,
                payment_method=data.payment_method,
                receiver=data.receiver,
                discount_type=data.discount_type,
                discount_value=data.discount_value,
                installments=data.installments,
            )
            add_enrollment(single_data, db=db, sub_role=sub_role, authorization=authorization)
            added_student_ids.append(student_id)
        except HTTPException as exc:
            db.rollback()
            detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
            rejected.append({"student_id": student_id, "reason": detail})
        except Exception:
            # خطای یک شاگرد نباید موفقیت قبلی‌ها را rollback کند؛ commit مسیر تکی مستقل است.
            db.rollback()
            rejected.append({"student_id": student_id, "reason": "خطای غیرمنتظره هنگام ثبت"})

    added_count = len(added_student_ids)
    rejected_count = len(rejected)
    return {
        "message": f"{added_count} اضافه شد، {rejected_count} رد شد",
        "added_count": added_count,
        "rejected_count": rejected_count,
        "added_student_ids": added_student_ids,
        "rejected": rejected,
    }


def _own_writable_class(teacher):
    owned = exists().where(Course.id == Enrollment.course_id, Course.teacher_id == teacher.id,
                           Course.is_deleted.is_(False), Course.is_suspended.is_not(True))
    if teacher.branch_id is not None:
        owned = owned.where(or_(Course.branch_id.is_(None), Course.branch_id == teacher.branch_id))
    return owned


class MembershipSuspension(BaseModel):
    suspended: StrictBool


@router.patch("/teacher/enrollments/{enrollment_id}/suspension")
def set_own_member_suspension(
    enrollment_id: int, body: MembershipSuspension, authorization: str | None = Header(None),
    db: Session = Depends(get_db), role: str = Depends(check_user_login),
):
    teacher = get_logged_in_teacher(db, authorization) if role == "teacher" else None
    if not teacher or teacher.is_deleted or teacher.is_suspended:
        raise HTTPException(403, "این عملیات فقط برای معلم فعال مجاز است")
    result = db.execute(update(Enrollment).where(
        Enrollment.id == enrollment_id, Enrollment.is_deleted.is_(False), _own_writable_class(teacher),
        exists().where(Student.id == Enrollment.student_id, Student.is_deleted.is_(False)),
    ).values(is_suspended=body.suspended))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(404, "عضویت فعال در کلاس شما پیدا نشد")
    db.commit()
    return {"message": "عضویت دانش‌آموز در این کلاس معلق شد" if body.suspended else "عضویت دانش‌آموز در این کلاس فعال شد"}


@router.delete("/teacher/enrollments/{enrollment_id}")
def remove_own_class_member(
    enrollment_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db),
    role: str = Depends(check_user_login),
):
    teacher = get_logged_in_teacher(db, authorization) if role == "teacher" else None
    if not teacher or teacher.is_deleted or teacher.is_suspended:
        raise HTTPException(403, "این عملیات فقط برای معلم فعال مجاز است")
    result = db.execute(update(Enrollment).where(
        Enrollment.id == enrollment_id, Enrollment.is_deleted.is_(False), _own_writable_class(teacher),
        func.coalesce(Enrollment.total_paid, 0) == 0,
        ~exists().where(models.Transaction.enrollment_id == Enrollment.id),
        ~exists().where(models.Transaction.course_id == Enrollment.course_id,
                        models.Transaction.student_id == Enrollment.student_id),
        ~exists().where(models.Installment.enrollment_id == Enrollment.id),
        ~exists().where(Attendance.student_id == Enrollment.student_id, Attendance.session_id == SessionLog.id,
                        SessionLog.course_id == Enrollment.course_id),
    ).values(is_deleted=True))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "عضویت قابل برداشتن نیست؛ برای عضویت دارای سابقهٔ مالی یا حضور با مدیریت تماس بگیرید")
    db.commit()
    return {"message": "عضویت دانش‌آموز در این کلاس برداشته شد"}


@router.delete("/enrollments/{enrollment_id}")
def delete_enrollment(enrollment_id: int, db: Session = Depends(get_db), _: str = Depends(check_admin_access)):
    # FIX: Bug 13 - exclude archived Enrollment rows from this active view.
    enrollment = db.query(Enrollment).filter(Enrollment.is_deleted == False).filter(Enrollment.id == enrollment_id).first()
    if not enrollment:
        raise HTTPException(
            status_code=404, detail="این دانش‌آموز در این کلاس ثبت نام نشده است"
        )

    from dependencies import perform_delete_enrollment
    perform_delete_enrollment(enrollment, db, record_withdrawal_basis=True)
    db.commit()
    return {"message": "دانش‌آموز از کلاس حذف شد و حساب‌ها اصلاح گردید."}


@router.get("/classes/{id}/full_report")
def get_class_full_report(id: int, db: Session = Depends(get_db), authorization: str | None = Header(None), sub_role: str = Depends(check_user_login)):
    # REFAC(P3b): بدنهٔ دامنه به `services/class_reports.py` رفت؛ این پوسته فقط لایهٔ HTTP است
    # (همان امضا، همان تزریق‌ها، همان پاسخ JSON). نام تابع عمداً این‌جا می‌ماند:
    # تست‌ها و اسکریپت‌ها این handler را مستقیم — گاهی با آرگومان پوزیشنال —
    # صدا می‌زنند، پس `routers.classes.get_class_full_report` باید همان قرارداد قبلی را داشته باشد.
    return class_reports.get_class_full_report(id, db, authorization, sub_role)


# ==========================================
# 16. API تنظیمات سهم آموزشگاه (Share Config)
# ==========================================


# مدل ورودی و خروجی


@router.get("/classes/{class_id}/students_full/excel")
def get_class_students_excel(class_id: int, db: Session = Depends(get_db), _: str = Depends(check_admin_or_secretary_access)):
    # REFAC(P3c): بدنهٔ دامنه (105 خط) به `services/class_reports.py` رفت؛ این پوسته فقط لایهٔ HTTP است
    # (همان decorator، همان امضا، همان پاسخ JSON). نام تابع عمداً این‌جا می‌ماند:
    # امضا قراردادِ OpenAPI است و تست‌ها این handler را مستقیم از `routers.classes`
    # صدا می‌زنند.
    return class_reports.get_class_students_excel(class_id, db, _)


@router.get("/classes/{id}/students_full")
def get_class_students_full(id: int, db: Session = Depends(get_db), authorization: str | None = Header(None), sub_role: str = Depends(check_user_login)):
    # REFAC(P3c): بدنهٔ دامنه (105 خط) به `services/class_reports.py` رفت؛ این پوسته فقط لایهٔ HTTP است
    # (همان decorator، همان امضا، همان پاسخ JSON). نام تابع عمداً این‌جا می‌ماند:
    # امضا قراردادِ OpenAPI است و تست‌ها این handler را مستقیم از `routers.classes`
    # صدا می‌زنند.
    return class_reports.get_class_students_full(id, db, authorization, sub_role)


# ==========================================
# 🔥 بخش جدید: مدیریت مالی هوشمند (نسخه 2)
# ==========================================


# 1. مدل‌های ورودی و خروجی جدید


@router.delete("/classes/{course_id}")
def delete_class_endpoint(
    course_id: int,
    forgive_session_charges: bool = True,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    _: str = Depends(check_admin_access)
):
    # حذف مستقیم و فوری فقط برای ادمین (معلم/منشی از مسیر درخواست + تایید استفاده می‌کنند)
    course = db.query(Course).filter(Course.id == course_id, Course.is_deleted == False).first()
    if not course:
        raise HTTPException(status_code=404, detail="کلاس یافت نشد")

    snapshot = _build_class_deletion_snapshot(db, course)
    snapshot["restore_provenance"] = _apply_class_deletion(db, course, forgive_session_charges)
    # ثبت ردیف تاییدشده برای یکدستی تاریخچه حسابرسی
    # FIX H9: شناسه‌ی تصمیم‌گیرنده باید کاربر واقعی همین درخواست باشد (الگوی H8-P2).
    # چون check_admin_access بالا توکن خراب را از قبل رد کرده، None عملاً نباید بماند (فقط safety net).
    from dependencies import resolve_actor_user_id  # FIX(A2): helper مشترک (یکدستی سه مسیر حذف)
    _actor_user_id = resolve_actor_user_id(db, authorization)
    db.add(models.ClassDeletionRequest(
        course_id=course.id,
        requested_by_role="admin",
        requested_by_user_id=_actor_user_id,
        forgive_session_charges=forgive_session_charges,
        status="approved",
        snapshot_json=json.dumps(snapshot, ensure_ascii=False, default=str),
        decided_at=datetime.datetime.now(),
        decided_by_user_id=_actor_user_id
    ))
    db.commit()
    return {"message": "کلاس با موفقیت حذف و آرشیو شد."}


# ==========================================
# فلوی درخواست حذف کلاس + تایید ادمین
# ==========================================
class DeletionRequestCreate(BaseModel):
    forgive_session_charges: bool = False


class DeletionDecisionRequest(BaseModel):
    admin_note: str | None = None


@router.post("/classes/{course_id}/request_delete")
def request_class_deletion(
    course_id: int,
    data: DeletionRequestCreate,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    sub_role: str = Depends(check_user_login)
):
    # معلم (فقط کلاس خودش) و منشی (همه کلاس‌ها) درخواست می‌دهند؛ ادمین مستقیم حذف می‌کند
    if sub_role not in ["secretary", "teacher"]:
        raise HTTPException(status_code=403, detail="ادمین از مسیر حذف مستقیم استفاده می‌کند")
    course = db.query(Course).filter(Course.id == course_id, Course.is_deleted == False).first()
    if not course:
        raise HTTPException(status_code=404, detail="کلاس یافت نشد")
    from dependencies import get_current_user
    current_user = get_current_user(authorization, db)
    teacher_id = None
    if sub_role == "teacher":
        teacher = db.query(Teacher).filter(Teacher.mobile == current_user.username).first()
        if not teacher or course.teacher_id != teacher.id:
            raise HTTPException(status_code=403, detail="شما مجاز به حذف کلاس‌های معلمان دیگر نیستید")
        teacher_id = teacher.id
    pending = db.query(models.ClassDeletionRequest).filter(
        models.ClassDeletionRequest.course_id == course.id,
        models.ClassDeletionRequest.status == "pending"
    ).first()
    if pending:
        raise HTTPException(status_code=400, detail="برای این کلاس یک درخواست حذف باز وجود دارد")
    snapshot = _build_class_deletion_snapshot(db, course)
    req = models.ClassDeletionRequest(
        course_id=course.id,
        requested_by_role=sub_role,
        requested_by_user_id=current_user.id,
        requested_by_teacher_id=teacher_id,
        forgive_session_charges=data.forgive_session_charges,
        status="pending",
        snapshot_json=json.dumps(snapshot, ensure_ascii=False, default=str)
    )
    db.add(req)
    db.commit()
    return {"request_id": req.id, "status": "pending", "message": "درخواست حذف ثبت شد و پس از تایید ادمین اعمال می‌گردد."}


@router.get("/classes/deletion_requests")
def list_class_deletion_requests(
    status: str | None = None,
    db: Session = Depends(get_db),
    _: str = Depends(check_admin_access)
):
    q = db.query(models.ClassDeletionRequest).order_by(desc(models.ClassDeletionRequest.id))
    if status:
        q = q.filter(models.ClassDeletionRequest.status == status)
    result = []
    for r in q.all():
        course = db.query(Course).filter(Course.id == r.course_id).first()
        requester_name = "نامشخص"
        if r.requested_by_teacher_id:
            t = db.query(Teacher).filter(Teacher.id == r.requested_by_teacher_id).first()
            if t:
                requester_name = display_name(t, "نامشخص")
        elif r.requested_by_user_id:
            u = db.query(User).filter(User.id == r.requested_by_user_id).first()
            if u:
                requester_name = u.username
        try:
            snapshot = json.loads(r.snapshot_json) if r.snapshot_json else {}
        except Exception:
            snapshot = {}
        result.append({
            "request_id": r.id,
            "course_id": r.course_id,
            "course_title": course.title if course else "کلاس حذف شده",
            "course_code": course.code if course else "",
            "requested_by_role": r.requested_by_role,
            "requester_name": requester_name,
            "forgive_session_charges": r.forgive_session_charges,
            "status": r.status,
            "admin_note": r.admin_note,
            "created_at": r.created_at.strftime("%Y/%m/%d %H:%M") if r.created_at else "---",
            "snapshot": snapshot,
        })
    return result


@router.post("/classes/deletion_requests/{request_id}/approve")
def approve_class_deletion(request_id: int, db: Session = Depends(get_db), _: str = Depends(check_admin_access), authorization: str | None = Header(None)):
    # FIX H9: شناسه‌ی تصمیم‌گیرنده باید کاربر واقعی همین درخواست باشد (الگوی H8-P2).
    # چون check_admin_access بالا توکن خراب را از قبل رد کرده، None عملاً نباید بماند (فقط safety net).
    from dependencies import resolve_actor_user_id  # FIX(A2): helper مشترک (یکدستی سه مسیر حذف)
    _actor_user_id = resolve_actor_user_id(db, authorization)
    req = db.query(models.ClassDeletionRequest).filter(models.ClassDeletionRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="درخواست یافت نشد")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="این درخواست قبلاً تعیین تکلیف شده است")
    course = db.query(Course).filter(Course.id == req.course_id, Course.is_deleted == False).first()
    if not course:
        req.status = "rejected"
        req.admin_note = "کلاس قبلاً حذف شده بود"
        req.decided_at = datetime.datetime.now()
        req.decided_by_user_id = _actor_user_id
        db.commit()
        raise HTTPException(status_code=400, detail="کلاس قبلاً حذف شده است؛ درخواست بسته شد")
    provenance = _apply_class_deletion(db, course, req.forgive_session_charges)
    try:
        deletion_snapshot = json.loads(req.snapshot_json or "{}")
        if not isinstance(deletion_snapshot, dict):
            deletion_snapshot = {}
    except (TypeError, ValueError):
        deletion_snapshot = _build_class_deletion_snapshot(db, course)
    deletion_snapshot["restore_provenance"] = provenance
    req.snapshot_json = json.dumps(deletion_snapshot, ensure_ascii=False, default=str)
    req.status = "approved"
    req.decided_at = datetime.datetime.now()
    req.decided_by_user_id = _actor_user_id
    db.commit()
    return {"message": "حذف کلاس تایید و اعمال شد."}


@router.post("/classes/deletion_requests/{request_id}/reject")
def reject_class_deletion(request_id: int, data: DeletionDecisionRequest, db: Session = Depends(get_db), _: str = Depends(check_admin_access), authorization: str | None = Header(None)):
    # FIX H9: شناسه‌ی تصمیم‌گیرنده باید کاربر واقعی همین درخواست باشد (الگوی H8-P2).
    # چون check_admin_access بالا توکن خراب را از قبل رد کرده، None عملاً نباید بماند (فقط safety net).
    from dependencies import resolve_actor_user_id  # FIX(A2): helper مشترک (یکدستی سه مسیر حذف)
    _actor_user_id = resolve_actor_user_id(db, authorization)
    req = db.query(models.ClassDeletionRequest).filter(models.ClassDeletionRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="درخواست یافت نشد")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="این درخواست قبلاً تعیین تکلیف شده است")
    req.status = "rejected"
    req.admin_note = data.admin_note
    req.decided_at = datetime.datetime.now()
    req.decided_by_user_id = _actor_user_id
    db.commit()
    return {"message": "درخواست حذف رد شد؛ کلاس دست نخورده باقی ماند."}


class TeacherRateInput(BaseModel):
    per_student: int | None = Field(default=None, ge=0, le=2**63 - 1, strict=True)
    fixed_total: int | None = Field(default=None, ge=0, le=2**63 - 1, strict=True)

    def to_rate(self) -> TeacherRate:
        try:
            return TeacherRate(per_student=self.per_student, fixed_total=self.fixed_total)
        except ValueError as exc:
            raise HTTPException(422, 'فقط یکی از دو مبلغ سهم معلم را وارد کنید') from exc


class TeacherRateChangeInput(BaseModel):
    expected: TeacherRateInput
    replacement: TeacherRateInput


class ClassUpdateInfoModel(BaseModel):
    title: str | None = None
    grade_level: str | None = None
    gender_type: str | None = None
    teacher_rate: TeacherRateChangeInput | None = None

# FIX (grade-289/srv): لیست معتبر مقاطع = همان لیست L13 در financial_calculations.py
# (ابتدایی/راهنمایی/دبیرستان + معادل‌ها) به‌علاوه‌ی مقادیر مشروعِ غیرتعرفه‌ای که مسیر ساخت
# (اسپینر AddClass) می‌پذیرد: «کنکور»، «فارغ‌التحصیل»، «مشاوره»، «آزمون»، «سایر». L13 خودش این‌ها را
# category=None می‌کند و فقط هنگام نیاز واقعی به تعرفه خطای واضح می‌دهد؛ پس این‌جا هم
# معتبرند و فقط آشغال واقعی (مثل «نامشخص» یا تایپی) 400 می‌گیرد.
_VALID_GRADE_LEVELS = frozenset({
    "اول", "دوم", "سوم", "چهارم", "پنجم", "ششم", "ابتدایی", "دبستان",
    "هفتم", "هشتم", "نهم", "راهنمایی", "متوسطه اول",
    "دهم", "یازدهم", "دوازدهم", "دبیرستان", "متوسطه دوم",
    "کنکور", "فارغ‌التحصیل", "مشاوره", "آزمون", "سایر",
})

@router.put("/classes/update_info/{course_id}")
def update_class_info(
    course_id: int,
    data: ClassUpdateInfoModel,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    sub_role: str = Depends(check_user_login)
):
    course = db.query(Course).filter(Course.id == course_id, Course.is_deleted == False).first()
    if not course:
        raise HTTPException(status_code=404, detail="کلاس یافت نشد")

    if data.teacher_rate is not None:
        owner_id = admin_user_id = None
        if sub_role == "admin":
            admin_user_id = int(get_current_user(authorization, db).id)
        elif sub_role == "teacher":
            owner = get_logged_in_teacher(db, authorization)
            if not owner or owner.id != course.teacher_id:
                raise HTTPException(403, "فقط معلمِ مالک کلاس می‌تواند نرخ را تغییر دهد")
            owner_id = int(owner.id)
        else:
            raise HTTPException(403, "تغییر نرخ فقط برای مدیر یا معلمِ مالک کلاس مجاز است")
        if data.title is not None or data.grade_level is not None or data.gender_type is not None:
            raise HTTPException(422, "تغییر نرخ را جداگانه ثبت کنید")
        if course.is_suspended:
            raise HTTPException(403, "کلاس معلق است")
        expected = data.teacher_rate.expected.to_rate()
        replacement = data.teacher_rate.replacement.to_rate()
        if (replacement.fixed_total or replacement.per_student or 0) > MAX_TEACHER_SESSION_PRICE:
            raise HTTPException(400, f"مبلغ سهم معلم نمی‌تواند بیشتر از {MAX_TEACHER_SESSION_PRICE:,} تومان باشد")
        change_course_teacher_rate(db, course_id, expected, replacement, datetime.date.today(),
                                   owner_id=owner_id, admin_user_id=admin_user_id)
        db.commit()
        return {"message": "نرخ جدید فقط برای جلسات بعدی ثبت شد.", "teacher_rate_updated": True}

    # FIX (audit-v2/H-caller): فقط ادمین/منشی یا معلمِ مالکِ همین کلاس — قبلاً هر لاگینی
    # (حتی شاگرد) عنوان و grade_level هر کلاسی را عوض می‌کرد. معلمِ مالک عمداً مجاز است چون
    # ClassDetail اپ (مسیر مشروع معلم) همین اندپوینت را صدا می‌زند (قدم ۴)؛ باقی‌مانده‌ی آگاهانه:
    # grade_level روی تعرفه اثر دارد پس تغییرش توسط معلم بعداً باید audit شود (follow-up).
    if sub_role not in ("admin", "secretary"):
        logged = get_logged_in_teacher(db, authorization)
        if not logged or logged.id != course.teacher_id:
            raise HTTPException(status_code=403, detail="شما مجاز به ویرایش اطلاعات این کلاس نیستید")

    gender = None
    if data.gender_type is not None:
        if sub_role not in ("admin", "secretary"):
            raise HTTPException(403, "تغییر جنسیت کلاس فقط برای مدیر یا منشی مجاز است")
        gender = normalize_class_gender(data.gender_type)
        if gender is None:
            raise HTTPException(400, "جنسیت کلاس نامعتبر است")

    grade = (data.grade_level or "").strip()
    if grade:
        # FIX (grade-289/srv): اعتبارسنجی به‌جای پذیرش کورکورانه — نرمال‌سازی دقیقاً مثل L13.
        _g = grade.replace("ي", "ی").replace("ك", "ک").replace("‌", " ")
        _g = " ".join(_g.split())
        if _g not in _VALID_GRADE_LEVELS:
            raise HTTPException(status_code=400, detail=f"مقطع تحصیلی «{grade}» نامعتبر است")

    # Validate every supplied field before touching the course.
    title = (data.title or "").strip()
    if title:
        course.title = title
    if grade:
        course.grade_level = grade
    if gender is not None:
        course.gender_type = gender

    db.commit()
    return {"message": "اطلاعات کلاس با موفقیت ویرایش شد."}


# ==========================================
# اصلاح شده: جستجوی پیشرفته با محاسبه دقیق بدهی
# ==========================================


# ===================== گروه ۶: صف تأیید و ویرایش امن کلاس =====================
class BulkClassDecisionRequest(BaseModel):
    course_ids: list[int]
    reason: str | None = None
    allow_unscheduled: bool = False


class ClassAdminUpdateModel(BaseModel):
    title: str | None = None
    grade_level: str | None = None
    days_of_week: str | None = None
    class_time: str | None = None
    capacity: int | None = None
    teacher_id: int | None = None
    is_paused: bool | None = None


@router.get("/classes/pending_approval")
def pending_classes_for_admin(
    db: Session = Depends(get_db), _: str = Depends(check_admin_access)
):
    rows = db.query(Course).filter(
        Course.is_deleted == False, Course.is_admin_approved == False
    ).order_by(desc(Course.pending_since), desc(Course.id)).all()
    return [{
        "id": c.id, "title": c.title, "code": c.code, "teacher_id": c.teacher_id,
        "teacher_name": display_name(c.teacher, "نامشخص") if c.teacher else "نامشخص",
        "days_of_week": c.days_of_week, "class_time": c.class_time,
        "capacity": c.capacity, "rejection_reason": c.rejection_reason,
        "pending_since": c.pending_since.isoformat() if c.pending_since else None,
    } for c in rows]


@router.post("/classes/pending_approval/bulk_approve")
def bulk_approve_classes(
    data: BulkClassDecisionRequest, db: Session = Depends(get_db),
    _: str = Depends(check_admin_access)
):
    courses = db.query(Course).filter(
        Course.id.in_(data.course_ids), Course.is_deleted == False,
        Course.is_admin_approved == False
    ).all()
    conflicts = []
    unscheduled_ids = []
    for course in courses:
        conflict = approval_schedule_conflicts(db, course, data.allow_unscheduled)
        if conflict is None:
            unscheduled_ids.append(course.id)
        if conflict:
            conflicts.append({"course_id": course.id, "conflict_course_ids": [c.id for c in conflict]})
    if conflicts:
        raise HTTPException(status_code=409, detail={"message": "تداخل زمان‌بندی وجود دارد", "conflicts": conflicts})
    for course in courses:
        _record_class_decision(db, course, "approve", data.reason)
        if course.id in unscheduled_ids:
            db.add(ActivityLog(admin_username="group6", action="class_schedule_unchecked", target_id=course.id,
                               target_name=course.title, details="تأیید صریح بدون بررسی تداخل: برنامه نامشخص"))
    db.commit()
    return {"message": "تایید شد", "approved_count": len(courses), "course_ids": [c.id for c in courses], "unscheduled_course_ids": unscheduled_ids}


@router.post("/classes/pending_approval/bulk_reject")
def bulk_reject_classes(
    data: BulkClassDecisionRequest, db: Session = Depends(get_db),
    _: str = Depends(check_admin_access)
):
    if not data.reason or not data.reason.strip():
        raise HTTPException(status_code=400, detail="علت رد کلاس الزامی است")
    courses = db.query(Course).filter(
        Course.id.in_(data.course_ids), Course.is_deleted == False,
        Course.is_admin_approved == False
    ).all()
    for course in courses:
        _record_class_decision(db, course, "reject", data.reason.strip())
    db.commit()
    return {"rejected_count": len(courses), "course_ids": [c.id for c in courses], "reason": data.reason.strip()}


@router.put("/classes/update")
def update_class_by_admin(
    data: ClassAdminUpdateModel, course_id: int,
    db: Session = Depends(get_db), _: str = Depends(check_admin_access)
):
    """Admin-only schedule/capacity/teacher transfer with conflict and finance guards."""
    course = db.query(Course).filter(Course.id == course_id, Course.is_deleted == False).first()
    if not course:
        raise HTTPException(status_code=404, detail="کلاس یافت نشد")
    new_teacher = data.teacher_id if data.teacher_id is not None else course.teacher_id
    new_days = data.days_of_week if data.days_of_week is not None else course.days_of_week
    new_time = data.class_time if data.class_time is not None else course.class_time
    if data.capacity is not None and data.capacity < 1:
        raise HTTPException(status_code=400, detail="ظرفیت باید حداقل یک نفر باشد")
    active_enrollments = db.query(Enrollment).filter(
        Enrollment.course_id == course.id, Enrollment.is_deleted == False
    ).count()
    if data.capacity is not None and data.capacity < active_enrollments:
        raise HTTPException(status_code=409, detail="ظرفیت جدید از ثبت‌نام‌های فعلی کمتر است")
    if data.teacher_id is not None and data.teacher_id != course.teacher_id:
        from services.class_credit import protect_course_teacher

        protect_course_teacher(db, course_id)
        # انتقال مالک مالیِ کلاس پس از billing/settlement ممنوع است؛ اصلاحش باید از مسیر
        # reversal همان ledger انجام شود، نه با تغییر retroactive teacher_id.
        existing_session_ids = [row[0] for row in db.query(SessionLog.id).filter(
            SessionLog.course_id == course.id, SessionLog.is_deleted == False
        ).all()]
        if existing_session_ids:
            billed = db.query(Attendance).filter(
                Attendance.session_id.in_(existing_session_ids), Attendance.is_billed == True,
                Attendance.is_deleted == False
            ).first()
            settled = db.query(models.Settlement).filter(
                models.Settlement.is_reversed == False,
                models.Settlement.session_ids_json.isnot(None)
            ).all()
            settled_scope = False
            for item in settled:
                try:
                    scope = {int(value) for value in json.loads(item.session_ids_json or "[]")}
                except (TypeError, ValueError, json.JSONDecodeError):
                    scope = set()
                if set(existing_session_ids).intersection(scope):
                    settled_scope = True
                    break
            if billed or settled_scope:
                raise HTTPException(status_code=409, detail="انتقال معلم پس از اثر مالی جلسه نیازمند reversal/audit است")
    conflicts = check_scheduling_conflicts(db, new_teacher, new_days or "", new_time or "", course.id)
    if data.days_of_week is not None or data.class_time is not None or new_teacher != course.teacher_id:
        extras = extra_weekly_slots(db, [course.id]).get(course.id, [])
        proposed = parse_time_to_minutes(new_time or "")
        if proposed and any(overlaps_weekly_slot(slot, weekly_days(new_days), *proposed) for slot in extras):
            raise HTTPException(409, "این ساعت با نوبت دیگر همین کلاس تداخل دارد")
        if new_teacher != course.teacher_id:
            for day, start, end in extras:
                span = f"{start // 60:02d}:{start % 60:02d}-{end // 60:02d}:{end % 60:02d}"
                conflicts.extend(check_scheduling_conflicts(db, new_teacher, WEEKDAY_NAMES[day], span, course.id))
    if conflicts:
        raise HTTPException(status_code=409, detail={
            "message": "تداخل زمان‌بندی با کلاس فعال", "conflict_course_ids": list(dict.fromkeys(c.id for c in conflicts))
        })
    if data.title is not None:
        course.title = data.title.strip() or course.title
    if data.grade_level is not None:
        course.grade_level = data.grade_level.strip() or course.grade_level
    course.days_of_week = new_days
    course.class_time = new_time
    course.teacher_id = new_teacher
    if data.capacity is not None:
        course.capacity = data.capacity
    if data.is_paused is not None:
        course.is_paused = data.is_paused
    db.add(ActivityLog(
        admin_username="group6", action="class_update", target_id=course.id,
        target_name=course.title,
        details=json.dumps({"teacher_id": new_teacher, "days_of_week": new_days,
                            "class_time": new_time, "capacity": course.capacity,
                            "is_paused": course.is_paused}, ensure_ascii=False)
    ))
    db.commit()
    return {"message": "کلاس با guardهای زمان‌بندی و مالی ویرایش شد", "course_id": course.id}
