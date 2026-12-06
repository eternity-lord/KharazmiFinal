"""Interactive reset safety against isolated, synthetic SQLite databases."""
import sqlite3
import subprocess
import sys

from test_safe_upgrade_passwords import SERVER, _environment, _seed

from dependencies import hash_password, verify_password

MOBILE = '09120000003'
NEW_PASSWORD = 'synthetic-new-password'


def _teacher(db, mobile=MOBILE):
    with sqlite3.connect(db) as conn:
        conn.execute('INSERT INTO teachers (mobile,password,is_approved,is_deleted,is_suspended) VALUES (?,?,?,?,?)',
                     (mobile, hash_password('synthetic-old-password'), 1, 0, 0))


def _shadow(db, mobile=MOBILE, role='teacher'):
    with sqlite3.connect(db) as conn:
        conn.execute('INSERT INTO users (username,password,role,sub_role) VALUES (?,?,?,?)',
                     (mobile, hash_password('synthetic-old-password'), role, role))


def _snapshot(db):
    with sqlite3.connect(db) as conn:
        return (conn.execute('SELECT id,username,password FROM users ORDER BY id').fetchall(),
                conn.execute('SELECT id,mobile,password FROM teachers ORDER BY id').fetchall())


def _run(db, mobile=MOBILE, dry=False, confirm='YES'):
    args = [sys.executable, 'scripts/reset_user_password.py', mobile]
    if dry:
        args.append('--dry-run')
    return subprocess.run(args, cwd=SERVER, env=_environment(db), capture_output=True, text=True,
                          input=f'{confirm}\n{NEW_PASSWORD}\n{NEW_PASSWORD}\n', timeout=60)


def test_teacher_and_linked_user_updated_atomically_and_teacher_login(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    _teacher(db)
    _shadow(db)
    before = _snapshot(db)
    result = _run(db)
    assert result.returncode == 0
    assert 'Teacher: 1' in result.stdout and 'User: 1' in result.stdout
    after = _snapshot(db)
    assert after[0][:2] == before[0][:2]
    assert verify_password(NEW_PASSWORD, after[0][-1][-1])
    assert verify_password(NEW_PASSWORD, after[1][0][-1])
    assert NEW_PASSWORD not in result.stdout + result.stderr
    backups = list((tmp_path / 'backups').glob('*.sqlite3'))
    assert len(backups) == 1 and _snapshot(backups[0]) == before
    probe = "from fastapi.testclient import TestClient; from main import app; " \
            "r=TestClient(app).post('/auth/login',json={'mobile':'09120000003','password':'synthetic-new-password'}); " \
            "assert r.status_code==200 and r.json()['role']=='teacher'"
    assert subprocess.run([sys.executable, '-c', probe], cwd=SERVER, env=_environment(db),
                          capture_output=True, text=True, timeout=60).returncode == 0


def test_teacher_only_reset(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    _teacher(db)
    before = _snapshot(db)
    result = _run(db)
    assert result.returncode == 0
    assert 'Teacher: 1' in result.stdout and 'User: 0' in result.stdout
    after = _snapshot(db)
    assert before[0] == after[0]
    assert verify_password(NEW_PASSWORD, after[1][0][-1])


def test_user_only_reset_and_login(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    result = _run(db, '09120000002')
    assert result.returncode == 0
    assert 'Teacher: 0' in result.stdout and 'User: 1' in result.stdout
    probe = "from fastapi.testclient import TestClient; from main import app; " \
            "r=TestClient(app).post('/auth/login',json={'mobile':'09120000002','password':'synthetic-new-password'}); " \
            "assert r.status_code==200 and r.json()['role']=='admin'"
    assert subprocess.run([sys.executable, '-c', probe], cwd=SERVER, env=_environment(db),
                          capture_output=True, text=True, timeout=60).returncode == 0


def test_ambiguous_teacher_and_admin_is_refused(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    _teacher(db)
    _shadow(db, role='admin')
    before = _snapshot(db)
    result = _run(db)
    assert result.returncode != 0
    assert 'ambiguous' in result.stderr.lower()
    assert _snapshot(db) == before
    assert not (tmp_path / 'backups').exists()


def test_ambiguous_mobile_variants_refused(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    _teacher(db)
    _teacher(db, '+989120000003')
    before = _snapshot(db)
    result = _run(db)
    assert result.returncode != 0 and 'ambiguous' in result.stderr.lower()
    assert _snapshot(db) == before


def test_second_update_failure_rolls_back_both(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    _teacher(db)
    _shadow(db)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TRIGGER fail_reset BEFORE UPDATE OF password ON users BEGIN SELECT RAISE(ABORT, 'synthetic'); END")
    before = _snapshot(db)
    assert _run(db).returncode != 0
    assert _snapshot(db) == before
    assert len(list((tmp_path / 'backups').glob('*.sqlite3'))) == 1


def test_dry_run_no_changes_and_no_backup(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    _teacher(db)
    _shadow(db)
    before = _snapshot(db)
    result = _run(db, dry=True)
    assert result.returncode == 0
    assert 'Teacher: 1' in result.stdout and 'User: 1' in result.stdout
    assert _snapshot(db) == before
    assert not (tmp_path / 'backups').exists()


def test_confirmation_must_be_yes(tmp_path):
    db = tmp_path / 'test.sqlite3'
    _seed(db)
    _teacher(db)
    before = _snapshot(db)
    assert _run(db, confirm='NO').returncode != 0
    assert _snapshot(db) == before
    assert not (tmp_path / 'backups').exists()
