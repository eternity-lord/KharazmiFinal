"""Synthetic tests for Python 3.10 and Windows-compatible backup paths."""
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from test_safe_upgrade_passwords import SERVER, _environment

from services.startup_guard import StartupUpgradeError, run_guarded_startup


def test_second_real_start_succeeds_without_python311_sqlite_constants(tmp_path):
    directory = tmp_path / 'synthetic folder with spaces'
    directory.mkdir()
    db = directory / 'old sample.sqlite3'
    script = """
import sqlite3
for name in ('SQLITE_BUSY', 'SQLITE_LOCKED'):
    if hasattr(sqlite3, name):
        delattr(sqlite3, name)
import main
"""
    for _ in range(2):
        result = subprocess.run([sys.executable, '-c', script], cwd=SERVER,
                                env=_environment(db), capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stdout + result.stderr
    backups = list((directory / 'backups').glob('*.sqlite3'))
    assert len(backups) == 1
    assert not re.search(r'[<>:"/\\|?*\x00-\x1f]', backups[0].name)
    assert re.fullmatch(r'old sample-\d{8}T\d{12}Z-[0-9a-f]{32}\.sqlite3', backups[0].name)
    with sqlite3.connect(backups[0]) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert conn.execute('SELECT count(*) FROM schema_version').fetchone()[0] == 100
        assert conn.execute('SELECT version, name FROM schema_version WHERE version > 93 ORDER BY version').fetchall() == [
            (94, 'column_courses_teacher_session_total'), (95, 'column_attendances_fixed_teacher_selected'),
            (96, 'teacher_rate_history_and_snapshots'), (97, 'column_transactions_receipt_class_snapshot'),
            (98, 'column_enrollments_withdrawal_session_basis'),
            (99, 'column_transactions_original_receipt_amount'),
            (100, 'column_students_archive_identity_removed'),
        ]
    assert 'startup migrations applied=0' in result.stdout.lower()


def test_pooled_connections_closed_before_backup(tmp_path, monkeypatch):
    from services import startup_guard

    db = tmp_path / 'folder with spaces' / 'test db.sqlite3'
    db.parent.mkdir()
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE marker(id INTEGER)')
    engine = create_engine(f'sqlite:///{db}')
    closed = []
    event.listen(engine, 'close', lambda connection, record: closed.append(True))
    with engine.connect() as conn:
        conn.exec_driver_sql('SELECT 1')
    assert engine.pool.checkedin() == 1
    original = startup_guard.backup_database
    def verify_closed(source, path):
        assert closed == [True]
        assert path == db.resolve()
        return original(source, path)
    monkeypatch.setattr(startup_guard, 'backup_database', verify_closed)
    run_guarded_startup(engine, Path(db.parent / '.' / db.name), lambda conn: None)
    engine.dispose()


def test_backup_failure_diagnostic_safe_and_fail_closed(tmp_path, monkeypatch, capsys):
    from services import startup_guard

    db = tmp_path / 'spaces here' / 'test.sqlite3'
    db.parent.mkdir()
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE marker(id INTEGER)')
    engine = create_engine(f'sqlite:///{db}')
    def fail(source, path):
        raise PermissionError('private sample password 09012345678')
    monkeypatch.setattr(startup_guard, 'backup_database', fail)
    initialized = []
    with pytest.raises(StartupUpgradeError, match='Startup backup failed; no migration was run'):
        run_guarded_startup(engine, db, lambda conn: initialized.append(True))
    output = capsys.readouterr().out
    assert 'PermissionError' in output and 'permission denied' in output.lower()
    assert str(db.resolve()) in output and str(db.parent.resolve() / 'backups') in output
    assert 'private sample password' not in output and '09012345678' not in output
    assert initialized == []
    with sqlite3.connect(db) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    engine.dispose()


def test_windows_absolute_path_uri_and_filename_are_portable():
    from pathlib import PureWindowsPath

    from sqlalchemy.engine import make_url

    path = PureWindowsPath(r'C:\Kharazmi Data\sample #1.sqlite3')
    assert path.as_uri() == 'file:///C:/Kharazmi%20Data/sample%20%231.sqlite3'
    assert PureWindowsPath(make_url('sqlite:///C:/Kharazmi Data/sample #1.sqlite3').database) == path
    stamp = '20261202T123456123456Z'
    candidate = f'{path.stem}-{stamp}-' + 'a' * 32 + '.sqlite3'
    assert not re.search(r'[<>:"/\\|?*\x00-\x1f]', candidate)


@pytest.mark.parametrize('status', [5, 6, 5 | 0x100, 6 | 0x100])
def test_backup_lock_stops_without_python311_constants(monkeypatch, status):
    from services.sqlite_backup import _backup_without_lock_retry

    monkeypatch.delattr(sqlite3, 'SQLITE_BUSY', raising=False)
    monkeypatch.delattr(sqlite3, 'SQLITE_LOCKED', raising=False)
    class FakeSource:
        def backup(self, target, progress):
            progress(status, 1, 1)
    with pytest.raises(RuntimeError, match='locked'):
        _backup_without_lock_retry(FakeSource(), object())


def test_relative_database_path_with_spaces_and_hash_is_normalized(tmp_path, monkeypatch):
    directory = tmp_path / 'test folder #1'
    directory.mkdir()
    monkeypatch.chdir(tmp_path)
    path = Path('test folder #1') / 'synthetic.sqlite3'
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE marker(id INTEGER)')
        conn.execute('INSERT INTO marker VALUES (9)')
    engine = create_engine(f'sqlite:///{path}')
    run_guarded_startup(engine, path, lambda conn: None)
    backup = next((directory / 'backups').glob('*.sqlite3'))
    with sqlite3.connect(backup) as conn:
        assert conn.execute('SELECT id FROM marker').fetchone() == (9,)
    engine.dispose()


def test_unknown_sqlite_error_diagnostic_never_logs_exception_text(tmp_path, monkeypatch, capsys):
    from services import startup_guard

    db = tmp_path / 'synthetic.sqlite3'
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE marker(id INTEGER)')
    engine = create_engine(f'sqlite:///{db}')
    def fail(source, path):
        raise sqlite3.OperationalError('private synthetic login and phone 09011112222')
    monkeypatch.setattr(startup_guard, 'backup_database', fail)
    with pytest.raises(StartupUpgradeError):
        run_guarded_startup(engine, db, lambda conn: pytest.fail('must not initialize'))
    output = capsys.readouterr().out
    assert 'type=OperationalError; reason=SQLite database error' in output
    assert 'private synthetic' not in output and '09011112222' not in output
    engine.dispose()
