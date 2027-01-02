"""Value/state audit for teacher settlement and read contracts."""
from __future__ import annotations

import json

from .route_registry import route_id, routes

ROUTE_IDS = [
    'GET /teachers/me/attendance/today',
    'GET /teachers/me/weekly-schedule',
    'GET /teachers/me/weekly-schedule/slot-choices',
    'PUT /teachers/me/weekly-schedule/{course_id}',
    'PUT /teachers/me/weekly-schedule/slots/{day}',
    'DELETE /teachers/me/weekly-schedule/slots/{day}/{course_id}',
    'GET /teachers/me/weekly-schedule/{course_id}/roster',
    'POST /teachers/student-directory/search',
    'GET /teachers/me/class-debtors',
    'GET /teachers/me/remittances',
    'POST /teachers/me/remittances',
    'PATCH /teachers/me/remittances/{transaction_id}',
    'GET /teachers/me/profile',
    'POST /teachers/me/photo',
    'GET /teachers/{teacher_id}/photo',
    'GET' + ' ' + '/teachers/list',
    'GET' + ' ' + '/teachers/list/excel',
    'POST' + ' ' + '/teachers/register',
    'PUT' + ' ' + '/teachers/update/{teacher_id}',
    'GET' + ' ' + '/teachers/{id}/full_profile',
    'GET' + ' ' + '/teachers/{id}/today_summary',
    'POST' + ' ' + '/teachers/{id}/upload_photo',
    'GET' + ' ' + '/teachers/{teacher_id}',
    'GET' + ' ' + '/teachers/{teacher_id}/classes',
    'GET' + ' ' + '/teachers/{teacher_id}/collaboration_summary',
    'GET' + ' ' + '/teachers/{teacher_id}/communication_history',
    'GET' + ' ' + '/teachers/{teacher_id}/incomplete_classes',
    'GET' + ' ' + '/teachers/{teacher_id}/pending_classes',
    'GET' + ' ' + '/teachers/{teacher_id}/pending_settlement',
    'POST' + ' ' + '/teachers/{teacher_id}/settle',
    'GET' + ' ' + '/teachers/{teacher_id}/settlement_history',
    'PUT' + ' ' + '/teachers/{teacher_id}/settlements/{settlement_id}/edit',
    'POST' + ' ' + '/teachers/{teacher_id}/settlements/{settlement_id}/reverse',
]


def test_teachers_route_inventory_is_explicit():
    expected = {route_id(row) for row in routes() if row["handler"].split(".")[1] == 'teachers'}
    assert set(ROUTE_IDS) == expected


