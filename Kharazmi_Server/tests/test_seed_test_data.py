import sqlite3
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_test_data.py"


def test_seed_is_idempotent_and_refuses_existing_files(tmp_path):
    db = tmp_path / "fake.sqlite3"
    for _ in range(2):
        subprocess.run([sys.executable, str(SCRIPT), "--db", str(db)], check=True, capture_output=True, text=True)
    with sqlite3.connect(db) as conn:
        for table, count in (("users", 2), ("teachers", 2), ("students", 2), ("branches", 1), ("courses", 2), ("enrollments", 2), ("installments", 6)):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == count
        assert conn.execute("SELECT password FROM users LIMIT 1").fetchone()[0].startswith("$pbkdf2-sha256$")
    denied = tmp_path / "gaj_db.db"
    result = subprocess.run([sys.executable, str(SCRIPT), "--db", str(denied)], capture_output=True, text=True)
    assert result.returncode != 0
    assert not denied.exists()
    foreign = tmp_path / "foreign.sqlite3"
    with sqlite3.connect(foreign) as conn:
        conn.execute("CREATE TABLE important (id INTEGER)")
    result = subprocess.run([sys.executable, str(SCRIPT), "--db", str(foreign)], capture_output=True, text=True)
    assert result.returncode != 0
    with sqlite3.connect(foreign) as conn:
        assert conn.execute("SELECT count(*) FROM important").fetchone()[0] == 0


def test_seed_includes_fake_parent_numbers_for_reminders(tmp_path):
    db = tmp_path / "fake.sqlite3"
    subprocess.run([sys.executable, str(SCRIPT), "--db", str(db)], check=True, capture_output=True, text=True)
    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT parent_mobile FROM students ORDER BY id").fetchall()
    assert rows == [("09000000007",), ("09000000008",)]
