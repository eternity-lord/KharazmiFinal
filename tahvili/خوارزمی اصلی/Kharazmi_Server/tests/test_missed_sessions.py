"""Teacher requests do not alter the ledger; only a reviewed admin decision can post it."""

from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_wallet_finance_audit import make_engine, seed_world

import models
from dependencies import get_db
from routers import attendance, auth, session_counts
from services.class_teacher_rates import RateTimeline, TeacherRate
from today_summary import jalali_to_gregorian, parse_project_date

OWNER = {"Authorization": "Bearer missed-owner-token"}
OTHER = {"Authorization": "Bearer missed-other-token"}
ADMIN = {"Authorization": "Bearer wallet-admin-token"}
QUEUE = "/admin/missed_session_requests"
SEND = "/attendance/missed_session/requests"
DAY = "1405/06/10"


@pytest.fixture
def world(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'missed.db'}")
    with Session(engine) as db:
        data = seed_world(db)
        data.enrollment.register_date = "1405/06/01"
        data.course.teacher_rate_history = RateTimeline(TeacherRate(per_student=60)).schedule(
            parse_project_date("1405/06/20"), TeacherRate(per_student=90),
        ).serialize()
        data.course.teacher_session_price = 90
        db.add_all([models.User(id=2, username=data.teacher.mobile, role="teacher", sub_role="teacher"),
                    models.User(id=3, username="09120000102", role="teacher", sub_role="teacher"),
                    models.Teacher(id=2, mobile="09120000102", teacher_code=102, branch_id=1),
                    models.Student(id=102, first_name="بعدی", branch_id=1),
                    models.Student(id=103, first_name="نامشخص", branch_id=1),
                    models.Student(id=104, first_name="کناره‌گیری", branch_id=1)])
        db.flush()
        db.add_all([models.UserSession(user_id=2, teacher_id=1, token="missed-owner-token", created_at=datetime.now()),
                    models.UserSession(user_id=3, teacher_id=2, token="missed-other-token", created_at=datetime.now()),
                    models.Enrollment(id=2, course_id=1, student_id=102, register_date="1405/06/12"),
                    models.Enrollment(id=3, course_id=1, student_id=103),
                    models.Enrollment(id=4, course_id=1, student_id=104, register_date="1405/06/01", is_deleted=True)])
        db.commit()

    def test_db():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(attendance.router)
    app.include_router(auth.router)
    app.include_router(session_counts.router)
    app.dependency_overrides[get_db] = test_db
    with TestClient(app) as client:
        yield client, engine
    engine.dispose()


def body(day=DAY, student=101, enrollment=1, status="Present"):
    return {"course_id": 1, "date": day, "items": [{"student_id": student, "status": status}],
            "enrollment_ids": [enrollment]}


