"""Reset a single unambiguous account; run only while the server is stopped."""
import argparse
import getpass
import os
import sqlite3
import sys
import warnings
from contextlib import closing
from pathlib import Path

from dotenv import load_dotenv
from passlib.hash import pbkdf2_sha256
from sqlalchemy.engine import make_url

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))
from services.sqlite_backup import backup_database


def _normalize_mobile(value):
    """Match the login mobile normalization without importing the server."""
    if value is None:
        return None
    text = str(value).translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')).strip()
    for char in (' ', '-', '(', ')'):
        text = text.replace(char, '')
    if text.startswith('+'):
        text = text[1:]
    if text.startswith('0098'):
        text = text[4:]
    elif text.startswith('98') and len(text) == 12:
        text = text[2:]
    if len(text) == 10 and text.startswith('9'):
        text = '0' + text
    if len(text) == 11 and text.startswith('09') and text.isdigit():
        return text
    return None


def _resolve(conn, mobile):
    teachers = [(row[0], row[1]) for row in conn.execute('SELECT id, mobile FROM teachers')
                if _normalize_mobile(row[1]) == mobile]
    users = [(row[0], row[1], row[2], row[3]) for row in conn.execute('SELECT id, username, role, sub_role FROM users')
             if _normalize_mobile(row[1]) == mobile]
    if len(teachers) > 1 or len(users) > 1:
        raise ValueError('Ambiguous mobile: multiple matching rows. No changes made.')
    if teachers and users and (users[0][2] != 'teacher' or users[0][3] not in (None, '', 'teacher')):
        raise ValueError('Ambiguous mobile: teacher and non-teacher user match. No changes made.')
    if not teachers and not users:
        raise ValueError('No matching account. No changes made.')
    return teachers, users


def _hidden_password(prompt):
    # When the input is a terminal, refusing a GetPassWarning prevents an
    # uncontrolled echo. A redirected pipe has no terminal echo to disable.
    with warnings.catch_warnings():
        warnings.simplefilter('error' if sys.stdin.isatty() else 'ignore', getpass.GetPassWarning)
        return getpass.getpass(prompt)


def main() -> int:
    parser = argparse.ArgumentParser(description='Reset one unambiguous account after stopping the server.')
    parser.add_argument('mobile')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    mobile = _normalize_mobile(args.mobile)
    if mobile is None:
        print('Invalid mobile number; no changes made.', file=sys.stderr)
        return 2
    load_dotenv(SERVER_DIR / '.env')
    try:
        url = make_url(os.getenv('DATABASE_URL', 'sqlite:///gaj_db.db'))
    except Exception:
        print('A valid file-based SQLite DATABASE_URL is required.', file=sys.stderr)
        return 2
    if url.get_backend_name() != 'sqlite' or not url.database or url.database == ':memory:' or url.query:
        print('A file-based SQLite DATABASE_URL is required.', file=sys.stderr)
        return 2
    db = Path(url.database).resolve()
    if not db.is_file():
        print('Database file does not exist.', file=sys.stderr)
        return 2
    try:
        mode = 'ro' if args.dry_run else 'rw'
        with closing(sqlite3.connect(db.as_uri() + f'?mode={mode}', uri=True, timeout=5)) as conn, conn:
            if not args.dry_run:
                conn.execute('BEGIN IMMEDIATE')
            teachers, users = _resolve(conn, mobile)
            print(f'Teacher: {len(teachers)} row(s), User: {len(users)} row(s)', flush=True)
            if args.dry_run:
                return 0
            if input('Type YES to confirm: ').strip() != 'YES':
                print('Cancelled; no changes made.', file=sys.stderr)
                return 2
            password = _hidden_password('New password: ')
            if len(password) < 8:
                print('Password must have at least 8 characters.', file=sys.stderr)
                return 2
            if password != _hidden_password('Confirm new password: '):
                print('Passwords do not match.', file=sys.stderr)
                return 2
            hashed = pbkdf2_sha256.hash(password)
            del password
            with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=5)) as reader:
                backup = backup_database(reader, db)
            if teachers:
                conn.execute('UPDATE teachers SET password = ? WHERE id = ?', (hashed, teachers[0][0]))
            if users:
                conn.execute('UPDATE users SET password = ? WHERE id = ?', (hashed, users[0][0]))
            conn.commit()
        print(f'Password reset completed. Backup: {backup}')
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (sqlite3.Error, OSError, RuntimeError, EOFError, getpass.GetPassWarning):
        print('Reset failed; database update was rolled back.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
