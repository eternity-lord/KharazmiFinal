"""Synthetic cross-view coverage for payment order, live sessions and linked receipts."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session
from test_finance_cross_view_scenarios import api as shared_finance_api
from test_finance_cross_view_scenarios import (
    assert_student,
    ledger_views,
    pay,
    report,
    request,
    submit,
)

from models import (
    Attendance,
    Course,
    Enrollment,
    Installment,
    SessionLog,
    Settlement,
    Transaction,
    TransactionInstallmentAllocation,
)
from today_summary import gregorian_to_jalali

# Expose the shared pytest fixture without rebinding its import name in each test.
api = shared_finance_api


def post_payment(api, teacher, institute):
    if teacher and institute:
        return pay(api, 101, "1405/06/13", teacher=teacher, institute=institute)
    return request(api, "POST", "/finance/pay", json={
        "student_id": 101, "amount": teacher or institute,
        "target_wallet": "teacher" if teacher else "institute",
        "enrollment_id": api.enrollments[101], "description": "synthetic",
        "payment_method": "نقدی", "date": "1405/06/13",
    })


@pytest.mark.parametrize("order", ["prepaid", "postpaid"])
@pytest.mark.parametrize("teacher,institute,paid_sessions", [
    (1, 0, 0), (0, 1, 0), (350_000, 0, 0), (0, 100_000, 0),
    (350_000, 100_000, 1), (700_000, 100_000, 1),
    (350_000, 250_000, 1), (700_000, 200_000, 2), (801_001, 250_003, 2),
], ids=["teacher-one", "institute-one", "teacher-share", "institute-share", "exact-first",
        "teacher-full", "institute-credit", "fully-paid", "overpaid-both"])
def test_two_session_ledger_depends_on_paid_shares_not_posting_order(api, order, teacher, institute, paid_sessions):
    if order == "prepaid":
        post_payment(api, teacher, institute)
    submit(api, "1405/06/10")
    submit(api, "1405/06/11")
    if order == "postpaid":
        post_payment(api, teacher, institute)
    teacher_left = max(0, 700_000 - teacher)
    institute_left = max(0, 200_000 - institute)
    profile, details = assert_student(api, 101, present=2, paid=paid_sessions, unpaid=2-paid_sessions,
                                      debt=teacher_left + institute_left)
    assert (details["debt_teacher"], details["debt_institute"]) == (teacher_left, institute_left)
    assert (profile["wallet_teacher"], profile["wallet_institute"]) == (teacher-700_000, institute-200_000)
    assert_student(api, 102, present=2, paid=0, unpaid=2, debt=900_000)
    assert report(api)["info"]["total_revenue"] == teacher + institute


def test_cancel_live_after_marking_present_does_not_post_finance(api):
    live = request(api, "POST", "/attendance/1/start_live")["live_session_id"]
    request(api, "POST", f"/attendance/{live}/live_status", json={
        "items": {"101": {"status": "Present"}, "102": {"status": "Late"}},
    })
    for _ in range(2):
        cancellation = request(api, "POST", f"/attendance/{live}/cancel_live")
        assert cancellation["status"] == "CANCELLED"
    with Session(api.engine) as db:
        assert db.query(SessionLog).count() == db.query(Attendance).count() == db.query(Transaction).count() == 0
    assert_student(api, 101, present=0, paid=0, unpaid=0, debt=0)


def test_manual_then_live_same_day_does_not_post_second_session(api):
    now = datetime.now().date()
    day = "{:04d}/{:02d}/{:02d}".format(*gregorian_to_jalali(now))
    original = submit(api, day)
    live = request(api, "POST", "/attendance/1/start_live")["live_session_id"]
    res = request(api, "POST", f"/attendance/{live}/end_live", json={
        "items": {"101": {"status": "Present"}, "102": {"status": "Present"}},
    })
    assert res["duplicate_date"] is True
    assert res["existing_session_id"] == original["session_id"]
    assert_student(api, 101, present=1, paid=0, unpaid=1, debt=450_000)
    assert_student(api, 102, present=1, paid=0, unpaid=1, debt=450_000)
    assert report(api)["info"]["session_count"] == 1


@pytest.mark.parametrize("picked", [False, True], ids=["excused-not-selected", "excused-selected"])
def test_fixed_live_absence_waits_for_confirmation_before_writing_money(api, picked):
    with Session(api.engine) as db:
        db.get(Course, 1).teacher_session_total = 900_000
        db.commit()
    live = request(api, "POST", "/attendance/1/start_live")["live_session_id"]
    end = f"/attendance/{live}/end_live"
    waiting = request(api, "POST", end, json={"items": {
        "101": {"status": "Present"}, "102": {"status": "Absent", "excused": True},
    }})
    assert waiting["needs_teacher_share"] is True
    with Session(api.engine) as db:
        assert db.query(SessionLog).count() == db.query(Transaction).count() == 0
    done = request(api, "POST", end, json={"teacher_absence_ids": [102] if picked else []})
    assert done["session_id"] is not None
    present = 550_000 if picked else 1_000_000
    assert_student(api, 101, present=1, paid=0, unpaid=1, debt=present)
    assert_student(api, 102, present=0, paid=0, unpaid=int(picked), debt=450_000 if picked else 0)
    assert report(api)["sessions"][0]["total_cost"] == 1_000_000


def with_contract_installments(api):
    with Session(api.engine) as db:
        db.get(Enrollment, api.enrollments[101]).total_tuition = 600_000
        db.commit()
    return [request(api, "POST", "/finance/installments", json={"enrollment_id": api.enrollments[101],
                    "amount": 300_000, "due_date": day})["installment_id"]
            for day in ("1405/06/10", "1405/07/10")]


def installment_coverage(api, ids):
    with Session(api.engine) as db:
        rows = [db.get(Installment, i) for i in ids]
        return [(row.paid_amount or 0, row.is_paid) for row in rows]


def only_receipt(api):
    with Session(api.engine) as db:
        return db.query(Transaction).filter_by(student_id=101, type="deposit").one().id


def test_single_receipt_covers_two_installments_and_refund_unwinds_both(api):
    ids = with_contract_installments(api)
    post_payment(api, 0, 450_000)
    receipt = only_receipt(api)
    with Session(api.engine) as db:
        allocations = db.query(TransactionInstallmentAllocation).filter_by(transaction_id=receipt).all()
        assert {a.installment_id: a.amount for a in allocations} == {ids[0]: 300_000, ids[1]: 150_000}
    assert installment_coverage(api, ids) == [(300_000, True), (150_000, False)]
    assert ledger_views(api, 101)[0]["total_debt"] == 150_000
    request(api, "POST", f"/finance/transaction/{receipt}/refund")
    assert installment_coverage(api, ids) == [(0, False), (0, False)]
    assert ledger_views(api, 101)[0]["total_debt"] == 600_000
    assert report(api)["info"]["total_revenue"] == 0


def test_installment_partial_then_manual_pays_only_remainder(api):
    first, second = with_contract_installments(api)
    post_payment(api, 0, 115_003)
    request(api, "POST", f"/finance/installments/{first}/pay")
    request(api, "POST", f"/finance/installments/{first}/pay", status=400)
    assert installment_coverage(api, [first, second]) == [(300_000, True), (0, False)]
    with Session(api.engine) as db:
        receipts = db.query(Transaction).filter_by(student_id=101, target_wallet="institute").all()
        assert sorted(r.amount for r in receipts) == [115_003, 184_997]
    assert ledger_views(api, 101)[0]["total_debt"] == 300_000
    assert report(api)["info"]["total_revenue"] == 300_000


def receipt_allocation_state(api, receipt):
    with Session(api.engine) as db:
        trans = db.get(Transaction, receipt)
        allocations = db.query(TransactionInstallmentAllocation).filter_by(transaction_id=receipt).all()
        return (trans.amount, trans.description, trans.date, trans.is_reversed,
                {a.installment_id: a.amount for a in allocations})


@pytest.mark.parametrize("new_amount", [250_000, 500_000, 450_000])
def test_installment_receipt_edit_conflict_leaves_all_views_unchanged(api, new_amount):
    ids = with_contract_installments(api)
    post_payment(api, 0, 450_000)
    receipt = only_receipt(api)
    before = receipt_allocation_state(api, receipt)
    assert before[-1] == {ids[0]: 300_000, ids[1]: 150_000}
    before_profile = ledger_views(api, 101)
    before_installments = request(api, "GET", "/students/101/installments")

    for _ in range(2):
        error = request(api, "PUT", f"/admin/transactions/{receipt}", status=409, json={
            "amount": new_amount, "description": "synthetic correction", "date": "1405/06/13",
        })
        assert "قسط" in error["detail"] and "استرداد" in error["detail"]
        assert receipt_allocation_state(api, receipt) == before
        assert installment_coverage(api, ids) == [(300_000, True), (150_000, False)]
        assert request(api, "GET", "/students/101/installments") == before_installments
        assert ledger_views(api, 101) == before_profile
        assert report(api)["info"]["total_revenue"] == 450_000


def test_installment_receipt_refund_then_replacement_keeps_receipt_history(api):
    ids = with_contract_installments(api)
    post_payment(api, 0, 450_000)
    receipt = only_receipt(api)
    request(api, "POST", f"/finance/transaction/{receipt}/refund")
    request(api, "POST", f"/finance/transaction/{receipt}/refund", status=400)
    assert installment_coverage(api, ids) == [(0, False), (0, False)]

    post_payment(api, 0, 250_000)
    assert receipt_allocation_state(api, receipt)[3:] == (True, {ids[0]: 300_000, ids[1]: 150_000})
    assert installment_coverage(api, ids) == [(250_000, False), (0, False)]
    installments = request(api, "GET", "/students/101/installments")
    assert [(row["paid_amount"], row["remaining"], row["is_paid"]) for row in installments] == [
        (250_000, 50_000, False), (0, 300_000, False),
    ]
    assert ledger_views(api, 101)[0]["total_debt"] == 350_000
    assert report(api)["info"]["total_revenue"] == 250_000


def test_receipt_without_installment_allocations_keeps_existing_edit_path(api):
    post_payment(api, 0, 450_000)
    receipt = only_receipt(api)
    assert receipt_allocation_state(api, receipt)[-1] == {}
    request(api, "PUT", f"/admin/transactions/{receipt}", json={
        "amount": 250_000, "description": "normal correction", "date": "1405/06/13",
    })
    assert receipt_allocation_state(api, receipt)[0:2] == (250_000, "normal correction")
    assert report(api)["info"]["total_revenue"] == 250_000


def test_generic_delete_refuses_installment_receipt_without_changing_ledger(api, monkeypatch):
    ids = with_contract_installments(api)
    post_payment(api, 0, 450_000)
    receipt = only_receipt(api)
    before = receipt_allocation_state(api, receipt)
    assert before[-1] == {ids[0]: 300_000, ids[1]: 150_000}
    before_profile = ledger_views(api, 101)
    before_installments = request(api, "GET", "/students/101/installments")

    with monkeypatch.context() as patch:
        patch.setattr(api.client._transport, "raise_server_exceptions", False)
        for _ in range(2):
            error = request(api, "DELETE", f"/admin/transactions/{receipt}", status=409)
            assert "قسط" in error["detail"] and "استرداد" in error["detail"]
            assert receipt_allocation_state(api, receipt) == before
            assert ledger_views(api, 101) == before_profile
            assert request(api, "GET", "/students/101/installments") == before_installments
            assert report(api)["info"]["total_revenue"] == 450_000

    # This is the existing Android remittance action, not generic physical deletion.
    request(api, "DELETE", f"/finance/remittances/{receipt}")
    request(api, "DELETE", f"/finance/remittances/{receipt}", status=404)
    assert receipt_allocation_state(api, receipt)[3:] == (True, before[-1])
    assert installment_coverage(api, ids) == [(0, False), (0, False)]
    assert ledger_views(api, 101)[0]["total_debt"] == 600_000
    assert report(api)["info"]["total_revenue"] == 0


def test_generic_delete_keeps_existing_path_for_unlinked_receipt(api):
    post_payment(api, 0, 450_000)
    receipt = only_receipt(api)
    assert receipt_allocation_state(api, receipt)[-1] == {}
    request(api, "DELETE", f"/admin/transactions/{receipt}")
    request(api, "DELETE", f"/admin/transactions/{receipt}", status=404)
    assert report(api)["info"]["total_revenue"] == 0


def settlement_document_state(api):
    with Session(api.engine) as db:
        settlements = db.query(Settlement).order_by(Settlement.id).all()
        documents = db.query(Transaction).filter(Transaction.student_id.is_(None)).order_by(Transaction.id).all()
        return (
            [(s.id, s.total_amount, s.payout_transaction_id, s.is_reversed) for s in settlements],
            [(t.id, t.type, t.amount, t.settlement_id, t.date, t.description, t.is_deleted) for t in documents],
        )


@pytest.mark.parametrize("link", ["current", "legacy-type", "legacy-back-reference"])
@pytest.mark.parametrize("action", ["edit", "delete"])
def test_generic_mutation_refuses_teacher_settlement_payout(api, link, action):
    saved = submit(api, "1405/06/10")
    settled = request(api, "POST", "/teachers/1/settle", json={"session_ids": [saved["session_id"]]})
    with Session(api.engine) as db:
        settlement = db.get(Settlement, settled["settlement_id"])
        payout_id = settlement.payout_transaction_id
        payout = db.get(Transaction, payout_id)
        if link != "current":
            payout.settlement_id = None
            if link == "legacy-type":
                settlement.payout_transaction_id = None
            else:
                payout.type = "expense"
            db.commit()

    before = settlement_document_state(api)
    profile = ledger_views(api, 101)
    path = f"/admin/transactions/{payout_id}"
    if action == "edit":
        error = request(api, "PUT", path, status=409,
                        json={"amount": -500_000, "description": "synthetic", "date": "1405/06/11"})
    else:
        error = request(api, "DELETE", path, status=409)
    assert "تسویه" in error["detail"] and "پروفایل معلم" in error["detail"]
    assert settlement_document_state(api) == before
    assert ledger_views(api, 101) == profile
    assert report(api)["info"]["total_revenue"] == 0
    assert request(api, "GET", "/teachers/1/pending_settlement")["total_amount"] == 0


def test_dedicated_settlement_edit_and_reverse_preserve_protected_documents(api):
    saved = submit(api, "1405/06/10")
    profile = ledger_views(api, 101)
    base = "/teachers/1"
    settled = request(api, "POST", f"{base}/settle", json={"session_ids": [saved["session_id"]]})
    first = settled["settlement_id"]
    edit = request(api, "PUT", f"{base}/settlements/{first}/edit",
                   json={"total_amount": 500_000, "reason": "synthetic settlement correction"})
    replacement = edit["settlement_id"]
    before = settlement_document_state(api)
    assert [(row[0], row[1], row[3]) for row in before[0]] == [(first, 700_000, True), (replacement, 500_000, False)]
    assert [(row[1], row[2]) for row in before[1]] == [
        ("settlement_payout", -700_000), ("reversal", 700_000), ("settlement_payout", -500_000),
    ]
    for document in before[1]:
        path = f"/admin/transactions/{document[0]}"
        request(api, "DELETE", path, status=409)
        request(api, "PUT", path, status=409, json={"amount": 1, "description": "synthetic", "date": "1405/06/11"})
    assert settlement_document_state(api) == before

    request(api, "POST", f"{base}/settlements/{replacement}/reverse", params={"reason": "synthetic reverse"})
    pending = request(api, "GET", f"{base}/pending_settlement")
    assert (pending["total_amount"], pending["settled_total_amount"]) == (700_000, 0)
    after = settlement_document_state(api)
    assert after[1][:-1] == before[1]
    assert after[1][-1][1:4] == ("reversal", 500_000, replacement)
    assert ledger_views(api, 101) == profile
    assert report(api)["info"]["total_revenue"] == 0


def test_cancel_enrollment_forgives_charges_not_actual_receipts_then_rejoin(api):
    submitted = submit(api, "1405/06/10")
    post_payment(api, 0, 90_000)
    old_id = api.enrollments[101]
    request(api, "DELETE", f"/enrollments/{old_id}")
    request(api, "DELETE", f"/enrollments/{old_id}", status=404)
    with Session(api.engine) as db:
        assert db.get(Enrollment, old_id).is_deleted
        old_charge, retained = db.query(Transaction).filter_by(
            student_id=101, type="session_charge", session_id=submitted["session_id"],
        ).order_by(Transaction.id).all()
        assert old_charge.is_deleted and old_charge.amount == -450_000
        assert (retained.is_deleted, retained.enrollment_id, retained.amount, retained.share_institute) == (False, old_id, -90_000, 90_000)
        old_receipt = db.query(Transaction).filter_by(student_id=101, type="deposit").one()
        assert not old_receipt.is_deleted and old_receipt.enrollment_id == old_id
    joined = request(api, "POST", "/enrollments/add", json={"student_id": 101, "course_id": 1,
                     "register_date": "1405/06/11", "shift": "عصر", "total_tuition": 0,
                     "without_base_tuition": True, "paid_amount": 0, "payment_method": "-", "receiver": "-"})
    api.enrollments[101] = joined["enrollment_id"]
    submit(api, "1405/06/12")
    profile, detail = ledger_views(api, 101)
    assert detail["sessions_unpaid"] == 1  # Only the new enrolment's non-forgiven charge.
    assert (detail["debt_teacher"], detail["debt_institute"]) == (350_000, 100_000)
    assert profile["total_debt"] == 450_000  # The old receipt remains in the wallet, not applied to the new enrollment.
    assert_student(api, 102, present=2, paid=0, unpaid=2, debt=900_000)


@pytest.mark.parametrize("case,status", [("wrong-enrollment", 400), ("no-enrollment", 400), ("negative", 400),
                           ("unknown-wallet", 400), ("invalid-date", 400)])
def test_bad_payment_inputs_do_not_change_any_financial_view(api, case, status):
    submit(api, "1405/06/10")
    with Session(api.engine) as db:
        db.add(Course(id=2, code="W10002", title="Test B", teacher_id=1, branch_id=1))
        db.flush()
        db.add(Enrollment(student_id=101, course_id=2, branch_id=1, total_tuition=0, total_paid=0))
        db.commit()
    before = report(api), ledger_views(api, 101), ledger_views(api, 102)
    data = {"student_id": 101, "amount": 70_000, "target_wallet": "institute", "date": "1405/06/11",
            "enrollment_id": api.enrollments[101], "description": "synthetic", "payment_method": "نقدی"}
    if case == "wrong-enrollment":
        data["enrollment_id"] = api.enrollments[102]
    elif case == "no-enrollment":
        data.pop("enrollment_id")
    elif case == "negative":
        data["amount"] = -1
    elif case == "unknown-wallet":
        data["target_wallet"] = "other"
    else:
        data["date"] = "not-a-date"
    request(api, "POST", "/finance/pay", json=data, status=status)
    assert (report(api), ledger_views(api, 101), ledger_views(api, 102)) == before
    with Session(api.engine) as db:
        assert db.query(Transaction).filter_by(type="deposit").count() == 0


@pytest.mark.parametrize("has_session,paid,covered,unused", [
    (True, 90_000, 90_000, 0), (True, 150_000, 100_000, 50_000), (False, 90_000, 0, 90_000),
])
def test_class_cash_history_distinguishes_paid_sessions_and_unused_credit_after_withdrawal(
    api, monkeypatch, has_session, paid, covered, unused,
):
    if has_session:
        submit(api, "1405/06/10")
    if covered:
        post_payment(api, 0, covered)
        covered_receipt = only_receipt(api)
    if unused:
        post_payment(api, 0, unused)
        with Session(api.engine) as db:
            unused_receipt = db.query(Transaction).filter_by(student_id=101, type="deposit").order_by(Transaction.id.desc()).first().id
    info = report(api)["info"]
    before = info["collections"]
    assert before == {
        "received": paid, "refunded": 0, "net_received": paid,
        "applied_to_sessions": covered, "unused_credit": unused, "unclassified": 0,
        "credit_transferred_out": 0, "credit_applied_from_other_classes": 0,
        "months": [{"month": "1405/06", "received": paid, "refunded": 0}],
    }
    request(api, "DELETE", f"/enrollments/{api.enrollments[101]}")
    with Session(api.engine) as db:
        tx = db.query(Transaction).filter_by(student_id=101, type="deposit", is_deleted=False, is_reversed=False).all()
        assert sum(row.amount for row in tx) == paid
        if covered:
            retained = db.query(Transaction).filter_by(student_id=101, type="session_charge", is_deleted=False).one()
            assert retained.amount == -covered and retained.enrollment_id == api.enrollments[101]
    info = report(api)["info"]
    assert info["total_students"] == 1 and info["total_revenue"] == 0  # old active-only contract
    assert info["collections"] == before

    from services import payments
    monkeypatch.setattr(payments, "_jalali_now_str", lambda: "1405/07/02")
    if covered:
        request(api, "DELETE", f"/finance/remittances/{covered_receipt}", status=409)
        assert report(api)["info"]["collections"] == before
    if unused:
        request(api, "DELETE", f"/finance/remittances/{unused_receipt}")
        assert report(api)["info"]["collections"] == {
            **before, "refunded": unused, "net_received": covered, "unused_credit": 0,
            "months": [{"month": "1405/06", "received": paid, "refunded": 0},
                       {"month": "1405/07", "received": 0, "refunded": unused}],
        }


def test_class_history_keeps_legacy_withdrawal_unclassified_and_does_not_count_it_twice_on_rejoin(api):
    post_payment(api, 0, 70_000)
    old_id = api.enrollments[101]
    request(api, "DELETE", f"/enrollments/{old_id}")
    with Session(api.engine) as db:
        db.get(Enrollment, old_id).withdrawal_session_basis = None
        db.commit()
    joined = request(api, "POST", "/enrollments/add", json={"student_id": 101, "course_id": 1,
                     "register_date": "1405/06/11", "shift": "عصر", "total_tuition": 0,
                     "without_base_tuition": True, "paid_amount": 0, "payment_method": "-", "receiver": "-"})
    api.enrollments[101] = joined["enrollment_id"]
    post_payment(api, 0, 30_000)
    info = report(api)["info"]
    assert info["total_students"] == 2 and info["total_revenue"] == 30_000
    totals = info["collections"]
    assert (totals["received"], totals["unclassified"], totals["unused_credit"]) == (100_000, 70_000, 30_000)


def test_class_cash_history_prefers_enrollment_link_and_never_counts_general_wallet(api):
    with Session(api.engine) as db:
        db.add(Course(id=2, code="W10002", title="Test B", teacher_id=1, branch_id=1))
        db.flush()
        other = Enrollment(student_id=101, course_id=2, branch_id=1, total_tuition=0, total_paid=0)
        db.add(other)
        db.flush()
        db.add_all([
            Transaction(student_id=101, enrollment_id=other.id, course_id=1, amount=60_000,
                        type="deposit", target_wallet="teacher", date=None),
            Transaction(student_id=101, amount=20_000, type="deposit", target_wallet="institute", date=None),
        ])
        db.commit()
    assert report(api)["info"]["collections"]["received"] == 0
    totals = request(api, "GET", "/classes/2/full_report")["info"]["collections"]
    assert (totals["received"], totals["unused_credit"]) == (60_000, 60_000)
    assert totals["months"] == [{"month": None, "received": 60_000, "refunded": 0}]


def test_explicit_split_is_authoritative_even_when_request_total_disagrees(api):
    submit(api, "1405/06/10")
    request(api, "POST", "/finance/pay", json={
        "student_id": 101, "amount": 70_000, "target_wallet": "both", "date": "1405/06/11",
        "amount_teacher": 20_000, "amount_institute": 5_000, "enrollment_id": api.enrollments[101],
        "description": "synthetic", "payment_method": "نقدی",
    })
    assert_student(api, 101, present=1, paid=0, unpaid=1, debt=425_000)
    assert report(api)["info"]["total_revenue"] == 25_000


def test_changed_rate_does_not_reprice_old_or_backdated_sessions(api):
    today = datetime.now().date()
    older, backdated, effective = ["{:04d}/{:02d}/{:02d}".format(*gregorian_to_jalali(day))
                                   for day in (today-timedelta(days=2), today-timedelta(days=1), today)]
    old = submit(api, older)
    rate = {"teacher_rate": {"expected": {"per_student": 350_000}, "replacement": {"fixed_total": 900_001}}}
    request(api, "PUT", "/classes/update_info/1", json=rate)
    request(api, "PUT", "/classes/update_info/1", json=rate, status=409)
    back = submit(api, backdated)
    new = submit(api, effective)
    with Session(api.engine) as db:
        def amounts(sid):
            return sorted(-row.amount for row in db.query(Transaction).filter_by(session_id=sid, type="session_charge").all())
        assert amounts(old["session_id"]) == amounts(back["session_id"]) == [450_000, 450_000]
        assert amounts(new["session_id"]) == [550_000, 550_001]
    assert sorted(s["total_cost"] for s in report(api)["sessions"]) == [900_000, 900_000, 1_100_001]
