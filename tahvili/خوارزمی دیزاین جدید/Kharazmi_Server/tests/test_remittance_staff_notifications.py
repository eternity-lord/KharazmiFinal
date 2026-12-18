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


def test_remittance_identity_search_for_registration_and_management(api):
    student = api.db.get(models.Student, 101)
    student.first_name, student.last_name, student.national_code = "علی", "ملكی‌پور", "0012345678"
    api.db.commit()
    admin = hdr("tok_admin")
    created = api.client.post("/finance/pay", headers=admin, json=payment("نقدی", "identity-search")).json()
    for term in ("علی", "ملکی پور", "  علی ملكی‌پور  ", "۰۰۱۲۳۴۵۶۷۸", "٠٠١٢٣٤٥٦٧٨"):
        invoicing = api.client.get("/finance/search_advanced", headers=admin, params={"query": term})
        management = api.client.get("/admin/transactions/list", headers=admin, params={"search": term})
        assert [row["student_id"] for row in invoicing.json() if row["type"] == "student"] == [101]
        assert [row["id"] for row in management.json()] == [created["receipt_id"]]
    for endpoint, key in (("/finance/search_advanced", "query"), ("/admin/transactions/list", "search")):
        assert api.client.get(endpoint, headers=admin, params={key: "%_"}).json() == []


def test_teacher_can_remove_only_own_teacher_share_and_accounting_is_reversed(api):
    db = api.db
    db.get(models.Student, 101).last_name = "کاظمی"
    db.get(models.Student, 101).national_code = "0012345678"
    second_enrollment = models.Enrollment(student_id=101, course_id=2, branch_id=1, total_tuition=1000)
    installment = models.Installment(enrollment_id=1, amount=100, due_date=TODAY_JALALI)
    db.add_all([second_enrollment, installment])
    db.commit()
    admin = hdr("tok_admin")
    owner = hdr("tok_teacher_a")
    other = hdr("tok_teacher_b")
    payload = payment("نقدی", "remove-split")
    payload.update(target_wallet="both", amount_teacher=30, amount_institute=70)
    split = api.client.post("/finance/pay", headers=admin, json=payload)
    assert split.status_code == 200, split.text
    teacher_id, institute_id = split.json()["receipt_ids"]
    another = api.client.post("/finance/pay", headers=admin, json={**payment("نقدی", "other-class"),
                              "target_wallet": "teacher", "enrollment_id": second_enrollment.id})
    assert another.status_code == 200, another.text
    other_id = another.json()["receipt_id"]
    for q in ("کاظمی", "شاگرد کاظمی", "۰۰۱۲۳۴۵۶۷۸"):
        result = api.client.get("/finance/teacher/remittances", headers=owner, params={"search": q})
        assert result.status_code == 200, result.text
        assert [row["id"] for row in result.json()] == [teacher_id]
    assert api.client.get("/finance/teacher/remittances", headers=other, params={"search": "کاظمی"}).json()[0]["id"] == other_id
    for row_id, headers in ((teacher_id, other), (institute_id, owner), (other_id, owner)):
        assert api.client.delete(f"/finance/remittances/{row_id}", headers=headers).status_code == 404
    for token in ("tok_secretary", "tok_parent", "tok_student"):
        assert api.client.delete(f"/finance/remittances/{teacher_id}", headers=hdr(token)).status_code == 403
    assert api.client.delete(f"/admin/transactions/{teacher_id}", headers=owner).status_code == 403
    response = api.client.delete(f"/finance/remittances/{teacher_id}", headers=owner)
    assert response.status_code == 200, response.text
    db.expire_all()
    assert db.get(models.Transaction, teacher_id).is_reversed
    assert not db.get(models.Transaction, institute_id).is_reversed
    assert db.get(models.Student, 101).wallet_teacher == 100  # Only the unrelated teacher share remains.
    assert db.get(models.Student, 101).wallet_institute == 70
    assert db.get(models.Enrollment, 1).total_paid == 70
    assert db.get(models.Installment, installment.id).paid_amount == 70
    assert api.client.delete(f"/finance/remittances/{teacher_id}", headers=owner).status_code == 404
    for row_id in (institute_id, other_id):
        assert api.client.delete(f"/finance/remittances/{row_id}", headers=admin).status_code == 200
    db.expire_all()
    assert db.get(models.Student, 101).wallet_balance == 0
    assert db.get(models.Installment, installment.id).paid_amount == 0