def test_teacher_settlement_retry_reversal_and_wallet_effect(client, auth_headers, db):
    """Independent numeric oracle: session 2 is a 300,000 تومان open claim."""
    import models

    teacher_headers = auth_headers["teacher"]
    admin_headers = auth_headers["admin"]
    student = db.get(models.Student, 1)
    wallet_before = (student.wallet_teacher, student.wallet_institute, student.wallet_balance)
    attendance = db.query(models.Attendance).filter(models.Attendance.session_id == 2).one()
    assert attendance.is_billed is False

    pending = client.get("/teachers/1/pending_settlement", headers=teacher_headers)
    assert pending.status_code == 200, pending.text
    pending_body = pending.json()
    session_row = next(row for row in pending_body["pending_sessions"] if row["session_id"] == 2)
    assert session_row["amount"] == 300_000
    assert pending_body["total_amount"] == 300_000

    before_transactions = db.query(models.Transaction).count()
    settled = client.post("/teachers/1/settle", json={"session_ids": [2]}, headers=admin_headers)
    assert settled.status_code == 200, settled.text
    settled_body = settled.json()
    assert settled_body["total_amount"] == 300_000
    assert settled_body["session_count"] == 1
    db.expire_all()
    settlement = db.get(models.Settlement, settled_body["settlement_id"])
    assert settlement.total_amount == 300_000
    assert sorted(json.loads(settlement.session_ids_json)) == [2]
    payout = db.get(models.Transaction, settlement.payout_transaction_id)
    assert payout.amount == -300_000
    assert payout.type == "settlement_payout"
    assert payout.settlement_id == settlement.id
    assert db.query(models.Transaction).count() == before_transactions + 1
    assert db.get(models.Attendance, attendance.id).is_billed is True
    assert (student.wallet_teacher, student.wallet_institute, student.wallet_balance) == wallet_before

    retry = client.post("/teachers/1/settle", json={"session_ids": [2]}, headers=admin_headers)
    assert retry.status_code == 400
    assert db.query(models.Transaction).count() == before_transactions + 1

    reversed_response = client.post(
        f"/teachers/1/settlements/{settlement.id}/reverse",
        params={"reason": "ممیزی برگشت"},
        headers=admin_headers,
    )
    assert reversed_response.status_code == 200, reversed_response.text
    reversal_body = reversed_response.json()
    assert reversal_body["session_ids"] == [2]
    db.expire_all()
    db.refresh(settlement)
    assert settlement.is_reversed is True
    reversal = db.get(models.Transaction, reversal_body["reversal_transaction_id"])
    assert reversal.amount == 300_000
    assert reversal.type == "reversal"
    assert db.get(models.Attendance, attendance.id).is_billed is False
    restored_pending = client.get("/teachers/1/pending_settlement", headers=teacher_headers).json()
    assert next(row for row in restored_pending["pending_sessions"] if row["session_id"] == 2)["amount"] == 300_000

    reverse_retry = client.post(
        f"/teachers/1/settlements/{settlement.id}/reverse",
        params={"reason": "تکرار"},
        headers=admin_headers,
    )
    assert reverse_retry.status_code == 409

    # Restore the fixture so this stateful audit is order-independent.
    db.rollback()
    db.query(models.Transaction).filter(models.Transaction.id.in_([payout.id, reversal.id])).delete(synchronize_session=False)
    db.delete(settlement)
    db.get(models.Attendance, attendance.id).is_billed = False
    db.commit()
    assert db.query(models.Transaction).count() == before_transactions
    assert (student.wallet_teacher, student.wallet_institute, student.wallet_balance) == wallet_before


def test_teacher_self_profile_and_private_avatar_replacement(client, auth_headers, db, tmp_path, monkeypatch):
    from io import BytesIO
    from pathlib import Path

    from PIL import Image

    from models import Teacher, User
    from services.teacher_avatars import avatar_path

    monkeypatch.setenv("KHARAZMI_UPLOAD_ROOT", str(tmp_path))
    path, update = "/teachers/me/profile", "/teachers/me/photo"
    teacher, admin = auth_headers["teacher"], auth_headers["admin"]
    own_image = "/teachers/1/photo"
    record = db.get(Teacher, 1)
    admin_account = db.get(User, 1)
    before, branch = record.profile_image, admin_account.branch_id

    def png(color):
        buffer = BytesIO()
        img = Image.new("RGB", (22, 30), color)
        exif = Image.Exif()
        exif[270] = "private-test-metadata"
        img.save(buffer, "PNG", exif=exif)
        return buffer.getvalue()

    def post(data, headers=teacher):
        return client.post(update, headers=headers, files={"file": ("photo.png", data, "image/png")})

    try:
        record.profile_image = None
        db.commit()
        for role in ("admin", "secretary", "student", "parent"):
            assert client.get(path, headers=auth_headers[role]).status_code == 403
            assert post(png("red"), auth_headers[role]).status_code == 403
        assert client.get(path).status_code == 401
        assert client.get(own_image).status_code == 401
        info = client.get(path, headers=teacher).json()
        assert info == {"teacher_id": 1, "name": "رضا فعال", "mobile": record.mobile,
                        "national_code": record.national_code, "birth_date": record.birth_date}
        assert client.get(own_image, headers=teacher).status_code == 404
        assert client.get("/teachers/2/photo", headers=teacher).status_code == 403
        assert post(b"not an image").status_code == 400
        assert post(b"\x89PNG\r\n\x1a\n").status_code == 400
        assert post(b"X" * (5 * 1024 * 1024 + 1)).status_code == 400
        assert not list(tmp_path.glob("teacher_avatars/*"))

        legacy = tmp_path / "profiles" / "legacy_teacher.png"
        legacy.parent.mkdir()
        legacy.write_bytes(png("blue"))
        record.profile_image = legacy.name
        db.commit()
        assert client.get(own_image, headers=admin).content == legacy.read_bytes()

        result = post(png("red"))
        assert result.status_code == 200, result.text
        db.refresh(record)
        first = avatar_path(record.profile_image)
        assert first is not None and legacy.exists()
        response = client.get(own_image, headers=teacher)
        assert response.content == first.read_bytes()
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["content-type"] == "image/jpeg"
        assert response.content == client.get(own_image, headers=admin).content
        assert record.profile_image == client.get("/teachers/1/full_profile", headers=admin).json()["info"]["profile_image"]
        with Image.open(BytesIO(response.content)) as decoded:
            assert decoded.size == (22, 30) and not decoded.getexif()
        assert client.get(f"/uploads/{first.name}", headers=teacher).status_code == 404
        assert client.get(own_image, headers=auth_headers["student"]).status_code == 403
        admin_account.branch_id = 2
        db.commit()
        assert client.get(own_image, headers=admin).status_code == 404

        assert post(b"bad replacement").status_code == 400
        assert client.get(own_image, headers=teacher).content == response.content
        assert post(png("green")).status_code == 200
        assert not first.exists()
        assert client.get(own_image, headers=teacher).content != response.content
        assert client.get(path, headers=teacher).json() == info
        assert len(list((Path(tmp_path) / "teacher_avatars").iterdir())) == 1
    finally:
        db.rollback()
        record.profile_image, admin_account.branch_id = before, branch
        db.commit()


