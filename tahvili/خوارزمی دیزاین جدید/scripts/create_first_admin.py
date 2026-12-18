"""Create the first administrator in an existing SQLite database, offline.

Requires an explicit DATABASE_URL. Never creates schema or a database file.
The operator must stop the server and all other writers before running it.
"""
import getpass
import os
import sqlite3
import sys
import warnings
from contextlib import closing
from pathlib import Path

from passlib.hash import pbkdf2_sha256
from sqlalchemy.engine import make_url

SERVER = Path(__file__).resolve().parents[1] / 'Kharazmi_Server'
sys.path.insert(0, str(SERVER))
sys.path.insert(0, str(SERVER / 'scripts'))
from reset_user_password import _normalize_mobile

from services.sqlite_backup import backup_database


def _hidden(prompt):
    # Never fall back to terminal echo when the platform cannot hide input.
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        return getpass.getpass(prompt)


def _target_database():
    raw = os.environ.get('DATABASE_URL', '')
    if not raw:
        return None
    try:
        url = make_url(raw)
    except Exception:
        return None
    if url.get_backend_name() != 'sqlite' or not url.database or url.database == ':memory:' or url.query:
        return None
    path = Path(url.database).resolve()
    return path if path.is_file() else None


def _admin_exists(conn):
    return bool(conn.execute("""
        SELECT EXISTS(SELECT 1 FROM users
        WHERE lower(trim(coalesce(role, ''))) = 'admin'
           OR lower(trim(coalesce(sub_role, ''))) = 'admin'
           OR (trim(coalesce(role, '')) = '' AND trim(coalesce(sub_role, '')) = ''))
    """).fetchone()[0])


def main() -> int:
    db = _target_database()
    if db is None:
        print('An explicit existing file-based SQLite DATABASE_URL is required.', file=sys.stderr)
        return 2
    try:
        print('Stop the server and all database writers before continuing.')
        mobile = _normalize_mobile(_hidden('Administrator mobile (hidden): '))
        if not mobile:
            print('Invalid mobile; no changes made.', file=sys.stderr)
            return 2
        password = _hidden('Password (hidden): ')
        confirmation = _hidden('Confirm password (hidden): ')
        if len(password) < 8 or password != confirmation:
            print('Password must match and contain at least 8 characters; no changes made.', file=sys.stderr)
            return 2
        hashed = pbkdf2_sha256.hash(password)
        del password, confirmation
        with closing(sqlite3.connect(db.as_uri() + '?mode=rw', uri=True, timeout=5)) as conn:
            conn.execute('BEGIN IMMEDIATE')
            if _admin_exists(conn):
                conn.rollback()
                print('An admin already exists; no changes made.', file=sys.stderr)
                return 2
            # Reject collisions even where stored numbers use alternate formatting.
            if any(_normalize_mobile(row[0]) == mobile for row in conn.execute('SELECT username FROM users')):
                conn.rollback()
                print('Account identifier already exists; no changes made.', file=sys.stderr)
                return 2
            if any(_normalize_mobile(row[0]) == mobile for row in conn.execute('SELECT mobile FROM teachers')):
                conn.rollback()
                print('Account identifier conflicts with a teacher; no changes made.', file=sys.stderr)
                return 2
            with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=5)) as source:
                backup_database(source, db)
            conn.execute('INSERT INTO users(username,password,full_name,role,sub_role,branch_id) VALUES (?,?,?,?,?,?)',
                         (mobile, hashed, 'مدیر سیستم', 'admin', 'admin', None))
            conn.commit()
        print('First admin created. Verified backup is in the backups directory beside the database.')
        return 0
    except (Exception, KeyboardInterrupt):
        # Context manager closes SQLite connection and rolls back uncommitted writes.
        # Do not print exception text: it can contain database content or input.
        print('First admin creation failed; no uncommitted changes were saved.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
