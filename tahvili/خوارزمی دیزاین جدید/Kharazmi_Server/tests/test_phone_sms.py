"""The Android SMS hand-off reads only explicitly authorized, current contacts."""
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import models as m
from dependencies import get_db
from routers import admin, dunning
from services.jalali_time import now_tehran
from today_summary import jalali_date_string


@pytest.fixture
def world():
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    m.Base.metadata.create_all(engine)
    with Session(engine) as db:
        for i, role in enumerate(['admin', 'teacher', 'parent', 'secretary', 'admin'], 1):
            db.add(m.User(id=i, username=f'u{i}', role=role, sub_role=role, branch_id=1 if i != 5 else None))
            db.add(m.UserSession(token=f'phone-role-{i}', user_id=i, teacher_id=11 if i == 2 else None, sub_role=role))
        for id_, branch in [(11, 1), (12, 2), (13, 1)]:
            db.add(m.Teacher(id=id_, first_name=f'Teacher {id_}', branch_id=branch, is_approved=True,
                             mobile=f'091200000{id_}'))
        for id_, branch in [(21, 1), (22, 2), (23, 1), (24, 1), (25, 1)]:
            db.add(m.Student(id=id_, first_name=f'هنرجوی {id_}', branch_id=branch,
                             parent_mobile='bad' if id_ == 25 else f'+9891200000{id_}', student_mobile=f'093500000{id_}',
                             is_suspended=id_ == 24))
        for id_, teacher, branch in [(31, 11, 1), (32, 12, 2), (33, 13, 1), (34, 11, 1)]:
            db.add(m.Course(id=id_, title=f'کلاس {id_}', teacher_id=teacher, branch_id=branch, is_admin_approved=id_ != 34))
        for id_, student, course in [(41, 21, 31), (42, 22, 32), (43, 23, 33), (44, 24, 31), (45, 25, 31), (46, 23, 34)]:
            db.add(m.Enrollment(id=id_, student_id=student, course_id=course))
        for id_, course, date, deleted in [(51, 31, '1405/09/10', False), (52, 33, '1405/09/10', False),
                                          (53, 31, '1405/09/10', True), (54, 31, '1405/09/11', False)]:
            db.add(m.SessionLog(id=id_, course_id=course, date=date, is_deleted=deleted))
        for session, student, status, excused, deleted in [(51, 21, 'Absent', False, False), (51, 23, 'Absent', False, False),
                (51, 24, 'Absent', False, False), (51, 25, 'Absent', True, False), (52, 23, 'Absent', False, False),
                (53, 21, 'Absent', False, False), (54, 21, 'Absent', False, True)]:
            db.add(m.Attendance(session_id=session, student_id=student, status=status, excused=excused, is_deleted=deleted))
        due = jalali_date_string(now_tehran().date() + timedelta(days=1))
        db.add_all([m.Installment(id=id_, enrollment_id=enrollment, due_date=due, amount=20)
                    for id_, enrollment in [(61, 41), (62, 42)]])
        db.commit()
        app = FastAPI()
        app.include_router(admin.router)
        app.include_router(dunning.router)
        app.dependency_overrides[get_db] = lambda: db
        with TestClient(app) as client:
            yield client, db
    engine.dispose()


def hdr(role):
    return {'Authorization': f'Bearer phone-role-{role}'}


def contacts(world, role, group, **params):
    return world[0].get('/sms/phone_recipients', params={'group': group, **params},
                        headers=hdr(role) if role else {})


def test_role_branch_course_and_number_scope(world):
    assert contacts(world, None, 'parents').status_code == 401
    assert contacts(world, 3, 'parents').status_code == 403
    assert contacts(world, 4, 'parents').status_code == 403
    assert contacts(world, 2, 'teachers').status_code == 403
    assert contacts(world, 2, 'manual').status_code == 422
    assert [r['key'] for r in contacts(world, 1, 'teachers').json()] == ['teacher:11', 'teacher:13']
    assert [r['key'] for r in contacts(world, 1, 'parents').json()] == ['parents:21', 'parents:23']
    assert [r['key'] for r in contacts(world, 5, 'parents').json()] == ['parents:21', 'parents:22', 'parents:23']
    assert contacts(world, 2, 'parents').json() == [
        {'key': 'parents:21', 'name': 'هنرجوی 21', 'phone': '09120000021', 'detail': None}]
    assert contacts(world, 2, 'students', search='9350000021').json()[0]['phone'] == '09350000021'
    assert contacts(world, 2, 'parents', search='هنرجوی 23').json() == []
    db = world[1]
    db.get(m.Teacher, 11).is_suspended = True
    db.commit()
    assert contacts(world, 2, 'students').status_code == 403


def test_absence_uses_only_active_enrollment_matching_class_and_day(world):
    response = contacts(world, 2, 'absences', date='۱۴۰۵/۰۹/۱۰')
    assert response.status_code == 200, response.text
    assert response.json() == [{'key': 'absence:1', 'name': 'هنرجوی 21', 'phone': '09120000021',
                                 'detail': 'کلاس 31 — 1405/09/10'}]
    assert contacts(world, 2, 'absences', date='1405/09/11').json() == []
    assert contacts(world, 2, 'absences', date='bad-date').status_code == 422
    assert world[1].query(m.SmsLog).count() == 0


def test_phone_dunning_drafts_dont_treat_simulation_as_delivery(world, monkeypatch):
    client, db = world
    monkeypatch.setattr(dunning, '_collect_recent_ids', lambda *_: {61})
    assert client.get('/dunning/drafts', headers=hdr(2)).status_code == 403
    assert client.get('/dunning/drafts', headers=hdr(1)).json() == []
    assert [row['installment_id'] for row in client.get('/dunning/drafts?phone=true', headers=hdr(1)).json()] == [61]
    assert db.query(m.SmsLog).count() == 0
