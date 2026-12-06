"""Versioning and defaults are tested with disposable synthetic SQLite files."""
import sqlite3
import subprocess
import sys

from test_safe_upgrade_passwords import SERVER, _environment, _seed


def _start(db):
    return subprocess.run([sys.executable, '-c', 'import main'], cwd=SERVER, env=_environment(db),
                          capture_output=True, text=True, timeout=60)


def test_existing_customized_branch_rules_and_prices_are_never_seeded_over(tmp_path):
    db = tmp_path / 'custom.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO branches(id,name,active) VALUES(2,'custom branch',1)")
        conn.execute("INSERT INTO automation_rules(id,name,condition_type,action_type,active) VALUES(42,'custom rule','other','other',1)")
        conn.execute("INSERT INTO pricing_table(id,category,count_1) VALUES(42,'custom',19)")
    result = _start(db)
    assert result.returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT id,name FROM branches').fetchall() == [(2, 'custom branch')]
        assert conn.execute('SELECT id,name FROM automation_rules').fetchall() == [(42, 'custom rule')]
        assert conn.execute('SELECT id,category,count_1 FROM pricing_table').fetchall() == [(42, 'custom', 19)]


def test_existing_previous_schema_is_inspected_upgraded_and_runs_once(tmp_path):
    db = tmp_path / 'legacy.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute('ALTER TABLE students DROP COLUMN profile_image')
    first = _start(db)
    assert first.returncode == 0
    with sqlite3.connect(db) as conn:
        assert 'profile_image' in {row[1] for row in conn.execute('PRAGMA table_info(students)')}
        versions = conn.execute('SELECT version,name FROM schema_version ORDER BY version').fetchall()
        assert versions
    second = _start(db)
    assert second.returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT version,name FROM schema_version ORDER BY version').fetchall() == versions


def test_new_db_seeds_once_and_versions_stable(tmp_path):
    db = tmp_path / 'fresh.sqlite3'
    first = _start(db)
    assert first.returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM branches').fetchone() == (1,)
        assert conn.execute('SELECT count(*) FROM automation_rules').fetchone() == (8,)
        assert conn.execute('SELECT count(*) FROM pricing_table').fetchone() == (4,)
        versions = conn.execute('SELECT version,name FROM schema_version ORDER BY version').fetchall()
        assert versions
    second = _start(db)
    assert second.returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM branches').fetchone() == (1,)
        assert conn.execute('SELECT count(*) FROM automation_rules').fetchone() == (8,)
        assert conn.execute('SELECT count(*) FROM pricing_table').fetchone() == (4,)
        assert conn.execute('SELECT version,name FROM schema_version ORDER BY version').fetchall() == versions


def test_each_legacy_patch_has_stable_numbered_entry(tmp_path):
    from services.legacy_startup_migrations import COLUMN_PATCHES, MIGRATIONS

    db = tmp_path / 'versions.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute('ALTER TABLE students DROP COLUMN profile_image')
    assert _start(db).returncode == 0
    with sqlite3.connect(db) as conn:
        versions = conn.execute('SELECT version,name FROM schema_version ORDER BY version').fetchall()
    assert versions == [(migration.version, migration.name) for migration in MIGRATIONS]
    names = {name for _, name in versions}
    assert 'column_students_profile_image' in names
    assert all(f'column_{table}_{column}' in names for table, column, _, _ in COLUMN_PATCHES)
    assert 'users_sub_role' in names and 'index_session_course_date' in names and 'number_remittances' in names


def test_unversioned_legacy_role_and_codes_are_backfilled_once(tmp_path):
    db = tmp_path / 'old.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute('ALTER TABLE users DROP COLUMN sub_role')
        conn.execute("INSERT INTO users(id,username,password,role) VALUES (3,'teacher:3','opaque','teacher')")
        conn.execute("INSERT INTO teachers(id,mobile,password,is_approved,is_deleted) VALUES (3,'09000000003','opaque',1,0)")
    assert _start(db).returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT sub_role FROM users WHERE id=3').fetchone() == ('teacher',)
        first_code = conn.execute('SELECT teacher_code FROM teachers WHERE id=3').fetchone()
        assert first_code[0] is not None
        versions = conn.execute('SELECT version,name FROM schema_version ORDER BY version').fetchall()
    assert _start(db).returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT teacher_code FROM teachers WHERE id=3').fetchone() == first_code
        assert conn.execute('SELECT version,name FROM schema_version ORDER BY version').fetchall() == versions


def test_incompatible_future_history_refuses_start_and_restores(tmp_path):
    db = tmp_path / 'future.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE schema_version(version INTEGER PRIMARY KEY, name TEXT NOT NULL)')
        conn.execute("INSERT INTO schema_version VALUES (999, 'unknown future')")
    result = _start(db)
    assert result.returncode != 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT version,name FROM schema_version').fetchall() == [(999, 'unknown future')]
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    assert len(list((tmp_path / 'backups').glob('*.sqlite3'))) == 1


def test_existing_empty_file_never_gets_defaults(tmp_path):
    db = tmp_path / 'existing-empty.sqlite3'
    db.touch()
    assert _start(db).returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM branches').fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM automation_rules').fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM pricing_table').fetchone() == (0,)


def test_existing_db_with_empty_default_tables_remains_unseeded(tmp_path):
    db = tmp_path / 'existing.sqlite3'
    _seed(db)
    assert _start(db).returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM branches').fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM automation_rules').fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM pricing_table').fetchone() == (0,)


