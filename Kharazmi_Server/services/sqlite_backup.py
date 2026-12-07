"""SQLite backup primitives. Not wired into startup; exclusive ownership required."""
import hashlib
import os
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def _verify_integrity(conn: sqlite3.Connection) -> None:
    if conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise RuntimeError('SQLite integrity check failed')


KEY_TABLES = (
    'users', 'teachers', 'students', 'courses', 'enrollments', 'installments',
    'transactions', 'session_logs', 'attendances', 'payments', 'financial_audit_logs',
)


def _key_table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return {name: conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for name in KEY_TABLES if name in tables}


def _logical_digest(conn: sqlite3.Connection) -> bytes:
    digest = hashlib.sha256()
    for line in conn.iterdump():
        digest.update(line.encode('utf-8'))
        digest.update(b'\n')
    return digest.digest()


# SQLite primary result codes are stable across SQLite and Python versions.
# sqlite3.SQLITE_BUSY / SQLITE_LOCKED are not exported by Python 3.10.
_SQLITE_BUSY = 5
_SQLITE_LOCKED = 6


def _backup_without_lock_retry(source: sqlite3.Connection, target: sqlite3.Connection) -> None:
    def progress(status: int, remaining: int, total: int) -> None:
        if (status & 0xff) in (_SQLITE_BUSY, _SQLITE_LOCKED):
            raise RuntimeError('SQLite backup or restore is locked')

    source.backup(target, progress=progress)


def backup_database(source: sqlite3.Connection, database_path: Path) -> Path:
    """Copy a consistent SQLite snapshot without overwriting an earlier backup."""
    folder = database_path.parent / 'backups'
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = folder / f'{database_path.stem}-{stamp}-{uuid.uuid4().hex}.sqlite3'
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:
        with closing(sqlite3.connect(path)) as target:
            _backup_without_lock_retry(source, target)
            _verify_integrity(target)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def restore_database(backup_path: Path, database_path: Path) -> None:
    """Restore and verify an offline DB. Caller must exclude every other writer.

    A failed restore must be treated as fatal by the caller; the backup remains.
    """
    if not backup_path.is_file() or not database_path.is_file():
        raise RuntimeError('Backup and database must be existing files')
    if os.path.samefile(backup_path, database_path):
        raise RuntimeError('Backup and database must be different files')
    with closing(sqlite3.connect(backup_path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as source:
        _verify_integrity(source)
        expected = _logical_digest(source)
        expected_counts = _key_table_counts(source)
        with closing(sqlite3.connect(database_path.resolve().as_uri() + '?mode=rw', uri=True, timeout=5)) as target:
            _backup_without_lock_retry(source, target)
            _verify_integrity(target)
            if _key_table_counts(target) != expected_counts:
                raise RuntimeError('Restored database key table row count mismatch')
            if _logical_digest(target) != expected:
                raise RuntimeError('Restored database does not match backup')


def prune_backups(database_path: Path, keep: int = 10) -> int:
    """Keep the newest backups for this DB only; call only after successful upgrade."""
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 1:
        raise ValueError('Backup retention must be a positive integer')
    folder = database_path.parent / 'backups'
    if not folder.is_dir():
        return 0
    pattern = re.compile(re.escape(database_path.stem) + r'-\d{8}T\d{12}Z-[0-9a-f]{32}\.sqlite3\Z')
    files = sorted(path for path in folder.iterdir()
                   if not path.is_symlink() and path.is_file() and pattern.fullmatch(path.name))
    old = files[:-keep]
    for path in old:
        path.unlink()
    return len(old)