def test_private_avatar_keeps_existing_file_when_database_commit_fails(db, tmp_path, monkeypatch):
    from io import BytesIO

    import pytest
    from PIL import Image

    from models import Teacher
    from services.teacher_avatars import avatar_path, replace_avatar

    monkeypatch.setenv("KHARAZMI_UPLOAD_ROOT", str(tmp_path))
    teacher = db.get(Teacher, 1)
    previous = teacher.profile_image
    data = BytesIO()
    Image.new("RGB", (2, 2), "green").save(data, "PNG")
    try:
        replace_avatar(db, teacher, data.getvalue())
        db.refresh(teacher)
        uploaded = teacher.profile_image
        path = avatar_path(uploaded)
        assert path is not None

        def commit_failed():
            raise RuntimeError("simulated database commit failure")

        with monkeypatch.context() as patch:
            patch.setattr(db, "commit", commit_failed)
            with pytest.raises(RuntimeError, match="simulated database commit failure"):
                replace_avatar(db, teacher, data.getvalue())
        assert teacher.profile_image == uploaded
        assert path.is_file()
        assert list((tmp_path / "teacher_avatars").iterdir()) == [path]
    finally:
        db.rollback()
        teacher.profile_image = previous
        db.commit()


def test_teacher_dashboard_directory_is_minimal_and_branch_scoped(client, auth_headers):
    route = '/teachers/student-directory/search'
    teacher = auth_headers['teacher']
    response = client.post(route, json={'q': '۰۰۲۰۰۰۰۰۰۱'}, headers=teacher)
    assert response.status_code == 200, response.text
    assert len(response.json()) == 1
    assert set(response.json()[0]) == {'full_name', 'guardian_name', 'phone'}
    assert response.json()[0]['guardian_name'] == 'پدر تست'
    for national_code in ('002000000', '0020000003', '0020000004'):
        assert client.post(route, json={'q': national_code}, headers=teacher).json() == []
    assert client.post(route, json={'q': 'تست'}, headers=auth_headers['student']).status_code == 403
    assert client.get('/teachers/me/class-debtors?side=institute', headers=teacher).status_code == 200
    assert client.get('/teachers/me/class-debtors?side=teacher', headers=auth_headers['student']).status_code == 403


def test_teacher_class_surname_filter_uses_roster_not_first_name(client, auth_headers):
    teacher = auth_headers['teacher']
    route = '/teachers/1/classes'
    result = client.get(route, params={'student_last_name': 'تست 4'}, headers=teacher)
    assert result.status_code == 200, result.text
    assert [row['id'] for row in result.json()] == [1]
    assert client.get(route, params={'student_last_name': 'دانش‌آموز'}, headers=teacher).json() == []
    assert client.get('/teachers/2/classes', params={'student_last_name': 'تست'}, headers=teacher).status_code == 403
    assert client.get(route, params={'student_last_name': '%'}, headers=teacher).json() == []