def test_split_references_and_class_snapshot_survive_changes_to_class(api):
    db = api.db
    headers = hdr("tok_admin")
    # Legacy counters overlapped. Preserve existing codes, even on archived rows,
    # and start above both counters (including previously issued but absent codes).
    for wallet in ("teacher", "institute"):
        db.add(models.Transaction(type="deposit", target_wallet=wallet, student_id=101,
                                  course_id=1, enrollment_id=1, amount=1,
                                  remittance_number=100700, is_deleted=True))
        db.add(models.SequenceCounter(name=f"remittance_{wallet}", current_value=100800))
    db.add(models.Enrollment(student_id=102, course_id=1, branch_id=1, total_tuition=500))
    db.add_all([
        models.Student(id=109, first_name="آزمایشی", is_deleted=True),
        models.Student(id=110, first_name="بایگانی آزمایشی"),
        models.Enrollment(student_id=109, course_id=1, branch_id=1),
        models.Enrollment(student_id=110, course_id=1, branch_id=1, is_deleted=True),
    ])
    db.commit()

    payload = payment("نقدی", "distinct-numbers")
    payload.update(target_wallet="both", amount_teacher=30, amount_institute=70, sessions_covered=1)
    result = api.client.post("/finance/pay", headers=headers, json=payload)
    assert result.status_code == 200, result.text
    ids = result.json()["receipt_ids"]
    assert len(ids) == 2 and ids[0] != ids[1]
    rows = [db.get(models.Transaction, row_id) for row_id in ids]
    assert [row.remittance_number for row in rows] == [100801, 100802]
    assert [row.amount for row in rows] == [30, 70]
    assert db.query(models.Transaction).filter_by(remittance_number=100700).count() == 2

    course = db.get(models.Course, 1)
    course.title, course.code, course.teacher_id = "عنوان جدید", "NEW-1", 2
    db.query(models.Enrollment).filter_by(student_id=102, course_id=1).update({"is_deleted": True})
    db.commit()
    for row, sibling in zip(rows, reversed(ids), strict=True):
        details = api.client.get(f"/finance/receipt/{row.id}", headers=headers)
        assert details.status_code == 200, details.text
        pdf_data = api.client.post("/finance/receipt/pdf", headers=headers,
                                   json={"transaction_id": row.id, "print_type": "pdf"})
        assert pdf_data.status_code == 200, pdf_data.text
        for view in (details.json(), pdf_data.json()["receipt_data"]):
            assert view["remittance_number"] == row.remittance_number
            assert view["related_receipt_ids"] == [sibling]
            assert view["course_name"] == "کلاس الف"
            assert view["course_code"] == "C-1"
            assert view["teacher_name"] == "معلم الف"
            assert view["class_student_count"] == 2
            assert view["sessions_covered"] == 1
            assert view["amount"] == row.amount
    replay = api.client.post("/finance/pay", headers=headers, json=payload)
    assert replay.json()["receipt_ids"] == ids and replay.json()["duplicate"]
    single = api.client.post("/finance/pay", headers=headers, json=payment("نقدی", "after-split")).json()
    assert db.get(models.Transaction, single["receipt_id"]).remittance_number == 100803
    assert db.get(models.Student, 101).wallet_teacher == 30
    assert db.get(models.Student, 101).wallet_institute == 170


def test_legacy_split_without_key_or_method_override_still_links_both_receipts(api):
    headers = hdr("tok_admin")
    payload = payment("نقدی", None)
    payload.update(target_wallet="both", amount_teacher=30, amount_institute=70)
    result = api.client.post("/finance/pay", headers=headers, json=payload)
    assert result.status_code == 200, result.text
    first, second = result.json()["receipt_ids"]
    assert api.client.get(f"/finance/receipt/{first}", headers=headers).json()["related_receipt_ids"] == [second]


def test_remittance_search_rows_identify_the_paid_class_and_teacher(api):
    db = api.db
    st = db.get(models.Student, 101)
    st.last_name = "کاظمی"
    db.get(models.Course, 2).title = db.get(models.Course, 1).title
    other_enrollment = models.Enrollment(student_id=101, course_id=2, branch_id=1, total_tuition=1000)
    db.add(other_enrollment)
    db.commit()

    admin, teacher = hdr("tok_admin"), hdr("tok_teacher_a")
    first = payment("نقدی", "class-a")
    first.update(target_wallet="teacher")
    second = {**first, "idempotency_key": "class-b", "enrollment_id": other_enrollment.id}
    ids = [api.client.post("/finance/pay", headers=admin, json=body).json()["receipt_id"] for body in (first, second)]
    db.get(models.Course, 1).code = "CHANGED"
    db.get(models.Teacher, 1).last_name = "ویرایش‌شده"
    legacy = models.Transaction(student_id=101, enrollment_id=other_enrollment.id, type="deposit", amount=1)
    unlinked = models.Transaction(student_id=101, type="deposit", amount=1)
    db.add_all([legacy, unlinked])
    db.commit()

    admin_rows = api.client.get("/admin/transactions/list", headers=admin, params={"search": "کاظمی"})
    assert admin_rows.status_code == 200, admin_rows.text
    rows = {row["id"]: (row["course_name"], row["course_code"], row["teacher_name"]) for row in admin_rows.json()}
    assert rows == {ids[0]: ("کلاس الف", "C-1", "معلم الف"), ids[1]: ("کلاس الف", "C-2", "معلم ب"),
                    legacy.id: ("کلاس الف", "C-2", "معلم ب"), unlinked.id: ("---", "", "")}
    teacher_rows = api.client.get("/finance/teacher/remittances", headers=teacher, params={"search": "کاظمی"})
    assert teacher_rows.status_code == 200, teacher_rows.text
    assert [(r["id"], r["course_code"], r["teacher_name"]) for r in teacher_rows.json()] == [(ids[0], "C-1", "معلم الف")]


def test_attendance_and_invoice_class_search_expose_identity_even_without_students(api):
    db = api.db
    db.add(models.Course(id=3, title="کلاس الف", code="C-EMPTY", teacher_id=1, branch_id=1))
    db.commit()
    teacher = hdr("tok_teacher_a")
    details = api.client.get("/classes/3/details", headers=teacher)
    assert details.status_code == 200, details.text
    assert details.json()["students"] == []
    assert details.json()["teacher_name"] == "معلم الف"
    assert details.json()["course_info"]["code"] == "C-EMPTY"
    assert api.client.get("/classes/3/details", headers=hdr("tok_teacher_b")).status_code == 403
    search = api.client.get("/finance/search_advanced", headers=teacher, params={"query": "کلاس الف"})
    assert search.status_code == 200, search.text
    assert {(r["id"], r["course_code"], r["teacher_name"]) for r in search.json() if r["type"] == "class"} == {
        (1, "C-1", "معلم الف"), (3, "C-EMPTY", "معلم الف"),
    }
