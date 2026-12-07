"""CI smoke test for a built server executable using only disposable data."""
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def main():
    executable = Path(sys.argv[1]).resolve()
    if not executable.is_file():
        raise RuntimeError('Bundle executable missing')
    with tempfile.TemporaryDirectory(prefix='kharazmi-bundle-ci-') as tmp:
        root = Path(tmp)
        database = root / 'fixture.sqlite3'
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        env = dict(os.environ, ENV='production', JWT_SECRET_KEY='synthetic-ci-only-key',
                   DATABASE_URL='sqlite:///' + database.as_posix(), PORT=str(port),
                   KHARAZMI_BIND_ADDRESS='127.0.0.1', PYTHONUNBUFFERED='1')

        def run_server(number):
            log = root / f'start-{number}.log'
            with log.open('w+', encoding='utf-8') as output:
                process = subprocess.Popen([str(executable), '--data-dir', str(root), 'serve'],
                                           env=env, stdout=output, stderr=subprocess.STDOUT)
                try:
                    deadline = time.monotonic() + 120
                    while time.monotonic() < deadline:
                        if process.poll() is not None:
                            raise RuntimeError('Server exited before health check')
                        try:
                            with urllib.request.urlopen(f'http://127.0.0.1:{port}/_installer/health', timeout=1) as response:
                                if response.status == 200 and b'"ok"' in response.read():
                                    break
                        except (OSError, ValueError):
                            time.sleep(0.25)
                    else:
                        raise RuntimeError('Server health check timed out')
                finally:
                    process.terminate()
                    try:
                        process.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=30)
            return log.read_text(encoding='utf-8', errors='replace')

        run_server(1)
        if not database.is_file():
            raise RuntimeError('Fresh database missing')
        with sqlite3.connect(database) as connection:
            if not connection.execute('SELECT count(*) FROM schema_version').fetchone()[0]:
                raise RuntimeError('Schema version not recorded')
        second_log = run_server(2)
        if 'Startup migrations applied=0' not in second_log:
            raise RuntimeError('Second startup did not report zero migrations')
        backups = list((root / 'backups').glob('*.sqlite3'))
        if not backups:
            raise RuntimeError('Second startup did not produce backup')
        with sqlite3.connect(backups[-1].as_uri() + '?mode=ro', uri=True) as connection:
            if connection.execute('PRAGMA integrity_check').fetchone() != ('ok',):
                raise RuntimeError('Backup integrity check failed')
        credentials = '09012345678\nsynthetic-ci-password\nsynthetic-ci-password\n'
        result = subprocess.run([str(executable), '--data-dir', str(root), 'first-admin'], env=env,
                                input=credentials, text=True, capture_output=True, timeout=90)
        if result.returncode or 'synthetic-ci-password' in result.stdout + result.stderr:
            raise RuntimeError('First-admin tool failed or disclosed its input')
        with sqlite3.connect(database) as connection:
            row = connection.execute("SELECT password FROM users WHERE username=? AND role='admin'", ('09012345678',)).fetchone()
            if not row or not row[0].startswith('$pbkdf2-sha256$'):
                raise RuntimeError('First admin was not created with a password hash')
        print('Bundle smoke passed: health, schema, backup, zero migrations and first admin')


if __name__ == '__main__':
    main()
