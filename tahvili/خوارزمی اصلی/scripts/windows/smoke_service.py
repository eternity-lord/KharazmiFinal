"""Exercise the Windows service using an isolated, synthetic database."""
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import closing
from pathlib import Path

from smoke_bundle import assert_database_unlocked

SERVICE = 'KharazmiServer'


def sc(*args):
    return subprocess.run(['sc.exe', *args], capture_output=True, text=True, timeout=60, check=False)


def wait_state(state):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        result = sc('query', SERVICE)
        if result.returncode == 0 and state in result.stdout:
            return
        time.sleep(0.5)
    raise RuntimeError(f'Service did not reach {state}')


def main():
    if os.name != 'nt':
        raise RuntimeError('Service smoke test requires Windows')
    wrapper = Path(sys.argv[1]).resolve()
    if not wrapper.is_file():
        raise RuntimeError('Service executable missing')
    if sc('query', SERVICE).returncode == 0:
        raise RuntimeError('Refusing to alter an existing service')
    with tempfile.TemporaryDirectory(prefix='kharazmi-service-ci-', ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        db = root / 'fixture.sqlite3'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        (root / '.env').write_text('ENV=production\nDATABASE_URL=sqlite:///' + db.as_posix()
                                    + '\nJWT_SECRET_KEY=synthetic-service-test-key\nPORT=' + str(port)
                                    + '\nKHARAZMI_BIND_ADDRESS=127.0.0.1\n', encoding='utf-8')
        command = f'"{wrapper}" --data-dir "{root}"'
        created = False
        try:
            if sc('create', SERVICE, 'binPath=', command, 'start=', 'demand').returncode:
                raise RuntimeError('Could not register test service')
            created = True
            if sc('start', SERVICE).returncode:
                raise RuntimeError('Could not start test service')
            wait_state('RUNNING')
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/_installer/health', timeout=1) as response:
                        if response.status == 200 and b'"ok"' in response.read():
                            break
                except OSError:
                    time.sleep(0.5)
            else:
                raise RuntimeError('Service health check timed out')
            if sc('stop', SERVICE).returncode:
                raise RuntimeError('Could not stop test service')
            wait_state('STOPPED')
            if not db.is_file():
                raise RuntimeError('Service did not create synthetic database')
            with closing(sqlite3.connect(db)) as connection:
                if not connection.execute('SELECT count(*) FROM schema_version').fetchone()[0]:
                    raise RuntimeError('Service did not initialize schema')
            assert_database_unlocked(db)
            service_log = (root / 'logs' / 'service.log').read_text(encoding='utf-8-sig')
            if 'Service stopped cleanly.' not in service_log or 'Service stop timed out.' in service_log:
                raise RuntimeError('Service did not stop cleanly through its private pipe')
            print('Windows service smoke passed: start, health, controlled stop and unlocked database')
        finally:
            if created:
                sc('stop', SERVICE)
                try:
                    wait_state('STOPPED')
                finally:
                    sc('delete', SERVICE)


if __name__ == '__main__':
    main()
