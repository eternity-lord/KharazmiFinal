"""FIN-10: traceable class-only credit authorization and undo."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from test_finance_cross_view_scenarios import api as api_fixture
from test_finance_cross_view_scenarios import ledger_views, pay, request, submit

from models import Branch, ClassCreditTransfer, Course, Enrollment, Student, Transaction, User
from services import class_credit, payments

api = api_fixture
ENDPOINT = "/finance/class-credit-transfers"


def prepare(api):
    submit(api, "1405/06/10")
    pay(api, 101, "1405/06/11", teacher=550_000, institute=100_000)
    with Session(api.engine) as db:
        db.add(Course(id=2, code="W10002", title="Second", teacher_id=1, branch_id=1,
                      teacher_session_price=350_000))
        db.flush()
        en = Enrollment(student_id=101, course_id=2, branch_id=1, total_tuition=0, register_date="1405/06/01")
        db.add(en)
        db.commit()
        destination = en.id
        cash = db.query(Transaction).filter_by(student_id=101, type="deposit", target_wallet="teacher").one().id
    request(api, "POST", "/attendance/submit_session", json={"course_id": 2, "date": "1405/06/12",
            "items": [{"student_id": 101, "status": "Present", "excused": False}]})
    return {"receipt_id": cash, "destination_enrollment_id": destination, "amount": 200_000,
            "reason": "رضایت برای تخصیص اعتبار به کلاس دوم", "operation_key": "fin-10-idempotency"}


def snapshot(api):
    with Session(api.engine) as db:
        st = db.get(Student, 101)
        tx = db.query(Transaction).order_by(Transaction.id).all()
        return ((st.wallet_teacher, st.wallet_institute, st.wallet_balance),
                [(row.id, row.enrollment_id, row.amount, row.is_deleted, row.is_reversed) for row in tx])


def test_credit_move_requires_approval_is_not_cash_and_can_be_revoked(api):
    data = prepare(api)
    old_id = api.enrollments[101]
    before = snapshot(api)
    candidates = request(api, "GET", ENDPOINT, params={"source_enrollment_id": old_id})
    offer, = candidates["offers"]
    assert (offer["wallet"], offer["max_amount"], offer["destination_enrollment_id"]) == (
        "teacher", 200_000, data["destination_enrollment_id"],
    )
    request(api, "POST", ENDPOINT, json={**data, "amount": 200_001}, status=409)
    moved = request(api, "POST", ENDPOINT, json=data)
    assert moved == request(api, "POST", ENDPOINT, json=data)
    request(api, "POST", ENDPOINT, json={**data, "amount": 1}, status=409)
    request(api, "POST", ENDPOINT, json={**data, "amount": 1, "operation_key": "fin-10-another-key"}, status=409)
    profile, source = ledger_views(api, 101)
    invoice = request(api, "GET", f"/finance/invoice/{data['destination_enrollment_id']}")
    assert (invoice["payable_balance"], invoice["total_paid"]) == (250_000, 0)
    assert invoice["credit_received"] == {"teacher": 200_000, "institute": 0}
    assert (profile["total_debt"], source["credit_balance"], moved["source_enrollment_id"]) == (250_000, 0, old_id)
    assert snapshot(api) == before
    receipt = data["receipt_id"]
    request(api, "POST", f"/finance/transaction/{receipt}/refund", status=409)
    request(api, "DELETE", f"/admin/transactions/{receipt}", status=409)
    request(api, "PUT", f"/admin/transactions/{receipt}", json={"date": "1405/06/11", "amount": 10, "description": "edit"}, status=409)
    assert snapshot(api) == before
    revoked = request(api, "POST", f"{ENDPOINT}/{moved['id']}/revoke", json={"reason": "انصراف از تخصیص"})
    assert revoked["revoked_by"] == moved["approved_by"]
    assert request(api, "POST", f"{ENDPOINT}/{moved['id']}/revoke", json={"reason": "انصراف از تخصیص"}) == revoked
    assert request(api, "GET", f"/finance/invoice/{data['destination_enrollment_id']}")["payable_balance"] == 450_000
    assert snapshot(api) == before
    request(api, "POST", f"/finance/transaction/{receipt}/refund", status=409)


@pytest.mark.parametrize("mismatch,code", [("teacher", 409), ("student", 409), ("branch", 403), ("contract", 409)])
def test_transfer_cannot_cross_ownership_or_mix_legacy_contract(api, mismatch, code):
    data = prepare(api)
    with Session(api.engine) as db:
        en = db.get(Enrollment, data["destination_enrollment_id"])
        if mismatch == "teacher":
            en.course.teacher_id = None
        elif mismatch == "student":
            en.student_id = 102
        elif mismatch == "branch":
            db.add(Branch(id=2, name="شعبه دوم"))
            db.flush()
            en.branch_id = 2
        else:
            en.total_tuition = 500_000
        db.commit()
    request(api, "POST", ENDPOINT, json=data, status=code)
    with Session(api.engine) as db:
        assert db.query(ClassCreditTransfer).count() == 0


def test_refund_and_allocation_cannot_both_commit(api, tmp_path):
    data = prepare(api)
    path = tmp_path / "race.db"
    with api.engine.connect() as conn:
        import sqlite3

        with sqlite3.connect(path) as target:
            conn.connection.driver_connection.backup(target)
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 10})
    sync = Barrier(2)

    def run(which):
        with Session(engine) as db:
            user = db.query(User).filter_by(sub_role="admin").first()
            sync.wait(timeout=5)
            try:
                if which == "transfer":
                    class_credit.transfer(db, user, class_credit.TransferRequest(**data))
                else:
                    payments.refund_transaction(data["receipt_id"], db, "Bearer wallet-admin-token", "admin")
                return 200
            except HTTPException as exc:
                return exc.status_code

    try:
        with ThreadPoolExecutor() as pool:
            assert sorted(pool.map(run, ("transfer", "refund"))) == [200, 409]
        with Session(engine) as db:
            receipt = db.get(Transaction, data["receipt_id"])
            assert not receipt.is_reversed
            assert db.query(ClassCreditTransfer).count() == 1
    finally:
        engine.dispose()


def test_transfer_survives_receipt_history_and_only_class_coverage_changes(api):
    data = prepare(api)
    origin_id = api.enrollments[101]
    request(api, "DELETE", f"/enrollments/{origin_id}")
    archived = request(api, "GET", "/admin/students/101/full_profile")["archived_class_credits"]
    assert [(row["enrollment_id"], row["teacher"], row["institute"]) for row in archived] == [(origin_id, 200_000, 0)]
    moved = request(api, "POST", ENDPOINT, json=data)
    source = request(api, "GET", "/classes/1/full_report")["info"]["collections"]
    target = request(api, "GET", "/classes/2/full_report")["info"]["collections"]
    assert (source["received"], source["applied_to_sessions"], source["unused_credit"], source["credit_transferred_out"]) == (
        650_000, 450_000, 0, 200_000,
    )
    assert (target["received"], target["credit_applied_from_other_classes"]) == (0, 200_000)
    with Session(api.engine) as db:
        from services.class_credit import protect_course_teacher

        for course_id in (1, 2):
            with pytest.raises(HTTPException) as exc:
                protect_course_teacher(db, course_id)
            assert exc.value.status_code == 409
    request(api, "POST", f"{ENDPOINT}/{moved['id']}/revoke", json={"reason": "لغو تصمیم ادمین"})


def test_student_cannot_list_or_approve_credit(api):
    from datetime import datetime

    from dependencies import ensure_student_shadow_users
    from models import UserSession

    data = prepare(api)
    with Session(api.engine) as db:
        student = db.get(Student, 101)
        ensure_student_shadow_users(db, student)
        db.add(UserSession(token="finance-student-test", user_id=student.user_id,
                           sub_role="student", created_at=datetime.now()))
        db.commit()
    h = {"Authorization": "Bearer finance-student-test"}
    request(api, "GET", ENDPOINT, params={"source_enrollment_id": api.enrollments[101]}, headers=h, status=403)
    request(api, "POST", ENDPOINT, json=data, headers=h, status=403)
