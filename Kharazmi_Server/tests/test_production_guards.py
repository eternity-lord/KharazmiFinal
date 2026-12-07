"""Production-only guards exercised in an isolated interpreter and database."""
import os
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]


def test_production_disables_diagnostics_docs_and_mock_payments(tmp_path):
    script = '''
from fastapi.testclient import TestClient
import main
from dependencies import check_admin_access
from payment_gateways import get_payment_gateway
main.app.dependency_overrides[check_admin_access] = lambda: "admin"
client = TestClient(main.app)
for path in ("/docs", "/redoc", "/openapi.json"):
    assert client.get(path).status_code == 404, path
response = client.post("/test/transaction_logic", json={"student_id": 1, "amount": 100, "target_wallet": "teacher", "description": "fixture", "payment_method": "cash", "date": "1405/06/08"})
assert response.status_code == 404, response.status_code
try:
    get_payment_gateway("zarinpal")
except RuntimeError:
    pass
else:
    raise AssertionError("mock gateway was enabled in production")
'''
    env = dict(os.environ, ENV='production', DATABASE_URL=f'sqlite:///{tmp_path / "fixture.sqlite3"}',
               JWT_SECRET_KEY='isolated-test-only-key', KHARAZMI_UPLOAD_ROOT=str(tmp_path / 'uploads'))
    result = subprocess.run([sys.executable, '-c', script], cwd=SERVER, env=env,
                            capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stderr
