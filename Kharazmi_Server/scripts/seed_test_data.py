#!/usr/bin/env python3
"""Create a separate, clearly synthetic local test database; never use real data."""
import argparse
import os
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))
DEFAULT_DB = SERVER_DIR.parent / "test-data" / "kharazmi-test.sqlite3"


def seed(path: Path) -> None:
    path = path.expanduser().resolve()
    if path.name.lower() == "gaj_db.db" or path == (SERVER_DIR / "gaj_db.db").resolve():
        raise ValueError("Refusing to use gaj_db.db")
    if path.exists():
        import sqlite3
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
            marker = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='synthetic_seed_marker'").fetchone()
        if not marker:
            raise ValueError("Refusing to modify an existing non-seed database")
        print_accounts(path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    # models initializes its engine during import: set the safe path first.
    os.environ["DATABASE_URL"] = f"sqlite:///{path}"
    from passlib.handlers.pbkdf2 import pbkdf2_sha256
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    import models

    engine = create_engine(f"sqlite:///{path}")
    try:
        models.Base.metadata.create_all(engine)
        with Session(engine) as db, db.begin():
            db.execute(text("CREATE TABLE synthetic_seed_marker (version INTEGER NOT NULL)"))
            db.execute(text("INSERT INTO synthetic_seed_marker VALUES (1)"))
            branch = models.Branch(name="شعبه آزمایشی", active=True)
            db.add(branch)
            db.flush()
            for name, mobile, role in [("مدیر آزمایشی", "09000000001", "admin"), ("منشی آزمایشی", "09000000002", "secretary")]:
                db.add(models.User(username=mobile, password=pbkdf2_sha256.hash("Test12345"), full_name=name, role="admin", sub_role=role, branch_id=branch.id))
            teachers = []
            for i in (1, 2):
                teacher = models.Teacher(first_name="معلم آزمایشی", last_name=str(i), national_code=f"10000000{i:02}", mobile=f"0900000000{i + 2}", password=pbkdf2_sha256.hash("Test12345"), branch_id=branch.id, is_approved=True, teacher_code=100 + i)
                teachers.append(teacher)
                db.add(teacher)
            students = []
            for i in (1, 2):
                student = models.Student(first_name="دانش‌آموز آزمایشی", last_name=str(i), national_code=f"20000000{i:02}", student_mobile=f"0900000000{i + 4}", parent_mobile=f"0900000000{i + 6}", branch_id=branch.id, student_code=200 + i, study_status="فعال")
                students.append(student)
                db.add(student)
            db.flush()
            courses = []
            for i, teacher in enumerate(teachers, 1):
                course = models.Course(title=f"کلاس آزمایشی {i}", code=f"TEST-{i}", branch_id=branch.id, teacher_id=teacher.id, is_admin_approved=True, teacher_session_price=100000, class_time="10:00", days_of_week="شنبه")
                courses.append(course)
                db.add(course)
            db.flush()
            for student in students:
                enrollment = models.Enrollment(student_id=student.id, course_id=courses[0].id, branch_id=branch.id, register_date="1405/01/01", shift="صبح", total_tuition=300000, total_paid=0)
                db.add(enrollment)
                db.flush()
                for month in (1, 2, 3):
                    db.add(models.Installment(enrollment_id=enrollment.id, amount=100000, due_date=f"1405/{month:02}/01", paid_amount=0, is_paid=False))
    finally:
        engine.dispose()
    print_accounts(path)


def print_accounts(path: Path) -> None:
    print(f"دیتابیس آزمایشی: {path}")
    print("نقش | شناسه ورود | رمز یا روش ورود | دسترسی")
    for row in (
        "مدیر | 09000000001 | Test12345 | مدیریت",
        "منشی | 09000000002 | Test12345 | شعبه آزمایشی",
        "معلم ۱ | 09000000003 | Test12345 | کلاس آزمایشی ۱",
        "معلم ۲ | 09000000004 | Test12345 | کلاس آزمایشی ۲",
        "دانش‌آموز ۱ | 09000000005 | OTP | اطلاعات خود",
        "دانش‌آموز ۲ | 09000000006 | OTP | اطلاعات خود",
    ):
        print(row)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    seed(args.db)


if __name__ == "__main__":
    main()