def test_teacher_events_summary_is_opt_in_and_owner_only(client, auth_headers):
    route = '/teachers/1/today_summary'
    teacher = auth_headers['teacher']
    baseline = client.get(route, headers=teacher)
    assert baseline.status_code == 200 and 'events_summary' not in baseline.json()
    requested = client.get(route, params={'include_events': 'true'}, headers=teacher)
    assert requested.status_code == 200, requested.text
    assert set(requested.json()['events_summary']) == {
        'active_classes', 'completed_classes', 'sessions_today', 'sessions_week', 'sessions_month',
        'teacher_unsettled_month', 'institute_unsettled_month',
    }
    for role in ('student', 'admin'):
        assert client.get(route, params={'include_events': 'true'}, headers=auth_headers[role]).status_code == 403
    assert client.get('/teachers/2/today_summary', params={'include_events': 'true'}, headers=teacher).status_code == 403


def test_teacher_weekly_schedule_validates_scope_and_90_minute_slots(client, auth_headers, db, request):
    import models
    from .conftest import restore_tables

    tables = ('ActivityLog', 'Course')
    before = {table.name: db.execute(table.select()).all() for table in (getattr(models, n).__table__ for n in tables)}
    request.addfinalizer(lambda: restore_tables(db, before, tables))
    route = '/teachers/me/weekly-schedule'
    teacher = auth_headers['teacher']
    initial = client.get(route, headers=teacher)
    assert initial.status_code == 200, initial.text
    assert 1 in {row['id'] for row in initial.json()['classes']}
    assert client.get(route, headers=auth_headers['student']).status_code == 403
    for role in ('admin', 'parent'):
        assert client.put(f'{route}/1', headers=auth_headers[role], json={'days': [6], 'start_minute': 1230}).status_code == 403
    assert client.get(f'{route}/3/roster', headers=teacher).status_code == 404
    assert client.put(f'{route}/3', headers=teacher, json={'days': [6], 'start_minute': 1230}).status_code == 404
    for days, minute in (([1], 800), ([3], 1240), ([1, 1], 480), ([7], 480), ([6], 1290)):
        assert client.put(f'{route}/1', headers=teacher, json={'days': days, 'start_minute': minute}).status_code == 422
    saved = client.put(f'{route}/1', headers=teacher, json={'days': [6, 1], 'start_minute': 1260})
    assert saved.status_code == 200, saved.text
    row = next(row for row in client.get(route, headers=teacher).json()['classes'] if row['id'] == 1)
    assert (row['days'], row['start_minute'], row['end_minute']) == ([1, 6], 1260, 1350)
    conflict = client.put(f'{route}/5', headers=teacher, json={'days': [3, 6], 'start_minute': 1200})
    assert conflict.status_code == 409, conflict.text
    assert next(row for row in client.get(route, headers=teacher).json()['classes'] if row['id'] == 5)['days'] == [0, 2]
    assert client.put(f'{route}/5', headers=teacher, json={'days': [6], 'start_minute': 1140}).status_code == 200
    roster = client.get(f'{route}/1/roster', headers=teacher)
    assert roster.status_code == 200, roster.text
    assert roster.json()['sessions_held'] == 1
    assert all(set(row) == {'name', 'code', 'sessions_recorded', 'sessions_present'} for row in roster.json()['students'])
    assert any(row['sessions_present'] for row in roster.json()['students'])


