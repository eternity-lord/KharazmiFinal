"""Banner counts class meetings once, without changing each student's debt."""
from collections import Counter

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_wallet_finance_audit import make_engine, seed_world

import models
from dependencies import get_db
from routers import attendance, classes, finance, teachers


@pytest.fixture
def banner_api(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'session_count.db'}")
    with Session(engine) as db:
        world = seed_world(db)
        world.course.teacher_session_price = 350_000
        world.enrollment.total_tuition = 0
        world.enrollment.register_date = "1405/06/01"
        db.query(models.InstituteShare).one().count_2 = 200_000
        db.add(models.Student(id=102, student_code=100102, first_name="شاگرد", last_name="دوم",
                              student_mobile="09121110102", national_code="W-102", branch_id=1,
                              wallet_teacher=0, wallet_institute=0, wallet_balance=0))
        db.flush()
        db.add(models.Enrollment(id=2, student_id=102, course_id=1, branch_id=1, total_tuition=0,
                                 total_paid=0, register_date="1405/06/01"))
        db.commit()

    def get_test_db():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    for module in (attendance, classes, finance, teachers):
        app.include_router(module.router)
    app.dependency_overrides[get_db] = get_test_db
    with TestClient(app, headers={"Authorization": "Bearer wallet-admin-token"}) as client:
        yield client, engine
    engine.dispose()


def assert_banners(client, *, held, distinct, unpaid, billed, teacher, institute):
    expected = (held, distinct, unpaid, billed, teacher, institute)
    for path in ("/classes/list", "/teachers/1/classes"):
        response = client.get(path)
        response.raise_for_status()
        row = next(row for row in response.json() if row["id"] == 1)
        assert tuple(row[key] for key in (
            "session_count", "unpaid_class_sessions", "unpaid_sessions", "sessions_billed",
            "debt_to_teacher", "debt_to_institute",
        )) == expected, path


def test_delete_and_rerecord_counts_distinct_active_sessions_without_changing_debt(banner_api):
    client, engine = banner_api

    def submit(day):
        response = client.post("/attendance/submit_session", json={
            "course_id": 1, "date": day,
            "items": [{"student_id": student_id, "status": "Present"} for student_id in (101, 102)],
        })
        response.raise_for_status()
        return response.json()["session_id"]

    def pay(student_id, suffix):
        client.post("/finance/pay", json={
            "student_id": student_id, "enrollment_id": student_id - 100, "date": "1405/06/12",
            "amount": 450_000, "target_wallet": "both", "amount_teacher": 350_000, "amount_institute": 100_000,
            "payment_method": "نقدی", "description": "isolated test", "idempotency_key": f"count-{student_id}-{suffix}",
        }).raise_for_status()

    dates = ("1405/06/10", "1405/06/11")
    old_ids = [submit(day) for day in dates]
    assert_banners(client, held=2, distinct=2, unpaid=4, billed=4, teacher=1_400_000, institute=400_000)
    for sid in old_ids:
        client.post(f"/attendance/classes/1/sessions/{sid}/delete").raise_for_status()
    assert_banners(client, held=0, distinct=0, unpaid=0, billed=0, teacher=0, institute=0)
    new_ids = [submit(day) for day in dates]
    assert not (set(old_ids) & set(new_ids))
    assert_banners(client, held=2, distinct=2, unpaid=4, billed=4, teacher=1_400_000, institute=400_000)

    with Session(engine) as db:
        charges = db.query(models.Transaction).filter_by(type="session_charge").all()
        active_counts = Counter(row.session_id for row in charges if not row.is_deleted and not row.is_reversed)
        assert active_counts == Counter(new_ids * 2)

    pay(101, "first")
    assert_banners(client, held=2, distinct=2, unpaid=3, billed=4, teacher=1_050_000, institute=300_000)
    pay(102, "first")
    assert_banners(client, held=2, distinct=1, unpaid=2, billed=4, teacher=700_000, institute=200_000)
    for student_id in (101, 102):
        view = client.get("/finance/student_class_status", params={"student_id": student_id, "course_id": 1})
        view.raise_for_status()
        assert view.json()["unpaid_sessions"] == 1
        assert [item["session_id"] for item in view.json()["unpaid_session_items"]] == [new_ids[-1]]
        pay(student_id, "second")
    assert_banners(client, held=2, distinct=0, unpaid=0, billed=4, teacher=0, institute=0)


