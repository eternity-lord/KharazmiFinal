"""Explicitly reset one user password; run only while the server is stopped."""
import getpass
import os
import sqlite3
import sys
from pathlib import Path

from dotenv import load_dotenv
from passlib.hash import pbkdf2_sha256
from sqlalchemy.engine import make_url

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))
from services.sqlite_backup import backup_database


def main() -> int:
    if len(sys.argv) != 2:
        print('Usage: reset_user_password.py MOBILE', file=sys.stderr)
        return 2
    load_dotenv(SERVER_DIR / '.env')
    url = make_url(os.getenv('DATABASE_URL', 'sqlite:///gaj_db.db'))
    if url.get_backend_name() != 'sqlite' or not url.database or url.database == ':memory:' or url.query:
        print('A file-based SQLite DATABASE_URL is required.', file=sys.stderr)
        return 2
    db = Path(url.database).resolve()
    if not db.is_file():
        print('Database file does not exist.', file=sys.stderr)
        return 2
    password = getpass.getpass('New password: ')
    if len(password) < 8:
        print('Password must have at least 8 characters.', file=sys.stderr)
        return 2
    if password != getpass.getpass('Confirm new password: '):
        print('Passwords do not match.', file=sys.stderr)
        return 2
    hashed = pbkdf2_sha256.hash(password)
    del password
    try:
        # BEGIN IMMEDIATE excludes other writers until the backup and update commit.
        with sqlite3.connect(db.as_uri() + '?mode=rw', uri=True, timeout=5) as conn:
            conn.execute('BEGIN IMMEDIATE')
            matches = conn.execute('SELECT COUNT(*) FROM users WHERE username = ?', (sys.argv[1],)).fetchone()[0]
            if matches != 1:
                print('Expected exactly one matching user; no changes made.', file=sys.stderr)
                return 2
            with sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=5) as reader:
                backup = backup_database(reader, db)
            conn.execute('UPDATE users SET password = ? WHERE username = ?', (hashed, sys.argv[1]))
            conn.commit()
        print(f'Password reset completed. Backup: {backup}')
        return 0
    except (sqlite3.Error, OSError, RuntimeError):
        print('Reset failed; database update was rolled back.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
