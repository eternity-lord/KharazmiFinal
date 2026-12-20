"""Run a test command against the selected variant's real routers on loopback.

Only synthetic data and identities are available. Never import main (which
starts operational workers); the DB and upload directory live in a temp dir.
"""
import argparse
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VARIANTS = {"original": "خوارزمی اصلی", "redesign": "خوارزمی دیزاین جدید"}


def run(variant, command):
    server_root = ROOT / "tahvili" / VARIANTS[variant] / "Kharazmi_Server"
    with tempfile.TemporaryDirectory(prefix="kharazmi-wire-") as temp, socket.socket() as listener:
        os.environ.update(DATABASE_URL=f"sqlite:///{temp}/wire.db", KHARAZMI_UPLOAD_ROOT=f"{temp}/uploads",
                          JWT_SECRET_KEY="only-synthetic-wire-contract-" + "x" * 40,
                          FCM_SERVER_KEY="", PAYMENT_GATEWAY_ENABLED="false")
        sys.path[:0] = [str(server_root), str(server_root / "tests")]
        import requests
        import uvicorn
        from fastapi import FastAPI
        from sqlalchemy.orm import Session
        from test_wallet_finance_audit import make_engine, seed_world

        from dependencies import ensure_student_shadow_users, get_db
        from models import Course, Enrollment, InstituteShare, Student, UserSession
        from routers import admin, attendance, classes, finance, students

        def no_provider(*args, **kwargs):
            raise AssertionError("external providers are disabled in the wire contract")

        requests.Session.request = no_provider
        engine = make_engine(os.environ["DATABASE_URL"])
        with Session(engine) as db:
            world = seed_world(db)
            world.course.teacher_session_price = 100_000
            world.enrollment.total_tuition = 0
            world.enrollment.register_date = "1405/06/01"
            db.query(InstituteShare).one().count_1 = 40_000
            db.add(Course(id=2, code="W10002", title="کلاس مقصد تست", branch_id=1, teacher_id=1,
                          teacher_session_price=50_000))
            db.flush()
            db.add(Enrollment(id=2, student_id=101, course_id=2, branch_id=1, total_tuition=0,
                              total_paid=0, register_date="1405/06/01"))
            db.add(Student(id=102, student_code=100102, first_name="هنرجوی", last_name="آزمایشی",
                           student_mobile="09121110102", national_code="WIRE-102", branch_id=1))
            db.flush()
            db.add(Enrollment(id=3, student_id=102, course_id=1, branch_id=1, total_tuition=80_000,
                              total_paid=0, register_date="1405/06/01"))
            ensure_student_shadow_users(db, world.student)
            db.add(UserSession(token="wire-demo-student", user_id=world.student.user_id, sub_role="student"))
            db.commit()
        app = FastAPI()
        for module in (admin, attendance, classes, finance, students):
            app.include_router(module.router)

        def test_db():
            with Session(engine) as db:
                yield db

        app.dependency_overrides[get_db] = test_db
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        http = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off", ws="none"))
        thread = threading.Thread(target=http.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not http.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            if not http.started:
                raise RuntimeError("synthetic contract server did not start")
            env = os.environ | {"KHARAZMI_WIRE_URL": f"http://127.0.0.1:{port}/"}
            return subprocess.run(command, env=env, check=False).returncode
        finally:
            http.should_exit = True
            thread.join(timeout=10)
            engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=VARIANTS)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a test command is required")
    raise SystemExit(run(args.variant, command))
