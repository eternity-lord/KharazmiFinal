"""Partial refunds keep session consumption and the face value of receipts intact."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session
from test_class_credit_transfer import ENDPOINT as OPTIONS
from test_class_credit_transfer import prepare, snapshot
from test_finance_cross_view_scenarios import api as api_fixture
from test_finance_cross_view_scenarios import pay, request, submit

from models import ActivityLog, Branch, ClassCreditRefund, Course, Enrollment, Student, Transaction, User
from services import class_credit, credit_refunds, payments

api = api_fixture
ENDPOINT = "/finance/class-credit-refunds"


def mixed(api, status="Present"):
    with Session(api.engine) as db:
        db.get(Course, 1).teacher_session_price = 100_000
        db.commit()
    if status:
        submit(api, "1405/06/10", (status, "Present"))
    pay(api, 101, "1405/06/11", key="original-payment", teacher=150_000)
    with Session(api.engine) as db:
        receipt = db.query(Transaction).filter_by(student_id=101, type="deposit", target_wallet="teacher").one().id
    return {"receipt_id": receipt, "amount": 50_000, "reason": "بازگشت مازاد", "operation_key": "partial-refund-one"}


def options(api):
    return request(api, "GET", OPTIONS, params={"source_enrollment_id": api.enrollments[101]})


@pytest.mark.parametrize("attendance", ["Present", "Late"])
@pytest.mark.parametrize("archived", [False, True])
def test_mixed_receipt_refunds_only_the_unused_share(api, attendance, archived):
    data = mixed(api, attendance)
    enrollment = api.enrollments[101]
    receipt = data["receipt_id"]
    if archived:
        request(api, "DELETE", f"/enrollments/{enrollment}")
    before = snapshot(api)
    request(api, "POST", f"/finance/transaction/{receipt}/refund", status=409)
    offer, = options(api)["refund_offers"]
    assert (offer["receipt_id"], offer["max_amount"]) == (receipt, 50_000)
    request(api, "POST", ENDPOINT, json={**data, "amount": 50_001}, status=409)
    assert snapshot(api) == before
    a = request(api, "POST", ENDPOINT, json={**data, "amount": 20_000})
    assert a == request(api, "POST", ENDPOINT, json={**data, "amount": 20_000})
    request(api, "POST", ENDPOINT, json=data, status=409)
    assert options(api)["refund_offers"][0]["max_amount"] == 30_000
    b = request(api, "POST", ENDPOINT, json={**data, "amount": 30_000, "operation_key": "partial-refund-two"})
    assert b["remaining_amount"] == 100_000
    assert options(api)["refund_offers"] == []
    assert [r["amount"] for r in options(api)["refunds"]] == [30_000, 20_000]
    request(api, "POST", f"/finance/transaction/{receipt}/refund", status=409)
    for doc in (receipt, a["refund_transaction_id"], b["refund_transaction_id"]):
        request(api, "DELETE", f"/admin/transactions/{doc}", status=409)
        request(api, "PUT", f"/admin/transactions/{doc}", json={"date": "1405/06/11", "amount": 100, "description": "edit"}, status=409)
    with Session(api.engine) as db:
        cash = db.get(Transaction, receipt)
        st = db.get(Student, 101)
        assert (cash.amount, cash.original_receipt_amount, cash.is_reversed) == (100_000, 150_000, False)
        assert (st.wallet_teacher, st.wallet_institute, st.wallet_balance) == tuple(
            value - (0 if idx == 1 else 50_000) for idx, value in enumerate(before[0])
        )
        assert db.get(Enrollment, enrollment).total_paid == 200_000
        assert db.query(ActivityLog).filter_by(action="class_credit_refund").count() == 2
        assert db.get(Transaction, a["refund_transaction_id"]).amount == -20_000
    printed = request(api, "GET", f"/finance/receipt/{receipt}")
    assert (printed["amount"], printed["remaining_receipt_amount"]) == (150_000, 100_000)
    history = request(api, "GET", "/finance/student/101/transactions")
    journal = request(api, "GET", "/admin/transactions/list")
    for rows in (history, journal):
        by_id = {r["id"]: r for r in rows}
        assert sum(by_id[doc]["amount"] for doc in (receipt, a["refund_transaction_id"], b["refund_transaction_id"])) == 100_000
    if archived:
        archived_rows = request(api, "GET", "/admin/students/101/full_profile")["archived_class_credits"]
        assert [(r["enrollment_id"], r["teacher"], r["institute"]) for r in archived_rows] == [(enrollment, 0, 0)]
    collections = request(api, "GET", "/classes/1/full_report")["info"]["collections"]
    assert (collections["received"], collections["refunded"], collections["applied_to_sessions"], collections["unused_credit"]) == (250_000, 50_000, 200_000, 0)
    rev = request(api, "GET", "/finance/reports/revenue_summary")["totals"]
    assert (rev["total_revenue"], rev["refund_total_amount"]) == (200_000, 50_000)
    if not archived:
        assert pay(api, 101, "1405/06/11", key="original-payment", teacher=150_000)["duplicate"]
        invoice = request(api, "GET", f"/finance/invoice/{enrollment}")
        assert invoice["payable_balance"] == 0


def test_exhausted_receipt_is_still_printable_and_refund_retries(api):
    data = {**mixed(api, None), "amount": 150_000}
    result = request(api, "POST", ENDPOINT, json=data)
    assert result["remaining_amount"] == 0
    assert request(api, "POST", ENDPOINT, json=data) == result
    request(api, "POST", ENDPOINT, json={**data, "amount": 1, "operation_key": "new-refund-key"}, status=409)
    receipt = request(api, "GET", f"/finance/receipt/{data['receipt_id']}")
    assert (receipt["amount"], receipt["remaining_receipt_amount"]) == (150_000, 0)


@pytest.mark.parametrize("kind", ["branch", "contract", "no_enrollment", "ambiguous_wallet", "wallet_shortfall"])
def test_unverified_cash_cannot_be_refunded(api, kind):
    data = mixed(api)
    with Session(api.engine) as db:
        tx = db.get(Transaction, data["receipt_id"])
        if kind == "branch":
            db.add(Branch(id=2, name="Branch 2"))
            db.flush()
            tx.branch_id = 2
        elif kind == "contract":
            db.get(Enrollment, tx.enrollment_id).total_tuition = 500_000
        elif kind == "no_enrollment":
            tx.enrollment_id = None
        elif kind == "ambiguous_wallet":
            tx.target_wallet = "both"
        else:
            db.get(Student, 101).wallet_teacher = 0
        db.commit()
    request(api, "POST", ENDPOINT, json=data, status={"branch": 403, "no_enrollment": 404}.get(kind, 409))
    assert options(api)["refund_offers"] == []


@pytest.mark.parametrize("other", ["transfer", "full", "same"])
def test_refund_is_serialized_with_other_receipt_writers(api, tmp_path, other):
    import sqlite3

    from sqlalchemy import create_engine

    move = prepare(api)
    # The destination has a debt, but previously deposited unassigned cash
    # means the student's global wallet can fund a refund from the source.
    with Session(api.engine) as db:
        st = db.get(Student, 101)
        st.wallet_teacher += 350_000
        st.sync_wallet_balance()
        db.commit()
    data = {key: value for key, value in move.items() if key != "destination_enrollment_id"}
    path = tmp_path / "refund-race.db"
    with api.engine.connect() as conn, sqlite3.connect(path) as target:
        conn.connection.driver_connection.backup(target)
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 10})
    sync = Barrier(2)

    def run(which):
        with Session(engine) as db:
            user = db.query(User).filter_by(sub_role="admin").first()
            sync.wait(timeout=5)
            try:
                if which == "transfer":
                    class_credit.transfer(db, user, class_credit.TransferRequest(**move))
                elif which == "full":
                    payments.refund_transaction(data["receipt_id"], db, "Bearer wallet-admin-token", "admin")
                else:
                    credit_refunds.refund(db, user, credit_refunds.CreditRefundRequest(**data))
                return 200
            except HTTPException as exc:
                return exc.status_code

    try:
        with ThreadPoolExecutor() as pool:
            assert sorted(pool.map(run, ("partial", other))) == ([200, 200] if other == "same" else [200, 409])
        with Session(engine) as db:
            assert db.query(ClassCreditRefund).count() == (1 if other == "same" else int(db.get(Transaction, data["receipt_id"]).original_receipt_amount is not None))
    finally:
        engine.dispose()


def test_refund_requires_admin_and_rolls_back_when_document_fails(api, monkeypatch):
    from datetime import datetime

    import dependencies
    from models import UserSession

    data = mixed(api)
    before = snapshot(api)
    with Session(api.engine) as db:
        student = db.get(Student, 101)
        dependencies.ensure_student_shadow_users(db, student)
        db.add(UserSession(token="finance-refund-student", user_id=student.user_id,
                           sub_role="student", created_at=datetime.now()))
        db.commit()
    request(api, "POST", ENDPOINT, json=data, status=403,
            headers={"Authorization": "Bearer finance-refund-student"})

    def fail(*args):
        raise RuntimeError("synthetic document failure")

    with monkeypatch.context() as patch, Session(api.engine) as db:
        patch.setattr(dependencies, "get_next_sequence_value", fail)
        user = db.query(User).filter_by(sub_role="admin").first()
        with pytest.raises(RuntimeError, match="synthetic document failure"):
            credit_refunds.refund(db, user, credit_refunds.CreditRefundRequest(**data))
    assert snapshot(api) == before
    assert options(api)["refunds"] == []
    request(api, "POST", ENDPOINT, json=data)


def test_institute_pos_refund_does_not_change_teacher_revenue(api):
    submit(api, "1405/06/10")
    pay(api, 101, "1405/06/11")
    payment = request(api, "POST", "/finance/pay", json={"student_id": 101, "amount": 50_000,
            "target_wallet": "institute", "date": "1405/06/11", "enrollment_id": api.enrollments[101],
            "payment_method": "کارت‌خوان", "description": "POS"})
    offer, = [row for row in options(api)["refund_offers"] if row["receipt_id"] == payment["receipt_id"]]
    assert (offer["wallet"], offer["max_amount"]) == ("institute", 50_000)
    request(api, "POST", ENDPOINT, json={"receipt_id": offer["receipt_id"], "amount": 20_000,
            "reason": "استرداد سهم آموزشگاه", "operation_key": "institute-pos-refund"})
    revenue = request(api, "GET", "/finance/reports/revenue_summary")
    assert revenue["revenue_by_wallet"]["institute_wallet"]["pos"] == 30_000
    assert revenue["revenue_by_wallet"]["teacher_wallet"]["total"] == 350_000
    assert revenue["totals"]["refund_total_amount"] == 20_000
