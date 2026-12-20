"""Compare reports and invoice data with an independent chronological allocation model."""
import pytest
from sqlalchemy.orm import Session
from test_finance_cross_view_scenarios import api as shared_finance_api
from test_finance_cross_view_scenarios import ledger_views, pay, report, request, submit
from test_finance_lifecycle_matrix import post_payment

from models import Course, Enrollment, Transaction

# Expose the shared pytest fixture without rebinding its import name in each test.
api = shared_finance_api


DATED_CHARGES = [("1405/06/10", 350_000, 100_000), ("1405/06/11", 450_000, 100_000),
                 ("1405/06/12", 230_000, 100_000)]
CREDIT_CASES = [(0, 0), (349_999, 100_000), (350_000, 100_000), (800_000, 200_000),
                (1_031_001, 50_000), (450_000, 300_001), (800_000, 199_999), (1_030_000, 300_000)]


def student_class(api, course=1):
    return request(api, "GET", "/finance/student_class_status", params={"student_id": 101, "course_id": course})


def expected_fifo(teacher, institute):
    # Each cumulative interval is settled separately per wallet. This is deliberately
    # expressed without a mutable remainder or any call into the product calculator.
    prefix_t = prefix_i = 0
    expected = []
    for day, t, i in DATED_CHARGES:
        prefix_t += t
        prefix_i += i
        left_t = min(t, max(0, prefix_t - teacher))
        left_i = min(i, max(0, prefix_i - institute))
        if left_t or left_i:
            expected.append((day, left_t, left_i, left_t + left_i))
    return expected


@pytest.mark.parametrize("teacher,institute", CREDIT_CASES)
@pytest.mark.parametrize("posting_order", [(0, 1, 2), (2, 0, 1)], ids=["chronological", "backfilled"])
@pytest.mark.parametrize("reverse_teacher", [False, True], ids=["keep-payment", "refund-teacher"])
def test_variable_rate_invoice_items_match_independent_fifo(api, teacher, institute, posting_order, reverse_teacher):
    tx_ids = {}
    for idx in posting_order:
        day, fee, _ = DATED_CHARGES[idx]
        with Session(api.engine) as db:
            db.get(Course, 1).teacher_session_price = fee
            db.commit()
        tx_ids[day] = submit(api, day)["session_id"]
    if teacher or institute:
        post_payment(api, teacher, institute)
    if reverse_teacher and teacher:
        with Session(api.engine) as db:
            receipt = db.query(Transaction).filter_by(student_id=101, type="deposit", target_wallet="teacher").one().id
        cost = sum(t for _, t, _ in DATED_CHARGES)
        if teacher > cost:
            # A mixed receipt is not a full-refund case: reverse only the surplus
            # and reconcile all views to the independently computed covered amount.
            request(api, "POST", f"/finance/transaction/{receipt}/refund", status=409)
            request(api, "POST", "/finance/class-credit-refunds", json={"receipt_id": receipt,
                    "amount": teacher - cost, "reason": "synthetic surplus", "operation_key": "variable-rate-surplus"})
            teacher = cost
        else:
            request(api, "POST", f"/finance/transaction/{receipt}/refund")
            teacher = 0
    wanted = expected_fifo(teacher, institute)
    status = student_class(api)
    rows = status["unpaid_session_items"]
    assert [(x["date"], x["remaining_teacher"], x["remaining_institute"], x["remaining_total"]) for x in rows] == wanted
    assert [x["session_id"] for x in rows] == [tx_ids[r[0]] for r in wanted]
    assert status["remaining_tuition"] == sum(r[3] for r in wanted)
    assert status["unpaid_sessions"] == len(wanted)
    assert (status["due_to_teacher"], status["due_to_institute"]) == (sum(r[1] for r in wanted), sum(r[2] for r in wanted))
    profile, detail = ledger_views(api, 101)
    assert profile["total_debt"] == status["remaining_tuition"]
    assert detail["sessions_paid"] == 3 - len(wanted)
    assert report(api)["info"]["total_revenue"] == teacher + institute


def test_payment_metadata_reports_value_without_creating_paid_sessions(api):
    submit(api, "1405/06/10")
    result = request(api, "POST", "/finance/pay", json={
        "student_id": 101, "enrollment_id": api.enrollments[101], "amount": 1,
        "target_wallet": "teacher", "sessions_covered": 3, "date": "1405/06/13",
        "description": "synthetic", "payment_method": "نقدی",
    })
    assert result["sessions_covered"] == 3
    assert student_class(api)["remaining_tuition"] == 449_999
    assert ledger_views(api, 101)[1]["sessions_paid"] == 0
    assert report(api)["info"]["total_revenue"] == 1


