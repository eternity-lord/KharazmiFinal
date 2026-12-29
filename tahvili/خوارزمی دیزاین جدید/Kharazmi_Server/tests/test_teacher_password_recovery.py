import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from dependencies import get_db, hash_password, limiter, verify_password
from models import ActivityLog, Base, Branch, Teacher, TeacherPasswordRecovery, User, UserSession
from routers import auth, password_recovery

PUBLIC = "/auth/teacher-password-recovery"
QUEUE = "/admin/teacher-password-recovery"
BODY = {"mobile": "۰۹۱۲۰۰۰۰۰۰۱", "national_code": "۰۰۱۲۳۴۵۶۷۸", "password": "abcd", "confirmation": "abcd"}


def headers(role="admin"):
    return {"Authorization": f"Bearer {role}-token"}


@pytest.fixture
def recovery():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(auth.router)
    app.include_router(password_recovery.router)

    def test_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    limiter.reset()
    with factory() as db:
        old_hash = hash_password("old-password")
        db.add_all([Branch(id=1, name="مرکزی"), Branch(id=2, name="فرعی")])
        db.add(Teacher(id=1, mobile="09120000001", national_code="0012345678", first_name="مریم",
                       last_name="معلم", password=old_hash, is_approved=True, branch_id=1))
        db.add_all([
            User(id=1, username="admin", role="admin", sub_role="admin", branch_id=1),
            User(id=2, username="09120000001", password=old_hash, role="teacher", sub_role="teacher", branch_id=1),
            User(id=3, username="secretary", role="admin", sub_role="secretary", branch_id=1),
            User(id=4, username="other", role="admin", sub_role="admin", branch_id=2),
        ])
        db.flush()
        db.add_all([
            UserSession(token="admin-token", user_id=1, sub_role="admin"),
            UserSession(token="teacher-token", user_id=2, sub_role="teacher", teacher_id=1),
            UserSession(token="legacy-token", user_id=2, sub_role="teacher"),
            UserSession(token="secretary-token", user_id=3, sub_role="secretary"),
            UserSession(token="other-token", user_id=4, sub_role="admin"),
        ])
        db.commit()
    with TestClient(app) as client:
        yield client, factory
    engine.dispose()


def submit(client, **overrides):
    result = client.post(PUBLIC, json=BODY | overrides)
    assert result.status_code == 202, result.text
    assert result.headers["cache-control"] == "no-store"
    return result.json()["reference"]


def decide(client, id_, approve=True, reference=None, role="admin"):
    return client.post(f"{QUEUE}/{id_}", headers=headers(role), json={"approve": approve, "reference": reference})


def test_pending_keeps_old_login_then_approval_activates_new_and_revokes_sessions(recovery):
    client, factory = recovery
    ref = submit(client)
    assert len(ref) == 16
    assert client.post("/auth/login", json={"mobile": "09120000001", "password": "abcd"}).status_code == 400
    assert client.post("/auth/login", json={"mobile": "09120000001", "password": "old-password"}).status_code == 200
    queue = client.get(QUEUE, headers=headers()).json()
    item, = queue["items"]
    assert item["mobile_suffix"] == "0001"
    assert set(item) == {"id", "teacher_name", "mobile_suffix", "requested_at"}
    with factory() as db:
        record = db.get(TeacherPasswordRecovery, item["id"])
        assert record is not None and record.reference_digest != ref
        assert record.pending_password != "abcd" and verify_password("abcd", record.pending_password)
    assert decide(client, item["id"], reference=None).status_code == 400
    assert decide(client, item["id"], reference="X" * 16).status_code == 400
    assert decide(client, item["id"], reference=ref).json() == {"status": "approved"}
    assert decide(client, item["id"], reference=ref).status_code == 409
    with factory() as db:
        teacher, shadow = db.get(Teacher, 1), db.get(User, 2)
        assert teacher is not None and shadow is not None
        assert verify_password("abcd", teacher.password) and teacher.password == shadow.password
        assert db.query(UserSession).filter(UserSession.sub_role == "teacher").count() == 0
        assert db.query(UserSession).filter_by(token="admin-token").count() == 1
        assert db.query(ActivityLog).filter_by(action="teacher_password_recovery_approved", target_id=1).count() == 1
        assert db.query(TeacherPasswordRecovery).filter(TeacherPasswordRecovery.pending_password.is_not(None)).count() == 0
    assert client.post("/auth/login", json={"mobile": "09120000001", "password": "old-password"}).status_code == 400
    assert client.post("/auth/login", json={"mobile": "09120000001", "password": "abcd"}).status_code == 200


