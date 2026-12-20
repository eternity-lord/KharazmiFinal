"""Probe archive/restore boundaries and payment replay with synthetic API fixtures."""
import json

import pytest
from sqlalchemy.orm import Session
from test_finance_cross_view_scenarios import api as shared_finance_api
from test_finance_cross_view_scenarios import assert_student, pay, report, request, session_payload, submit

from models import Enrollment, Installment, PaymentOperation, PaymentOperationReceipt, Student, Transaction

# Expose the shared pytest fixture without rebinding its import name in each test.
api = shared_finance_api


RESTORE = "/admin/deleted_classes/1/restore"


def wallets(api, student_id):
    with Session(api.engine) as db:
        row = db.get(Student, student_id)
        return (row.wallet_teacher, row.wallet_institute)


def charges(api, student_id, *, archived):
    with Session(api.engine) as db:
        return db.query(Transaction).filter_by(student_id=student_id, type="session_charge",
                                               is_deleted=archived, is_reversed=False).count()


@pytest.mark.parametrize("full", [False, True], ids=["metadata", "full"])
@pytest.mark.parametrize("forgive", [False, True], ids=["retained", "forgiven"])
@pytest.mark.parametrize("original_sessions", [1, 2], ids=["one-session", "two-sessions"])
def test_operational_restore_does_not_modify_wallets_or_charge_flags(api, full, forgive, original_sessions):
    for day in range(10, 10 + original_sessions):
        submit(api, f"1405/06/{day}")
    pay(api, 102, "1405/06/15")
    request(api, "DELETE", "/classes/1", params={"forgive_session_charges": forgive})
    state = wallets(api, 101), wallets(api, 102)
    active_before, archived_before = charges(api, 101, archived=False), charges(api, 101, archived=True)
    assert (active_before, archived_before) == ((0, original_sessions) if forgive else (original_sessions, 0))
    request(api, "GET", "/classes/1/full_report", status=404)
    detail = request(api, "GET", "/admin/deleted_classes/1")
    assert detail["financial_restore_available"]
    request(api, "POST", RESTORE, json={"mode": "full" if full else "metadata_only", "include_financial_history": False})
    assert (wallets(api, 101), wallets(api, 102)) == state
    assert (charges(api, 101, archived=False), charges(api, 101, archived=True)) == (active_before, archived_before)
    snapshot = report(api)
    assert snapshot["info"]["session_count"] == (original_sessions if full or not forgive else 0)
    assert snapshot["info"]["total_revenue"] == (450_000 if full else 0)
    request(api, "POST", RESTORE, status=409, json={"mode": "full"})
    assert report(api) == snapshot


@pytest.mark.parametrize("prepaid", [0, 1, 2], ids=["debtor", "exactly-covered", "credit"])
@pytest.mark.parametrize("session_count", [1, 2])
def test_financial_restore_uses_sufficient_wallet_credit_or_rolls_back(api, prepaid, session_count):
    for day in range(10, 10 + session_count):
        submit(api, f"1405/06/{day}")
    for _ in range(prepaid):
        for sid in (101, 102):
            pay(api, sid, "1405/06/15")
    before = report(api)
    wallet_snapshot = wallets(api, 101), wallets(api, 102)
    request(api, "DELETE", "/classes/1", params={"forgive_session_charges": True})
    archived_snapshot = wallets(api, 101), wallets(api, 102)
    if prepaid < session_count:
        request(api, "POST", RESTORE, status=409, json={"include_financial_history": True})
        assert (wallets(api, 101), wallets(api, 102)) == archived_snapshot
        assert charges(api, 101, archived=True) == session_count
        request(api, "GET", "/classes/1/full_report", status=404)
    else:
        request(api, "POST", RESTORE, json={"include_financial_history": True})
        assert (wallets(api, 101), wallets(api, 102)) == wallet_snapshot
        assert charges(api, 101, archived=False) == session_count
        assert before == report(api)


def test_metadata_only_never_accepts_financial_opt_in(api):
    submit(api, "1405/06/10")
    request(api, "DELETE", "/classes/1")
    saved = wallets(api, 101)
    request(api, "POST", RESTORE, status=400, json={"mode": "metadata_only", "include_financial_history": True})
    assert wallets(api, 101) == saved
    assert charges(api, 101, archived=True) == 1
    request(api, "GET", "/classes/1/full_report", status=404)


