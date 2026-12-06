"""Startup must reject non-SQLite URLs before any connection is opened."""
import os
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]


def test_non_sqlite_refused_before_models_create_engine(tmp_path):
    env = dict(os.environ, DATABASE_URL='postgresql://localhost/synthetic',
               JWT_SECRET_KEY='isolated-test-only-key')
    result = subprocess.run([sys.executable, '-c', 'import models'], cwd=SERVER, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert 'only sqlite' in (result.stdout + result.stderr).lower()
    assert not list(tmp_path.iterdir())


def test_sqlite_file_is_accepted_without_opening_it(tmp_path):
    db = tmp_path / 'guard-test.sqlite3'
    env = dict(os.environ, DATABASE_URL=f'sqlite:///{db}', JWT_SECRET_KEY='isolated-test-only-key')
    result = subprocess.run([sys.executable, '-c', 'import models'], cwd=SERVER, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0
    assert not db.exists()
