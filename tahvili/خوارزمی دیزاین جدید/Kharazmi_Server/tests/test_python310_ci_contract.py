"""The additional compatibility job must run the Python suites on 3.10."""
from pathlib import Path


def test_ci_runs_additional_python310_server_and_route_suites():
    workflow = (Path(__file__).resolve().parents[2] / '.github' / 'workflows' / 'tests.yml').read_text(encoding='utf-8')
    assert 'python-310:' in workflow
    job = workflow.split('  python-310:', 1)[1].split('\n  route-audit:', 1)[0]
    assert 'python-version: "3.10"' in job
    assert 'python -m pytest Kharazmi_Server/tests -q' in job
    assert 'python -m pytest tests/route_audit -q' in job
    assert 'md5sum Kharazmi_Server/gaj_db.db' in job


def test_route_audit_does_not_require_python311_datetime_utc():
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[2]
    script = "import datetime,pytest; delattr(datetime,'UTC') if hasattr(datetime,'UTC') else None; raise SystemExit(pytest.main(['tests/route_audit','--collect-only','-q']))"
    result = subprocess.run([sys.executable, '-c', script], cwd=root, text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    seed = (root / 'tests/route_audit/seed.py').read_text(encoding='utf-8')
    assert 'dt.UTC' not in seed