def test_teacher_class_cards_count_distinct_active_students_without_finance(client, auth_headers, db, request, monkeypatch):
    import models
    from routers import teachers
    from .conftest import restore_tables

    tables = ('Enrollment', 'Student', 'Course')
    before = {table.name: db.execute(table.select()).all() for table in (getattr(models, n).__table__ for n in tables)}
    request.addfinalizer(lambda: restore_tables(db, before, tables))
    db.add_all([models.Course(id=991, title='کلاس دخترانه', code='000991', teacher_id=1, gender_type='دخترانه'),
                models.Course(id=992, title='کلاس بدون عضو', code='000992', teacher_id=1, gender_type=None)])
    db.add_all([models.Student(id=991, first_name='نگار', last_name='فهرست'),
                models.Student(id=992, first_name='بهار', last_name='فهرست', is_suspended=True),
                models.Student(id=993, first_name='دیبا', last_name='فهرست', is_deleted=True)])
    db.flush()
    db.add_all([models.Enrollment(course_id=991, student_id=991), models.Enrollment(course_id=991, student_id=991),
                models.Enrollment(course_id=991, student_id=992), models.Enrollment(course_id=991, student_id=993),
                models.Enrollment(course_id=992, student_id=991, is_suspended=True),
                models.Enrollment(course_id=992, student_id=991, is_deleted=True)])
    db.commit()

    def fail_financial_lookup(*args, **kwargs):
        raise AssertionError('Class card summaries must not compute balances')

    teacher = auth_headers['teacher']
    full = client.get('/teachers/1/classes', headers=teacher)
    assert full.status_code == 200, full.text
    full_cards = {row['id']: row for row in full.json()}
    assert (full_cards[991]['student_count'], full_cards[991]['gender_type']) == (1, 'دخترانه')
    assert (full_cards[992]['student_count'], full_cards[992]['gender_type']) == (0, None)
    assert 'students_preview' in full_cards[991] and 'debt_to_teacher' in full_cards[991]

    monkeypatch.setattr(teachers, 'calculate_enrollment_debt_breakdown', fail_financial_lookup)
    query = {'card_summary': 'true'}
    response = client.get('/teachers/1/classes', params=query, headers=teacher)
    assert response.status_code == 200, response.text
    by_id = {row['id']: row for row in response.json()}
    assert set(by_id[991]) == {'id', 'title', 'code', 'gender_type', 'student_count', 'is_admin_approved', 'is_suspended'}
    assert (by_id[991]['student_count'], by_id[991]['gender_type']) == (1, 'دخترانه')
    assert (by_id[992]['student_count'], by_id[992]['gender_type']) == (0, None)
    filtered = client.get('/teachers/1/classes', params={**query, 'student_last_name': 'فهرست'}, headers=teacher)
    assert [row['id'] for row in filtered.json() if row['id'] == 991] == [991]
    assert all(row['student_count'] == 1 for row in filtered.json() if row['id'] == 991)
    assert client.get('/teachers/2/classes', params=query, headers=teacher).status_code == 403
    assert client.get('/teachers/1/classes', params=query, headers=auth_headers['student']).status_code == 403


def test_weekly_slot_assignment_and_replacement_preserve_other_days_and_roll_back(client, auth_headers, db, request):
    import models
    from .conftest import restore_tables

    tables = ('ActivityLog', 'Course')
    snapshot = {table.name: db.execute(table.select()).all() for table in (getattr(models, n).__table__ for n in tables)}
    request.addfinalizer(lambda: restore_tables(db, snapshot, tables))
    db.add_all([
        models.Course(id=991, teacher_id=1, class_time='08:00-09:30', days_of_week='شنبه,جمعه'),
        models.Course(id=992, teacher_id=1),
        models.Course(id=993, teacher_id=1, class_time='09:30-11:00', days_of_week='دوشنبه'),
        models.Course(id=994, teacher_id=1, class_time='08:30-10:00', days_of_week='شنبه'),
        models.Course(id=995, teacher_id=2),
    ])
    db.commit()
    path = '/teachers/me/weekly-schedule/slots'
    teacher = auth_headers['teacher']
    body = {'course_id': 992, 'start_minute': 480}

    def call(day, **params):
        return client.put(f'{path}/{day}', json={**body, **params}, headers=teacher)

    assert client.put(f'{path}/6', json=body, headers=auth_headers['student']).status_code == 403
    assert call(7).status_code == 422
    assert call(6, start_minute=1290).status_code == 422
    assert call(6, course_id=995).status_code == 404
    assert call(6, previous_course_id=995).status_code == 404
    assert call(6).status_code == 409  # Already occupied.
    assert call(0, previous_course_id=991).status_code == 409  # Another class overlaps after removing the old slot.
    assert call(6, previous_course_id=991, start_minute=570).status_code == 409  # Stale slot.
    db.expire_all()
    assert db.get(models.Course, 991).days_of_week == 'شنبه,جمعه'
    assert not db.get(models.Course, 992).days_of_week or db.get(models.Course, 992).days_of_week == 'نامشخص'

    changed = call(6, previous_course_id=991)
    assert changed.status_code == 200, changed.text
    added = call(5)
    assert added.status_code == 200, added.text
    db.expire_all()
    assert db.get(models.Course, 991).days_of_week == 'شنبه'
    assert db.get(models.Course, 991).class_time == '08:00-09:30'
    assert db.get(models.Course, 992).days_of_week == 'پنج‌شنبه,جمعه'
    assert db.get(models.Course, 992).class_time == '08:00-09:30'
    assert db.get(models.Course, 993).days_of_week == 'دوشنبه'