def test_settled_session_edit_and_delete_stay_blocked_until_reversal(api):
    day = "1405/06/10"
    posted = submit(api, day)
    session = f"/attendance/session/{posted['session_code']}"
    settled = request(api, "POST", "/teachers/1/settle", json={"session_ids": [posted["session_id"]]})
    before = report(api)
    for method in ("PUT", "DELETE"):
        opts = {"json": session_payload(day, ("Late", "Absent"))} if method == "PUT" else {}
        response = api.client.request(method, session, **opts)
        assert response.status_code in (400, 409), response.text
    assert before == report(api)
    assert_student(api, 102, present=1, paid=0, unpaid=1, debt=450_000)
    request(api, "POST", f"/teachers/1/settlements/{settled['settlement_id']}/reverse", params={"reason": "synthetic"})
    request(api, "PUT", session, json=session_payload(day, ("Late", "Absent")))
    assert_student(api, 102, present=0, paid=0, unpaid=0, debt=0)
    request(api, "DELETE", session)
    assert report(api)["info"]["session_count"] == 0


def payload(api, *, key="audit-replay-v4", target="both"):
    out = {"student_id": 101, "enrollment_id": api.enrollments[101], "amount": 70_003,
           "target_wallet": target, "date": "1405/06/12", "payment_method": "نقدی",
           "description": "synthetic", "idempotency_key": key}
    if target == "both":
        out.update(amount_teacher=45_002, amount_institute=25_001)
    return out


def ledger_state(api):
    with Session(api.engine) as db:
        return (db.query(PaymentOperation).count(), db.query(PaymentOperationReceipt).count(),
                [(r.id, r.amount, r.is_reversed) for r in db.query(Transaction).order_by(Transaction.id)],
                [(r.id, r.total_paid) for r in db.query(Enrollment).order_by(Enrollment.id)],
                [(r.wallet_teacher, r.wallet_institute) for r in db.query(Student).order_by(Student.id)])


@pytest.mark.parametrize("change", ["student", "enrollment", "wallet", "amount", "distribution", "method", "teacher-method"])
def test_replay_with_financially_different_request_rejects_and_keeps_ledger(api, change):
    data = payload(api)
    request(api, "POST", "/finance/pay", json=data)
    before = ledger_state(api)
    if change == "student":
        data["student_id"] = 102
    elif change == "enrollment":
        data["enrollment_id"] = api.enrollments[102]
    elif change == "wallet":
        data["target_wallet"] = "institute"
    elif change == "amount":
        data["amount"] += 1
    elif change == "distribution":
        data["amount_teacher"] -= 1
        data["amount_institute"] += 1
    elif change == "method":
        data["payment_method"] = "کارت به کارت"
    else:
        data["payment_method_teacher"] = "کارت به کارت"
    request(api, "POST", "/finance/pay", json=data, status=422)
    assert before == ledger_state(api)


@pytest.mark.parametrize("operation", ["independent-payment", "edit", "partial-refund", "full-refund"])
def test_replaying_old_key_never_undoes_a_later_operation(api, operation):
    saved = payload(api)
    first = request(api, "POST", "/finance/pay", json=saved)
    ids = first["receipt_ids"]
    if operation == "independent-payment":
        another = request(api, "POST", "/finance/pay", json=payload(api, key="second-key"))
        assert set(another["receipt_ids"]).isdisjoint(ids)
    elif operation == "edit":
        request(api, "PUT", f"/admin/transactions/{ids[1]}", json={
            "date": "1405/06/12", "description": "synthetic edit", "amount": 15_000,
        })
    else:
        for receipt in ids if operation == "full-refund" else ids[:1]:
            request(api, "POST", f"/finance/transaction/{receipt}/refund")
            request(api, "GET", f"/finance/receipt/{receipt}", status=404)
    after_operation = ledger_state(api)
    again = request(api, "POST", "/finance/pay", json=saved)
    assert again["duplicate"] is True and again["receipt_ids"] == ids
    assert ledger_state(api) == after_operation
    assert (again["new_balance_teacher"], again["new_balance_institute"]) == (
        first["new_balance_teacher"], first["new_balance_institute"],
    )  # Replay returns original result, not today's live wallet balance.


