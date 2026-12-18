from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "Kharazmi_Server"
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

from .clock import FIXED_NOW, freeze_loaded_server_modules
from .seed import restore_role_sessions, seed_database


@pytest.fixture(scope="session")
def audit_context(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("route-audit") / "demo.db"
    os.environ["JWT_SECRET_KEY"] = "route-audit-pytest-secret-" + "x" * 40
    os.environ["FCM_SERVER_KEY"] = ""
    manifest = seed_database(db_path)
    yield {"path": db_path, "manifest": manifest}


@pytest.fixture(scope="session")
def audit_app(audit_context):
    # Import only after seed selected the temporary DATABASE_URL. The route-audit
    # never starts the live auto-end worker: it would mutate the shared fixture DB.
    original_start = threading.Thread.start

    def no_live_auto_end_worker(thread, *args, **kwargs):
        if thread.name == "live-session-auto-ender":
            return None
        return original_start(thread, *args, **kwargs)

    try:
        threading.Thread.start = no_live_auto_end_worker
        import main  # type: ignore
    finally:
        threading.Thread.start = original_start
    # FIX route-audit-rot: importِ main، auto_patch_database() را با ساعت واقعی اجرا
    # می‌کند و سشن‌های seed (تاریخ FIXED_NOW) را به‌عنوان «منقضی» می‌بُرد. همان ردیف‌ها
    # با همان توکن قطعی برگردانده می‌شوند تا سوئیت مثل روزِ نوشته‌شدنش رفتار کند.
    restore_role_sessions(audit_context["manifest"])
    return main.app


@pytest.fixture(scope="session")
def frozen_server_clock(audit_app):
    restore = freeze_loaded_server_modules()
    yield FIXED_NOW.date()
    restore()


@pytest.fixture(scope="session")
def client(audit_app, frozen_server_clock):
    with TestClient(audit_app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def network_isolation(monkeypatch):
    """Never allow SMS/push/provider code in route tests to reach a network."""
    monkeypatch.setenv("FCM_SERVER_KEY", "")
    import socket
    import urllib.request

    import requests

    def blocked_provider_request(*args, **kwargs):
        raise AssertionError("route-audit attempted an external network request")

    monkeypatch.setattr(requests, "post", blocked_provider_request)
    monkeypatch.setattr(requests, "request", blocked_provider_request)
    monkeypatch.setattr(requests.sessions.Session, "request", blocked_provider_request)
    monkeypatch.setattr(urllib.request, "urlopen", blocked_provider_request)
    monkeypatch.setattr(socket, "create_connection", blocked_provider_request)
    monkeypatch.setattr(socket.socket, "connect", blocked_provider_request)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked_provider_request)


@pytest.fixture
def auth_headers(audit_context):
    return {role: {"Authorization": f"Bearer {token}"} for role, token in audit_context["manifest"]["roles"].items()}


@pytest.fixture
def db(audit_context):
    import models  # type: ignore
    session = models.SessionLocal()
    try:
        yield session
    finally:
        session.close()


def restore_tables(db, before, model_names):
    """Restore selected ORM tables to their exact pre-test row sets."""
    from sqlalchemy import and_, delete, insert, select, update

    import models

    db.rollback()
    db.expire_all()
    for model_name in model_names:
        table = getattr(models, model_name).__table__
        columns = list(table.columns)
        column_names = [column.name for column in columns]
        primary_keys = list(table.primary_key.columns)
        key_indexes = [column_names.index(column.name) for column in primary_keys]
        baseline_rows = before[table.name]
        baseline = {tuple(row[index] for index in key_indexes): row for row in baseline_rows}
        current_rows = [tuple(row) for row in db.execute(select(table)).all()]
        current = {tuple(row[index] for index in key_indexes): row for row in current_rows}

        for key in current.keys() - baseline.keys():
            predicate = and_(*(column == value for column, value in zip(primary_keys, key, strict=True)))
            db.execute(delete(table).where(predicate))

        for key, row in baseline.items():
            predicate = and_(*(column == value for column, value in zip(primary_keys, key, strict=True)))
            values = dict(zip(column_names, row, strict=True))
            if key in current:
                non_primary_values = {
                    name: value for name, value in values.items()
                    if name not in {column.name for column in primary_keys}
                }
                db.execute(update(table).where(predicate).values(**non_primary_values))
            else:
                db.execute(insert(table).values(**values))
        db.flush()
    db.commit()
    db.expire_all()
