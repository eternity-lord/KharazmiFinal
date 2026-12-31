"""Attendance picker: conjunctive search, full rosters and actor scoping at the API boundary."""
from .conftest import restore_tables

PATH = '/attendance/class-picker'


def test_picker_combines_filters_without_leaking_other_classes(client, auth_headers, db, request, frozen_server_clock):
    from datetime import timedelta

    import models
    from today_summary import jalali_date_string

    tables = ('Attendance', 'SessionLog', 'Enrollment', 'Student', 'Course', 'Teacher', 'User', 'Branch')
    before = {table.name: db.execute(table.select()).all() for table in (getattr(models, n).__table__ for n in tables)}
    request.addfinalizer(lambda: restore_tables(db, before, tables))

    def actor(role):
        token = auth_headers[role]['Authorization'].split()[1]
        return db.query(models.UserSession).filter_by(token=token).one()

    owner_id = actor('teacher').teacher_id
    assert owner_id is not None
    db.get(models.Teacher, owner_id).first_name = 'كيان'  # Compare both scripts and full names.
    db.get(models.Teacher, owner_id).last_name = 'موسوی'
    db.add_all([models.Branch(id=871, name='شعبهٔ آزمون'), models.Branch(id=872, name='شعبهٔ دیگر')])
    db.flush()
    db.get(models.User, actor('admin').user_id).branch_id = 871
    db.get(models.User, actor('secretary').user_id).branch_id = 871
    db.add(models.Teacher(id=872, first_name='کیان', last_name='موسوی', branch_id=871))
    db.add_all([
        models.Student(id=871, first_name='نگار', last_name='محمدي'),
        models.Student(id=872, first_name='پارسا', last_name='رضایی'),
        models.Student(id=873, first_name='ثبت‌نام', last_name='بایگانی'),
        models.Student(id=874, first_name='فرد', last_name='معلق', is_suspended=True),
    ])
    db.flush()
    for ident, branch, teacher, grade, paused in [
        (871, 871, owner_id, 'نهم', False), (872, 871, owner_id, 'دهم', False),
        (873, 872, 872, 'یازدهم', False), (874, 871, owner_id, 'نهم', True),
        (875, 871, 872, 'نهم', False), (876, 872, owner_id, 'نهم', False),
    ]:
        db.add(models.Course(id=ident, title=f'کلاس {ident}', code=f'00{ident}', branch_id=branch,
                             teacher_id=teacher, grade_level=grade, is_paused=paused, is_admin_approved=ident != 876))
    db.flush()
    db.add_all([
        models.Enrollment(course_id=871, student_id=871), models.Enrollment(course_id=871, student_id=871),
        models.Enrollment(course_id=871, student_id=872),
        models.Enrollment(course_id=871, student_id=873, is_deleted=True),
        models.Enrollment(course_id=871, student_id=874),
        models.Enrollment(course_id=872, student_id=871),
        models.Enrollment(course_id=873, student_id=871),
        models.Enrollment(course_id=874, student_id=871),
        models.Enrollment(course_id=875, student_id=872),
    ])
    db.commit()

    def get(role='admin', **params):
        response = client.get(PATH, headers=auth_headers[role], params=params)
        response.raise_for_status()
        return response.json()

    assert client.get(PATH).status_code == 401
    for role in ('student', 'parent'):
        assert client.get(PATH, headers=auth_headers[role]).status_code == 403
    assert client.get(PATH, headers=auth_headers['teacher'], params={'teacher': 'موسوی'}).status_code == 403
    initial = get(limit=1)
    assert initial['total'] == 3 and initial['grades'] == ['دهم', 'نهم'] and initial['can_filter_teacher']
    assert initial['classes'][0]['students'] is None
    assert 'session_count' not in initial['classes'][0] and 'attendance_taken_today' not in initial['classes'][0]
    next_page = get(limit=1, offset=1)
    assert next_page['classes'][0]['id'] == 872
    assert get(student='محمدی')['total'] == 2
    assert get(grade='نهم')['total'] == 2
    assert get(teacher='کیان موسوی')['total'] == 3
    both = get(teacher='کیان موسوی', student='نگار محمدی', grade='نهم')
    row, = both['classes']
    assert row['id'] == 871 and row['code'] == '00871' and row['student_count'] == 2
    assert {member['name']: member['matches'] for member in row['students']} == {'نگار محمدي': True, 'پارسا رضایی': False}
    for no_match in ('%', '_', 'بایگانی', 'معلق', 'نگار رضایی'):
        assert get(student=no_match)['classes'] == []
    own = get('teacher', grade='نهم')
    assert not own['can_filter_teacher'] and [item['id'] for item in own['classes']] == [871]
    assert 'یازدهم' not in get('secretary')['grades']
    # The new guided mode excludes pending/suspended classes as well as paused,
    # archived, out-of-branch and other-teacher matches. It counts the full roster,
    # not just the pupil who matched or the ten names on a management card.
    db.add(models.Teacher(id=879, first_name='سارا', last_name='حسینی', branch_id=871))
    db.flush()
    db.add_all([
        models.Course(id=877, title='کلاس منتظر تأیید', code='00877', branch_id=871,
                      teacher_id=owner_id, is_admin_approved=False),
        models.Course(id=878, title='کلاس معلق', code='00878', branch_id=871,
                      teacher_id=owner_id, is_admin_approved=True, is_suspended=True),
        models.Course(id=879, title='کلاس معلم دیگر', code='00879', branch_id=871,
                      teacher_id=879, is_admin_approved=True),
    ])
    db.add_all(models.Student(id=ident, first_name='دانش‌آموز', last_name=f'نمونه {ident}')
               for ident in range(881, 892))
    db.flush()
    db.add_all(models.Enrollment(course_id=ident, student_id=871) for ident in (877, 878, 879))
    db.add_all(models.Enrollment(course_id=871, student_id=ident) for ident in range(881, 892))
    db.commit()

    today = frozen_server_clock
    today_jalali = jalali_date_string(today).translate(str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹'))
    completed = models.SessionLog(course_id=871, date=today_jalali)
    yesterday = models.SessionLog(course_id=871, date=(today - timedelta(days=1)).isoformat())
    deleted = models.SessionLog(course_id=871, date=today_jalali, is_deleted=True)
    empty_today = models.SessionLog(course_id=872, date=today.isoformat())
    running = models.SessionLog(course_id=872, date=today_jalali, status='Running')
    db.add_all([completed, yesterday, deleted, empty_today, running])
    db.flush()
    db.add_all([
        models.Attendance(session_id=completed.id, student_id=871, status='Absent'),
        models.Attendance(session_id=deleted.id, student_id=871, status='Present'),
        models.Attendance(session_id=empty_today.id, student_id=871, status='Present', is_deleted=True),
        models.Attendance(session_id=running.id, student_id=871, status='Present'),
    ])
    db.commit()

    own_unfiltered = {row['id']: row for row in get('teacher')['classes']}
    assert 875 not in own_unfiltered
    assert len(own_unfiltered[871]['students']) == own_unfiltered[871]['student_count'] == 13
    assert all(set(member) == {'name', 'matches'} for member in own_unfiltered[871]['students'])
    assert own_unfiltered[871]['session_count'] == 2 and own_unfiltered[871]['attendance_taken_today'] is True
    assert own_unfiltered[872]['session_count'] == 1 and own_unfiltered[872]['attendance_taken_today'] is False

    guided = get(teacher='کيان موسوی', student='نگار محمدی', active_only=True)['classes']
    assert {row['id']: row['student_count'] for row in guided} == {871: 13, 872: 1}
    assert get('teacher', student='نگار محمدی', active_only=True)['total'] == 2

    def management(role='admin', **params):
        response = client.get('/classes/list', headers=auth_headers[role], params=params)
        response.raise_for_status()
        return response.json()

    filters = {'teacher_name': 'کيان موسوی', 'student_name': 'نگار محمدی', 'active_only': True}
    for role in ('admin', 'secretary'):
        results = management(role, **filters)
        assert {row['id']: row['student_count'] for row in results} == {871: 13, 872: 1}
        assert len(next(row for row in results if row['id'] == 871)['students_preview']) == 10
    for role in ('teacher', 'student', 'parent'):
        assert client.get('/classes/list', headers=auth_headers[role], params=filters).status_code == 403
    assert management(teacher_name='کیان موسوی', student_name='نگار رضایی', active_only=True) == []
    assert management(teacher_name='کیان موسوی', student_name='%_', active_only=True) == []
    assert [row['id'] for row in management(q='00878')] == [878]  # legacy management still finds suspended classes

    db.get(models.User, actor('secretary').user_id).branch_id = None
    db.commit()
    assert client.get(PATH, headers=auth_headers['secretary']).status_code == 403
    assert client.get('/classes/list', headers=auth_headers['secretary'], params=filters).status_code == 403
