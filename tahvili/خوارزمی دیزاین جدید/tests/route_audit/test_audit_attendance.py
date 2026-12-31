"""Value and state-transition audit for routers.attendance."""
from __future__ import annotations

from .clock import FIXED_NOW

ATTENDANCE_ROUTES = [
    ("GET", "/attendance/class-picker"),
    ("GET", "/attendance/classes/{course_id}/session-status"),
    ("GET", "/admin/attendance/today"),
    ("PUT", "/attendance/session/{session_code}/date"),
    ("GET", "/attendance/missed_session/classes"),
    ("GET", "/attendance/missed_session/classes/{course_id}/roster"),
    ("POST", "/attendance/missed_session/requests"),
    ("GET", "/admin/missed_session_requests/{request_id}"),
    ("POST", "/admin/missed_session_requests/{request_id}/decision"),
    ("GET", "/attendance/session_search"),
    ("GET", "/attendance/session_search/students"),
    ("GET", "/attendance/session_search/students/{student_id}/sessions"),
    ("GET", "/admin/session_deletion_requests"),
    ("POST", "/admin/session_deletion_requests/{request_id}/decision"),
    ("GET", "/attendance/classes/{course_id}/deletable_sessions"),
    ("POST", "/attendance/classes/{course_id}/sessions/{session_id}/delete"),
    ("GET", "/admin/live_sessions"),
    ("GET", "/admin/live_sessions/{session_id}/roster"),
    ("POST", "/attendance/get"),
    ("POST", "/attendance/get_history"),
    ("GET", "/attendance/live/current"),
    ("POST", "/attendance/qr_check-in"),
    ("DELETE", "/attendance/session/{session_code}"),
    ("GET", "/attendance/session/{session_code}"),
    ("PUT", "/attendance/session/{session_code}"),
    ("POST", "/attendance/student_history"),
    ("POST", "/attendance/submit_session"),
    ("POST", "/attendance/{course_id}/session/{session_code}/teacher_rate_correction"),
    ("POST", "/attendance/{course_id}/start_live"),
    ("POST", "/attendance/{session_id}/cancel_live"),
    ("POST", "/attendance/{session_id}/end_live"),
    ("POST", "/attendance/{session_id}/live_status"),
]
ROUTE_IDS = [f"{method} {path}" for method, path in ATTENDANCE_ROUTES]


def test_attendance_route_inventory_is_explicit(client):
    paths = {(path, method.upper()) for path, operations in client.app.openapi()["paths"].items() for method in operations}
    assert [(m, p) for m, p in ATTENDANCE_ROUTES if (p, m.upper()) not in paths] == []