def test_unlinked_legacy_charge_retains_debt_without_inventing_a_session(banner_api):
    client, engine = banner_api
    with Session(engine) as db:
        db.add(models.Transaction(student_id=101, enrollment_id=1, course_id=1, branch_id=1,
                                  session_id=None, type="session_charge", amount=-150, share_teacher=100,
                                  share_institute=50, date="1405/06/10", description="legacy fixture"))
        db.commit()
    assert_banners(client, held=0, distinct=0, unpaid=1, billed=1, teacher=100, institute=50)


def test_class_overview_keeps_student_cash_and_each_wallet_session_count_separate(banner_api):
    client, _ = banner_api
    for day in ("1405/06/10", "1405/06/11"):
        client.post("/attendance/submit_session", json={
            "course_id": 1, "date": day,
            "items": [{"student_id": student_id, "status": "Present"} for student_id in (101, 102)],
        }).raise_for_status()
    # Pay only the teacher's share of the first meeting for the first student.
    client.post("/finance/pay", json={
        "student_id": 101, "enrollment_id": 1, "amount": 350_000, "target_wallet": "teacher",
        "date": "1405/06/12", "payment_method": "نقدی", "description": "test", "idempotency_key": "overview-1",
    }).raise_for_status()

    response = client.get("/classes/1/full_report")
    response.raise_for_status()
    report = response.json()
    first, second = sorted(report["students"], key=lambda row: row["enrollment_id"])
    keys = ("student_code", "paid", "debt_to_teacher", "debt_to_institute", "unpaid_teacher_sessions",
            "unpaid_institute_sessions")
    assert tuple(first[k] for k in keys) == (100101, 350_000, 350_000, 200_000, 1, 2)
    assert tuple(second[k] for k in keys) == (100102, 0, 700_000, 200_000, 2, 2)
    for per_student, total in (("paid", "total_revenue"), ("debt_to_teacher", "debt_to_teacher"),
                               ("debt_to_institute", "debt_to_institute")):
        assert first[per_student] + second[per_student] == report["info"][total]


def test_class_overview_does_not_convert_contract_to_sessions(banner_api):
    client, engine = banner_api
    with Session(engine) as db:
        db.get(models.Enrollment, 1).total_tuition = 90_000
        db.commit()
    response = client.get("/classes/1/full_report")
    response.raise_for_status()
    first = next(row for row in response.json()["students"] if row["enrollment_id"] == 1)
    assert first["debt_to_institute"] == 90_000
    assert first["unpaid_institute_sessions"] is None
    assert first["unpaid_teacher_sessions"] == 0


def test_receipt_uses_each_students_present_sessions_including_late_not_total_meetings(banner_api):
    client, _ = banner_api

    def roster_counts():
        response = client.get("/classes/1/students_full")
        response.raise_for_status()
        return {row["student_id"]: (row["present_count"], row["total_sessions"])
                for row in response.json()["students"]}

    assert roster_counts() == {101: (0, 0), 102: (0, 0)}
    sessions = []
    for day, statuses in enumerate((("Present", "Absent"), ("Late", "Absent"), ("Absent", "Present")), 10):
        response = client.post("/attendance/submit_session", json={
            "course_id": 1,
            "date": f"1405/06/{day}",
            "items": [{"student_id": student_id, "status": status}
                      for student_id, status in zip((101, 102), statuses, strict=True)],
        })
        response.raise_for_status()
        sessions.append(response.json()["session_id"])
    assert roster_counts() == {101: (2, 3), 102: (1, 3)}

    client.post(f"/attendance/classes/1/sessions/{sessions[1]}/delete").raise_for_status()
    assert roster_counts() == {101: (1, 2), 102: (1, 2)}
