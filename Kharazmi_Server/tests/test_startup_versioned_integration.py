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
