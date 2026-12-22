"""Archive and restore an existing person's records without moving any money."""
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import models
from dependencies import check_admin_access, get_current_user, get_db
from routers import admin, people_archive

BASE = '/admin/people_archive'


@pytest.fixture
def world(tmp_path):
    # Intentionally no SQLite FK enforcement: the purge predicates must protect
    # older databases where the relationship is only declared in the application.
    engine = create_engine(f'sqlite:///{tmp_path / "legacy_people.db"}')
    models.Base.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(people_archive.router)

    def session():
        with Session(engine) as db:
            yield db

    def actor():
        if state['role'] is None:
            raise HTTPException(401)
        return models.User(username='fixture', role=state['role'], branch_id=state['branch'])

    def admin_access():
        if actor().role != 'admin':
            raise HTTPException(403)
        return 'admin'

    app.dependency_overrides.update({get_db: session, get_current_user: actor, check_admin_access: admin_access})
    state = {'role': 'admin', 'branch': None}
    with Session(engine) as db:
        db.add_all([
            models.Branch(id=1, name='یک'), models.Branch(id=2, name='دو'),
            models.Student(id=1, student_code=10001, branch_id=1, first_name='علی', national_code='0012349011',
                           wallet_teacher=350_000, wallet_institute=100_000, is_suspended=True),
            models.Student(id=2, student_code=10002, branch_id=1, first_name='بدون سابقه', national_code='0012349012'),
            models.Student(id=3, student_code=10003, branch_id=2, is_deleted=True),
            models.Student(id=4, student_code=10004, branch_id=1, is_deleted=True),
            models.Student(id=5, student_code=10005, branch_id=1, is_deleted=True, wallet_teacher=-50),
            models.Teacher(id=1, teacher_code=51, branch_id=1, first_name='معلم', is_approved=False, is_suspended=True),
            models.Teacher(id=2, teacher_code=52, branch_id=1, is_approved=True),
            models.Course(id=1, branch_id=1, teacher_id=1, title='کلاس آرشیوشده', is_deleted=True),
            models.Enrollment(id=1, branch_id=1, student_id=4, course_id=1, is_deleted=True),
            models.Transaction(id=1, branch_id=1, student_id=1, course_id=1, amount=400_000, is_deleted=True),
        ])
        db.commit()
        admin.delete_student(1, db, 'admin')
        admin.delete_student(2, db, 'admin')
        admin.delete_teacher(1, db, 'admin')
        admin.delete_teacher(2, db, 'admin')
        with TestClient(app) as client:
            yield db, client, state
    engine.dispose()


def test_admin_search_list_scopes_by_branch_and_does_not_reveal_credentials(world):
    _, client, state = world
    state['branch'] = 1
    items = client.get(f'{BASE}/students').json()['items']
    assert {row['id'] for row in items} == {1, 2, 4, 5}
    assert {row['id'] for row in items if row['can_purge']} == {2}
    response = client.get(f'{BASE}/students', params={'q': '۰۰۱۲۳۴۹۰۱۱'})
    assert response.json()['items'] == [{'id': 1, 'name': 'علی', 'code': 10001, 'branch_name': 'یک', 'can_purge': False}]
    assert client.get(f'{BASE}/teachers').json()['items'][1]['can_purge'] is False
    assert client.post(f'{BASE}/students/3/restore', json={'expected_code': 10003}).status_code == 404
    assert client.post(f'{BASE}/students/3/purge', json={'expected_code': 10003, 'confirmation': 'permanent_delete'}).status_code == 404
    for role, code in ((None, 401), ('secretary', 403), ('teacher', 403), ('student', 403)):
        state['role'] = role
        assert client.get(f'{BASE}/students').status_code == code
        assert client.post(f'{BASE}/students/1/restore', json={'expected_code': 10001}).status_code == code
        assert client.post(f'{BASE}/students/2/purge', json={'expected_code': 10002, 'confirmation': 'permanent_delete'}).status_code == code


def test_restore_same_student_and_teacher_retains_history_approval_and_suspension(world):
    db, client, _ = world
    db.add(models.UserSession(teacher_id=1, token='archived-teacher-session', sub_role='teacher'))
    db.commit()
    assert client.post(f'{BASE}/students/1/restore', json={'expected_code': 10001}).status_code == 200
    assert client.post(f'{BASE}/students/4/restore', json={'expected_code': 10004}).status_code == 200
    assert client.post(f'{BASE}/teachers/1/restore', json={'expected_code': 51}).status_code == 200
    assert client.post(f'{BASE}/teachers/1/restore', json={'expected_code': 51}).status_code == 404
    db.expire_all()
    student = db.get(models.Student, 1)
    teacher = db.get(models.Teacher, 1)
    assert not student.is_deleted and student.is_suspended and student.national_code == '0012349011'
    assert (student.student_code, student.wallet_teacher, student.wallet_institute, student.wallet_balance) == (10001, 350_000, 100_000, 450_000)
    assert not teacher.is_deleted and teacher.is_suspended and not teacher.is_approved
    assert db.query(models.UserSession).filter_by(teacher_id=1).count() == 0
    assert db.get(models.Transaction, 1).amount == 400_000 and db.get(models.Transaction, 1).is_deleted
    assert db.get(models.Enrollment, 1).is_deleted and db.get(models.Course, 1).is_deleted
    assert db.query(models.ActivityLog).filter_by(action='restore_archived_students').count() == 2


