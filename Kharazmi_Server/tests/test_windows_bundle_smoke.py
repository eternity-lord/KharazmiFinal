"""Smoke runner diagnostics must not leak arbitrary server output."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'windows' / 'smoke_bundle.py'


def _module():
    spec = importlib.util.spec_from_file_location('smoke_bundle_fixture', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_diagnostics_redact_unknown_lines_and_preserve_safe_startup_messages(tmp_path, capsys):
    smoke = _module()
    (tmp_path / 'start-2.log').write_text('JWT=synthetic-private\nStartup migrations applied=0\nINFO: Application startup complete.\n', encoding='utf-8')
    (tmp_path / '.env').write_text('synthetic-private', encoding='utf-8')
    smoke.print_failure_diagnostics(tmp_path)
    output = capsys.readouterr().out
    assert 'synthetic-private' not in output
    assert 'Startup migrations applied=0' in output
    assert 'Application startup complete.' in output
    assert '.env' in output


def test_stop_server_waits_and_escalates_after_timeout(monkeypatch):
    import subprocess

    smoke = _module()
    monkeypatch.setattr(smoke.os, 'name', 'posix')

    class Process:
        def __init__(self):
            self.actions = []
            self.calls = 0

        def poll(self):
            return None

        def terminate(self):
            self.actions.append('terminate')

        def kill(self):
            self.actions.append('kill')

        def wait(self, timeout):
            self.actions.append('wait')
            self.calls += 1
            if self.calls == 1:
                raise subprocess.TimeoutExpired('fixture', timeout)
            return 0

    process = Process()
    smoke.stop_server(process)
    assert process.actions == ['terminate', 'wait', 'kill', 'wait']