def test_teacher_approval_exact_finance_and_notification(world):
    c, engine = world
    assert c.get("/attendance/missed_session/classes", headers=OWNER).json()[0]["id"] == 1
    roster = c.get("/attendance/missed_session/classes/1/roster", params={"date": DAY}, headers=OWNER).json()
    assert {s["student_id"]: s["eligibility"] for s in roster["students"]} == {
        101: "eligible", 102: "later", 103: "unverified", 104: "archived",
    }
    assert c.post(SEND, json=body(), headers=OTHER).status_code == 403
    assert c.post(SEND, json=body(student=102, enrollment=2), headers=OWNER).status_code == 422
    assert c.post(SEND, json=body(student=104, enrollment=4), headers=OWNER).status_code == 422
    assert c.post("/attendance/submit_session", json=body(), headers=OWNER).status_code == 422
    res = c.post(SEND, json=body(status="Absent"), headers=OWNER)
    res.raise_for_status()
    request = res.json()["request_id"]
    assert c.post(SEND, json=body(), headers=OWNER).status_code == 409
    url = f"{QUEUE}/{request}"
    assert c.get(url, headers=OWNER).status_code == 403
    assert c.post(f"{url}/decision", json={"approve": False}, headers=OWNER).status_code == 403
    assert c.get("/notifications", headers=OTHER).json() == []
    assert [(n["type"], n["request_id"]) for n in c.get("/notifications", headers=ADMIN).json()] == [("missed_session_request", request)]
    with Session(engine) as db:
        assert db.query(models.SessionLog).count() == 0
        assert db.query(models.Transaction).count() == 0
        assert db.get(models.Student, 101).wallet_balance == 0
    preview = c.get(url, headers=ADMIN).json()
    assert preview["rate_source"] == "historical"
    assert preview["charges"] == [{"student_id": 101, "teacher": 60, "institute": 40, "teacher_credit": 0, "institute_credit": 0}]
    decision = {"approve": True, "confirm_tariffs": True, "charges": preview["charges"]}
    with Session(engine) as db:
        db.query(models.InstituteShare).one().count_1 = 45
        db.commit()
    assert c.post(f"{url}/decision", json=decision, headers=ADMIN).status_code == 409
    assert c.get(url, headers=ADMIN).json()["status"] == "pending"
    decision["charges"] = c.get(url, headers=ADMIN).json()["charges"]
    result = c.post(f"{url}/decision", json=decision, headers=ADMIN)
    result.raise_for_status()
    assert c.post(f"{url}/decision", json=decision, headers=ADMIN).status_code == 409
    with Session(engine) as db:
        session = db.query(models.SessionLog).one()
        attendance_row = db.query(models.Attendance).one()
        charge = db.query(models.Transaction).one()
        assert (session.id, session.date, attendance_row.status) == (result.json()["session_id"], DAY, "Absent")
        assert (charge.amount, charge.share_teacher, charge.share_institute, charge.date) == (-105, 60, 45, DAY)
        assert db.query(models.Notification).filter_by(recipient_role="parent").count() == 0
        assert db.query(models.SmsLog).count() == 0
        assert db.get(models.Student, 101).wallet_balance == -105
        assert db.get(models.Student, 102).wallet_balance in (None, 0)
    assert c.get("/notifications", headers=OWNER).json()[0]["type"] == "missed_session_result"


def test_rejection_has_no_financial_effect(world):
    c, engine = world
    request = c.post(SEND, json=body(), headers=OWNER).json()["request_id"]
    url = f"{QUEUE}/{request}"
    c.post(f"{url}/decision", json={"approve": False}, headers=ADMIN).raise_for_status()
    assert c.get(url, headers=ADMIN).json()["status"] == "rejected"
    assert c.post(SEND, json=body(), headers=OWNER).status_code == 200
    with Session(engine) as db:
        assert db.query(models.SessionLog).count() == 0
        assert db.query(models.Transaction).count() == 0


def test_date_only_keeps_session_snapshot_attendance_and_receipt(world):
    c, engine = world
    result = c.post("/attendance/submit_session", json=body(), headers=ADMIN)
    result.raise_for_status()
    session_id = result.json()["session_id"]
    url = f"/attendance/session/{result.json()['session_code']}/date"
    c.post("/attendance/submit_session", json=body("1405/06/11"), headers=ADMIN).raise_for_status()
    with Session(engine) as db:
        db.add(models.Transaction(type="deposit", session_id=session_id, student_id=101, branch_id=1,
                                  enrollment_id=1, course_id=1, amount=10, date=DAY))
        db.commit()
        before = db.get(models.Student, 101).wallet_balance
        att_id = db.query(models.Attendance).filter_by(session_id=session_id).one().id
        snapshot = db.get(models.SessionLog, session_id).teacher_rate_snapshot
    for role, date, code in [(OTHER, "1405/06/21", 403), (OWNER, "1405/06/11", 409),
                             (OWNER, "1500/01/01", 422), (OWNER, "1405/06/21", 200)]:
        assert c.put(url, json={"original_date": DAY, "date": date}, headers=role).status_code == code
    assert c.put(url, json={"original_date": DAY, "date": "1405/06/22"}, headers=OWNER).status_code == 409
    with Session(engine) as db:
        session = db.get(models.SessionLog, session_id)
        assert (session.date, session.teacher_rate_snapshot, session.final_teacher_cost) == ("1405/06/21", snapshot, 60)
        assert db.get(models.Attendance, att_id).status == "Present"
        assert db.query(models.Transaction).filter_by(type="session_charge", session_id=session_id).one().date == "1405/06/21"
        assert db.query(models.Transaction).filter_by(type="deposit").one().date == DAY
        assert db.get(models.Student, 101).wallet_balance == before
        assert db.query(models.ActivityLog).filter_by(action="session_date_correction").count() == 1
        db.get(models.Attendance, att_id).is_billed = True
        db.commit()
    assert c.put(url, json={"original_date": "1405/06/21", "date": "1405/06/22"}, headers=OWNER).status_code == 409