def test_purge_rechecks_history_and_confirmation_and_frees_only_unused_identity(world):
    db, client, _ = world
    def purge(kind, identity, code):
        return client.post(f'{BASE}/{kind}/{identity}/purge', json={'expected_code': code, 'confirmation': 'permanent_delete'})

    assert purge('students', 1, 10001).status_code == 409
    assert purge('students', 4, 10004).status_code == 409
    assert purge('students', 5, 10005).status_code == 409
    assert purge('teachers', 1, 51).status_code == 409
    assert purge('students', 2, 12345).status_code == 404
    assert client.post(f'{BASE}/students/2/purge', json={'expected_code': 10002}).status_code == 422
    assert purge('students', 2, 10002).status_code == 200
    assert purge('teachers', 2, 52).status_code == 200
    assert purge('students', 2, 10002).status_code == 404
    db.expire_all()
    assert db.get(models.Student, 2) is None and db.get(models.Teacher, 2) is None
    assert db.get(models.Student, 4).is_deleted and db.get(models.Teacher, 1).is_deleted
    db.add(models.Student(id=2, student_code=10006, national_code='0012349012', branch_id=1))
    db.commit()
    assert purge('students', 2, 10006).status_code == 404  # active row must never be purged
    admin.delete_student(2, db, 'admin')
    assert purge('students', 2, 10002).status_code == 404  # stale confirmation cannot delete a reused ID
    assert db.query(models.ActivityLog).filter_by(action='purge_archived_students').count() == 1


def test_purge_rechecks_new_link_after_the_list_was_loaded(world):
    db, client, _ = world
    listed = next(item for item in client.get(f'{BASE}/students').json()['items'] if item['id'] == 2)
    assert listed['can_purge']
    db.add(models.Enrollment(student_id=2, course_id=1, is_deleted=True))
    db.commit()
    result = client.post(f'{BASE}/students/2/purge', json={'expected_code': 10002, 'confirmation': 'permanent_delete'})
    assert result.status_code == 409
    assert db.get(models.Student, 2).is_deleted


def test_confirmed_identity_removal_keeps_history_and_revokes_only_owned_access(world):
    db, client, state = world
    student = db.get(models.Student, 4)
    student.first_name, student.last_name, student.national_code = 'نام', 'آزمایشی', '0123459007'
    student.profile_image = 'profiles/old.png'
    db.add_all([
        models.User(id=41, username='student:4', full_name='نام آزمایشی', role='student', sub_role='student'),
        models.User(id=42, username='admin', role='admin', sub_role='admin'),
        models.UserSession(user_id=41, token='retired-token'),
        models.UserSession(user_id=42, token='admin-token'),
        models.DeviceToken(user_id=41, role='student', token='retired-device'),
        models.Transaction(id=44, student_id=4, course_id=1, amount=245, type="deposit"),
    ])
    student.user_id = 41
    student.parent_user_id = 42  # corrupt legacy linkage, never permission to delete admin
    db.commit()
    body = {'expected_code': 10004, 'confirmation': 'remove_student_identity_keep_history'}
    state['branch'] = 2
    assert client.post(f'{BASE}/students/4/purge', json=body).status_code == 404
    state['branch'] = 1
    state['role'] = 'secretary'
    assert client.post(f'{BASE}/students/4/purge', json=body).status_code == 403
    state['role'] = 'admin'
    assert client.post(f'{BASE}/teachers/1/purge', json=body).status_code == 422
    assert client.post(f'{BASE}/students/4/purge', json=body).status_code == 200
    assert client.post(f'{BASE}/students/4/purge', json=body).status_code == 404
    assert client.post(f'{BASE}/students/4/restore', json={'expected_code': 10004}).status_code == 404
    assert 4 not in {row['id'] for row in client.get(f'{BASE}/students').json()['items']}
    db.expire_all()
    assert student.archive_identity_removed and student.is_deleted
    assert student.national_code is student.profile_image is student.user_id is student.parent_user_id is None
    assert db.get(models.Transaction, 44).amount == 245 and db.get(models.Enrollment, 1).student_id == 4
    with pytest.raises(HTTPException) as retired_edit:
        admin.delete_transaction(44, db, 'admin')
    assert retired_edit.value.status_code == 409
    assert db.get(models.User, 42).username == 'admin'
    assert db.get(models.User, 41).username is None
    assert db.query(models.UserSession.token).all() == [('admin-token',)]
    assert db.query(models.DeviceToken).count() == 0
    assert db.query(models.ActivityLog).filter_by(action='retire_archived_student_identity').count() == 1


def test_identity_removal_blocks_wallet_and_class_debt_even_when_net_is_zero(world):
    db, client, _ = world
    body = {'expected_code': 10005, 'confirmation': 'remove_student_identity_keep_history'}
    assert client.post(f'{BASE}/students/5/purge', json=body).status_code == 409
    student = db.get(models.Student, 5)
    student.wallet_teacher = 0
    db.add(models.Enrollment(student_id=5, course_id=1, is_deleted=False, total_tuition=100))
    db.commit()
    assert client.post(f'{BASE}/students/5/purge', json=body).status_code == 409
    db.expire_all()
    assert not student.archive_identity_removed
    assert client.post(f'{BASE}/students/5/restore', json={'expected_code': 10005}).status_code == 200


def test_archive_rejects_branch_mismatch_and_never_revokes_unrelated_account(world):
    db, _, _ = world
    db.add_all([models.User(id=61, username='admin', role='admin', sub_role='admin'),
                models.UserSession(user_id=61, token='admin-session')])
    student = models.Student(id=6, student_code=10006, branch_id=2, user_id=61)
    db.add(student)
    db.commit()
    with pytest.raises(HTTPException) as error:
        admin.delete_student(6, db, 'admin', models.User(branch_id=1))
    assert error.value.status_code == 404
    assert not student.is_deleted
    admin.delete_student(6, db, 'admin', models.User(branch_id=2))
    assert student.is_deleted and student.user_id is None
    assert db.get(models.User, 61).username == 'admin'
    assert db.query(models.UserSession.token).scalar() == 'admin-session'
