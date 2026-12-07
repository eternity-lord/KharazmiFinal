"""First-admin CLI tests use only isolated synthetic databases."""
import importlib.util
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine

import models
from dependencies import verify_password

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'create_first_admin.py'
MOBILE = '09012345678'
PASSWORD = 'synthetic-first-password'


def _module():
    spec = importlib.util.spec_from_file_location('synthetic_first_admin', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _database(path):
    engine = create_engine(f'sqlite:///{path}')
    models.Base.metadata.create_all(engine)
    engine.dispose()


def _answers(monkeypatch, module, mobile=MOBILE, first=PASSWORD, second=PASSWORD):
    values = iter([mobile, first, second])
    monkeypatch.setattr(module.getpass, 'getpass', lambda prompt: next(values))


def test_creates_only_first_admin_with_hash_after_verified_backup(tmp_path, monkeypatch, capsys):
    db = tmp_path / 'synthetic.sqlite3'
    _database(db)
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db}')
    module = _module()
    _answers(monkeypatch, module)
    assert module.main() == 0
    output = capsys.readouterr()
    assert MOBILE not in output.out + output.err and PASSWORD not in output.out + output.err
    backups = list((tmp_path / 'backups').glob('*.sqlite3'))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert conn.execute('SELECT count(*) FROM users').fetchone() == (0,)
    with sqlite3.connect(db) as conn:
        username, hashed, role, sub_role, branch = conn.execute('SELECT username,password,role,sub_role,branch_id FROM users').fetchone()
        assert username == MOBILE and hashed.startswith('$pbkdf2-sha256$') and verify_password(PASSWORD, hashed)
        assert (role, sub_role, branch) == ('admin', 'admin', None)


@pytest.mark.parametrize('role,sub_role', [('admin', 'teacher'), ('teacher', 'admin'), ('', ''), ('ADMIN', None)])
def test_existing_admin_never_creates_another(tmp_path, monkeypatch, capsys, role, sub_role):
    db = tmp_path / 'synthetic.sqlite3'
    _database(db)
    with sqlite3.connect(db) as conn:
        conn.execute('INSERT INTO users(username,password,role,sub_role) VALUES (?,?,?,?)', ('old', 'old-hash', role, sub_role))
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db}')
    module = _module()
    _answers(monkeypatch, module)
    assert module.main() != 0
    output = capsys.readouterr()
    assert 'admin' in (output.out + output.err).lower()
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT username,password,role,sub_role FROM users').fetchall() == [('old', 'old-hash', role, sub_role)]
    assert not (tmp_path / 'backups').exists()


def test_failed_backup_cannot_create_admin_or_print_secret(tmp_path, monkeypatch, capsys):
    db = tmp_path / 'synthetic.sqlite3'
    _database(db)
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db}')
    module = _module()
    _answers(monkeypatch, module)
    def fail(*args):
        raise RuntimeError('private synthetic backup failure')
    monkeypatch.setattr(module, 'backup_database', fail)
    assert module.main() != 0
    output = capsys.readouterr()
    assert 'private synthetic' not in output.out + output.err
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM users').fetchone() == (0,)


@pytest.mark.parametrize('url', ['postgresql://example.invalid/test', 'sqlite:///:memory:', 'sqlite:///missing.sqlite3', ''])
def test_only_existing_file_sqlite_is_accepted(tmp_path, monkeypatch, url):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('DATABASE_URL', url)
    module = _module()
    _answers(monkeypatch, module)
    assert module.main() != 0
    assert not (tmp_path / 'missing.sqlite3').exists()


def test_teacher_mobile_collision_fails_closed(tmp_path, monkeypatch):
    db = tmp_path / 'synthetic.sqlite3'
    _database(db)
    with sqlite3.connect(db) as conn:
        conn.execute('INSERT INTO teachers(mobile) VALUES (?)', ('+989012345678',))
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db}')
    module = _module()
    _answers(monkeypatch, module)
    assert module.main() != 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM users').fetchone() == (0,)


@pytest.mark.parametrize('first,second', [('short', 'short'), (PASSWORD, 'synthetic-different')])
def test_invalid_password_never_writes_or_backs_up(tmp_path, monkeypatch, first, second):
    db = tmp_path / 'synthetic.sqlite3'
    _database(db)
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db}')
    module = _module()
    _answers(monkeypatch, module, first=first, second=second)
    assert module.main() != 0
    assert not (tmp_path / 'backups').exists()
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM users').fetchone() == (0,)


def test_insert_failure_keeps_backup_and_rolls_back_without_leaking(tmp_path, monkeypatch, capsys):
    db = tmp_path / 'synthetic.sqlite3'
    _database(db)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TRIGGER fail_admin BEFORE INSERT ON users BEGIN SELECT RAISE(ABORT, 'private synthetic'); END")
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db}')
    module = _module()
    _answers(monkeypatch, module)
    assert module.main() != 0
    output = capsys.readouterr()
    assert 'private synthetic' not in output.out + output.err
    assert PASSWORD not in output.out + output.err and MOBILE not in output.out + output.err
    assert len(list((tmp_path / 'backups').glob('*.sqlite3'))) == 1
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM users').fetchone() == (0,)


def test_getpass_echo_fallback_is_rejected(tmp_path, monkeypatch, capsys):
    import warnings

    db = tmp_path / 'synthetic.sqlite3'
    _database(db)
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db}')
    module = _module()
    def insecure_input(prompt):
        warnings.warn('synthetic', module.getpass.GetPassWarning, stacklevel=2)
        return MOBILE
    monkeypatch.setattr(module.getpass, 'getpass', insecure_input)
    assert module.main() != 0
    assert not (tmp_path / 'backups').exists()
    assert MOBILE not in capsys.readouterr().out


def test_first_admin_can_authenticate_on_isolated_server(tmp_path, monkeypatch):
    import subprocess
    import sys

    from test_safe_upgrade_passwords import SERVER, _environment

    db = tmp_path / 'synthetic.sqlite3'
    _database(db)
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db}')
    module = _module()
    _answers(monkeypatch, module)
    assert module.main() == 0
    probe = "from fastapi.testclient import TestClient; from main import app; " \
            "r=TestClient(app).post('/auth/login',json={'mobile':'09012345678','password':'synthetic-first-password'}); " \
            "assert r.status_code==200 and r.json()['sub_role']=='admin'"
    result = subprocess.run([sys.executable, '-c', probe], cwd=SERVER, env=_environment(db),
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0
