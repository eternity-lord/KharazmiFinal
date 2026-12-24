"""Only seed the dedicated emulator fixture; never use a product database."""
import os
from pathlib import Path

from dependencies import hash_password
from models import Branch, DeviceToken, InstituteSettings, SessionLocal, Teacher, User

path = Path(os.environ["DATABASE_URL"].removeprefix("sqlite:///"))
assert path.name == "gap-ui-only.sqlite3" and path.is_absolute()
assert path.is_relative_to(Path(os.environ["RUNNER_TEMP"]))
with SessionLocal() as db:
    assert db.query(DeviceToken).count() == 0
    branch = db.query(Branch).order_by(Branch.id).first()
    assert branch is not None
    settings = db.query(InstituteSettings).first()
    if settings:
        settings.teachers_active = True
    pw = hash_password("GapDemo1405")
    db.add(User(id=801, username="09129999801", password=pw, role="admin", sub_role="admin",
                full_name="مدیر آزمایشی", branch_id=branch.id))
    db.add_all([Teacher(id=901, first_name="معلم", last_name="آزمایشی یک", mobile="09129999901", password=pw,
                        is_approved=True, branch_id=branch.id),
                Teacher(id=902, first_name="معلم", last_name="آزمایشی دو", mobile="09129999902", password=pw,
                        is_approved=True, branch_id=branch.id)])
    # Model teachers who have used the app before, with existing notification accounts.
    db.add_all([User(id=851, username="09129999901", password=pw, role="teacher", sub_role="teacher",
                     full_name="معلم آزمایشی یک", branch_id=branch.id),
                User(id=852, username="09129999902", password=pw, role="teacher", sub_role="teacher",
                     full_name="معلم آزمایشی دو", branch_id=branch.id)])
    db.commit()
