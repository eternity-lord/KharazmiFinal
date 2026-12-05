"""Remittances are immediate and notify only admins in the payment branch."""
from test_roles_installment_notifications_audit import TODAY_JALALI, hdr

import models

pytest_plugins = ["test_roles_installment_notifications_audit"]


def payment(method="کارت به کارت", key="remittance-test"):
    return {"student_id": 101, "amount": 100, "target_wallet": "institute", "description": "تست", "payment_method": method, "date": TODAY_JALALI, "enrollment_id": 1, "idempotency_key": key}


def test_secretary_remittance_notifies_branch_admins_once_no_sms(api):
    api.db.add_all([
        models.Branch(id=2, name="شعبه دیگر", active=True),
        models.User(id=11, username="local-admin-2", password="unused", full_name="مدیر دوم", role="admin", sub_role="admin", branch_id=1),
        models.User(id=12, username="other-admin", password="unused", full_name="مدیر دیگر", role="admin", sub_role="admin", branch_id=2),
    ])
    api.db.commit()
    old_sms = api.db.query(models.SmsLog).count()
    response = api.client.post("/finance/pay", headers=hdr("tok_secretary"), json=payment())
    assert response.status_code == 200, response.text
    assert response.json()["receipt_id"] > 0
    notifications = api.db.query(models.Notification).filter_by(type="remittance").order_by(models.Notification.recipient_user_id).all()
    assert [n.recipient_user_id for n in notifications] == [1, 11]
    for item in notifications:
        assert item.recipient_role == "admin"
        assert "u2" in item.body
        assert "شاگرد" in item.body
        assert "کلاس" in item.body
        assert "100" in item.body
        assert "کارت به کارت" in item.body
    assert api.db.query(models.SmsLog).count() == old_sms
    assert api.client.post("/finance/pay", headers=hdr("tok_secretary"), json=payment()).status_code == 200
    assert api.db.query(models.Notification).filter_by(type="remittance").count() == 2


def test_cash_not_notified_and_teacher_remains_forbidden(api):
    assert api.client.post("/finance/pay", headers=hdr("tok_admin"), json=payment("نقدی", "cash-1")).status_code == 200
    assert api.db.query(models.Notification).filter_by(type="remittance").count() == 0
    assert api.client.post("/finance/pay", headers=hdr("tok_teacher_a"), json=payment()).status_code == 403


def test_admin_transfer_creates_notification(api):
    response = api.client.post("/finance/pay", headers=hdr("tok_admin"), json=payment("حواله", "transfer-1"))
    assert response.status_code == 200
    assert api.db.query(models.Notification).filter_by(type="remittance", recipient_user_id=1).count() == 1


def test_separate_identical_payments_have_distinct_notifications(api):
    assert api.client.post("/finance/pay", headers=hdr("tok_admin"), json=payment(key="first")).status_code == 200
    assert api.client.post("/finance/pay", headers=hdr("tok_admin"), json=payment(key="second")).status_code == 200
    rows = api.db.query(models.Notification).filter_by(type="remittance", recipient_user_id=1).all()
    assert len(rows) == 2
    assert rows[0].body != rows[1].body
    response = api.client.get("/notifications", headers=hdr("tok_admin"))
    assert response.status_code == 200
    assert any(item["type"] == "remittance" for item in response.json())


def test_split_payment_sends_one_notice_with_actual_total(api):
    payload = payment(key="split")
    payload.update(target_wallet="both", amount_teacher=30, amount_institute=70)
    res = api.client.post("/finance/pay", headers=hdr("tok_secretary"), json=payload)
    assert res.status_code == 200
    assert len(res.json()["receipt_ids"]) == 2
    notifications = api.db.query(models.Notification).filter_by(type="remittance", recipient_user_id=1).all()
    assert len(notifications) == 1
    assert "100" in notifications[0].body
