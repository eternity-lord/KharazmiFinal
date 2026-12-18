"""Exercise the seeded accounts and the existing test-database OTP path."""
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_test_data.py"
SERVER = SCRIPT.parents[1]


def test_synthetic_seed_supports_all_six_logins(tmp_path):
    db = tmp_path / "fake.sqlite3"
    env = os.environ.copy()
    env.update(DATABASE_URL=f"sqlite:///{db}", JWT_SECRET_KEY="test-only-signing-key", ENV="test", KHARAZMI_UPLOAD_ROOT=str(tmp_path / "uploads"))
    subprocess.run([sys.executable, str(SCRIPT), "--db", str(db)], env=env, check=True, capture_output=True, text=True)
    program = r'''
import re
import sqlite3
from fastapi.testclient import TestClient
from main import app
import os
from urllib.parse import urlparse
p = urlparse(os.environ['DATABASE_URL']).path
with TestClient(app) as c:
    for mobile in ['09000000001','09000000002','09000000003','09000000004']:
        r = c.post('/auth/login', json={'mobile':mobile, 'password':'Test12345'})
        assert r.status_code == 200, (mobile,r.status_code,r.text)
    for mobile in ['09000000005','09000000006']:
        r = c.post('/auth/student/request_otp', json={'mobile':mobile})
        assert r.status_code == 200, (r.status_code,r.text)
        with sqlite3.connect(p) as conn:
            msg = conn.execute('SELECT message_text FROM sms_logs WHERE target_group=? ORDER BY id DESC LIMIT 1', ('student_otp_'+mobile,)).fetchone()[0]
        otp = re.search(r'\b\d{6}\b', msg).group(0)
        r = c.post('/auth/student/login', json={'mobile':mobile,'otp':otp})
        assert r.status_code == 200, (r.status_code,r.text)
'''
    subprocess.run([sys.executable, "-c", program], env=env, cwd=SERVER, check=True, capture_output=True, text=True)
