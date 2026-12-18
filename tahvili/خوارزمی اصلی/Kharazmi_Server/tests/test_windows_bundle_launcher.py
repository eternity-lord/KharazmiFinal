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


def test_reset_password_uses_private_stdin_and_restores_argv(monkeypatch, capsys):
    import io
    import sys
    from types import SimpleNamespace

    launcher = _launcher()
    secret = 'synthetic-reset-password'
    monkeypatch.setattr(sys, 'stdin', io.StringIO('09012345678\nYES\n' + secret + '\n' + secret + '\n'))
    old_argv = sys.argv
    def fake_main():
        assert sys.argv == ['reset_user_password', '09012345678']
        assert module.input('confirm') == 'YES'
        assert module._hidden_password('password') == secret
        assert module._hidden_password('confirm') == secret
        return 0
    module = SimpleNamespace(main=fake_main, _hidden_password=lambda _: None)
    monkeypatch.setitem(sys.modules, 'reset_user_password', module)
    assert launcher._reset_password() == 0
    assert sys.argv is old_argv
    assert secret not in capsys.readouterr().out


def test_data_directory_configuration_takes_precedence_over_inherited_environment(tmp_path, monkeypatch):
    launcher = _launcher()
    db = tmp_path / 'synthetic.sqlite3'
    (tmp_path / '.env').write_text('ENV=production\nDATABASE_URL=sqlite:///' + db.as_posix() + '\nJWT_SECRET_KEY=synthetic-file-key\n', encoding='utf-8')
    monkeypatch.setenv('ENV', 'development')
    monkeypatch.setenv('JWT_SECRET_KEY', 'synthetic-inherited-key')
    monkeypatch.setenv('DATABASE_URL', 'sqlite:////tmp/not-the-fixture.sqlite3')
    monkeypatch.setenv('PORT', '1234')
    monkeypatch.setenv('KHARAZMI_BIND_ADDRESS', '127.0.0.1')
    assert launcher._configure(tmp_path) == db.resolve()
    import os
    assert os.environ['JWT_SECRET_KEY'] == 'synthetic-file-key'
    assert os.environ['ENV'] == 'production'
    assert 'PORT' not in os.environ and 'KHARAZMI_BIND_ADDRESS' not in os.environ


def test_launcher_accepts_persian_diagnostics_on_legacy_windows_stdio(tmp_path, monkeypatch):
    import io
    import sys

    launcher = _launcher()
    message = 'کلاس آزمایشی'
    with (io.TextIOWrapper(io.BytesIO(), encoding='cp1252', errors='strict') as stdout,
          io.TextIOWrapper(io.BytesIO(), encoding='cp1252', errors='strict') as stderr):
        monkeypatch.setattr(sys, 'stdout', stdout)
        monkeypatch.setattr(sys, 'stderr', stderr)
        monkeypatch.setattr(launcher, '_configure', lambda _: tmp_path / 'synthetic.sqlite3')

        def emit_diagnostics():
            print(message)
            print(message, file=sys.stderr)
            return 0

        monkeypatch.setattr(launcher, '_create_admin', emit_diagnostics)
        assert launcher.main(['--data-dir', str(tmp_path), 'first-admin']) == 0
        assert stdout.buffer.getvalue().decode('utf-8') == message + '\n'
        assert stderr.buffer.getvalue().decode('utf-8') == message + '\n'