def test_weekly_slot_choices_show_matching_students_metadata_and_unavailable_classes(client, auth_headers, db, request):
    import models
    from .conftest import restore_tables

    tables = ('Enrollment', 'Student', 'Course')
    snapshot = {table.name: db.execute(table.select()).all() for table in (getattr(models, n).__table__ for n in tables)}
    request.addfinalizer(lambda: restore_tables(db, snapshot, tables))
    db.add_all([models.Course(id=991, teacher_id=1, title='ریاضی نهم', code='881991', gender_type='خانم'),
                models.Course(id=992, teacher_id=1, title='ریاضی نهم', code='881992', gender_type='آقا',
                              class_time='09:30-11:00', days_of_week='دوشنبه'),
                models.Course(id=993, teacher_id=2, title='کلاس معلم دیگر', code='881993'),
                models.Course(id=994, teacher_id=1, title='کلاس شعبه دیگر', branch_id=2, code='881994'),
                models.Course(id=995, teacher_id=1, title='کلاس فعلی', code='881995',
                              class_time='08:00-09:30', days_of_week='شنبه')])
    db.add_all([models.Student(id=991, first_name='مریم', last_name='ملكی', branch_id=1),
                models.Student(id=992, first_name='بهار', last_name='آزمون', branch_id=1),
                models.Student(id=993, first_name='تعلیقی', last_name='صرفاً', is_suspended=True, branch_id=1),
                models.Student(id=994, first_name='پنهان', last_name='شعبه', branch_id=2)])
    db.flush()
    db.add_all([models.Enrollment(course_id=991, student_id=991), models.Enrollment(course_id=991, student_id=991),
                models.Enrollment(course_id=991, student_id=992), models.Enrollment(course_id=991, student_id=993),
                models.Enrollment(course_id=991, student_id=994), models.Enrollment(course_id=992, student_id=991),
                models.Enrollment(course_id=993, student_id=991), models.Enrollment(course_id=994, student_id=991)])
    db.commit()
    path = '/teachers/me/weekly-schedule/slot-choices'
    own = auth_headers['teacher']
    params = {'day': 0, 'start_minute': 480, 'previous_course_id': 995}

    def choices(query='', **overrides):
        filters = {k: v for k, v in {**params, 'q': query, **overrides}.items() if v is not None}
        response = client.get(path, params=filters, headers=own)
        assert response.status_code == 200, response.text
        return {row['id']: row for row in response.json()['classes']}

    assert client.get(path, params=params).status_code == 401
    assert client.get(path, params=params, headers=auth_headers['student']).status_code == 403
    for invalid in ({'day': 7}, {'start_minute': 525}, {'q': 'a' * 101}):
        assert client.get(path, params={**params, **invalid}, headers=own).status_code == 422
    rows = choices('مريم ملکی')
    assert list(rows) == [991, 992]
    assert rows[991]['student_count'] == 2  # Distinct, active and in scope, independent of search.
    assert rows[991]['matched_students'] == ['مریم ملكی']
    assert rows[991]['match_count'] == 1
    assert rows[991]['gender_type'] == 'دخترانه' and rows[991]['unavailable_reason'] is None
    assert rows[992]['gender_type'] == 'پسرانه' and rows[992]['unavailable_reason'] is None and rows[992]['scheduled']
    assert list(choices('ملک')) == [991, 992]
    assert list(choices('۸۸۱۹۹۱')) == [991]
    assert list(choices('ریاضی 881992')) == [992]
    assert choices('تعلیقی') == choices('پنهان') == choices('%') == {}
    assert choices()[991]['matched_students'] == []
    assert choices()[995]['unavailable_reason'] == 'current'
    assert client.get(path, params={**params, 'previous_course_id': 994}, headers=own).status_code == 404
    assert client.get(path, params={**params, 'previous_course_id': 992}, headers=own).status_code == 409
    assert choices(previous_course_id=None)[991]['unavailable_reason'] == 'overlap'
    preview = client.get('/teachers/me/weekly-schedule/991/roster', headers=own)
    assert {row['name'] for row in preview.json()['students']} == {'مریم ملكی', 'بهار آزمون'}


