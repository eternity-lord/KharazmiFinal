"""Exercise the same HTML endpoint the Android report screen prints."""
import datetime
import re
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_wallet_finance_audit import make_engine, seed_world

import models
from dependencies import get_db
from routers import admin, attendance, finance, reports


@pytest.fixture
def report_api(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'statement.db'}")
    with Session(engine) as db:
        world = seed_world(db)
        world.course.teacher_session_price = 350_000
        world.enrollment.total_tuition = 0
        world.enrollment.register_date = "1405/06/01"
        db.query(models.InstituteShare).one().count_1 = 100_000
        db.query(models.InstituteSettings).one().card_number = "۶۰۳۷۹۹۷۹۷۹۷۹۷۹۷۹"
        db.add(models.Course(id=2, title="کلاس دوم", code="W22222", branch_id=1, teacher_id=1))
        db.flush()
        db.add(models.Enrollment(id=2, student_id=101, course_id=2, branch_id=1, total_tuition=0,
                                 total_paid=0, register_date="1405/06/01"))
        db.commit()

    def get_test_db():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.dependency_overrides[get_db] = get_test_db
    for module in (admin, attendance, finance, reports):
        app.include_router(module.router)
    with TestClient(app, headers={"Authorization": "Bearer wallet-admin-token"}) as client:
        yield client, engine
    engine.dispose()


def statement(client, *, printable=False):
    path = "/reports/student_statement" + ("/print" if printable else "")
    response = client.get(path, params={"student_id": 101})
    assert response.status_code == 200, response.text
    return response.text if printable else response.json()


def assert_print_total(client, expected):
    html = statement(client, printable=True)
    assert re.search(r"جمع بدهی قابل پرداخت:</span>\s*<span[^>]+>" + f"{expected:,} تومان</span>", html)
    assert statement(client)["total_debt"] == expected
    return html


def test_print_total_uses_enrollment_debt_after_unrelated_payment(report_api):
    client, _ = report_api
    client.post("/attendance/submit_session", json={
        "course_id": 1, "date": "1405/06/10", "items": [{"student_id": 101, "status": "Present"}],
    }).raise_for_status()
    assert_print_total(client, 450_000)
    payment = {"student_id": 101, "enrollment_id": 2, "amount": 200_000, "target_wallet": "institute", "date": "1405/06/11",
                   "payment_method": "نقدی", "description": "synthetic payment", "idempotency_key": "statement-other-class"}
    client.post("/finance/pay", json=payment).raise_for_status()
    assert statement(client)["total_debt_institute"] == 0  # legacy wallet only
    html = assert_print_total(client, 450_000)
    first_class = html.split('<section class="class-card">')[1]
    assert 'ماندهٔ معلم</dt><dd><span class="money"><bdi dir="ltr">350,000</bdi>' in first_class
    assert 'ماندهٔ آموزشگاه</dt><dd><span class="money"><bdi dir="ltr">100,000</bdi>' in first_class
    assert 'جمع قابل پرداخت کلاس</dt><dd><span class="money"><bdi dir="ltr">450,000</bdi>' in first_class
    client.post("/finance/pay", json=payment | {
        "enrollment_id": 1, "amount": 450_000, "target_wallet": "both", "amount_teacher": 350_000, "amount_institute": 100_000,
        "idempotency_key": "statement-settlement",
    }).raise_for_status()
    assert_print_total(client, 0)


def test_print_includes_unassigned_legacy_debt_once(report_api):
    client, engine = report_api
    with Session(engine) as db:
        student = db.get(models.Student, 101)
        student.wallet_teacher, student.wallet_institute, student.wallet_balance = -400, -300, -700
        db.commit()
    assert statement(client)["unassigned_debt"] == 700
    assert "بدون انتساب به کلاس" in assert_print_total(client, 700)


def test_print_date_uses_iran_local_day_and_solar_hijri_calendar(report_api, monkeypatch):
    client, _ = report_api
    utc = datetime.datetime(2026, 12, 19, 22, 15, tzinfo=datetime.timezone.utc)

    class FixedTime(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return utc.astimezone(tz) if tz else utc.replace(tzinfo=None)

    monkeypatch.setattr(reports, "datetime", SimpleNamespace(datetime=FixedTime))
    assert 'تاریخ چاپ: <bdi dir="ltr">1405/09/29 01:45</bdi>' in statement(client, printable=True)


def test_print_card_is_optional_and_settings_round_trip(report_api):
    client, _ = report_api
    settings = "/admin/institute_settings"
    body = {"name": "آموزشگاه تست", "address": "آدرس تست", "phone": "000"}
    assert "card-number\"" not in statement(client, printable=True)
    assert client.get(settings).json()["card_number"] == ""
    for invalid in ("123", "000011112222333A", "۶۰۳۷۹۹۷۹۷۹۷۹۷۹۷۹"):
        assert client.put(settings, json=body | {"card_number": invalid}).status_code == 422
    saved = client.put(settings, json=body | {"card_number": "۰۰۰۰-۱۱۱۱ ٢٢٢٢ 3333"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["settings"]["card_number"] == "0000111122223333"
    for partial in (body, body | {"card_number": None}):
        client.put(settings, json=partial).raise_for_status()
        assert client.get(settings).json()["card_number"] == "0000111122223333"
    assert 'class="card-number" dir="ltr">0000 1111 2222 3333</p>' in statement(client, printable=True)
    assert statement(client)["institute_card_number"] == "0000111122223333"
    client.put(settings, json=body | {"card_number": ""}).raise_for_status()
    assert 'class="card-number"' not in statement(client, printable=True)
    assert statement(client)["institute_card_number"] == ""