@pytest.mark.parametrize("target", ["both", "teacher", "institute"])
def test_generic_delete_preserves_payment_operation_receipts_and_retries(api, monkeypatch, target):
    data = payload(api, target=target)
    first = request(api, "POST", "/finance/pay", json=data)
    ids = first["receipt_ids"]
    before = ledger_state(api)
    assert before[:2] == (1, len(ids))
    with monkeypatch.context() as patch:
        patch.setattr(api.client._transport, "raise_server_exceptions", False)
        for receipt in ids:
            error = request(api, "DELETE", f"/admin/transactions/{receipt}", status=409)
            assert "سابقهٔ ثبت پرداخت" in error["detail"] and "استرداد" in error["detail"]
            assert ledger_state(api) == before

    replay = request(api, "POST", "/finance/pay", json=data)
    assert replay["duplicate"] is True and replay["receipt_ids"] == ids
    assert ledger_state(api) == before

    request(api, "DELETE", f"/finance/remittances/{ids[0]}")
    after_refund = ledger_state(api)
    assert after_refund[:2] == before[:2]
    assert {row[0] for row in after_refund[2] if row[2]} == {ids[0]}
    replay = request(api, "POST", "/finance/pay", json=data)
    assert replay["duplicate"] is True and replay["receipt_ids"] == ids
    assert ledger_state(api) == after_refund


@pytest.mark.parametrize("field,value", [("date", "1405/06/13"), ("sessions_covered", 3)])
def test_changed_audit_metadata_should_conflict_when_reusing_payment_key(api, field, value):
    data = {**payload(api), "sessions_covered": 2}
    request(api, "POST", "/finance/pay", json=data)
    before = ledger_state(api)
    changed = api.client.post("/finance/pay", json={**data, field: value})
    assert ledger_state(api) == before
    assert changed.status_code == 422


def test_replay_uses_immutable_metadata_and_keeps_old_operations_compatible(api):
    data = {**payload(api), "sessions_covered": 2}
    first = request(api, "POST", "/finance/pay", json=data)
    rid = first["receipt_ids"][0]
    request(api, "PUT", f"/admin/transactions/{rid}", json={
        "amount": 45_002, "description": "edited receipt", "date": "1405/06/13",
    })
    before = ledger_state(api)
    equivalent = {**data, "date": "۱۴۰۵-۰۶-۱۲"}
    again = request(api, "POST", "/finance/pay", json=equivalent)
    assert again["duplicate"] is True and again["receipt_ids"] == first["receipt_ids"]
    request(api, "POST", "/finance/pay", json={**data, "date": "1405/06/13"}, status=422)
    assert ledger_state(api) == before

    with Session(api.engine) as db:
        operation = db.query(PaymentOperation).one()
        old = json.loads(operation.request_details)
        for field in ("version", "date", "sessions_covered"):
            old.pop(field)
        operation.request_details = json.dumps(old, sort_keys=True, ensure_ascii=False)
        db.commit()
    again = request(api, "POST", "/finance/pay", json=data)
    assert again["duplicate"] is True and again["receipt_ids"] == first["receipt_ids"]
    request(api, "POST", "/finance/pay", json={**data, "amount": 1}, status=422)
    assert ledger_state(api) == before


@pytest.mark.parametrize("wallet", ["teacher", "institute", "both"])
@pytest.mark.parametrize("lifecycle", ["rename-and-archive", "refund-related"], ids=["historical-context", "active-receipts"])
def test_receipt_reprint_preserves_class_snapshot_and_same_operation_links(api, wallet, lifecycle):
    first = request(api, "POST", "/finance/pay", json=payload(api, target=wallet))
    ids = first["receipt_ids"]
    another = request(api, "POST", "/finance/pay", json=payload(api, key="unrelated-key", target=wallet))
    assert set(ids).isdisjoint(another["receipt_ids"])
    path = f"/finance/receipt/{ids[-1]}"
    before = request(api, "GET", path)
    assert before["class_student_count"] == 2
    assert before["related_receipt_ids"] == ids[:-1]
    if lifecycle == "rename-and-archive":
        request(api, "PUT", "/classes/update_info/1", json={"title": "Renamed class"})
        request(api, "DELETE", f"/enrollments/{api.enrollments[102]}")
        request(api, "DELETE", "/classes/1")
        after = request(api, "GET", path)
        assert {k: after[k] for k in ("course_name", "course_code", "teacher_name", "class_student_count")} == {
            k: before[k] for k in ("course_name", "course_code", "teacher_name", "class_student_count")}
        assert after["class_remaining_teacher"] is None and after["class_remaining_institute"] is None
        assert after["related_receipt_ids"] == ids[:-1]
    else:
        request(api, "POST", f"/finance/transaction/{ids[0]}/refund")
        request(api, "GET", f"/finance/receipt/{ids[0]}", status=404)
        if len(ids) > 1:
            assert request(api, "GET", path)["related_receipt_ids"] == []
        assert request(api, "GET", f"/finance/receipt/{another['receipt_id']}")["related_receipt_ids"] == another["receipt_ids"][1:]


