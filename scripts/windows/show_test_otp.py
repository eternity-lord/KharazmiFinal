#!/usr/bin/env python3
"""Read a fake student's most recent OTP from the local synthetic DB only."""
import argparse
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = ROOT / "test-data"
DB = TEST_DIR / "kharazmi-test.sqlite3"
FAKE_MOBILES = ("09000000005", "09000000006")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mobile", choices=FAKE_MOBILES)
    args = parser.parse_args()
    path = DB.resolve()
    if path != TEST_DIR.resolve() / "kharazmi-test.sqlite3" or path.name.lower() == "gaj_db.db" or not path.is_file():
        raise SystemExit("Test database is missing or unsafe")
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        if db.execute("SELECT version FROM synthetic_seed_marker").fetchone() != (1,):
            raise SystemExit("Not a synthetic test database")
        row = db.execute("SELECT message_text FROM sms_logs WHERE target_group=? ORDER BY id DESC LIMIT 1", ("student_otp_" + args.mobile,)).fetchone()
    code = re.search(r"\b\d{6}\b", row[0]) if row else None
    if not code:
        raise SystemExit("No test OTP found. Request a code in the app first.")
    print(code.group())


if __name__ == "__main__":
    main()
