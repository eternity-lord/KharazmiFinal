"""Bundle launcher safety checks use synthetic SQLite databases only."""
import importlib.util
import sqlite3
from pathlib import Path

import pytest

LAUNCHER = Path(__file__).resolve().parents[2] / 'scripts' / 'windows' / 'bundle_launcher.py'


def _launcher():
    spec = importlib.util.spec_from_file_location('bundle_launcher_fixture', LAUNCHER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_binding_is_loopback_until_admin_exists_and_fails_closed_on_bad_db(tmp_path):
    launcher = _launcher()
    db = tmp_path / 'synthetic.sqlite3'
    assert launcher.binding_for_database(db, '0.0.0.0') == '127.0.0.1'
    assert not db.exists()
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE users (role TEXT, sub_role TEXT)')
    assert launcher.binding_for_database(db, '0.0.0.0') == '127.0.0.1'
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO users VALUES ('admin', 'admin')")
    assert launcher.binding_for_database(db, '0.0.0.0') == '0.0.0.0'
    assert launcher.binding_for_database(db, '127.0.0.1') == '127.0.0.1'
    with pytest.raises(ValueError):
        launcher.binding_for_database(db, '8.8.8.8')
    broken = tmp_path / 'bad.sqlite3'
    with sqlite3.connect(broken) as conn:
        conn.execute('CREATE TABLE other (id INTEGER)')
    with pytest.raises(sqlite3.Error):
        launcher.binding_for_database(broken, '0.0.0.0')


def test_service_stop_pipe_closes_server_on_stop_or_eof():
    import io

    launcher = _launcher()
    for message in ('STOP\n', ''):
        server = type('FakeServer', (), {'should_exit': False})()
        launcher.stop_on_service_input(server, io.StringIO(message))
        assert server.should_exit
