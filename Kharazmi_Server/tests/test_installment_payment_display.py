"""Partial installment coverage is exposed without changing payment behavior."""
from test_tuition_installments_audit import TOKEN, create_installment, pay

from routers.students import get_student_installments

pytest_plugins = ["test_tuition_installments_audit"]


def test_installment_partial_coverage_after_payment(world):
    installment_id = create_installment(world, amount=100, due_date="1405/07/01")["installment_id"]
    pay(world, 30, enrollment_id=1)
    rows = get_student_installments(student_id=101, db=world.db, authorization=f"Bearer {TOKEN}", role="admin")
    row = next(row for row in rows if row["id"] == installment_id)
    assert row["paid_amount"] == 30
    assert row["remaining"] == 70
    assert row["is_paid"] is False
    pay(world, 70, enrollment_id=1)
    row = next(row for row in get_student_installments(student_id=101, db=world.db, authorization=f"Bearer {TOKEN}", role="admin") if row["id"] == installment_id)
    assert row["paid_amount"] == 100
    assert row["remaining"] == 0
    assert row["is_paid"] is True
