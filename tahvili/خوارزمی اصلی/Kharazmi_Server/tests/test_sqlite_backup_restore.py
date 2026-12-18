"""Backup/restore primitives must operate only on synthetic SQLite files."""
import sqlite3

import pytest

from services.sqlite_backup import backup_database, prune_backups, restore_database


def _make_db(path, value='original'):
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)')
        conn.execute('INSERT INTO sample VALUES (1, ?)', (value,))


def _value(path):
    with sqlite3.connect(path) as conn:
        return conn.execute('SELECT value FROM sample').fetchone()[0]


def test_restore_valid_backup_overwrites_partial_migration(tmp_path):
    db = tmp_path / 'synthetic.sqlite3'
    _make_db(db)
    with sqlite3.connect(db) as conn:
        backup = backup_database(conn, db)
        conn.execute("UPDATE sample SET value='partial migration'")
        conn.execute('CREATE TABLE partial (id INTEGER)')
        conn.commit()
    restore_database(backup, db)
    assert _value(db) == 'original'
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM sqlite_master WHERE name='partial'").fetchone() == (0,)
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    assert _value(backup) == 'original'


def test_invalid_backup_cannot_replace_database(tmp_path):
    db = tmp_path / 'synthetic.sqlite3'
    _make_db(db)
    broken = tmp_path / 'broken.sqlite3'
    broken.write_text('not a sqlite database')
    with pytest.raises((sqlite3.DatabaseError, RuntimeError)):
        restore_database(broken, db)
    assert _value(db) == 'original'


def test_backups_are_unique_and_retention_affects_only_own_files(tmp_path):
    db = tmp_path / 'synthetic.sqlite3'
    other = tmp_path / 'other.sqlite3'
    _make_db(db)
    _make_db(other, 'other')
    with sqlite3.connect(db) as conn:
        backups = [backup_database(conn, db) for _ in range(4)]
    with sqlite3.connect(other) as conn:
        unrelated = backup_database(conn, other)
    assert len(set(backups)) == 4
    prune_backups(db, keep=2)
    assert all(p.exists() for p in backups[-2:])
    assert all(not p.exists() for p in backups[:2])
    assert unrelated.exists()
    assert _value(unrelated) == 'other'


def test_invalid_retention_fails_without_deleting_backups(tmp_path):
    db = tmp_path / 'synthetic.sqlite3'
    _make_db(db)
    with sqlite3.connect(db) as conn:
        backup = backup_database(conn, db)
    with pytest.raises(ValueError):
        prune_backups(db, keep=0)
    assert backup.exists()


def test_backup_and_restore_include_wal_changes(tmp_path):
    db = tmp_path / 'synthetic.sqlite3'
    _make_db(db)
    conn = sqlite3.connect(db)
    try:
        assert conn.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',)
        conn.execute("UPDATE sample SET value='in wal'")
        conn.commit()
        backup = backup_database(conn, db)
        assert _value(backup) == 'in wal'
    finally:
        conn.close()
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE sample SET value='changed'")
    restore_database(backup, db)
    assert _value(db) == 'in wal'


def test_restore_checks_counts_of_key_tables_in_backup_and_target(tmp_path, monkeypatch):
    from services import sqlite_backup

    db = tmp_path / 'synthetic.sqlite3'
    _make_db(db)
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE users (id INTEGER PRIMARY KEY)')
        conn.executemany('INSERT INTO users (id) VALUES (?)', [(1,), (2,)])
        conn.execute('CREATE TABLE enrollments (id INTEGER PRIMARY KEY)')
        conn.execute('INSERT INTO enrollments VALUES (1)')
        conn.commit()
        backup = backup_database(conn, db)
        conn.execute('DELETE FROM users')
        conn.commit()
    calls = []
    original = sqlite_backup._key_table_counts

    def record_counts(conn):
        counts = original(conn)
        calls.append(counts)
        return counts

    monkeypatch.setattr(sqlite_backup, '_key_table_counts', record_counts)
    restore_database(backup, db)
    assert calls == [{'users': 2, 'enrollments': 1}, {'users': 2, 'enrollments': 1}]


def test_restore_rejects_key_table_count_mismatch(tmp_path, monkeypatch):
    from services import sqlite_backup

    db = tmp_path / 'synthetic.sqlite3'
    _make_db(db)
    with sqlite3.connect(db) as conn:
        backup = backup_database(conn, db)
    counts = iter([{'users': 1}, {'users': 2}])
    monkeypatch.setattr(sqlite_backup, '_key_table_counts', lambda conn: next(counts))
    with pytest.raises(RuntimeError, match='row count'):
        restore_database(backup, db)


def test_restore_closes_both_connections_on_success(tmp_path, monkeypatch):
    from services import sqlite_backup

    db = tmp_path / 'synthetic.sqlite3'
    _make_db(db)
    with sqlite3.connect(db) as conn:
        backup = backup_database(conn, db)
    closed = []
    original_connect = sqlite3.connect

    class TrackingConnection(sqlite3.Connection):
        def close(self):
            closed.append(True)
            return super().close()

    def tracked_connect(*args, **kwargs):
        return original_connect(*args, factory=TrackingConnection, **kwargs)

    monkeypatch.setattr(sqlite_backup.sqlite3, 'connect', tracked_connect)
    restore_database(backup, db)
    assert len(closed) == 2


def test_restore_closes_connections_on_verification_failure(tmp_path, monkeypatch):
    from services import sqlite_backup

    db = tmp_path / 'synthetic.sqlite3'
    _make_db(db)
    with sqlite3.connect(db) as conn:
        backup = backup_database(conn, db)
    closed = []
    original_connect = sqlite3.connect

    class TrackingConnection(sqlite3.Connection):
        def close(self):
            closed.append(True)
            return super().close()

    def tracked_connect(*args, **kwargs):
        return original_connect(*args, factory=TrackingConnection, **kwargs)

    counts = iter([{'users': 1}, {'users': 2}])
    monkeypatch.setattr(sqlite_backup.sqlite3, 'connect', tracked_connect)
    monkeypatch.setattr(sqlite_backup, '_key_table_counts', lambda conn: next(counts))
    with pytest.raises(RuntimeError, match='row count'):
        restore_database(backup, db)
    assert len(closed) == 2


def test_restore_does_not_blindly_retry_when_file_is_locked(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    db = tmp_path / 'synthetic.sqlite3'
    _make_db(db)
    with sqlite3.connect(db) as conn:
        backup = backup_database(conn, db)
    blocker = sqlite3.connect(db)
    try:
        blocker.execute('BEGIN EXCLUSIVE')
        env = dict(os.environ, BACKUP_TEST=str(backup), DATABASE_TEST=str(db),
                   PYTHONPATH=str(Path(__file__).resolve().parents[1]))
        script = '''
import os
from pathlib import Path
from services.sqlite_backup import restore_database
try:
    restore_database(Path(os.environ['BACKUP_TEST']), Path(os.environ['DATABASE_TEST']))
except Exception:
    print('LOCK_REFUSED')
else:
    raise AssertionError('locked restore unexpectedly succeeded')
'''
        result = subprocess.run([sys.executable, '-c', script], env=env, text=True,
                                capture_output=True, timeout=8)
        assert result.returncode == 0
        assert 'LOCK_REFUSED' in result.stdout
    finally:
        blocker.rollback()
        blocker.close()
