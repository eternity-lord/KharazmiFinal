"""CI smoke test for a built server executable using only disposable data."""
import json
import os
import re
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

_SAFE_LOG = re.compile(r'^(?:Startup migrations applied=0|Startup migration version=\d+ count=\d+|INFO:\s+Application startup complete\.|INFO:\s+Application shutdown complete\.)$')


def print_failure_diagnostics(root):
    """Only allow known nonsensitive lines; list names and sizes, not content."""
    path = root / 'start-2.log'
    lines = path.read_text(encoding='utf-8', errors='replace').splitlines() if path.exists() else []
    safe = [line if _SAFE_LOG.fullmatch(line.strip()) else '[redacted non-allowlisted log line]' for line in lines]
    print('Second-run output, last 80 lines (unknown lines redacted):')
    print('\n'.join(safe[-80:]))
    print('Startup lines found (unknown lines redacted):')
    for line, sanitized in zip(lines, safe, strict=True):
        if line.strip().startswith('Startup '):
            print(sanitized)
    for directory in (root, root / 'backups'):
        print(f'Directory listing: {directory.name}')
        if directory.is_dir():
            for child in sorted(directory.iterdir()):
                try:
                    print(f'{child.name} {child.stat().st_size} bytes')
                except OSError:
                    print(f'{child.name} [size unavailable]')


def stop_server(process):
    if process.poll() is not None:
        process.wait(timeout=30)
        return
    if os.name == 'nt':
        try:
            process.send_signal(signal.CTRL_BREAK_EVENT)
        except OSError:
            pass
    else:
        process.terminate()
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        if os.name == 'nt':
            # /T kills the tree while the root is still present; no secrets are arguments.
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=30)


