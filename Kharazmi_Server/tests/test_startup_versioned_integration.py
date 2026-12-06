"""Versioning and defaults are tested with disposable synthetic SQLite files."""
import sqlite3
import subprocess
import sys

import pytest
from test_safe_upgrade_passwords import SERVER, _environment, _seed


def _start(db):
    return subprocess.run([sys.executable, '-c', 'import main'], cwd=SERVER, env=_environment(db),
                          capture_output=True, text=True, timeout=60)


@pytest.mark.xfail(strict=True, reason="versioned migration / no default-branch insert on existing DB / count-only log not done yet")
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


@pytest.mark.xfail(strict=True, reason="versioned migration / no default-branch insert on existing DB / count-only log not done yet")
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


@pytest.mark.xfail(strict=True, reason="versioned migration / no default-branch insert on existing DB / count-only log not done yet")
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
