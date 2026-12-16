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


def test_mixed_methods_are_preserved_in_all_receipt_views_and_retries(api):
    headers = hdr("tok_admin")
    payload = payment("نقدی", "mixed-methods")
    payload.update(target_wallet="both", amount_teacher=30, amount_institute=70, payment_method_teacher="کارت به کارت")
    res = api.client.post("/finance/pay", headers=headers, json=payload)
    assert res.status_code == 200, res.text
    teacher_id, institute_id = res.json()["receipt_ids"]

    for (rid, sibling, wallet, amount, method) in (
        (teacher_id, institute_id, "teacher", 30, "کارت به کارت"),
        (institute_id, teacher_id, "institute", 70, "نقدی"),
    ):
        detail = api.client.get(f"/finance/receipt/{rid}", headers=headers)
        assert detail.status_code == 200, detail.text
        views = [detail.json()]
        for kind in ("print", "pdf"):
            rendered = api.client.post(f"/finance/receipt/{kind}", headers=headers,
                                       json={"transaction_id": rid, "print_type": kind})
            assert rendered.status_code == 200, rendered.text
            views.append(rendered.json()["receipt_data"])
        for row in views:
            assert row["target_wallet"] == wallet
            assert row["amount"] == amount
            assert row["payment_method"] == method
            assert row["related_receipt_ids"] == [sibling]

    history = api.client.get("/admin/transactions/list", headers=headers)
    assert history.status_code == 200, history.text
    history_methods = {row["id"]: row["payment_method"] for row in history.json()}
    assert history_methods[teacher_id] == "کارت به کارت"
    assert history_methods[institute_id] == "نقدی"

    replay = api.client.post("/finance/pay", headers=headers, json=payload)
    assert replay.status_code == 200 and replay.json()["duplicate"] is True
    assert replay.json()["receipt_ids"] == [teacher_id, institute_id]
    changed = api.client.post("/finance/pay", headers=headers, json={**payload, "payment_method_teacher": "کارتخوان"})
    assert changed.status_code == 422
    changed = api.client.post("/finance/pay", headers=headers, json={**payload, "payment_method": "کارتخوان"})
    assert changed.status_code == 422
    notice = api.db.query(models.Notification).filter_by(type="remittance", recipient_user_id=1).one()
    assert "معلم: کارت به کارت، آموزشگاه: نقدی" in notice.body

    unrelated = api.client.post("/finance/pay", headers=headers, json=payment("نقدی", "unrelated")).json()["receipt_id"]
    api.db.get(models.Transaction, teacher_id).is_reversed = True
    api.db.commit()
    assert api.client.get(f"/finance/receipt/{institute_id}", headers=headers).json()["related_receipt_ids"] == []
    assert api.client.get(f"/finance/receipt/{unrelated}", headers=headers).json()["related_receipt_ids"] == []


def test_legacy_split_and_single_wallet_keep_original_method(api):
    headers = hdr("tok_admin")
    payload = payment("کارتخوان", "legacy-split")
    payload.update(target_wallet="both", amount_teacher=30, amount_institute=70)
    res = api.client.post("/finance/pay", headers=headers, json=payload)
    assert res.status_code == 200, res.text
    assert [api.db.get(models.Transaction, rid).payment_method for rid in res.json()["receipt_ids"]] == ["کارتخوان", "کارتخوان"]
    replay = api.client.post("/finance/pay", headers=headers, json={**payload, "payment_method_teacher": "کارتخوان"})
    assert replay.status_code == 200 and replay.json()["duplicate"] is True

    invalid = api.client.post("/finance/pay", headers=headers, json={**payment(key="invalid"), "payment_method_teacher": "نقدی"})
    assert invalid.status_code == 400
    single = api.client.post("/finance/pay", headers=headers, json=payment("نقدی", "invalid"))
    assert single.status_code == 200
    assert api.db.get(models.Transaction, single.json()["receipt_id"]).payment_method == "نقدی"


def test_split_without_a_retry_key_can_still_be_reprinted_as_a_pair(api):
    headers = hdr("tok_admin")
    payload = payment("نقدی", None)
    payload.update(target_wallet="both", amount_teacher=30, amount_institute=70, payment_method_teacher="کارتخوان")
    res = api.client.post("/finance/pay", headers=headers, json=payload)
    assert res.status_code == 200, res.text
    teacher_id, institute_id = res.json()["receipt_ids"]
    detail = api.client.get(f"/finance/receipt/{teacher_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["related_receipt_ids"] == [institute_id]
    assert api.db.query(models.Notification).filter_by(type="remittance").count() == 0
