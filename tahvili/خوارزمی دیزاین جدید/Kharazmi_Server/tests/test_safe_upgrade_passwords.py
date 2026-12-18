"""Password startup and reset contracts, using only temporary synthetic databases."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine

import models
from dependencies import hash_password, verify_password

SERVER = Path(__file__).resolve().parents[1]


def _environment(db):
    env = dict(os.environ)
    env['DATABASE_URL'] = f'sqlite:///{db}'
    env['JWT_SECRET_KEY'] = 'isolated-test-only-key'
    env['KHARAZMI_UPLOAD_ROOT'] = str(db.parent / 'uploads')
    return env


def _seed(db):
    engine = create_engine(f'sqlite:///{db}')
    models.Base.metadata.create_all(engine)
    engine.dispose()
    known_hash = hash_password('fixture-password-one')
    with sqlite3.connect(db) as conn:
        conn.executemany('INSERT INTO users (username,password,role,sub_role) VALUES (?,?,?,?)', [
            ('09120000001', known_hash, 'admin', 'admin'),
            ('09120000002', 'opaque-unknown-format', 'admin', 'admin'),
        ])
    return known_hash


def _passwords(db):
    with sqlite3.connect(db) as conn:
        return dict(conn.execute('SELECT username,password FROM users'))


def test_startup_leaves_unknown_passwords_unchanged_and_counts_them(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    before = _passwords(db)
    run = subprocess.run([sys.executable, '-c', 'import main'], cwd=SERVER,
                         env=_environment(db), capture_output=True, text=True, timeout=60)
    assert run.returncode == 0
    assert _passwords(db) == before
    assert 'unknown password formats: 1' in run.stdout.lower()
    assert 'opaque-unknown-format' not in run.stdout
    assert '09120000002' not in run.stdout


def test_reset_password_only_changes_target_and_creates_backup(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    before = _passwords(db)
    run = subprocess.run([sys.executable, 'scripts/reset_user_password.py', '09120000002'],
                         cwd=SERVER, env=_environment(db), capture_output=True, text=True,
                         input='YES\nfixture-new-password\nfixture-new-password\n', timeout=60)
    assert run.returncode == 0
    after = _passwords(db)
    assert after['09120000001'] == before['09120000001']
    assert verify_password('fixture-new-password', after['09120000002'])
    assert 'fixture-new-password' not in run.stdout + run.stderr
    backups = list((tmp_path / 'backups').glob('*.sqlite3'))
    assert backups
    assert _passwords(backups[-1]) == before


def test_reset_refuses_non_sqlite_before_requesting_password(tmp_path):
    env = _environment(tmp_path / 'test.sqlite3')
    env['DATABASE_URL'] = 'postgresql://localhost/synthetic'
    run = subprocess.run([sys.executable, 'scripts/reset_user_password.py', '09120000002'],
                         cwd=SERVER, env=env, capture_output=True, text=True, timeout=60)
    assert run.returncode != 0
    assert 'sqlite' in run.stderr.lower()
    assert 'New password:' not in run.stderr


def test_reset_unknown_user_does_not_change_db_or_create_backup(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    before = _passwords(db)
    run = subprocess.run([sys.executable, 'scripts/reset_user_password.py', '09120000003'],
                         cwd=SERVER, env=_environment(db), capture_output=True, text=True,
                         input='YES\nfixture-new-password\nfixture-new-password\n', timeout=60)
    assert run.returncode != 0
    assert _passwords(db) == before
    assert not (tmp_path / 'backups').exists()
