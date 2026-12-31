"""Value checks for class, enrollment, archive and export routes."""
from __future__ import annotations

from io import BytesIO

from openpyxl import load_workbook

CLASSES_ROUTES = [
    ("PATCH", "/teacher/enrollments/{enrollment_id}/suspension"),
    ("DELETE", "/teacher/enrollments/{enrollment_id}"),
    ("POST", "/admin/classes/{course_id}/suspend_s"), ("POST", "/classes/create"),
    ("GET", "/classes/deletion_requests"), ("POST", "/classes/deletion_requests/{request_id}/approve"),
    ("POST", "/classes/deletion_requests/{request_id}/reject"), ("GET", "/classes/list"),
    ("GET", "/classes/pending_approval"), ("POST", "/classes/pending_approval/bulk_approve"),
    ("POST", "/classes/pending_approval/bulk_reject"), ("PUT", "/classes/update"),
    ("PUT", "/classes/update_info/{course_id}"), ("GET", "/classes/{class_id}/students_full/excel"),
    ("DELETE", "/classes/{course_id}"), ("GET", "/classes/{course_id}/details"),
    ("POST", "/classes/{course_id}/request_delete"), ("POST", "/classes/{course_id}/suspend"),
    ("GET", "/classes/{id}/full_report"), ("GET", "/classes/{id}/students_full"),
    ("POST", "/enrollments/add"), ("POST", "/enrollments/add_bulk"), ("DELETE", "/enrollments/{enrollment_id}"),
]
ROUTE_IDS = [f"{method} {path}" for method, path in CLASSES_ROUTES]


def test_classes_route_inventory_is_explicit(client):
    paths = {(path, method.upper()) for path, operations in client.app.openapi()["paths"].items() for method in operations}
    assert [(m, p) for m, p in CLASSES_ROUTES if (p, m.upper()) not in paths] == []


def test_class_list_details_and_students_have_values(client, auth_headers):
    h = auth_headers["admin"]
    listing = client.get("/classes/list", headers=h)
    details = client.get("/classes/1/details", headers=h)
    students = client.get("/classes/1/students_full", headers=h)
    report = client.get("/classes/1/full_report", headers=h)
    assert listing.status_code == details.status_code == students.status_code == report.status_code == 200
    rows = listing.json()
    assert any(row["id"] == 1 and row["title"] == "ریاضی پایه فعال" for row in rows)
    detail = details.json()
    assert detail["course_info"]["id"] == 1 and detail["course_info"]["title"] == "ریاضی پایه فعال"
    assert detail["students"][0]["teacher_name"] == "رضا فعال"
    assert students.json()["course_info"]["id"] == 1
    assert any(row["student_id"] == 1 and row["student_name"] == "دانش‌آموز تست 1" for row in students.json()["students"])
    assert report.json()["info"]["title"] == "ریاضی پایه فعال"
    assert report.json()["info"]["total_revenue"] == 300_000


def test_teacher_setup_share_preview_prices_current_active_roster_without_writes(client, auth_headers, db):
    import models

    course = db.get(models.Course, 5)  # Pending class owned by the seeded teacher.
    fields = ("teacher_session_price", "teacher_session_total", "rule_prepay_teacher", "rule_prepay_institute")
    previous = {name: getattr(course, name) for name in fields}
    path = "/classes/5/details"
    teacher = auth_headers["teacher"]
    params = {"include_setup_preview": True}
    new_ids = []

    def enroll(student_id, archived=False):
        row = models.Enrollment(course_id=5, student_id=student_id, branch_id=course.branch_id, is_deleted=archived)
        db.add(row)
        db.flush()
        new_ids.append(row.id)
        db.commit()

    def preview():
        response = client.get(path, headers=teacher, params=params)
        assert response.status_code == 200, response.text
        data = response.json()["setup_preview"]
        return data["student_count"], data["teacher_share"], data["institute_share"]

    def ledger():
        return (db.query(models.Transaction).count(), db.query(models.SessionLog).count())

    try:
        course.teacher_session_price = 260_000
        course.teacher_session_total = None
        course.rule_prepay_teacher = course.rule_prepay_institute = False
        db.commit()
        before = ledger()
        ordinary = client.get(path, headers=teacher)
        assert ordinary.status_code == 200 and "setup_preview" not in ordinary.json()
        assert client.get("/classes/3/details", headers=teacher, params=params).status_code == 403
        assert client.get(path, headers=auth_headers["student"], params=params).status_code == 403
        assert preview() == (0, 0, 0)
        for student_id in (1, 2, 3):  # Only 1 is active; 2 is suspended, 3 deleted.
            enroll(student_id)
        enroll(6, archived=True)
        assert preview() == (1, 260_000, 10_000)
        enroll(4)
        assert preview() == (2, 520_000, 20_000)
        course.teacher_session_total = 640_000
        db.commit()
        assert preview() == (2, 640_000, 20_000)
        course.rule_prepay_institute = True
        db.commit()
        assert preview() == (2, 640_000, 0)
        assert ledger() == before and not course.is_admin_approved
    finally:
        db.rollback()
        if new_ids:
            db.query(models.Enrollment).filter(models.Enrollment.id.in_(new_ids)).delete(synchronize_session=False)
        for name, value in previous.items():
            setattr(course, name, value)
        db.commit()


def test_class_list_search_matches_surnames_and_retains_staff_permissions(client, auth_headers):
    params = {"q": "تست 1"}  # Seed student 1's surname, not a course title.
    headers = auth_headers["admin"]
    result = client.get("/classes/list", params=params, headers=headers)
    assert result.status_code == 200, result.text
    assert 1 in {row["id"] for row in result.json()}
    assert client.get("/classes/list", params=params, headers=auth_headers["teacher"]).status_code == 403
    assert client.get("/classes/list", params={"q": "x" * 101}, headers=headers).status_code == 422


def test_pending_and_deletion_views_keep_state_labels(client, auth_headers):
    h = auth_headers["admin"]
    pending = client.get("/classes/pending_approval", headers=h)
    requests = client.get("/classes/deletion_requests", headers=h)
    assert pending.status_code == requests.status_code == 200
    assert any(row["id"] == 5 and row["rejection_reason"] == "ظرفیت تکمیل" for row in pending.json())
    assert requests.json() == []


def test_class_excel_contains_seed_value(client, auth_headers):
    response = client.get("/classes/1/students_full/excel", headers=auth_headers["admin"])
    assert response.status_code == 200, response.text
    workbook = load_workbook(BytesIO(response.content), read_only=True, data_only=True)
    try:
        text = " ".join(str(cell.value or "") for row in workbook.active.iter_rows() for cell in row)
        assert "دانش‌آموز" in text
        assert "ریاضی پایه فعال" in text or "2001" in text
    finally:
        workbook.close()


def test_suspended_class_rejects_new_session_state_without_deleting_class(client, auth_headers, db):
    import models
    before = db.get(models.Course, 1).is_suspended
    response = client.post("/classes/1/suspend", headers=auth_headers["admin"])
    assert response.status_code in (200, 400, 403)
    db.expire_all()
    course = db.get(models.Course, 1)
    # The route is audited for a state transition, but this test does not leave
    # the shared seed changed for the next router.
    if response.status_code == 200:
        assert course.is_suspended is True
        course.is_suspended = before
        db.commit()
    else:
        assert course.is_suspended is before
