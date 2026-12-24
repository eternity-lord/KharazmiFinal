"""Canonical read model for analytical cards, witnesses and exports."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dependencies import get_enrollment_tuition_and_discount
from financial_calculations import INSTITUTE_CASH_TYPES
from services.analytics_history import closing_state, current_state
from today_summary import gregorian_to_jalali, parse_project_date

try:
    TEHRAN = ZoneInfo("Asia/Tehran")
except ZoneInfoNotFoundError:  # Windows without IANA tzdata; coverage is prospective.
    TEHRAN = timezone(timedelta(hours=3, minutes=30))
CASH_TYPES = {*INSTITUTE_CASH_TYPES, None}
STATES = {"Present", "Late", "Absent"}


@dataclass(frozen=True)
class Scope:
    start: date
    end: date
    branch: int | None
    course: int | None
    teacher: int | None

    def contains(self, day):
        return day is not None and self.start <= day <= self.end


def jalali(day):
    if day is None:
        return ""
    year, month, day_of_month = gregorian_to_jalali(day)
    return f"{year:04d}/{month:02d}/{day_of_month:02d}"


def person(row):
    return " ".join((row.get(key) or "").strip() for key in ("first_name", "last_name")).strip() or "نامشخص"


def active(row):
    return row is not None and not row.get("is_deleted")


def effective_branch(*ids):
    candidates = {key for key in ids if key is not None}
    return next(iter(candidates)) if len(candidates) == 1 else None


def in_scope(scope, course, branch):
    return ((scope.branch is None or scope.branch == branch)
            and (scope.course is None or scope.course == course.get("id"))
            and (scope.teacher is None or scope.teacher == course.get("teacher_id")))


def witness(key, label, context="", day=None, amount=1, denominator=None, detail=""):
    return dict(id=key, label=label, context=context, date=jalali(day), amount=amount,
                denominator=denominator, detail=detail)


def card(key, title, unit, rows, *, note="", available=True):
    ordered = sorted(rows, key=lambda row: (row["date"], row["id"]), reverse=True)
    return dict(key=key, title=title, unit=unit, note=note, available=available, rows=ordered,
                row_count=len(ordered), total=sum(r["amount"] for r in ordered) if available else None,
                denominator=(sum(r["denominator"] or 0 for r in ordered) if unit == "percent" and available else None))


def _sum_payments(rows):
    paid = dict(teacher=0, institute=0)
    for tx in rows:
        amount = int(tx["amount"] or 0)
        wallet = tx["target_wallet"]
        if wallet in paid:
            paid[wallet] += amount
        elif wallet == "both":
            t, i = int(tx["share_teacher"] or 0), int(tx["share_institute"] or 0)
            if t + i != amount:
                t, i = amount // 2, amount - amount // 2
            paid["teacher"] += t
            paid["institute"] += i
    return paid


def _balance(enrollment, payment_rows, charges, net):
    """Same payable (not outstanding-period subtraction) as class_balance_fields."""
    from types import SimpleNamespace
    tuition, _ = get_enrollment_tuition_and_discount(SimpleNamespace(**enrollment))
    paid = _sum_payments(payment_rows)
    ledger = sum(paid.values())
    recorded = int(enrollment["total_paid"] or 0)
    paid["institute"] += max(0, recorded - ledger)
    if charges:
        teacher = max(0, sum(int(t["share_teacher"] or 0) for t in charges) - paid["teacher"] - net["teacher"])
        institute = max(0, sum(int(t["share_institute"] or 0) for t in charges) - paid["institute"] - net["institute"])
    else:
        teacher, institute = 0, 0
    contract = max(0, int(tuition or 0) - max(ledger, recorded) - sum(net.values()))
    payable = max(contract, teacher + institute)
    return payable, teacher, payable - teacher


def balance_rows(state, scope):
    courses, students, sessions = (state[key] for key in ("courses", "students", "session_logs"))
    payments, legacy_payments, charges = defaultdict(list), defaultdict(list), defaultdict(list)
    transfers = defaultdict(Counter)
    for tx in state["transactions"].values():
        if tx["is_deleted"] or tx["is_reversed"]:
            continue
        if tx["type"] in CASH_TYPES and (tx["amount"] or 0) > 0:
            if tx["enrollment_id"] is None:
                legacy_payments[tx["student_id"], tx["course_id"]].append(tx)
            else:
                payments[tx["enrollment_id"]].append(tx)
        if tx["type"] == "session_charge":
            session = sessions.get(tx["session_id"])
            if tx["session_id"] is not None and not active(session):
                continue
            course_id = session["course_id"] if session else tx["course_id"]
            if session is None and tx["enrollment_id"] is not None:
                enrollment = state["enrollments"].get(tx["enrollment_id"])
                if enrollment:
                    course_id = enrollment["course_id"]
            charges[tx["student_id"], course_id].append(tx)
    for allocation in state["class_credit_transfers"].values():
        if allocation["revoked_at"] is None and allocation["wallet"] in {"teacher", "institute"}:
            wallet, amount = allocation["wallet"], int(allocation["amount"] or 0)
            transfers[allocation["source_enrollment_id"]][wallet] -= amount
            transfers[allocation["destination_enrollment_id"]][wallet] += amount

    result = []
    for en in state["enrollments"].values():
        course, student = courses.get(en["course_id"]), students.get(en["student_id"])
        if not (active(en) and active(course) and active(student)):
            continue
        branch = effective_branch(en["branch_id"], course["branch_id"])
        if not in_scope(scope, course, branch):
            continue
        pair = (en["student_id"], en["course_id"])
        txs = payments[en["id"]] + legacy_payments[pair]
        bills = [bill for bill in charges[pair] if bill["enrollment_id"] in (None, en["id"])]
        if scope.branch is not None:
            # Never infer a foreign branch's transaction into this branch's balances.
            txs = [tx for tx in txs if tx["branch_id"] in (None, branch)]
            bills = [tx for tx in bills if tx["branch_id"] in (None, branch)]
        payable, teacher, institute = _balance(en, txs, bills, transfers[en["id"]])
        if payable:
            result.append(witness(en["id"], person(student), course["title"] or "کلاس بدون عنوان", amount=payable,
                                  detail=f"معلم: {teacher:,} · آموزشگاه: {institute:,} تومان"))
    return result


def _educational_cards(conn, state, scope, tab):
    counts, outstanding, unique = defaultdict(Counter), Counter(), defaultdict(set)
    for sid, student, status, billed, fixed in conn.exec_driver_sql("""SELECT session_id, student_id, status, is_billed,
            fixed_teacher_selected FROM attendances WHERE is_deleted = 0"""):
        if status in STATES:
            counts[sid][status] += 1
            if status in ("Present", "Late") and active(state["students"].get(student)):
                unique[sid].add(student)
        if billed == 0 and (status in ("Present", "Late") or fixed):
            outstanding[sid] += 1
    courses = state["courses"]
    sessions, rate, pending, registrations, undated = [], [], [], [], []
    course_witnesses = {}
    students_per_group = defaultdict(set)
    for session in state["session_logs"].values():
        course = courses.get(session["course_id"])
        if not (active(session) and active(course)) or session["status"] != "Finished":
            continue
        if not in_scope(scope, course, course["branch_id"]):
            continue
        day = parse_project_date(session["date"])
        teacher = person(state["teachers"].get(course["teacher_id"], {}))
        name = course["title"] or "کلاس بدون عنوان"
        context = f"{teacher} · جلسهٔ {session['session_code'] or session['id']}"
        if tab == "teacher" and course["teacher_id"] is None:
            continue
        penalty = int(session["absent_penalty_teacher"] or 0)
        if outstanding[session["id"]] or (penalty and not session["is_penalty_settled"]):
            pending.append(witness(session["id"], name, context, day,
                                   int(session["final_teacher_cost"] or 0) + penalty))
        if day is None:
            undated.append(witness(session["id"], name, context))
        if not scope.contains(day):
            continue
        sessions.append(witness(session["id"], name, context, day))
        course_witnesses[course["id"]] = witness(course["id"], name, teacher)
        group = course["id"] if tab == "class" else course["teacher_id"]
        students_per_group[group].update(unique[session["id"]])
        c = counts[session["id"]]
        rate.append(witness(session["id"], name, context, day, c["Present"] + c["Late"], sum(c.values()),
                            f"حاضر {c['Present']} · دیررس {c['Late']} · غایب {c['Absent']}"))
    current_note = "در زمان تهیه؛ فیلتر تاریخ اعمال نمی‌شود."
    if tab == "teacher":
        return [card("teacher_classes", "کلاس‌های دارای جلسه", "count", list(course_witnesses.values())),
                card("teacher_sessions", "جلسات بر اساس انتساب فعلی کلاس", "count", sessions),
                card("teacher_attendance", "نرخ حضور کلاس‌های معلمان", "percent", rate),
                card("teacher_pending", "طلب تسویه‌نشدهٔ فعلی", "toman", pending, note=current_note),
                card("teacher_undated", "جلسات با تاریخ نامشخص", "count", undated, note=current_note)]
    for en in state["enrollments"].values():
        course, student = courses.get(en["course_id"]), state["students"].get(en["student_id"])
        day = parse_project_date(en["register_date"])
        if (active(en) and active(course) and active(student) and scope.contains(day)
                and in_scope(scope, course, effective_branch(en["branch_id"], course["branch_id"]))):
            registrations.append(witness(en["id"], person(student), course["title"] or "کلاس بدون عنوان", day))
    # This counts distinct people across the selected scope, not a sum of each class's distinct count.
    student_ids = {student for group in students_per_group.values() for student in group}
    participants = [witness(key, person(state["students"][key])) for key in student_ids]
    return [card("class_count", "کلاس‌های دارای جلسه", "count", list(course_witnesses.values())),
            card("class_sessions", "جلسات برگزارشده", "count", sessions),
            card("class_attendance", "نرخ حضور ثبت‌شده", "percent", rate, note="حاضر و دیررس ÷ تمامی حضورهای معتبر"),
            card("class_registrations", "ثبت‌نام‌های معتبر در بازه", "count", registrations),
            card("class_students", "افراد یکتای دارای حضور", "count", participants),
            card("class_undated", "جلسات با تاریخ نامشخص", "count", undated, note=current_note)]


def _financial_cards(conn, state, scope, today):
    courses, sessions, enrollments = (state[key] for key in ("courses", "session_logs", "enrollments"))
    receipts, commitments, undated, uncertain, installments, refunds = [], [], [], [], [], []
    for tx in state["transactions"].values():
        if tx["is_deleted"] or tx["is_reversed"]:
            continue
        charge = tx["type"] == "session_charge"
        receipt = (tx["type"] in CASH_TYPES and tx["target_wallet"] in (None, "institute", "both") and (tx["amount"] or 0) > 0)
        if not (charge or receipt):
            continue
        session, enrollment = sessions.get(tx["session_id"]), enrollments.get(tx["enrollment_id"])
        if charge and tx["session_id"] is not None and not active(session):
            continue
        candidates = [c for c in (session and session["course_id"], enrollment and enrollment["course_id"], tx["course_id"]) if c is not None]
        course = courses.get(candidates[0], {}) if candidates else {}
        conflict = len(set(candidates)) > 1
        branch = effective_branch(tx["branch_id"], enrollment and enrollment["branch_id"], course.get("branch_id"))
        if not in_scope(scope, {} if conflict else course, None if conflict else branch):
            continue
        # Do not rewrite dates when the authoritative linked session has no usable date.
        day = parse_project_date(session["date"] if charge and session else tx["date"])
        key = tx["id"]
        amount = int((tx["share_institute"] if charge else tx["amount"]) or 0)
        detail = "سهم ثبت‌شدهٔ جلسه" if charge else "مبلغ معتبر فعلی رسید"
        if receipt and tx["original_receipt_amount"] is not None:
            detail += f" · مبلغ آغازین {tx['original_receipt_amount']:,} تومان"
        row = witness(key, f"{'سند تعهد' if charge else 'رسید'} {key}",
                      (course.get("title") or "بدون کلاس منتسب") if not conflict else "انتساب متعارض", day, amount, detail=detail)
        if branch is None or conflict:
            uncertain.append(row)
        elif day is None:
            undated.append(row)
        elif scope.contains(day):
            (commitments if charge else receipts).append(row)

    # Linked cash reversals are separate witnesses, never subtracted a second time from net receipts.
    for refund in conn.exec_driver_sql("""SELECT ref.id, ref.amount, original.id AS receipt_id, effective.date,
            effective.branch_id, effective.course_id, effective.enrollment_id
        FROM class_credit_refunds AS ref
        JOIN transactions AS original ON original.id = ref.receipt_id
        JOIN transactions AS effective ON effective.id = ref.refund_transaction_id
        WHERE effective.is_deleted = 0 AND effective.is_reversed = 0""").mappings():
        enrollment = enrollments.get(refund["enrollment_id"])
        explicit = refund["course_id"]
        implied = enrollment and enrollment["course_id"]
        course = courses.get(implied if implied is not None else explicit, {})
        branch = effective_branch(refund["branch_id"], enrollment and enrollment["branch_id"], course.get("branch_id"))
        conflict = explicit is not None and implied is not None and explicit != implied
        day = parse_project_date(refund["date"])
        if branch is not None and not conflict and scope.contains(day) and in_scope(scope, course, branch):
            refunds.append(witness(refund["id"], f"استرداد رسید {refund['receipt_id']}",
                                   course.get("title") or "بدون کلاس منتسب", day, refund["amount"]))

    for row in conn.exec_driver_sql("""SELECT id, enrollment_id, amount, due_date, is_paid, paid_amount
            FROM installments WHERE is_deleted = 0""").mappings():
        en = enrollments.get(row["enrollment_id"])
        course = courses.get(en["course_id"]) if active(en) else None
        if not active(course) or not active(state["students"].get(en["student_id"])):
            continue
        if not in_scope(scope, course, effective_branch(en["branch_id"], course["branch_id"])):
            continue
        day = parse_project_date(row["due_date"])
        amount = max(0, (row["amount"] or 0) - (row["paid_amount"] or 0))
        if day and day < today and not row["is_paid"] and amount:
            installments.append(witness(row["id"], person(state["students"].get(en["student_id"], {})),
                                        course["title"] or "کلاس بدون عنوان", day, amount))
    current = balance_rows(state, scope)
    current_note = "در زمان تهیه؛ فیلتر تاریخ اعمال نمی‌شود."
    if scope.end == today:
        historical = current
        history_note = "امروز هنوز پایان نیافته؛ عدد تا زمان تهیهٔ گزارش است."
    else:
        cutoff = datetime.combine(scope.end + timedelta(days=1), time.min, TEHRAN).astimezone(timezone.utc)
        since, historic_state = closing_state(conn, cutoff.isoformat(timespec="milliseconds").replace("+00:00", "Z"))
        historical = balance_rows(historic_state, scope) if historic_state is not None else None
        start_label = jalali(datetime.fromisoformat(since.replace("Z", "+00:00")).astimezone(TEHRAN).date()) if since else "نامشخص"
        history_note = (f"پایان روز {jalali(scope.end)} به وقت تهران" if historical is not None else
                        f"سابقهٔ قابل اتکا از {start_label} شروع می‌شود؛ برای پایان این بازه عدد معتبر نداریم.")
    return [card("receipts", "دریافت معتبر آموزشگاه", "toman", receipts),
            card("commitments", "تعهد ثبت‌شدهٔ آموزشگاه", "toman", commitments),
            card("refunds", "استردادهای ثبت‌شده در بازه", "toman", refunds,
                 note="ردیف‌های استردادِ دارای پیوند به رسید؛ دوباره از دریافت معتبر کسر نشود."),
            card("current_debt", "ماندهٔ قابل پرداخت فعلی", "toman", current, note=current_note),
            card("closing_debt", "ماندهٔ قابل پرداخت پایان بازه", "toman", historical or [],
                 note=history_note, available=historical is not None),
            card("overdue", "ماندهٔ اقساط سررسیدگذشته", "toman", installments, note=current_note + " با بدهی جمع نشود."),
            card("undated_money", "سندهای مالی با تاریخ نامشخص", "toman", undated, note="خارج از جمع بازه؛ ترکیب رسید و تعهد."),
            card("unassigned_money", "سندهای مالی با شعبهٔ نامشخص/متعارض", "toman", uncertain,
                 note="خارج از جمع شعبه‌ها و بازه؛ فقط برای مدیر کل بدون فیلتر شعبه.")]


def report_cards(conn, scope, tab, today):
    state = current_state(conn)
    if tab == "finance":
        return _financial_cards(conn, state, scope, today)
    return _educational_cards(conn, state, scope, tab)