def test_paid_contract_does_not_hide_another_class_session_debt(api):
    submit(api, "1405/06/10")
    with Session(api.engine) as db:
        db.add(Course(id=2, code="W10002", title="Contract", teacher_id=1, branch_id=1))
        db.flush()
        paid_contract = Enrollment(student_id=101, course_id=2, branch_id=1, total_tuition=600_000, total_paid=600_000)
        db.add(paid_contract)
        db.commit()
    profile, _ = ledger_views(api, 101)
    assert profile["total_debt"] == 450_000
    assert student_class(api, 1)["remaining_tuition"] == 450_000
    assert student_class(api, 2)["remaining_tuition"] == 0
    debtors = request(api, "GET", "/finance/reports/debtors_list")
    row = next(row for row in debtors if row["student_id"] == 101)
    assert row["total_debt"] == 450_000
    assert not any(entry["is_unassigned"] for entry in row["teachers"])


def test_class_status_should_not_count_consumed_payment_as_credit(api):
    submit(api, "1405/06/10")
    pay(api, 101, "1405/06/11")
    status = student_class(api)
    profile, detail = ledger_views(api, 101)
    assert status["remaining_tuition"] == profile["total_debt"] == 0
    assert detail["sessions_paid"] == 1
    assert profile["wallet_teacher"] == profile["wallet_institute"] == 0
    assert status["credit_balance"] == 0


def test_debtors_categories_should_reconcile_to_total_for_single_session_class(api):
    submit(api, "1405/06/10")
    line = next(row for row in request(api, "GET", "/finance/reports/debtors_list") if row["student_id"] == 101)
    assert line["total_debt"] == 450_000
    assert (line["debt_teacher"], line["debt_institute"]) == (350_000, 100_000)
    assert not any(row["is_unassigned"] for row in line["teachers"])


def test_detailed_invoice_should_agree_with_quick_remittance_for_sessions(api):
    submit(api, "1405/06/10")
    invoice = request(api, "GET", f"/finance/invoice/{api.enrollments[101]}")
    assert student_class(api)["remaining_tuition"] == 450_000
    assert invoice["balance_due"] == invoice["contract_balance_due"] == 0
    assert invoice["payable_balance"] == invoice["session_balance_due"] == 450_000


@pytest.mark.parametrize("wallet", ["teacher", "institute"])
@pytest.mark.parametrize("method", ["نقدی", "کارت به کارت", "online", "کارتخوان",
], ids=["cash", "transfer", "online", "pos"])
def test_revenue_summary_includes_supported_payment_methods(api, wallet, method):
    request(api, "POST", "/finance/pay", json={"student_id": 101, "enrollment_id": api.enrollments[101],
            "amount": 73_001, "target_wallet": wallet, "date": "1405/06/13",
            "description": "synthetic", "payment_method": method})
    assert report(api)["info"]["total_revenue"] == 73_001
    data = request(api, "GET", "/finance/reports/revenue_summary")
    assert data["totals"]["total_revenue"] == 73_001
    assert data["revenue_by_wallet"][f"{wallet}_wallet"]["total"] == 73_001


@pytest.mark.parametrize("refunded", ["teacher", "institute"])
def test_split_method_report_refund_keeps_other_wallet_method(api, refunded):
    request(api, "POST", "/finance/pay", json={"student_id": 101, "enrollment_id": api.enrollments[101],
            "amount": 195_003, "target_wallet": "both", "date": "1405/06/13", "description": "synthetic",
            "amount_teacher": 115_002, "amount_institute": 80_001,
            "payment_method_teacher": "کارتخوان", "payment_method": "نقدی"})
    endpoint = "/finance/reports/revenue_summary"
    before = request(api, "GET", endpoint)
    assert before["revenue_by_wallet"]["teacher_wallet"]["pos"] == 115_002
    assert before["revenue_by_wallet"]["institute_wallet"]["cash"] == 80_001
    with Session(api.engine) as db:
        receipt = db.query(Transaction).filter_by(student_id=101, type="deposit", target_wallet=refunded).one()
        reversed_id, amount = receipt.id, receipt.amount
    request(api, "POST", f"/finance/transaction/{reversed_id}/refund")
    after = request(api, "GET", endpoint)
    assert after["totals"] == {"total_revenue": 195_003 - amount, "refund_count": 1, "refund_total_amount": amount}
    assert after["revenue_by_wallet"][f"{refunded}_wallet"]["total"] == 0
    assert report(api)["info"]["total_revenue"] == 195_003 - amount


@pytest.mark.parametrize("bad_date", ["not-a-date", "2099/01/01"], ids=["invalid", "future"])
def test_payment_edit_should_not_move_receipt_outside_report_with_invalid_date(api, bad_date):
    pay(api, 101, "1405/06/11", teacher=20_000, institute=80_000)
    with Session(api.engine) as db:
        receipt = db.query(Transaction).filter_by(student_id=101, type="deposit", target_wallet="institute").one()
        receipt_id = receipt.id
        previous = (receipt.amount, receipt.date, receipt.description)
    params = {"user_type": "institute", "year": 1405, "month": 6}
    summary = "/reports/financial_summary"
    assert request(api, "GET", summary, params=params)["monthly"]["collected"] == 80_000
    response = api.client.put(f"/admin/transactions/{receipt_id}", json={
        "amount": 79_999, "description": "must not be persisted", "date": bad_date,
    })
    after = request(api, "GET", summary, params=params)
    assert (response.status_code, after["monthly"]["collected"]) == (400, 80_000)
    with Session(api.engine) as db:
        receipt = db.get(Transaction, receipt_id)
        assert (receipt.amount, receipt.date, receipt.description) == previous