def assert_database_unlocked(path):
    if os.name != 'nt':
        # A completed process and closed test-owned handles are checked separately.
        return
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    handle = create(str(path), 0, 0, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        raise RuntimeError('Database file remains open after server exit')
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle(handle)


def main():
    executable = Path(sys.argv[1]).resolve()
    if not executable.is_file():
        raise RuntimeError('Bundle executable missing')
    with tempfile.TemporaryDirectory(prefix='kharazmi-bundle-ci-', ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        # The name makes clear this is a synthetic CI database. It does not
        # exist until the first server start, just like a fresh installation.
        database = root / 'fixture.sqlite3'
        if database.exists():
            raise RuntimeError('Fresh test database must not exist')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        env = dict(os.environ, ENV='production', JWT_SECRET_KEY='synthetic-ci-only-key',
                   DATABASE_URL='sqlite:///' + database.as_posix(), PORT=str(port),
                   KHARAZMI_BIND_ADDRESS='127.0.0.1', PYTHONUNBUFFERED='1', PYTHONUTF8='1')
        current = None

        def run_server(number, probe=None):
            nonlocal current
            log = root / f'start-{number}.log'
            with log.open('w', encoding='utf-8') as output:
                flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
                launch_env = dict(env, PYTHONIOENCODING='cp1252') if probe else env
                current = subprocess.Popen([str(executable), '--data-dir', str(root), 'serve'], env=launch_env,
                                           stdout=output, stderr=subprocess.STDOUT, creationflags=flags)
                try:
                    deadline = time.monotonic() + 180
                    while time.monotonic() < deadline:
                        if current.poll() is not None:
                            raise RuntimeError('Server exited before startup completed')
                        text = log.read_text(encoding='utf-8', errors='replace')
                        if 'Application startup complete.' in text:
                            try:
                                with urllib.request.urlopen(f'http://127.0.0.1:{port}/_installer/health', timeout=1) as response:
                                    if response.status == 200 and b'"ok"' in response.read():
                                        break
                            except (OSError, ValueError):
                                pass
                        time.sleep(0.25)
                    else:
                        raise RuntimeError('Server startup or health check timed out')
                    if probe:
                        probe()
                finally:
                    stop_server(current)
                    current = None
            return log.read_text(encoding='utf-8', errors='replace')

        try:
            first_log = run_server(1)
            if not database.is_file():
                raise RuntimeError('Fresh database missing')
            if not re.search(r'^Startup migration version=\d+ count=\d+$', first_log, re.MULTILINE):
                raise RuntimeError('Fresh startup did not report applied migrations')
            with closing(sqlite3.connect(database)) as connection:
                if not connection.execute('SELECT count(*) FROM schema_version').fetchone()[0]:
                    raise RuntimeError('Schema version not recorded')
            assert_database_unlocked(database)
            second_log = run_server(2)
            assert_database_unlocked(database)
            if 'Startup migrations applied=0' not in second_log:
                raise RuntimeError('Second startup did not report zero migrations')
            backups = list((root / 'backups').glob('*.sqlite3'))
            if not backups:
                raise RuntimeError('Second startup did not produce backup')
            with closing(sqlite3.connect(backups[-1].as_uri() + '?mode=ro', uri=True)) as connection:
                if connection.execute('PRAGMA integrity_check').fetchone() != ('ok',):
                    raise RuntimeError('Backup integrity check failed')
            credentials = '09012345678\nsynthetic-ci-password\nsynthetic-ci-password\n'
            result = subprocess.run([str(executable), '--data-dir', str(root), 'first-admin'], env=env,
                                    input=credentials, text=True, capture_output=True, timeout=90)
            if result.returncode or 'synthetic-ci-password' in result.stdout + result.stderr:
                raise RuntimeError('First-admin tool failed or disclosed its input')
            with closing(sqlite3.connect(database)) as connection:
                row = connection.execute("SELECT password FROM users WHERE username=? AND role='admin'", ('09012345678',)).fetchone()
                if not row or not row[0].startswith('$pbkdf2-sha256$'):
                    raise RuntimeError('First admin was not created with a password hash')
            assert_database_unlocked(database)
            reset_input = '09012345678\nYES\nsynthetic-new-ci-password\nsynthetic-new-ci-password\n'
            reset = subprocess.run([str(executable), '--data-dir', str(root), 'reset-password'], env=env,
                                   input=reset_input, text=True, capture_output=True, timeout=90)
            if reset.returncode or 'synthetic-new-ci-password' in reset.stdout + reset.stderr:
                raise RuntimeError('Password reset failed or disclosed its input')
            with closing(sqlite3.connect(database)) as connection:
                updated = connection.execute("SELECT password FROM users WHERE username=?", ('09012345678',)).fetchone()
            from passlib.hash import pbkdf2_sha256
            if not updated or not pbkdf2_sha256.verify('synthetic-new-ci-password', updated[0]):
                raise RuntimeError('Password reset did not update the synthetic admin')
            assert_database_unlocked(database)
            # Model a real first-admin session with a nonempty class list: an
            # empty list misses the Persian diagnostics executed for each class.
            title = 'کلاس آزمایشی'
            with closing(sqlite3.connect(database)) as connection:
                connection.execute('INSERT INTO courses (title, code, is_deleted) VALUES (?, ?, 0)',
                                   (title, 'synthetic-ci-class'))
                connection.commit()
            assert_database_unlocked(database)

            def verify_authenticated_class_list():
                base = f'http://127.0.0.1:{port}'
                login = urllib.request.Request(base + '/auth/login', headers={'Content-Type': 'application/json'},
                    data=json.dumps({'mobile': '09012345678', 'password': 'synthetic-new-ci-password'}).encode('utf-8'))
                try:
                    with urllib.request.urlopen(login, timeout=10) as response:
                        token = json.load(response)['token']
                except (urllib.error.HTTPError, OSError, ValueError, KeyError):
                    raise RuntimeError('Bundled server synthetic login failed') from None
                classes = urllib.request.Request(base + '/classes/list', headers={'Authorization': f'Bearer {token}'})
                try:
                    with urllib.request.urlopen(classes, timeout=10) as response:
                        listing = json.load(response)
                except (urllib.error.HTTPError, OSError, ValueError):
                    raise RuntimeError('Bundled server authenticated class list failed') from None
                if not any(row.get('title') == title for row in listing):
                    raise RuntimeError('Bundled server did not return the synthetic Persian class')

            run_server(3, probe=verify_authenticated_class_list)
            assert_database_unlocked(database)
            print('Bundle smoke passed: health, schema, backup, zero migrations, first admin, password reset and class list')
        except Exception:
            print_failure_diagnostics(root)
            raise
        finally:
            if current is not None:
                stop_server(current)


if __name__ == '__main__':
    main()
