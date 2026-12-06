"""Guarded initialization: tests touch only isolated synthetic SQLite files."""
import sqlite3

import pytest
from sqlalchemy import create_engine, text

from services.startup_guard import StartupUpgradeError, run_guarded_startup


def _db(path):
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, marker TEXT)')
        conn.execute("INSERT INTO users VALUES (1,'original')")


def _marker(path):
    with sqlite3.connect(path) as conn:
        return conn.execute('SELECT marker FROM users').fetchone()[0]


def test_backup_verified_before_initialization(tmp_path):
    path = tmp_path / 'synthetic.sqlite3'
    _db(path)
    engine = create_engine(f'sqlite:///{path}')

    def initialize(conn):
        backups = list((tmp_path / 'backups').glob('*.sqlite3'))
        assert len(backups) == 1
        with sqlite3.connect(backups[0]) as backup:
            assert backup.execute('PRAGMA integrity_check').fetchone() == ('ok',)
            assert backup.execute('SELECT marker FROM users').fetchone() == ('original',)
        conn.execute(text('CREATE TABLE after_backup (id INTEGER)'))
        conn.commit()
        return 7

    assert run_guarded_startup(engine, path, initialize) == 7


def test_failed_upgrade_closes_connection_disposes_then_restores(tmp_path, monkeypatch, capsys):
    from services import startup_guard

    path = tmp_path / 'synthetic.sqlite3'
    _db(path)
    engine = create_engine(f'sqlite:///{path}')
    events = []
    original_dispose = engine.dispose
    original_restore = startup_guard.restore_database

    def dispose():
        assert engine.pool.checkedout() == 0
        events.append('dispose')
        original_dispose()

    def restore(backup, target):
        assert events == ['dispose']
        events.append('restore')
        original_restore(backup, target)

    monkeypatch.setattr(engine, 'dispose', dispose)
    monkeypatch.setattr(startup_guard, 'restore_database', restore)

    def initialize(conn):
        conn.execute(text("UPDATE users SET marker='partial'"))
        conn.commit()
        raise RuntimeError('private synthetic diagnostic')

    with pytest.raises(StartupUpgradeError):
        run_guarded_startup(engine, path, initialize)
    assert events == ['dispose', 'restore']
    assert _marker(path) == 'original'
    backup = next((tmp_path / 'backups').glob('*.sqlite3'))
    output = capsys.readouterr().out
    assert str(backup) in output
    assert 'private synthetic diagnostic' not in output


def test_restore_lock_fails_closed_without_retry(tmp_path, monkeypatch, capsys):
    from services import startup_guard

    path = tmp_path / 'synthetic.sqlite3'
    _db(path)
    engine = create_engine(f'sqlite:///{path}')
    attempts = []

    def locked(backup, target):
        attempts.append(1)
        raise OSError('synthetic file lock')

    monkeypatch.setattr(startup_guard, 'restore_database', locked)
    with pytest.raises(StartupUpgradeError):
        run_guarded_startup(engine, path, lambda conn: (_ for _ in ()).throw(RuntimeError('failure')))
    assert attempts == [1]
    assert str(next((tmp_path / 'backups').glob('*.sqlite3'))) in capsys.readouterr().out


def test_new_database_does_not_create_backup(tmp_path):
    path = tmp_path / 'new.sqlite3'
    engine = create_engine(f'sqlite:///{path}')

    def initialize(conn):
        conn.execute(text('CREATE TABLE first (id INTEGER)'))
        conn.commit()

    run_guarded_startup(engine, path, initialize)
    assert path.exists()
    assert not (tmp_path / 'backups').exists()


def test_invalid_retention_refuses_before_database_changes(tmp_path, monkeypatch):
    path = tmp_path / 'synthetic.sqlite3'
    _db(path)
    engine = create_engine(f'sqlite:///{path}')
    monkeypatch.setenv('KHARAZMI_BACKUP_KEEP', '0')
    invoked = []
    with pytest.raises(StartupUpgradeError):
        run_guarded_startup(engine, path, lambda conn: invoked.append(True))
    assert not invoked
    assert _marker(path) == 'original'
    assert not (tmp_path / 'backups').exists()


def test_checked_out_connection_refuses_before_any_changes(tmp_path):
    path = tmp_path / 'synthetic.sqlite3'
    _db(path)
    engine = create_engine(f'sqlite:///{path}')
    with engine.connect(), pytest.raises(StartupUpgradeError):
        run_guarded_startup(engine, path, lambda conn: None)
    assert _marker(path) == 'original'
    assert not (tmp_path / 'backups').exists()


def test_configured_retention_is_applied_after_success(tmp_path, monkeypatch):
    path = tmp_path / 'synthetic.sqlite3'
    _db(path)
    engine = create_engine(f'sqlite:///{path}')
    monkeypatch.setenv('KHARAZMI_BACKUP_KEEP', '2')
    for _ in range(4):
        run_guarded_startup(engine, path, lambda conn: None)
    assert len(list((tmp_path / 'backups').glob('*.sqlite3'))) == 2


def test_interrupted_initialization_also_restores_and_stops(tmp_path, capsys):
    path = tmp_path / 'synthetic.sqlite3'
    _db(path)
    engine = create_engine(f'sqlite:///{path}')

    def interrupted(conn):
        conn.execute(text("UPDATE users SET marker='partial'"))
        conn.commit()
        raise KeyboardInterrupt()

    with pytest.raises(StartupUpgradeError):
        run_guarded_startup(engine, path, interrupted)
    assert _marker(path) == 'original'
    assert str(next((tmp_path / 'backups').glob('*.sqlite3'))) in capsys.readouterr().out