def test_session_removal_contract_lists_only_class_sessions_and_protects_admin_queue(client, auth_headers):
    admin, teacher = auth_headers["admin"], auth_headers["teacher"]
    path = "/attendance/classes/1/deletable_sessions"
    for headers, can_delete in ((admin, True), (teacher, False)):
        response = client.get(path, headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["can_delete_directly"] is can_delete
        assert any(row["session_code"] == 5001 and row["date"] == "1405/06/10" for row in response.json()["sessions"])
    assert client.get(path, headers=auth_headers["secretary"]).status_code == 403
    queue = "/admin/session_deletion_requests"
    assert client.get(queue, headers=admin).json() == []
    assert client.get(queue, headers=teacher).status_code == 403
    decision = f"{queue}/99999/decision"
    assert client.post(decision, headers=teacher, json={"approve": True}).status_code == 403
    assert client.post(decision, headers=admin, json={"approve": True}).status_code == 404
    assert client.post(decision, headers=admin, json={"approve": "true"}).status_code == 422
    assert client.post("/attendance/classes/1/sessions/99999/delete", headers=admin).status_code == 404


def test_session_search_routes_require_login_and_disallow_portals(client, auth_headers):
    unified = "/attendance/session_search"
    search = f"{unified}/students"
    detail = f"{search}/1/sessions"
    assert client.get(search, params={"query": "تست"}).status_code == 401
    assert client.get(unified, params={"query": "۵۰۰۱"}).status_code == 401
    for role in ("student", "parent"):
        assert client.get(unified, params={"query": "۵۰۰۱"}, headers=auth_headers[role]).status_code == 403
        assert client.get(search, params={"query": "تست"}, headers=auth_headers[role]).status_code == 403
        assert client.get(detail, headers=auth_headers[role]).status_code == 403
    exact = client.get(unified, params={"query": "۵۰۰۱"}, headers=auth_headers["admin"])
    assert exact.status_code == 200, exact.text
    assert exact.json()["exact_session"]["session_code"] == 5001
    result = client.get(detail, headers=auth_headers["admin"])
    assert result.status_code == 200, result.text
    assert any(row["session_code"] == 5001 for row in result.json()["sessions"])


def test_session_details_and_class_attendance_have_values(client, auth_headers):
    headers = auth_headers["admin"]
    details = client.get("/attendance/session/5001", headers=headers)
    by_date = client.post("/attendance/get", json={"course_id": 1, "date": "1405/06/10"}, headers=headers)
    history = client.post("/attendance/get_history", json={"course_id": 1}, headers=headers)
    student = client.post("/attendance/student_history", json={"student_id": 1, "course_id": 1}, headers=headers)
    assert details.status_code == by_date.status_code == history.status_code == student.status_code == 200
    body = details.json()
    assert body["session_code"] == 5001
    assert body["class_title"] == "ریاضی پایه فعال"
    assert body["attendee_count"] == 3
    assert {item["status"] for item in body["items"]} == {"Present", "Late", "Absent"}
    assert by_date.json()[0]["name"] == "دانش‌آموز تست 1"
    assert history.json()[0]["date"] == "1405/06/10"
    assert history.json()[0]["total_cost"] == 600_000
    assert student.json()["present_count"] == 1
    assert student.json()["attendance_history"][0]["status"] == "حاضر"


def test_qr_checkin_rejects_stale_session_and_redirects_posted_same_day_attendance(client, auth_headers, db, frozen_server_clock):
    """Stale rejection and same-day correction guidance both leave the ledger untouched."""
    import models
    from today_summary import jalali_date_string

    session = db.query(models.SessionLog).filter_by(session_code=5001).one()
    attendance = db.query(models.Attendance).filter_by(session_id=session.id, student_id=1).one()
    original_date = session.date
    original_status = attendance.status
    original_notification_ids = {row.id for row in db.query(models.Notification).all()}
    original_transaction_ids = {row.id for row in db.query(models.Transaction).all()}
    payload = {
        "session_code": 5001,
        "token": "route-audit-qr-token",
        "expires_at": FIXED_NOW.timestamp() + 600,
        "salt": "route-audit-qr-salt",
    }
    try:
        stale = client.post("/attendance/qr_check-in", json=payload, headers=auth_headers["student"])
        assert stale.status_code == 403
        db.expire_all()
        assert db.query(models.Attendance).filter_by(session_id=session.id, student_id=1).one().status == original_status

        session = db.query(models.SessionLog).filter_by(session_code=5001).one()
        attendance = db.query(models.Attendance).filter_by(session_id=session.id, student_id=1).one()
        session.date = jalali_date_string(FIXED_NOW.date())
        attendance.status = "Absent"
        db.commit()
        posted = client.post("/attendance/qr_check-in", json=payload, headers=auth_headers["student"])
        assert posted.status_code == 409, posted.text
        db.expire_all()
        attendance = db.query(models.Attendance).filter_by(session_id=session.id, student_id=1).one()
        assert attendance.status == "Absent"
        assert "اصلاح حضور" in posted.json()["detail"]
        assert {row.id for row in db.query(models.Notification).all()} == original_notification_ids
        assert {row.id for row in db.query(models.Transaction).all()} == original_transaction_ids
    finally:
        db.expire_all()
        session = db.query(models.SessionLog).filter_by(session_code=5001).one()
        attendance = db.query(models.Attendance).filter_by(session_id=session.id, student_id=1).one()
        session.date = original_date
        attendance.status = original_status
        db.query(models.Notification).filter(~models.Notification.id.in_(original_notification_ids)).delete(synchronize_session=False)
        db.commit()


def test_live_start_status_cancel_is_idempotent_without_financial_effect(client, auth_headers, db):
    import models
    headers = auth_headers["admin"]
    sessions_before = db.query(models.SessionLog).count()
    tx_before = db.query(models.Transaction).count()
    started = client.post("/attendance/1/start_live", headers=headers)
    assert started.status_code == 200, started.text
    live_id = started.json()["live_session_id"]
    assert started.json()["status"] == "LIVE"
    duplicate = client.post("/attendance/1/start_live", headers=headers)
    assert duplicate.status_code == 409
    saved = client.post(f"/attendance/{live_id}/live_status", json={"items": {"1": {"status": "Present", "excused": False}, "2": {"status": "Late", "excused": False}}}, headers=headers)
    assert saved.status_code == 200
    assert saved.json()["count"] == 2
    cancelled = client.post(f"/attendance/{live_id}/cancel_live", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    replay = client.post(f"/attendance/{live_id}/cancel_live", headers=headers)
    assert replay.status_code == 200
    db.expire_all()
    live = db.get(models.LiveSession, live_id)
    assert live.status == "CANCELLED"
    assert db.query(models.SessionLog).count() == sessions_before
    assert db.query(models.Transaction).count() == tx_before


def test_session_charge_retry_is_atomic_and_rejects_duplicate_date(client, auth_headers, db):
    import models
    headers = auth_headers["admin"]
    payload = {
        "course_id": 1,
        "date": "1403/08/03",
        "items": [{"student_id": 1, "status": "Present", "excused": False}],
    }
    before_sessions = {row.id for row in db.query(models.SessionLog).all()}
    before_attendance = {row.id for row in db.query(models.Attendance).all()}
    before_transactions = {row.id for row in db.query(models.Transaction).all()}
    student = db.get(models.Student, 1)
    enrollment = db.get(models.Enrollment, 1)
    before_wallets = (student.wallet_teacher, student.wallet_institute, student.wallet_balance)
    before_paid = enrollment.total_paid

    first = client.post("/attendance/submit_session", json=payload, headers=headers)
    retry = client.post("/attendance/submit_session", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    assert retry.status_code == 409, retry.text

    db.expire_all()
    new_sessions = db.query(models.SessionLog).filter(~models.SessionLog.id.in_(before_sessions)).all()
    new_attendance = db.query(models.Attendance).filter(~models.Attendance.id.in_(before_attendance)).all()
    new_transactions = db.query(models.Transaction).filter(~models.Transaction.id.in_(before_transactions)).all()
    assert len(new_sessions) == 1
    assert len(new_attendance) == 1
    assert len(new_transactions) >= 1
    session_id = new_sessions[0].id
    assert all(row.session_id == session_id for row in new_transactions)

    # Remove only this test's ledger rows and restore the seeded wallet snapshot.
    tx_ids = {row.id for row in new_transactions}
    for allocation in db.query(models.TransactionInstallmentAllocation).filter(models.TransactionInstallmentAllocation.transaction_id.in_(tx_ids)).all():
        db.delete(allocation)
    for row in new_attendance:
        db.delete(row)
    for row in new_transactions:
        db.delete(row)
    for row in new_sessions:
        db.delete(row)
    student = db.get(models.Student, 1)
    student.wallet_teacher, student.wallet_institute, student.wallet_balance = before_wallets
    db.get(models.Enrollment, 1).total_paid = before_paid
    db.commit()


def test_live_state_and_role_specific_reads(client, auth_headers):
    teacher_live = client.get("/attendance/live/current", headers=auth_headers["teacher"])
    admin_live = client.get("/attendance/live/current", headers=auth_headers["admin"])
    all_live = client.get("/admin/live_sessions", headers=auth_headers["admin"])
    roster = client.get("/admin/live_sessions/1/roster", headers=auth_headers["admin"])
    assert teacher_live.status_code == admin_live.status_code == all_live.status_code == roster.status_code == 200
    assert teacher_live.json()["live_session_id"] == 1
    assert admin_live.json() is None
    assert any(row["live_session_id"] == 1 and row["present"] == 1 for row in all_live.json())
    assert roster.json()["live_session_id"] == 1
    assert roster.json()["students"][0]["status"] == "Present"


def test_suspended_course_cannot_start_live_without_writing(client, auth_headers, db):
    import models
    before = db.query(models.LiveSession).count()
    response = client.post("/attendance/3/start_live", headers=auth_headers["admin"])
    assert response.status_code == 403
    db.expire_all()
    assert db.query(models.LiveSession).count() == before



def test_session_charge_uses_the_declared_teacher_share_value(client, auth_headers, db):
    """Numeric oracle: a one-student class priced at 260,000 charges exactly 260,000."""
    import models

    course = db.get(models.Course, 1)
    original_rule, original_price = course.rule_prepay_teacher, course.teacher_session_price
    course.rule_prepay_teacher = False
    course.teacher_session_price = 260_000
    db.commit()
    student = db.get(models.Student, 1)
    before_wallet = (student.wallet_teacher, student.wallet_institute, student.wallet_balance)
    before_sessions = {row.id for row in db.query(models.SessionLog).all()}
    before_attendance = {row.id for row in db.query(models.Attendance).all()}
    before_transactions = {row.id for row in db.query(models.Transaction).all()}
    created_session = None
    created_transaction = None
    try:
        response = client.post(
            "/attendance/submit_session",
            json={"course_id": 1, "date": "1403/08/04", "items": [{"student_id": 1, "status": "Present", "excused": False}]},
            headers=auth_headers["admin"],
        )
        assert response.status_code == 200, response.text
        db.expire_all()
        created_session = db.query(models.SessionLog).filter(~models.SessionLog.id.in_(before_sessions)).one()
        created_transaction = db.query(models.Transaction).filter(~models.Transaction.id.in_(before_transactions)).one()
        assert created_session.final_teacher_cost == 260_000
        assert created_session.final_institute_share == 0
        assert created_transaction.amount == -260_000
        assert created_transaction.share_teacher == 260_000
        assert created_transaction.share_institute == 0
        student = db.get(models.Student, 1)
        assert (student.wallet_teacher, student.wallet_institute) == (-270_000, 5_000)
    finally:
        if created_transaction is None:
            created_transaction = next((row for row in db.query(models.Transaction).all() if row.id not in before_transactions), None)
        if created_session is None:
            created_session = next((row for row in db.query(models.SessionLog).all() if row.id not in before_sessions), None)
        if created_transaction is not None:
            db.query(models.TransactionInstallmentAllocation).filter(models.TransactionInstallmentAllocation.transaction_id == created_transaction.id).delete(synchronize_session=False)
            db.delete(created_transaction)
        for row in db.query(models.Attendance).filter(~models.Attendance.id.in_(before_attendance)).all():
            db.delete(row)
        if created_session is not None:
            db.delete(created_session)
        course = db.get(models.Course, 1)
        course.rule_prepay_teacher, course.teacher_session_price = original_rule, original_price
        student = db.get(models.Student, 1)
        student.wallet_teacher, student.wallet_institute, student.wallet_balance = before_wallet
        db.commit()



def test_deleting_a_settled_session_is_a_conflict_without_side_effects(client, auth_headers, db):
    """Independent oracle: billed session 5001 must remain active and return HTTP 409."""
    import models

    before_attendance = db.query(models.Attendance).filter(models.Attendance.session_id == 1).count()
    before_session_transactions = {row.id for row in db.query(models.Transaction).filter(models.Transaction.session_id == 1).all()}
    response = client.delete("/attendance/session/5001", headers=auth_headers["admin"])
    assert response.status_code == 409, response.text
    db.expire_all()
    session = db.query(models.SessionLog).filter(models.SessionLog.session_code == 5001).one()
    assert session.is_deleted is False
    assert db.query(models.Attendance).filter(models.Attendance.session_id == session.id).count() == before_attendance
    assert {row.id for row in db.query(models.Transaction).filter(models.Transaction.session_id == session.id).all()} == before_session_transactions
    assert db.query(models.Attendance).filter(models.Attendance.session_id == session.id, models.Attendance.is_billed == True).count() == 2


def test_rate_correction_route_requires_admin_or_owner_and_protects_paid_history(client, auth_headers):
    path = '/attendance/1/session/5001/teacher_rate_correction'
    for role in ('secretary', 'student'):
        result = client.post(path, json={}, headers=auth_headers[role])
        assert result.status_code == 403
    for role in ('admin', 'teacher'):
        paid = client.post(path, json={}, headers=auth_headers[role])
        assert paid.status_code == 409


def test_today_attendance_is_latest_first_per_teacher_and_branch(client, auth_headers, db, monkeypatch, request):
    from datetime import datetime, timedelta

    import models
    from services import today_attendance
    from today_summary import jalali_date_string

    from .conftest import restore_tables

    tables = ('Attendance', 'SessionLog', 'Enrollment', 'Student', 'Course', 'Teacher', 'User', 'Branch')
    original = {table.name: db.execute(table.select()).all()
                for table in (getattr(models, name).__table__ for name in tables)}
    request.addfinalizer(lambda: restore_tables(db, original, tables))
    moment = datetime(2026, 12, 23, 16)
    day = moment.date()
    jalali = jalali_date_string(day)
    persian = jalali.translate(str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹'))
    monkeypatch.setattr(today_attendance, 'now_tehran', lambda: moment)
    token = auth_headers['admin']['Authorization'].split()[1]
    admin = db.get(models.User, db.query(models.UserSession).filter_by(token=token).one().user_id)
    admin.branch_id = 91
    db.add_all([models.Branch(id=91, name='آزمون شعبه'), models.Branch(id=92, name='شعبه دیگر')])
    teacher = db.get(models.Teacher, 1)  # The seeded teacher session belongs to this record.
    teacher.branch_id = 91
    db.add(models.Teacher(id=92, first_name=teacher.first_name, last_name=teacher.last_name, branch_id=91))
    db.flush()
    for i, cid, owner_id, branch, date, deleted, attend in (
        (1, 1, 1, 91, jalali, False, True),
        (2, 2, 92, 91, persian, False, True),
        (3, 3, 1, 91, f'{day.isoformat()}T12:00:00', False, True),
        (4, 4, 1, 91, (day - timedelta(days=1)).isoformat(), False, True),
        (5, 5, 1, 91, jalali, True, True),
        (6, 6, 1, 91, jalali, False, False),
        (7, 7, 1, 92, jalali, False, True),
        (8, 1, 1, 91, day.isoformat(), False, True),
    ):
        course_id, session_id = 90 + cid, 90 + i
        if i == cid:
            db.add(models.Course(id=course_id, code=f'00{course_id}', title=f'کلاس {course_id}',
                                 teacher_id=owner_id, branch_id=branch, is_deleted=False,
                                 gender_type={91: 'دخترانه', 92: 'مختلط', 93: ' آقايان '}.get(course_id)))
        db.add(models.SessionLog(id=session_id, course_id=course_id, date=date, is_deleted=deleted))
        if attend:
            db.add(models.Attendance(session_id=session_id, student_id=1, status='Absent'))
    db.add_all([
        models.Student(id=9101), models.Student(id=9102), models.Student(id=9103, is_suspended=True),
        models.Student(id=9104, is_deleted=True), models.Student(id=9105),
    ])
    db.flush()
    db.add_all([
        models.Enrollment(course_id=91, student_id=9101),
        models.Enrollment(course_id=91, student_id=9101),  # Duplicate legacy row must count only once.
        models.Enrollment(course_id=91, student_id=9102),
        models.Enrollment(course_id=91, student_id=9103),
        models.Enrollment(course_id=91, student_id=9104),
        models.Enrollment(course_id=91, student_id=9105, is_deleted=True),
        models.Enrollment(course_id=97, student_id=9105),  # Hidden branch must stay hidden.
    ])
    db.commit()
    path = '/admin/attendance/today'
    assert client.get(path).status_code == 401
    assert client.get(path, headers=auth_headers['teacher']).status_code == 403
    assert client.get(path, headers=auth_headers['secretary']).status_code == 403
    response = client.get(path, headers=auth_headers['admin'])
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['date'] == jalali
    assert [group['teacher_id'] for group in result['teachers']] == [1, 92]
    assert [[row['course_id'] for row in group['classes']] for group in result['teachers']] == [[91, 93], [92]]
    first, second = result['teachers'][0]['classes']
    mixed, = result['teachers'][1]['classes']
    assert (first['course_code'], first['class_gender'], first['student_count']) == ('0091', 'female', 2)
    assert (second['class_gender'], second['student_count']) == ('male', 0)
    assert (mixed['class_gender'], mixed['student_count']) == (None, 0)
    assert db.query(models.SessionLog).filter(models.SessionLog.id >= 91).count() == 8
    own_path = '/teachers/me/attendance/today'
    assert client.get(own_path).status_code == 401
    for role in ('admin', 'secretary', 'student', 'parent'):
        assert client.get(own_path, headers=auth_headers[role]).status_code == 403
    own = client.get(own_path, headers=auth_headers['teacher'], params={'teacher_id': 92, 'branch_id': 92})
    assert own.status_code == 200, own.text
    assert own.json() == {'date': jalali, 'teachers': result['teachers'][:1]}
    teacher.is_suspended = True
    db.commit()
    assert client.get(own_path, headers=auth_headers['teacher']).status_code == 403
    teacher.is_suspended = False
    db.commit()
    monkeypatch.setattr(today_attendance, 'now_tehran', lambda: moment + timedelta(days=1))
    assert client.get(path, headers=auth_headers['admin']).json()['teachers'] == []
    assert client.get(own_path, headers=auth_headers['teacher']).json()['teachers'] == []
