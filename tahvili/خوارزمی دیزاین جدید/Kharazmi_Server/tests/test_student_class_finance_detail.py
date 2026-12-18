"""A class finance view is scoped to one enrollment and one student."""
from test_roles_installment_notifications_audit import TODAY_JALALI, hdr

import models

pytest_plugins = ["test_roles_installment_notifications_audit"]


def _world(api):
    api.db.add(models.Enrollment(id=3, student_id=101, course_id=2, branch_id=1,
                                 total_tuition=1000, total_paid=0, register_date=TODAY_JALALI))
    api.db.add_all([
        models.SessionLog(id=101, course_id=1, date="1404/01/01", is_deleted=False),
        models.SessionLog(id=102, course_id=1, date="1404/01/02", is_deleted=False),
        models.SessionLog(id=103, course_id=2, date="1404/01/01", is_deleted=False),
        models.SessionLog(id=104, course_id=1, date="1404/01/03", is_deleted=True),
    ])
    api.db.flush()
    api.db.add_all([
        models.Attendance(session_id=101, student_id=101, status="Present", is_deleted=False),
        models.Attendance(session_id=102, student_id=101, status="Absent", is_deleted=False),
        models.Attendance(session_id=103, student_id=101, status="Late", is_deleted=False),
        models.Attendance(session_id=104, student_id=101, status="Present", is_deleted=False),
        models.Transaction(student_id=101, enrollment_id=1, course_id=1, session_id=101, type="session_charge", amount=-150, share_teacher=100, share_institute=50, is_deleted=False, is_reversed=False, date="1404/01/01", description="هزینه جلسه الف"),
        models.Transaction(student_id=101, enrollment_id=1, course_id=1, type="deposit", target_wallet="teacher", amount=50, is_deleted=False, is_reversed=False, date="1404/01/02", description="پرداخت جزئی"),
        models.Transaction(student_id=101, enrollment_id=3, course_id=2, type="deposit", target_wallet="teacher", amount=999, is_deleted=False, is_reversed=False, date="1404/01/03", description="کلاس دیگر"),
        models.Transaction(student_id=102, enrollment_id=2, course_id=2, type="deposit", target_wallet="teacher", amount=888, is_deleted=False, is_reversed=False, date="1404/01/03", description="دانش آموز دیگر"),
    ])
    api.db.commit()


def test_class_finance_counts_and_transactions_are_scoped(api):
    _world(api)
    res = api.client.get("/students/101/enrollments/1/finance", headers=hdr("tok_admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["sessions_held"] == 2
    assert body["sessions_present"] == 1
    assert body["sessions_absent"] == 1
    assert body["sessions_paid"] == 0
    assert body["sessions_unpaid"] == 1
    assert {t["description"] for t in body["transactions"]} == {"هزینه جلسه الف", "پرداخت جزئی"}


def test_teacher_cannot_see_another_teachers_class_even_for_shared_student(api):
    _world(api)
    assert api.client.get("/students/101/enrollments/1/finance", headers=hdr("tok_teacher_a")).status_code == 200
    assert api.client.get("/students/101/enrollments/3/finance", headers=hdr("tok_teacher_a")).status_code == 403
    assert api.client.get("/students/102/enrollments/1/finance", headers=hdr("tok_admin")).status_code == 404
    assert api.client.get("/students/102/enrollments/2/finance", headers=hdr("tok_student")).status_code == 403


def test_android_exposes_per_class_finance_screen():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "KharazmiAdmin/app/src/main"
    manifest = (root / "AndroidManifest.xml").read_text(encoding="utf8")
    profile = (root / "java/com/example/kharazmiadmin/StudentProfileActivity.kt").read_text(encoding="utf8")
    api = (root / "java/com/example/kharazmiadmin/ProfileApi.kt").read_text(encoding="utf8")
    assert ".StudentClassFinanceActivity" in manifest
    assert "StudentClassFinanceActivity::class.java" in profile
    assert 'students/{id}/enrollments/{enrollmentId}/finance' in api


def test_paid_and_partial_sessions_follow_existing_class_fifo(api):
    _world(api)
    api.db.add(models.Transaction(student_id=101, enrollment_id=1, course_id=1, type="deposit", target_wallet="teacher", amount=50, is_deleted=False, is_reversed=False, date="1404/01/03", description="تکمیل سهم معلم"))
    api.db.add(models.Transaction(student_id=101, enrollment_id=1, course_id=1, type="deposit", target_wallet="institute", amount=50, is_deleted=False, is_reversed=False, date="1404/01/03", description="تکمیل سهم آموزشگاه"))
    api.db.commit()
    body = api.client.get("/students/101/enrollments/1/finance", headers=hdr("tok_admin")).json()
    assert body["sessions_paid"] == 1
    assert body["sessions_unpaid"] == 0


def test_contract_only_debt_does_not_invent_unpaid_session_count(api):
    _world(api)
    body = api.client.get("/students/101/enrollments/3/finance", headers=hdr("tok_admin")).json()
    assert body["sessions_paid"] is None
    assert body["sessions_unpaid"] is None