def test_weekly_slot_removal_only_unschedules_the_confirmed_occurrence(client, auth_headers, db, request):
    import models
    from .conftest import restore_tables

    tables = ('ActivityLog', 'Attendance', 'SessionLog', 'Enrollment', 'Student', 'Course')
    snapshot = {table.name: db.execute(table.select()).all() for table in (getattr(models, n).__table__ for n in tables)}
    request.addfinalizer(lambda: restore_tables(db, snapshot, tables))
    db.add_all([
        models.Course(id=991, teacher_id=1, title='ریاضی نهم', code='999991', days_of_week='شنبه,جمعه', class_time='۰۸:۰۰–۰۹:۳۰'),
        models.Course(id=992, teacher_id=2, days_of_week='شنبه', class_time='08:00-09:30'),
        models.Course(id=993, teacher_id=1, branch_id=2, days_of_week='شنبه', class_time='08:00-09:30'),
        models.Course(id=994, teacher_id=1, days_of_week='دوشنبه', class_time='14:00-15:00'),
        models.Student(id=991, first_name='نمونه', branch_id=1),
    ])
    db.flush()
    db.add_all([models.Enrollment(id=991, course_id=991, student_id=991), models.SessionLog(id=991, course_id=991, date='1405/10/01')])
    db.flush()
    db.add(models.Attendance(id=991, session_id=991, student_id=991, status='Present'))
    db.commit()

    path = '/teachers/me/weekly-schedule/slots'
    teacher = auth_headers['teacher']
    params = {'start_minute': 480, 'end_minute': 570}
    assert client.delete(f'{path}/0/991', params=params).status_code == 401
    assert client.delete(f'{path}/0/991', params=params, headers=auth_headers['student']).status_code == 403

    def remove(day, course=991, **times):
        return client.delete(f'{path}/{day}/{course}', params={**params, **times}, headers=teacher)

    assert remove(7).status_code == 422
    assert remove(0, 0).status_code == 422
    assert remove(0, end_minute=480).status_code == 422
    assert remove(0, 992).status_code == remove(0, 993).status_code == 404
    assert remove(1).status_code == remove(0, end_minute=600).status_code == 409
    db.expire_all()
    assert db.get(models.Course, 991).days_of_week == 'شنبه,جمعه'
    result = remove(0)
    assert result.status_code == 200, result.text
    assert remove(0).status_code == 409
    db.expire_all()
    assert db.get(models.Course, 991).days_of_week == 'جمعه'
    assert db.get(models.Course, 991).class_time == '۰۸:۰۰–۰۹:۳۰'
    assert remove(6).status_code == 200
    assert remove(2, 994, start_minute=840, end_minute=900).status_code == 200  # Legacy non-assignable slot.
    db.expire_all()
    course = db.get(models.Course, 991)
    assert (course.days_of_week, course.class_time) == ('نامشخص', 'نامشخص')
    assert not course.is_deleted and course.title == 'ریاضی نهم' and course.code == '999991'
    assert db.get(models.Enrollment, 991).course_id == db.get(models.SessionLog, 991).course_id == course.id
    assert db.get(models.Attendance, 991).status == 'Present'
    assert db.query(models.ActivityLog).filter_by(target_id=991, action='teacher_weekly_slot_removed').count() == 2
    roster = client.get('/teachers/me/weekly-schedule/991/roster', headers=teacher).json()
    assert roster['sessions_held'] == 1 and roster['students'][0]['sessions_present'] == 1
    rows = client.get('/teachers/me/weekly-schedule', headers=teacher).json()['classes']
    assert next(row for row in rows if row['id'] == 991)['days'] == []