def test_queue_is_admin_and_branch_scoped_and_reject_leaves_password(recovery):
    client, factory = recovery
    ref = submit(client)
    item, = client.get(QUEUE, headers=headers()).json()["items"]
    assert client.get(QUEUE).status_code == 401
    for role in ("teacher", "secretary"):
        assert client.get(QUEUE, headers=headers(role)).status_code == 403
        assert decide(client, item["id"], reference=ref, role=role).status_code == 403
    assert client.get(QUEUE, headers=headers("other")).json()["items"] == []
    assert decide(client, item["id"], reference=ref, role="other").status_code == 409
    assert decide(client, item["id"], approve=False).json() == {"status": "rejected"}
    with factory() as db:
        teacher = db.get(Teacher, 1)
        assert teacher is not None and verify_password("old-password", teacher.password)
        assert db.query(ActivityLog).filter_by(action="teacher_password_recovery_rejected").count() == 1


@pytest.mark.parametrize("overrides", [{"confirmation": "different"}, {"password": "123", "confirmation": "123"},
                                     {"password": " " * 4, "confirmation": " " * 4}, {"national_code": "123"}])
def test_invalid_submission_does_not_queue(recovery, overrides):
    client, factory = recovery
    assert client.post(PUBLIC, json=BODY | overrides).status_code == 400
    with factory() as db:
        assert db.query(TeacherPasswordRecovery).count() == 0


def test_unknown_or_suspended_identity_gets_same_receipt_shape(recovery):
    client, factory = recovery
    assert len(submit(client, national_code="1234567890")) == 16
    assert len(submit(client, mobile="09120000123")) == 16
    with factory.begin() as db:
        teacher = db.get(Teacher, 1)
        assert teacher is not None
        teacher.is_suspended = True
    assert len(submit(client)) == 16
    assert client.get(QUEUE, headers=headers()).json()["items"] == []


@pytest.mark.parametrize("change", ["expired", "password", "mobile", "suspended", "branch"])
def test_stale_requests_cannot_change_password(recovery, change):
    client, factory = recovery
    ref = submit(client)
    item, = client.get(QUEUE, headers=headers()).json()["items"]
    with factory.begin() as db:
        teacher = db.get(Teacher, 1)
        entry = db.get(TeacherPasswordRecovery, item["id"])
        assert teacher is not None and entry is not None
        if change == "expired":
            entry.expires_at = datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
        elif change == "password":
            teacher.password = hash_password("changed-after-request")
        elif change == "mobile":
            teacher.mobile = "09120000123"
        elif change == "branch":
            teacher.branch_id = 2
        else:
            teacher.is_suspended = True
    assert decide(client, item["id"], reference=ref).status_code == 409
    with factory() as db:
        teacher = db.get(Teacher, 1)
        assert teacher is not None and not verify_password("abcd", teacher.password)


def test_multiple_requests_require_the_corresponding_receipt_and_cannot_override_approval(recovery):
    client, _ = recovery
    old_ref = submit(client, password="1234", confirmation="1234")
    new_ref = submit(client)
    newest, oldest = client.get(QUEUE, headers=headers()).json()["items"]
    assert decide(client, newest["id"], reference=old_ref).status_code == 400
    assert decide(client, newest["id"], reference=new_ref).status_code == 200
    assert decide(client, oldest["id"], reference=old_ref).status_code == 409


def test_active_identity_has_bounded_request_volume(recovery):
    client, _ = recovery
    for _ in range(7):
        assert len(submit(client)) == 16
    assert len(client.get(QUEUE, headers=headers()).json()["items"]) == 5
