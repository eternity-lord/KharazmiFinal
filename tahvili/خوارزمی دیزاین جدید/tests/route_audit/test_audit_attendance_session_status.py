from datetime import timedelta

from .conftest import restore_tables


def test_session_status_is_owner_scoped_and_counts_only_completed_sessions(client, auth_headers, db,
                                                                          request, frozen_server_clock):
    import models
    from today_summary import jalali_date_string

    path = '/attendance/classes/1/session-status'
    teacher = auth_headers['teacher']
    today = frozen_server_clock
    jalali_today = jalali_date_string(today)
    for role in ('admin', 'secretary', 'student', 'parent'):
        assert client.get(path, headers=auth_headers[role]).status_code == 403
    assert client.get('/attendance/classes/3/session-status', headers=teacher).status_code == 404
    assert client.get('/attendance/classes/4/session-status', headers=teacher).status_code == 404
    assert client.get(path, headers=teacher, params={'date': 'bad'}).status_code == 422
    assert client.get(path, headers=teacher, params={'session_code': 5002}).status_code == 404
    initial = client.get(path, headers=teacher)
    assert initial.status_code == 200, initial.text
    assert initial.json() == {'kind': 'new', 'date': jalali_today, 'is_today': True, 'number': 2, 'session_code': None}
    historical = client.get(path, headers=teacher, params={'date': '۱۴۰۵/۰۶/۱۰'}).json()
    assert historical == {'kind': 'registered', 'date': '1405/06/10', 'is_today': False, 'number': 1, 'session_code': 5001}
    assert client.get(path, headers=teacher, params={'date': '1405/06/09'}).json()['kind'] == 'past'
    edit = client.get(path, headers=teacher, params={'session_code': 5001}).json()
    assert edit == {'kind': 'edit', 'date': '1405/06/10', 'is_today': False, 'number': 1, 'session_code': None}

    tables = ('Attendance', 'SessionLog')
    before = {table.name: db.execute(table.select()).all() for table in (getattr(models, n).__table__ for n in tables)}
    request.addfinalizer(lambda: restore_tables(db, before, tables))
    db.add_all([
        models.SessionLog(id=991, session_code=5991, course_id=1, date=jalali_date_string(today - timedelta(days=1)), status='InProgress'),
        models.SessionLog(id=992, session_code=5992, course_id=1, date=today.isoformat(), status='Finished'),
    ])
    db.commit()
    assert client.get(path, headers=teacher).json()['kind'] == 'blocked'  # not falsely marked as attendance
    db.add(models.Attendance(session_id=992, student_id=1, status='Absent'))
    db.commit()
    response = client.get(path, headers=teacher).json()
    assert response == {'kind': 'registered', 'date': jalali_today, 'is_today': True, 'number': 2, 'session_code': 5992}
    duplicate = client.post('/attendance/submit_session', headers=teacher, json={
        'course_id': 1, 'date': jalali_today, 'items': [{'student_id': 1, 'status': 'Present'}],
    })
    assert duplicate.status_code == 409, duplicate.text
    assert db.query(models.SessionLog).filter_by(course_id=1, date=jalali_today).count() == 0
    db.get(models.SessionLog, 992).is_deleted = True
    db.commit()
    assert client.get(path, headers=teacher).json() == initial.json()