def test_failed_posting_rolls_back_the_approval_and_all_rows(world):
    c, engine = world
    request_id = c.post(SEND, json=body(), headers=OWNER).json()["request_id"]
    url = f"{QUEUE}/{request_id}"
    with Session(engine) as db:
        db.get(models.Course, 1).branch_id = None
        db.get(models.Student, 101).branch_id = None
        db.commit()
    preview = c.get(url, headers=ADMIN).json()
    response = c.post(f"{url}/decision", json={"approve": True, "confirm_tariffs": True, "charges": preview["charges"]}, headers=ADMIN)
    assert response.status_code == 400
    with Session(engine) as db:
        assert db.get(models.MissedSessionRequest, request_id).status == "pending"
        assert db.query(models.SessionLog).count() == 0
        assert db.query(models.Attendance).count() == 0
        assert db.query(models.Transaction).count() == 0
        assert db.get(models.Student, 101).wallet_balance == 0


def test_session_report_tracks_review_attendance_edit_and_deletion(world, monkeypatch):
    client, _ = world
    report_date = jalali_to_gregorian(1405, 7, 1)
    monkeypatch.setattr(session_counts, "now_tehran", lambda: datetime.combine(report_date, datetime.min.time()))
    report = "/reports/session-counts"

    def overview(expected):
        response = client.get(report, params={"period": "year"}, headers=ADMIN)
        response.raise_for_status()
        result = response.json()
        assert {key: value["count"] for key, value in result["periods"].items()} == {
            "today": 0, "month": 0, "year": expected,
        }
        return result["items"]

    pending = client.post(SEND, json=body(status="Absent"), headers=OWNER)
    pending.raise_for_status()
    assert overview(0) == []
    decision = f"{QUEUE}/{pending.json()['request_id']}"
    preview = client.get(decision, headers=ADMIN)
    preview.raise_for_status()
    approved = client.post(f"{decision}/decision", headers=ADMIN, json={
        "approve": True, "confirm_tariffs": True, "charges": preview.json()["charges"],
    })
    approved.raise_for_status()
    before, = overview(1)
    assert (before["count"], before["absent"], before["present"]) == (1, 1, 0)
    details = client.get(f"{report}/details/student/101", params={"period": "year"}, headers=ADMIN)
    details.raise_for_status()
    meeting, = details.json()["items"]
    assert (meeting["id"], meeting["date"], meeting["attendance_status"]) == (approved.json()["session_id"], DAY, "absent")

    session_url = f"/attendance/session/{meeting['code']}"
    client.put(session_url, json=body(status="Present"), headers=ADMIN).raise_for_status()
    after, = overview(1)
    assert (after["count"], after["absent"], after["present"]) == (1, 0, 1)
    client.delete(session_url, headers=ADMIN).raise_for_status()
    assert overview(0) == []
