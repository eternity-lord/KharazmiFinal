"""Financial lifecycle checks through the production routers with synthetic data only."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from test_wallet_finance_audit import make_engine, seed_world

from dependencies import ensure_student_shadow_users, get_db
from models import Attendance, Course, Enrollment, InstituteShare, SessionLog, Student, Transaction, UserSession
from routers import admin, attendance, classes, finance, reports, students, teachers
from today_summary import gregorian_to_jalali


@pytest.fixture
def api():
    engine = make_engine(poolclass=StaticPool)
    with Session(engine) as db:
        world = seed_world(db)
        world.course.teacher_session_price = 350_000
        world.enrollment.total_tuition = 0
        world.enrollment.register_date = "1405/06/01"
        tariff = db.query(InstituteShare).one()
        tariff.count_1 = 100_000
        tariff.count_2 = 200_000
        db.add(Student(id=102, student_code=100102, first_name="Test", last_name="Two",
                       national_code="test-102", student_mobile="09121110102", branch_id=1,
                       wallet_teacher=0, wallet_institute=0, wallet_balance=0))
        db.flush()
        second = Enrollment(student_id=102, course_id=1, branch_id=1, total_tuition=0,
                            total_paid=0, register_date="1405/06/01")
        db.add(second)
        db.commit()
        enrollments = {101: world.enrollment.id, 102: second.id}

    app = FastAPI()
    for module in (admin, attendance, classes, finance, reports, students, teachers):
        app.include_router(module.router)

    def memory_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = memory_db
    with TestClient(app, headers={"Authorization": "Bearer wallet-admin-token"}) as client:
        yield SimpleNamespace(client=client, engine=engine, enrollments=enrollments)
    engine.dispose()


def request(api, method, path, *, status=200, **kwargs):
    response = api.client.request(method, path, **kwargs)
    assert response.status_code == status, (path, response.text)
    return response.json()


def session_payload(day, statuses=("Present", "Present")):
    return {"course_id": 1, "date": day,
            "items": [{"student_id": sid, "status": state, "excused": state == "Absent"} for sid, state in zip((101, 102), statuses, strict=True)]}


def submit(api, day, statuses=("Present", "Present"), **kwargs):
    return request(api, "POST", "/attendance/submit_session", json=session_payload(day, statuses), **kwargs)


def pay(api, student_id, day, *, key=None, teacher=350_000, institute=100_000):
    payload = {"student_id": student_id, "amount": teacher + institute, "amount_teacher": teacher,
               "amount_institute": institute, "target_wallet": "both", "date": day,
               "enrollment_id": api.enrollments[student_id], "payment_method": "نقدی", "description": "synthetic",
               "idempotency_key": key}
    return request(api, "POST", "/finance/pay", json=payload)


def ledger_views(api, sid):
    profile = request(api, "GET", f"/admin/students/{sid}/full_profile")
    detail = request(api, "GET", f"/students/{sid}/enrollments/{api.enrollments[sid]}/finance")
    roster = request(api, "GET", "/classes/1/students_full")["students"]
    row = next(r for r in roster if r["student_id"] == sid)
    assert row["present_count"] == detail["sessions_present"]
    assert row["debt_teacher"] == detail["debt_teacher"]
    assert row["debt_institute"] == detail["debt_institute"]
    return profile, detail


def assert_student(api, sid, *, present, paid, unpaid, debt):
    profile, detail = ledger_views(api, sid)
    assert (detail["sessions_present"], detail["sessions_paid"], detail["sessions_unpaid"]) == (present, paid, unpaid)
    assert profile["total_debt"] == debt == detail["debt_teacher"] + detail["debt_institute"]
    return profile, detail


def report(api):
    return request(api, "GET", "/classes/1/full_report")


@pytest.mark.parametrize("third_mode,third_fee", [("manual", 450_000), ("live-fixed", 550_000)])
def test_two_students_different_payments_and_one_missing_charge(api, third_mode, third_fee):
    for day in ("1405/06/10", "1405/06/11"):
        submit(api, day)
        pay(api, 102, day)
    if third_mode == "manual":
        third = submit(api, "1405/06/12")
    else:
        with Session(api.engine) as db:
            db.get(Course, 1).teacher_session_total = 900_000
            db.commit()
        live = request(api, "POST", "/attendance/1/start_live")["live_session_id"]
        roster = {"items": {str(sid): {"status": "Present"} for sid in (101, 102)}}
        request(api, "POST", f"/attendance/{live}/live_status", json=roster)
        third = request(api, "POST", f"/attendance/{live}/end_live", json=roster)
    assert_student(api, 101, present=3, paid=0, unpaid=3, debt=900_000 + third_fee)
    assert_student(api, 102, present=3, paid=2, unpaid=1, debt=third_fee)
    before = report(api)
    with Session(api.engine) as db:
        charges = db.query(Transaction).filter_by(session_id=third["session_id"], type="session_charge").order_by(Transaction.student_id).all()
        assert [(row.student_id, row.amount) for row in charges] == [(101, -third_fee), (102, -third_fee)]
        charge_id = charges[0].id
    request(api, "DELETE", f"/admin/transactions/{charge_id}")
    assert_student(api, 101, present=3, paid=0, unpaid=2, debt=900_000)
    assert_student(api, 102, present=3, paid=2, unpaid=1, debt=third_fee)
    after = report(api)
    assert before["sessions"] == after["sessions"]  # History uses the original assessment, not current active charges.
    assert before["info"]["total_revenue"] == after["info"]["total_revenue"] == 900_000


@pytest.mark.parametrize("tuition", [0, 600_000], ids=["session-only", "contract"])
def test_late_enrollment_leaves_past_attendance_and_charges_untouched(api, tuition):
    for day in ("1405/06/10", "1405/06/11", "1405/06/12"):
        submit(api, day)
    pay(api, 102, "1405/06/13")
    before = report(api)
    old_students = [ledger_views(api, sid) for sid in (101, 102)]
    with Session(api.engine) as db:
        db.add(Student(id=103, student_code=100103, first_name="Test", last_name="Three",
                       national_code="test-103", student_mobile="09121110103", branch_id=1,
                       wallet_teacher=0, wallet_institute=0, wallet_balance=0))
        db.commit()
    joined = request(api, "POST", "/enrollments/add", json={"student_id": 103, "course_id": 1,
                     "register_date": "1405/06/13", "shift": "عصر", "total_tuition": tuition,
                     "without_base_tuition": tuition == 0, "paid_amount": 0, "payment_method": "-", "receiver": "-"})
    api.enrollments[103] = joined["enrollment_id"]
    with Session(api.engine) as db:
        assert db.query(SessionLog).count() == 3
        assert db.query(Attendance).count() == 6
        assert db.query(Transaction).filter_by(type="session_charge").count() == 6
        assert db.query(Transaction).filter_by(student_id=103).count() == 0
    after = report(api)
    assert before["sessions"] == after["sessions"]
    assert before["info"]["total_revenue"] == after["info"]["total_revenue"] == 450_000
    assert after["info"]["debt_to_institute"] == before["info"]["debt_to_institute"] + tuition
    assert [ledger_views(api, sid) for sid in (101, 102)] == old_students
    profile, detail = ledger_views(api, 103)
    assert profile["total_debt"] == tuition
    assert (detail["sessions_held"], detail["sessions_present"], detail["sessions_absent"]) == (3, 0, 0)
    assert detail["sessions_unpaid"] == (None if tuition else 0)
    history = request(api, "POST", "/attendance/student_history", json={"student_id": 103, "course_id": 1})
    assert [entry["status"] for entry in history["attendance_history"]] == ["پیش از عضویت"] * 3
    assert all(entry["student_charge"] is None for entry in history["attendance_history"])
    assert [entry["session_cost"] for entry in history["attendance_history"]] == [450_000] * 3


def test_duplicate_correct_and_delete_never_double_charge(api):
    day = "1405/06/10"
    saved = submit(api, day)
    submit(api, day, status=409)
    assert_student(api, 101, present=1, paid=0, unpaid=1, debt=450_000)
    url = f"/attendance/session/{saved['session_code']}"
    request(api, "PUT", url, json=session_payload(day, ("Late", "Absent")))
    request(api, "PUT", url, json=session_payload(day, ("Late", "Absent")))
    with Session(api.engine) as db:
        assert db.query(Transaction).filter_by(session_id=saved["session_id"], type="session_charge", is_deleted=False, is_reversed=False).count() == 1
    assert_student(api, 102, present=0, paid=0, unpaid=0, debt=0)
    request(api, "DELETE", url)
    assert_student(api, 101, present=0, paid=0, unpaid=0, debt=0)
    assert report(api)["info"]["session_count"] == 0


def test_partial_split_replay_refund_then_cashflow_agrees(api):
    submit(api, "1405/06/10")
    for _ in range(2):
        pay(api, 101, "1405/06/11", key="synthetic-partial-replay", teacher=100_000, institute=50_000)
    assert_student(api, 101, present=1, paid=0, unpaid=1, debt=300_000)
    assert report(api)["info"]["total_revenue"] == 150_000
    with Session(api.engine) as db:
        receipts = db.query(Transaction).filter_by(student_id=101, type="deposit").all()
        assert len(receipts) == 2
        teacher = next(tx.id for tx in receipts if tx.target_wallet == "teacher")
    request(api, "POST", f"/finance/transaction/{teacher}/refund")
    _, detail = assert_student(api, 101, present=1, paid=0, unpaid=1, debt=400_000)
    assert (detail["debt_teacher"], detail["debt_institute"]) == (350_000, 50_000)
    assert report(api)["info"]["total_revenue"] == 50_000


def test_class_finance_total_should_agree_with_nonzero_session_debt(api):
    submit(api, "1405/06/10")
    profile, detail = assert_student(api, 101, present=1, paid=0, unpaid=1, debt=450_000)
    assert detail["debt"] == 0  # legacy contract field
    assert detail["payable_balance"] == profile["total_debt"]


def test_legacy_qr_redirects_posted_session_to_official_correction(api, monkeypatch):
    today = datetime.utcnow().date()
    date = "{:04d}/{:02d}/{:02d}".format(*gregorian_to_jalali(today))
    saved = submit(api, date, ("Absent", "Present"))
    with Session(api.engine) as db:
        student = db.get(Student, 101)
        ensure_student_shadow_users(db, student)
        db.add(UserSession(token="synthetic-student-token", user_id=student.user_id, sub_role="student", created_at=datetime.now()))
        db.commit()
    monkeypatch.setattr(attendance, "_QR_CHECKIN_ATTEMPTS", {})
    before = ledger_views(api, 101)
    response = request(api, "POST", "/attendance/qr_check-in", status=409, headers={"Authorization": "Bearer synthetic-student-token"},
            json={"session_code": saved["session_code"], "token": "fixture", "salt": "fixture", "expires_at": 0})
    assert "اصلاح حضور" in response["detail"]
    assert ledger_views(api, 101) == before
    with Session(api.engine) as db:
        assert db.query(Transaction).filter_by(student_id=101, session_id=saved["session_id"],
                                               type="session_charge", is_deleted=False, is_reversed=False).count() == 0


@pytest.mark.parametrize("teacher_prepaid,institute_prepaid,shares", [
    (True, False, (0, 100_000)), (False, True, (350_000, 0)), (True, True, (0, 0)),
])
def test_prepayment_flags_suppress_only_the_matching_share(api, teacher_prepaid, institute_prepaid, shares):
    with Session(api.engine) as db:
        course = db.get(Course, 1)
        course.rule_prepay_teacher = teacher_prepaid
        course.rule_prepay_institute = institute_prepaid
        db.commit()
    saved = submit(api, "1405/06/10")
    assert saved["details"]["total_session_cost"] == 2 * sum(shares)
    for sid in (101, 102):
        profile, detail = ledger_views(api, sid)
        assert detail["sessions_present"] == 1
        assert profile["total_debt"] == sum(shares)
        assert (detail["debt_teacher"], detail["debt_institute"]) == shares
    assert report(api)["info"]["total_revenue"] == 0


def test_teacher_settlement_reversal_does_not_alter_student_debt(api):
    saved = submit(api, "1405/06/10")
    initial = ledger_views(api, 101)
    base = "/teachers/1"
    pending = f"{base}/pending_settlement"
    assert request(api, "GET", pending)["total_amount"] == 700_000
    payload = {"session_ids": [saved["session_id"]]}
    settled = request(api, "POST", f"{base}/settle", json=payload)
    assert settled["total_amount"] == 700_000
    request(api, "POST", f"{base}/settle", json=payload, status=400)
    assert request(api, "GET", pending)["total_amount"] == 0
    reversal = request(api, "POST", f"{base}/settlements/{settled['settlement_id']}/reverse",
                       params={"reason": "synthetic reconciliation"})
    assert reversal["session_ids"] == [saved["session_id"]]
    assert request(api, "GET", pending)["total_amount"] == 700_000
    assert ledger_views(api, 101) == initial
    assert report(api)["info"]["total_revenue"] == 0


def test_reversed_settlement_should_not_double_count_teacher_earnings(api):
    saved = submit(api, "1405/06/10")
    initial = ledger_views(api, 101)
    initial_revenue = report(api)["info"]["total_revenue"]
    base = "/teachers/1"
    payload = {"session_ids": [saved["session_id"]]}

    def assert_totals(open_amount, settled_amount):
        pending = request(api, "GET", f"{base}/pending_settlement")
        summary = next(s for s in request(api, "GET", "/finance/reports/teacher_settlements_summary")
                       if s["teacher_id"] == 1)
        earned = open_amount + settled_amount
        assert (pending["total_amount"], pending["settled_total_amount"], pending["earned_total_amount"]) == (
            open_amount, settled_amount, earned,
        )
        assert (summary["pending_total_amount"], summary["settled_total_amount"], summary["earned_total_amount"]) == (
            open_amount, settled_amount, earned,
        )
        # Readable by the app in both versions; the student account must not be touched by teacher settlement.
        assert ledger_views(api, 101) == initial
        assert report(api)["info"]["total_revenue"] == initial_revenue

    assert_totals(700_000, 0)
    first = request(api, "POST", f"{base}/settle", json=payload)
    assert_totals(0, 700_000)
    request(api, "POST", f"{base}/settlements/{first['settlement_id']}/reverse",
            params={"reason": "synthetic reconciliation"})
    assert_totals(700_000, 0)
    second = request(api, "POST", f"{base}/settle", json=payload)
    assert_totals(0, 700_000)
    history = request(api, "GET", f"{base}/settlement_history")
    assert [(s["settlement_id"], s["is_reversed"]) for s in history] == [
        (second["settlement_id"], False), (first["settlement_id"], True),
    ]


@pytest.mark.parametrize("edition", ["خوارزمی اصلی", "خوارزمی دیزاین جدید"])
def test_teacher_settlement_app_contract(edition):
    root = (Path(__file__).resolve().parents[3] / edition / "KharazmiAdmin/app/src/main/java"
            / "com/example/kharazmiadmin")
    api_source = (root / "ProfileApi.kt").read_text(encoding="utf-8")
    models_source = (root / "AppModels.kt").read_text(encoding="utf-8")
    screen = (root / "TeacherProfileActivity.kt").read_text(encoding="utf-8")
    assert '@GET("teachers/{id}/pending_settlement")' in api_source
    assert '@GET("teachers/{id}/settlement_history")' in api_source
    pending_model = models_source.split("data class TeacherPendingSettlementResponse(", 1)[1].split(")", 1)[0]
    assert "val total_amount: Long" in pending_model
    assert "settled_total_amount" not in pending_model and "earned_total_amount" not in pending_model
    assert "data.total_amount" in screen and 'if (item.is_reversed) "برگشت‌خورده"' in screen


def test_personal_attendance_history_distinguishes_status_from_posted_charge(api):
    submit(api, "1405/06/10")
    submit(api, "1405/06/11", ("Late", "Present"))
    submit(api, "1405/06/12", ("Absent", "Present"))
    missing = submit(api, "1405/06/13")
    with Session(api.engine) as db:
        db.query(Attendance).filter_by(session_id=missing["session_id"], student_id=101).one().is_deleted = True
        db.commit()
    before = ledger_views(api, 101)
    rows = request(api, "POST", "/attendance/student_history", json={"student_id": 101, "course_id": 1})["attendance_history"]
    assert [(row["status"], row["student_charge"]) for row in rows] == [
        ("حاضر", 450_000), ("تاخیر", 450_000), ("غایب موجه", None),
        # Inconsistent legacy data: no presence, but a real posted charge.
        ("ثبت نشده", 450_000),
    ]
    assert ledger_views(api, 101) == before


def test_invoice_class_roster_exposes_payable_debt_only_for_its_active_enrollments(api):
    submit(api, "1405/06/10", ("Present", "Absent"))
    with Session(api.engine) as db:
        # An older contract can exceed its session debt, but a much larger
        # balance for the same student in another class must not affect rank.
        db.get(Enrollment, api.enrollments[102]).total_tuition = 200_000
        db.add(Course(id=2, code="W10002", title="Other class", teacher_id=1, branch_id=1))
        db.flush()
        db.add(Enrollment(student_id=102, course_id=2, branch_id=1, total_tuition=9_000_000, total_paid=0))
        db.commit()
    roster = request(api, "GET", "/classes/1/students_full")
    assert roster["course_info"]["id"] == 1
    rows = sorted(roster["students"], key=lambda row: -row["payable_balance"])
    assert [(row["student_id"], row["payable_balance"]) for row in rows] == [(101, 450_000), (102, 200_000)]
    assert [(row["payable_teacher"], row["payable_institute"]) for row in rows] == [(350_000, 100_000), (0, 200_000)]
    for row in rows:
        status = request(api, "GET", "/finance/student_class_status", params={"student_id": row["student_id"], "course_id": 1})
        assert (status["course_id"], status["enrollment_id"], status["payable_balance"]) == (1, row["enrollment_id"], row["payable_balance"])
        assert (status["payable_teacher"], status["payable_institute"]) == (row["payable_teacher"], row["payable_institute"])
    request(api, "DELETE", f"/enrollments/{api.enrollments[102]}")
    assert [r["student_id"] for r in request(api, "GET", "/classes/1/students_full")["students"]] == [101]