@pytest.mark.parametrize("stored,sent", [("date not recorded", "date not recorded"), (None, ""), ("1405/06/30", "1405/06/31")])
def test_payment_amount_edit_preserves_unchanged_legacy_date_and_accepts_valid_date_change(api, stored, sent):
    post_payment(api, 0, 80_000)
    with Session(api.engine) as db:
        receipt = db.query(Transaction).filter_by(student_id=101, type="deposit").one()
        receipt.date = stored
        receipt_id = receipt.id
        db.commit()
    request(api, "PUT", f"/admin/transactions/{receipt_id}", json={
        "amount": 70_000, "description": "corrected", "date": sent,
    })
    with Session(api.engine) as db:
        receipt = db.get(Transaction, receipt_id)
        expected_date = stored if not stored or stored == sent else sent
        assert (receipt.amount, receipt.date) == (70_000, expected_date)


@pytest.mark.parametrize("day", ["1405/06/30", "1405/06/31", "1405/07/01", "1405/07/30"])
def test_jalali_month_report_uses_exact_boundary_for_deposit(api, day):
    pay(api, 101, day, teacher=11_111, institute=22_223)
    for month in (6, 7):
        data = request(api, "GET", "/reports/financial_summary", params={"user_type": "institute", "year": 1405, "month": month})
        assert data["monthly"]["collected"] == (22_223 if int(day[5:7]) == month else 0)
        assert data["yearly"]["collected"] == 22_223


@pytest.mark.parametrize("discount_type,discount,expected", [("none", 0, 600_000), ("fixed", 90_000, 510_000),
                         ("percentage", 25, 450_000), ("percentage", 100, 0)])
@pytest.mark.parametrize("payment", [45_001, 600_001], ids=["partial-or-credit", "overpayment"])
def test_contract_invoice_reports_discount_and_credit_without_double_count(api, discount_type, discount, expected, payment):
    with Session(api.engine) as db:
        enrollment = db.get(Enrollment, api.enrollments[101])
        enrollment.total_tuition = 600_000
        enrollment.discount_type = discount_type
        enrollment.discount_value = discount
        db.commit()
    post_payment(api, 0, payment)
    invoice = request(api, "GET", f"/finance/invoice/{api.enrollments[101]}")
    assert (invoice["final_tuition"], invoice["discount_amount"]) == (expected, 600_000 - expected)
    assert (invoice["total_paid"], invoice["balance_due"], invoice["credit_balance"]) == (
        payment, max(0, expected-payment), max(0, payment-expected),
    )
    assert student_class(api)["remaining_tuition"] == max(0, expected-payment)
    assert ledger_views(api, 101)[0]["total_debt"] == max(0, expected-payment)


def test_recent_profile_limit_does_not_hide_charges_from_class_finance(api):
    for day_number in range(10, 17):
        submit(api, f"1405/06/{day_number}")
    profile, details = ledger_views(api, 101)
    assert len(profile["transactions"]) == 5
    assert len(details["transactions"]) == details["sessions_unpaid"] == 7
    assert {tx["date"] for tx in details["transactions"]} == {f"1405/06/{n}" for n in range(10, 17)}
    assert profile["total_debt"] == sum(-t["amount"] for t in details["transactions"]) == 3_150_000


def test_class_credit_is_separate_from_debt_in_another_class_with_the_same_teacher(api):
    submit(api, "1405/06/10")
    pay(api, 101, "1405/06/11", teacher=550_000, institute=100_000)
    with Session(api.engine) as db:
        db.add(Course(id=2, code="W10002", title="Second class", teacher_id=1, branch_id=1,
                      teacher_session_price=350_000))
        db.flush()
        en = Enrollment(student_id=101, course_id=2, branch_id=1, total_tuition=0,
                        register_date="1405/06/01")
        db.add(en)
        db.commit()
        second_id = en.id
    request(api, "POST", "/attendance/submit_session", json={"course_id": 2, "date": "1405/06/12",
            "items": [{"student_id": 101, "status": "Present", "excused": False}]})
    profile, _ = ledger_views(api, 101)
    assert profile["class_debt_total"] == profile["total_debt"] == 450_000
    assert profile["unassigned_debt"] == 0
    credit, = profile["class_credits"]
    assert (credit["course_id"], credit["teacher_id"], credit["credit_teacher"], credit["credit_institute"]) == (1, 1, 200_000, 0)
    assert student_class(api, 2)["credit_balance"] == 0
    assert request(api, "GET", f"/finance/invoice/{second_id}")["payable_balance"] == 450_000
    grouped = request(api, "GET", "/finance/reports/debtors_grouped")
    row = next(item for item in grouped["rows"] if item["student_id"] == 101)
    assert (row["debt_teacher"], row["debt_institute"], row["total_debt"]) == (350_000, 100_000, 450_000)
    assert not any(item["is_unassigned"] for item in row["teachers"])
