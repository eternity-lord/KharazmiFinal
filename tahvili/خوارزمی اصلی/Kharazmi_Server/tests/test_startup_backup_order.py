"""Startup backup and fail-closed checks against isolated synthetic files."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]


def _env(db):
    return dict(os.environ, DATABASE_URL=f'sqlite:///{db}',
                JWT_SECRET_KEY='isolated-test-only-key',
                KHARAZMI_UPLOAD_ROOT=str(db.parent / 'uploads'), ENV='production')


def _existing(path):
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE synthetic_marker (id INTEGER PRIMARY KEY, value TEXT)')
        conn.execute('INSERT INTO synthetic_marker VALUES (1, ?)', ('fixture',))


def test_verified_backup_exists_before_first_create_all(tmp_path):
    db = tmp_path / 'existing.sqlite3'
    _existing(db)
    script = '''
import os, sqlite3
from pathlib import Path
import models
original = models.Base.metadata.create_all
path = Path(os.environ['SYNTHETIC_DB'])
def checked(*args, **kwargs):
    backups = list((path.parent / 'backups').glob('*.sqlite3'))
    if not backups:
        raise AssertionError('backup missing before create_all')
    with sqlite3.connect(backups[-1]) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert conn.execute('SELECT count(*) FROM synthetic_marker').fetchone() == (1,)
    print('ORDER_VERIFIED', flush=True)
    raise RuntimeError('synthetic stop after order check')
models.Base.metadata.create_all = checked
try:
    import main
except RuntimeError:
    pass
'''
    env = _env(db)
    env['SYNTHETIC_DB'] = str(db)
    result = subprocess.run([sys.executable, '-c', script], cwd=SERVER, env=env,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, 'A verified backup must exist before create_all.'
    assert 'ORDER_VERIFIED' in result.stdout


def test_failed_initialization_restores_existing_db_and_refuses_start(tmp_path):
    db = tmp_path / 'existing.sqlite3'
    _existing(db)
    script = '''
import models
from sqlalchemy import text
def fail(*args, **kwargs):
    with models.engine.begin() as conn:
        conn.execute(text("UPDATE synthetic_marker SET value='changed'"))
    raise RuntimeError('synthetic failure')
models.Base.metadata.create_all = fail
import main
'''
    result = subprocess.run([sys.executable, '-c', script], cwd=SERVER, env=_env(db),
                            capture_output=True, text=True, timeout=60)
    assert result.returncode != 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT value FROM synthetic_marker').fetchone() == ('fixture',)
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    backups = list((tmp_path / 'backups').glob('*.sqlite3'))
    assert backups
    assert str(backups[-1]) in result.stdout + result.stderr


def test_index_failure_restores_backup_and_blocks_startup(tmp_path):
    db = tmp_path / 'existing.sqlite3'
    _existing(db)
    script = '''
import models
from sqlalchemy import event
@event.listens_for(models.engine, 'before_cursor_execute')
def fail_on_index(conn, cursor, statement, parameters, context, executemany):
    if 'CREATE UNIQUE INDEX IF NOT EXISTS uq_session_course_date_active' in statement:
        raise RuntimeError('synthetic private diagnostic')
import main
'''
    result = subprocess.run([sys.executable, '-c', script], cwd=SERVER, env=_env(db),
                            capture_output=True, text=True, timeout=60)
    assert result.returncode != 0
    assert 'synthetic private diagnostic' not in result.stdout + result.stderr
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert tables == {'synthetic_marker'}
        assert conn.execute('SELECT value FROM synthetic_marker').fetchone() == ('fixture',)
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    backups = list((tmp_path / 'backups').glob('*.sqlite3'))
    assert len(backups) == 1
    assert str(backups[0]) in result.stdout + result.stderr