def test_last_weekly_slot_is_searchable_assignable_and_removable(client, auth_headers, db, request):
    import models
    from .conftest import restore_tables

    tables = ('ActivityLog', 'Course')
    snapshot = {table.name: db.execute(table.select()).all() for table in (getattr(models, n).__table__ for n in tables)}
    request.addfinalizer(lambda: restore_tables(db, snapshot, tables))
    db.add(models.Course(id=991, teacher_id=1, title='کلاس پایانی'))
    db.commit()
    path = '/teachers/me/weekly-schedule'
    headers = auth_headers['teacher']
    filters = {'day': 6, 'start_minute': 1260, 'q': 'کلاس پایانی'}
    choices = client.get(f'{path}/slot-choices', params=filters, headers=headers)
    assert choices.status_code == 200, choices.text
    assert [(row['id'], row['unavailable_reason']) for row in choices.json()['classes']] == [(991, None)]
    assert client.get(f'{path}/slot-choices', params={**filters, 'start_minute': 1290}, headers=headers).status_code == 422
    assert client.put(f'{path}/slots/6', json={'course_id': 991, 'start_minute': 1260}, headers=headers).status_code == 200
    rows = client.get(path, headers=headers).json()['classes']
    row = next(row for row in rows if row['id'] == 991)
    assert (row['days'], row['start_minute'], row['end_minute']) == ([6], 1260, 1350)
    assert client.delete(f'{path}/slots/6/991', params={'start_minute': 1260, 'end_minute': 1350}, headers=headers).status_code == 200


def test_same_class_can_hold_multiple_times_without_moving_its_schedule(client, auth_headers, db, request):
    import models
    from .conftest import restore_tables

    tables = ('ActivityLog', 'CourseWeeklySlot', 'Course')
    snapshot = {table.name: db.execute(table.select()).all() for table in (getattr(models, n).__table__ for n in tables)}
    request.addfinalizer(lambda: restore_tables(db, snapshot, tables))
    db.add_all([models.Course(id=991, teacher_id=1, title='ریاضی هفتم', class_time='08:00-09:30', days_of_week='پنج‌شنبه'),
                models.Course(id=992, teacher_id=1, title='علوم', class_time='15:00-16:30', days_of_week='پنج‌شنبه')])
    db.commit()
    path = '/teachers/me/weekly-schedule'
    teacher = auth_headers['teacher']

    def picker(start, previous=None):
        params = {'day': 5, 'start_minute': start}
        if previous:
            params['previous_course_id'] = previous
        response = client.get(f'{path}/slot-choices', headers=teacher, params=params)
        assert response.status_code == 200, response.text
        return {row['id']: row for row in response.json()['classes']}

    def assign(start, course, previous=None):
        return client.put(f'{path}/slots/5', headers=teacher, json={
            'course_id': course, 'start_minute': start, 'previous_course_id': previous,
        })

    def remove(course, start):
        return client.delete(f'{path}/slots/5/{course}', headers=teacher,
                             params={'start_minute': start, 'end_minute': start + 90})

    def schedule(course):
        return next(row for row in client.get(path, headers=teacher).json()['classes'] if row['id'] == course)

    assert picker(570)[991]['scheduled'] and picker(570)[991]['unavailable_reason'] is None
    assert assign(570, 991).status_code == 200  # Same day, different non-overlapping hour.
    later = {'day': 5, 'start_minute': 570, 'end_minute': 660}
    row = schedule(991)
    assert (row['days'], row['start_minute'], row['end_minute'], row['extra_slots']) == ([5], 480, 570, [later])
    assert picker(600)[991]['unavailable_reason'] == picker(600)[992]['unavailable_reason'] == 'overlap'
    assert assign(600, 991).status_code == assign(600, 992).status_code == 409
    assert assign(570, 991).status_code == 409  # Duplicate does not create another row.
    assert picker(570, 991)[991]['unavailable_reason'] == 'current'
    assert picker(570, 991)[992]['unavailable_reason'] is None
    assert assign(570, 992, 991).status_code == 200  # Replace the extra occurrence with another scheduled class.
    assert schedule(991)['extra_slots'] == [] and schedule(991)['start_minute'] == 480
    assert schedule(992)['extra_slots'] == [later] and schedule(992)['start_minute'] == 900
    assert remove(992, 900).status_code == 200  # Promote the remaining extra when deleting the primary.
    assert schedule(992)['extra_slots'] == [] and schedule(992)['start_minute'] == 570
    assert remove(992, 570).status_code == 200 and schedule(992)['days'] == []
    assert schedule(991)['start_minute'] == 480
