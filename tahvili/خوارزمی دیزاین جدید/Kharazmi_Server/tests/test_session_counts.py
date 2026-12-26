from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from dependencies import check_admin_or_secretary_access, get_current_user, get_db
from models import Attendance, Base, Branch, Course, LiveSession, SessionLog, Student, Teacher, User
from routers import session_counts
from today_summary import jalali_to_gregorian

URL = "/reports/session-counts"


@pytest.fixture
def sample(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    day = jalali_to_gregorian(1404, 2, 3)
    monkeypatch.setattr(session_counts, "now_tehran", lambda: datetime.combine(day, datetime.min.time()))
    api = FastAPI()
    api.include_router(session_counts.router)

    def database():
        with Session(engine) as db:
            yield db

    actor = User(id=1, role="admin", branch_id=None)
    api.dependency_overrides.update({get_db: database, get_current_user: lambda: actor,
                                     check_admin_or_secretary_access: lambda: None})
    with Session(engine) as db:
        db.add_all([Branch(id=1, name="مرکز"), Branch(id=2, name="شرق"), Branch(id=3, name="خالی")])
        db.add_all([Teacher(id=11, first_name="مربی", last_name="آزمایشی"), Teacher(id=12, first_name="معلم شرق"),
                    Student(id=21, first_name="كيان", last_name="آزمایشی نام‌خانوادگی طولانی پژوهش‌سرای هنرهای دیجیتال"),
                    Student(id=22, first_name="آوا")])
        db.flush()
        db.add_all([Course(id=31, branch_id=1, title="ریاضی", code="CLASS31", teacher_id=11),
                    Course(id=32, branch_id=1, title="هنر", teacher_id=11, is_deleted=True),
                    Course(id=33, branch_id=2, title="جلسه شعبه شرق", teacher_id=12)])
        db.flush()
        db.add_all([
            SessionLog(id=41, course_id=31, date="۱۴۰۴/۰۲/۰۳", status="Finished"),
            SessionLog(id=42, course_id=31, date="1404-02-01", status="Reopened"),
            SessionLog(id=43, course_id=32, date="1404/01/01", status="Finished"),
            SessionLog(id=44, course_id=31, date="1403/12/30", status="Finished"),
            SessionLog(id=45, course_id=31, date="1404/02/02", status="Finished", is_deleted=True),
            SessionLog(id=46, course_id=31, date="1404/02/04", status="Finished"),
            SessionLog(id=47, course_id=33, date=day.isoformat(), status="Finished"),
            SessionLog(id=48, course_id=31, date="نامعتبر", status="Finished"),
            SessionLog(id=49, course_id=31, date="1404/01/02", status="Cancelled"),
            SessionLog(id=50, course_id=31, date="1404/01/03", status="Pending"),
            LiveSession(id=51, course_id=31, teacher_id=11, status="LIVE"),
        ])
        db.flush()
        db.add_all([
            Attendance(session_id=41, student_id=21, status="Late"),
            Attendance(session_id=42, student_id=21, status="Absent", excused=True),
            Attendance(session_id=43, student_id=21, status="Absent"),
            Attendance(session_id=41, student_id=22, status="Absent"),
            Attendance(session_id=42, student_id=22, status="Present", is_deleted=True),
            Attendance(session_id=45, student_id=22, status="Present"),
            Attendance(session_id=47, student_id=22, status="Present"),
        ])
        db.commit()
    with TestClient(api) as client:
        yield client, api, actor, engine
    engine.dispose()


def counts(payload):
    return {key: value["count"] for key, value in payload["periods"].items()}


def test_calendar_ranges_and_distinct_completed_sessions(sample):
    client, _, _, _ = sample
    result = client.get(URL, params={"branch_id": 1, "period": "year", "group": "class"}).json()
    assert counts(result) == {"today": 1, "month": 2, "year": 3}
    assert result["periods"]["month"]["start_date"] == "1404/02/01"
    assert result["periods"]["year"]["start_date"] == "1404/01/01"
    assert [(row["id"], row["count"], row["last_date"]) for row in result["items"]] == [
        (31, 2, "1404/02/03"), (32, 1, "1404/01/01")]
    assert counts(client.get(URL).json()) == {"today": 2, "month": 3, "year": 4}
    assert counts(client.get(URL, params={"branch_id": 3}).json()) == {"today": 0, "month": 0, "year": 0}
    starts, _ = session_counts._ranges(jalali_to_gregorian(1404, 1, 1))
    assert len(set(starts.values())) == 1


def test_group_search_details_and_pagination(sample):
    client, _, _, _ = sample
    params = {"period": "year", "branch_id": 1}
    student = client.get(URL, params={**params, "q": "کیان"}).json()["items"][0]
    assert {field: student[field] for field in ("id", "count", "present", "absent", "excused")} == {
        "id": 21, "count": 3, "present": 1, "absent": 1, "excused": 1}
    second = client.get(URL, params={**params, "limit": 1, "offset": 1}).json()
    assert second["total"] == 2 and second["items"][0]["id"] == 22 and second["items"][0]["count"] == 1
    teacher = client.get(URL, params={**params, "group": "teacher"}).json()["items"][0]
    assert (teacher["id"], teacher["count"], teacher["class_count"]) == (11, 3, 2)
    latest = client.get(f"{URL}/details/student/21", params={**params, "limit": 1}).json()["items"][0]
    assert (latest["attendance_status"], latest["present"]) == ("late", 1)
    details = client.get(f"{URL}/details/student/21", params={**params, "offset": 1, "limit": 2}).json()
    assert details["total"] == 3
    assert [(item["id"], item["attendance_status"]) for item in details["items"]] == [(42, "excused"), (43, "absent")]
    assert client.get(f"{URL}/details/class/31", params=params).json()["items"][0]["absent"] == 1
    assert client.get(f"{URL}/details/teacher/11", params=params).json()["total"] == 3


def test_roles_branch_scope_and_no_registration_side_effects(sample):
    client, _, actor, engine = sample
    actor.sub_role, actor.branch_id = "secretary", 1
    assert counts(client.get(URL).json())["today"] == 1
    assert client.get(URL).json()["branches"] == []
    assert client.get(URL, params={"branch_id": 2}).status_code == 403
    assert client.get(f"{URL}/details/class/33").json()["items"] == []
    assert client.get(f"{URL}/details/teacher/12", params={"branch_id": 2}).status_code == 403
    actor.branch_id = None
    assert client.get(URL).status_code == 403
    for role in ("teacher", "parent", "student"):
        actor.sub_role = role
        assert client.get(URL).status_code == 403
        assert client.get(f"{URL}/details/student/21").status_code == 403
    with Session(engine) as db:
        assert db.query(SessionLog).count() == 10
        assert db.query(Attendance).count() == 7
