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