def test_startup_logs_only_counts_and_versions_never_sensitive_values(tmp_path):
    db = tmp_path / 'sensitive-fixture.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO students(id,first_name,last_name,national_code,parent_mobile,is_deleted) VALUES (1,?,?,?,?,0)",
                     ('SyntheticPrivateName', 'SyntheticPrivateFamily', '1123581321', '09011112222'))
        conn.execute('INSERT INTO enrollments(id,student_id,is_deleted) VALUES (1,1,0)')
        conn.execute("INSERT INTO installments(id,enrollment_id,amount,due_date,is_paid,is_deleted) VALUES (1,1,864209753,'1400/01/01',0,0)")
    result = _start(db)
    assert result.returncode == 0
    output = result.stdout + result.stderr
    for sensitive in ('SyntheticPrivateName', 'SyntheticPrivateFamily', '1123581321', '09011112222',
                      '864209753', '864,209,753', 'opaque-unknown-format', '09120000001', '09120000002'):
        assert sensitive not in output
    assert 'startup migration version=' in output.lower()
    assert 'startup routine reminder count=1' in output.lower()
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM sms_logs WHERE target_group='installment_1'").fetchone() == (1,)


def test_routine_job_failure_warns_but_does_not_block_startup_or_restore(tmp_path):
    db = tmp_path / 'routine.sqlite3'
    _seed(db)
    script = '''
import models
original = models.SessionLocal
count = 0
def session_factory():
    global count
    count += 1
    if count == 2:
        raise RuntimeError('synthetic-sensitive-error')
    return original()
models.SessionLocal = session_factory
import main
'''
    result = subprocess.run([sys.executable, '-c', script], cwd=SERVER, env=_environment(db),
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0
    assert 'startup routine warning' in result.stdout.lower()
    assert 'synthetic-sensitive-error' not in result.stdout + result.stderr
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM schema_version').fetchone()[0] > 0
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)


def test_legacy_branch_backfill_refuses_missing_default_branch(tmp_path):
    db = tmp_path / 'legacy-no-default.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO branches(id,name,active) VALUES(2,'custom branch',1)")
        conn.execute('CREATE TABLE old_users(id INTEGER PRIMARY KEY, username TEXT, password TEXT, full_name TEXT, role TEXT, sub_role TEXT)')
        conn.execute('INSERT INTO old_users SELECT id, username, password, full_name, role, sub_role FROM users')
        conn.execute('DROP TABLE users')
        conn.execute('ALTER TABLE old_users RENAME TO users')
    result = _start(db)
    assert result.returncode != 0
    with sqlite3.connect(db) as conn:
        assert 'branch_id' not in {row[1] for row in conn.execute('PRAGMA table_info(users)')}
        assert conn.execute('SELECT id,name FROM branches').fetchall() == [(2, 'custom branch')]
        assert conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='schema_version'").fetchone() == (0,)
    assert len(list((tmp_path / 'backups').glob('*.sqlite3'))) == 1


def test_actual_previous_release_synthetic_schema_upgrades_safely(tmp_path):
    from pathlib import Path

    db = tmp_path / 'previous-release.sqlite3'
    fixture = Path(__file__).parent / 'fixtures' / 'previous_release_schema.sql'
    with sqlite3.connect(db) as conn:
        conn.executescript(fixture.read_text(encoding='utf-8'))
        conn.execute("INSERT INTO users(id,username,password,role,sub_role) VALUES (1,'synthetic-account','opaque-synthetic-value','admin','admin')")
    assert _start(db).returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT username,password FROM users WHERE id=1').fetchone() == ('synthetic-account', 'opaque-synthetic-value')
        assert conn.execute('SELECT count(*) FROM schema_version').fetchone()[0] > 0
        assert conn.execute('SELECT count(*) FROM branches').fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM automation_rules').fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM pricing_table').fetchone() == (0,)
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)


def test_actual_runner_applies_simulated_future_migration_once(tmp_path):
    db = tmp_path / 'future-migration.sqlite3'
    _seed(db)
    assert _start(db).returncode == 0
    script = '''
from services.legacy_startup_migrations import Migration, MIGRATIONS
def future(conn):
    conn.exec_driver_sql('CREATE TABLE synthetic_future (id INTEGER PRIMARY KEY)')
    return 1
MIGRATIONS.append(Migration(len(MIGRATIONS) + 1, 'synthetic_future', future))
import main
'''
    for _ in range(2):
        result = subprocess.run([sys.executable, '-c', script], cwd=SERVER, env=_environment(db),
                                capture_output=True, text=True, timeout=60)
        assert result.returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM schema_version WHERE name='synthetic_future'").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='synthetic_future'").fetchone() == (1,)


def test_legacy_unique_payment_index_is_preserved_and_warned(tmp_path):
    db = tmp_path / 'legacy-unique.sqlite3'
    _seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE UNIQUE INDEX uq_transactions_idempotency_key ON transactions (idempotency_key)')
    result = _start(db)
    assert result.returncode == 0
    assert 'startup warning legacy_unique_payment_index=1' in result.stdout.lower()
    with sqlite3.connect(db) as conn:
        indexes = conn.execute('PRAGMA index_list(transactions)').fetchall()
        assert any(row[1] == 'uq_transactions_idempotency_key' and row[2] == 1 for row in indexes)
    assert len(list((tmp_path / 'backups').glob('*.sqlite3'))) == 1
    second = _start(db)
    assert second.returncode == 0
    assert 'startup warning legacy_unique_payment_index=1' in second.stdout.lower()
