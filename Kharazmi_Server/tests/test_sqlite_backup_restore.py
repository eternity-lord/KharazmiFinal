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