@pytest.mark.parametrize("wallet", ["teacher", "institute", "both"])
def test_refund_while_archived_must_survive_operational_class_restore(api, wallet):
    eid = api.enrollments[101]
    with Session(api.engine) as db:
        db.get(Enrollment, eid).total_tuition = 600_000
        db.commit()
    receipt = request(api, "POST", "/finance/pay", json=payload(api, target=wallet))
    before = request(api, "GET", f"/finance/invoice/{eid}")
    assert (before["total_paid"], before["balance_due"]) == (70_003, 529_997)
    request(api, "DELETE", "/classes/1")
    remaining = 70_003
    for rid in receipt["receipt_ids"]:
        with Session(api.engine) as db:
            remaining -= db.get(Transaction, rid).amount
        request(api, "POST", f"/finance/transaction/{rid}/refund")
        with Session(api.engine) as db:
            archived = db.get(Enrollment, eid)
            assert archived.is_deleted and archived.total_paid == remaining
    assert wallets(api, 101) == (0, 0)
    with Session(api.engine) as db:
        row = db.get(Enrollment, eid)
        assert row.is_deleted and row.total_paid == 0
    request(api, "POST", RESTORE, json={"mode": "full", "include_financial_history": False})
    after = request(api, "GET", f"/finance/invoice/{eid}")
    assert (after["total_paid"], after["balance_due"], report(api)["info"]["total_revenue"]) == (0, 600_000, 0)


def test_refund_while_archived_clears_installment_without_reactivating_it(api):
    eid = api.enrollments[101]
    with Session(api.engine) as db:
        db.get(Enrollment, eid).total_tuition = 600_000
        db.commit()
    iid = request(api, "POST", "/finance/installments", json={
        "enrollment_id": eid, "amount": 70_003, "due_date": "1405/06/12",
    })["installment_id"]
    rid = request(api, "POST", "/finance/pay", json=payload(api, target="institute"))["receipt_id"]
    request(api, "DELETE", "/classes/1")
    with Session(api.engine) as db:
        assert db.get(Installment, iid).is_paid and db.get(Installment, iid).is_deleted
    request(api, "POST", f"/finance/transaction/{rid}/refund")
    request(api, "POST", f"/finance/transaction/{rid}/refund", status=400)
    with Session(api.engine) as db:
        item = db.get(Installment, iid)
        assert item.is_deleted and not item.is_paid and item.paid_amount == 0
    # The saved financial snapshot no longer agrees; don't resurrect it or disable the preflight guard.
    request(api, "POST", RESTORE, status=409, json={"mode": "full", "include_financial_history": True})
    request(api, "POST", RESTORE, json={"mode": "full", "include_financial_history": False})
    assert request(api, "GET", "/students/101/installments") == []
    assert request(api, "GET", f"/finance/invoice/{eid}")["total_paid"] == 0


@pytest.mark.parametrize("forgive_second", [False, True])
def test_second_archive_restore_never_resurrects_first_cycle_forgiven_charge(api, forgive_second):
    submit(api, "1405/06/10")
    request(api, "DELETE", "/classes/1", params={"forgive_session_charges": True})
    request(api, "POST", RESTORE, json={"mode": "full"})
    assert_student(api, 101, present=1, paid=0, unpaid=0, debt=0)
    submit(api, "1405/06/11")
    # Cover the new charge in both wallets so the second financial restore can pass.
    for sid in (101, 102):
        pay(api, sid, "1405/06/12")
    request(api, "DELETE", "/classes/1", params={"forgive_session_charges": forgive_second})
    request(api, "POST", RESTORE, json={"mode": "full", "include_financial_history": True})
    assert charges(api, 101, archived=True) == 1
    assert charges(api, 101, archived=False) == 1
    assert_student(api, 101, present=2, paid=1, unpaid=0, debt=0)
    assert report(api)["info"]["total_revenue"] == 900_000


@pytest.mark.parametrize("kind", ["malformed", "conflicting-active-date"])
def test_operational_restore_rejects_invalid_request_or_conflicting_history(api, kind):
    day = "1405/06/10"
    submit(api, day)
    request(api, "DELETE", "/classes/1")
    before = ledger_state(api)
    if kind == "malformed":
        request(api, "POST", RESTORE, status=400, json={"mode": "unknown"})
    else:
        from models import SessionLog
        with Session(api.engine) as db:
            db.add(SessionLog(course_id=1, date=day, session_code=775001, is_deleted=False))
            db.commit()
        request(api, "POST", RESTORE, status=409, json={"mode": "full"})
    assert before == ledger_state(api)
    assert charges(api, 101, archived=True) == 1
    request(api, "GET", "/classes/1/full_report", status=404)
