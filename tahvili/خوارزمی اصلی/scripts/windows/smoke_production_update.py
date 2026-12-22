"""Use the real production install/upgrade chain in a clean Windows CI VM, with synthetic data only."""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import closing
from pathlib import Path

from smoke_installer import SERVICE, run

FIXTURE = (937001, 'Upgrade Fixture', 'Synthetic', 350_000, 100_000)


def assert_fixture(database: Path) -> None:
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
        check = connection.execute('PRAGMA integrity_check').fetchone()
        row = connection.execute('SELECT id, first_name, last_name, wallet_teacher, wallet_institute '
                                 'FROM students WHERE id = ?', (FIXTURE[0],)).fetchone()
        if check != ('ok',) or row != FIXTURE:
            raise RuntimeError('Update or backup did not preserve the synthetic student and balances')


def assert_service_healthy() -> None:
    with urllib.request.urlopen('http://127.0.0.1:8000/_installer/health', timeout=5) as response:
        if response.status != 200 or b'"ok"' not in response.read():
            raise RuntimeError('Updated service did not return healthy status')


def verify_update(update: Path, data: Path, config_hash: bytes, args: tuple[str, ...]) -> None:
    config, database = data / '.env', data / 'gaj_db.db'
    backup_dir = data / 'backups'
    before = set(backup_dir.glob('*.sqlite3'))
    result = run(str(update), *args)
    if result.returncode:
        raise RuntimeError(f'Production update failed with exit code {result.returncode}')
    if hashlib.sha256(config.read_bytes()).digest() != config_hash:
        raise RuntimeError('Updater changed existing configuration')
    assert_fixture(database)
    backups = set(backup_dir.glob('*.sqlite3')) - before
    if not backups:
        raise RuntimeError('No new database backup was created during the update')
    for backup in backups:
        assert_fixture(backup)
    assert_service_healthy()


def seed_ledger(database: Path) -> None:
    """Add pre-existing tuition and attendance history before the candidate upgrade."""
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("INSERT INTO branches (id, name, active) VALUES (937002, 'Upgrade branch', 1)")
        connection.execute("INSERT INTO teachers (id, first_name, branch_id) VALUES (937002, 'Upgrade teacher', 937002)")
        connection.execute("INSERT INTO courses (id, title, code, teacher_id, branch_id, is_deleted) "
                           "VALUES (937002, 'Upgrade class', '937002', 937002, 937002, 0)")
        connection.execute("INSERT INTO enrollments (id, course_id, student_id, branch_id, total_tuition) "
                           "VALUES (937002, 937002, 937001, 937002, 450000)")
        connection.execute("INSERT INTO session_logs (id, course_id, date, session_code, attendee_count, "
                           "final_teacher_cost, final_institute_share, status) "
                           "VALUES (937002, 937002, '1405/06/15', 937002, 1, 350000, 100000, 'Finished')")
        connection.execute("INSERT INTO attendances (id, session_id, student_id, status, is_billed) "
                           "VALUES (937002, 937002, 937001, 'Present', 0)")
        connection.execute("INSERT INTO transactions (id, course_id, student_id, branch_id, enrollment_id, "
                           "date, amount, type, remittance_number, share_teacher, share_institute) "
                           "VALUES (937002, 937002, 937001, 937002, 937002, '1405/06/16', 450000, "
                           "'deposit', 937002, 350000, 100000)")


def ledger_snapshot(database: Path) -> tuple:
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
        return tuple(connection.execute(statement).fetchone() for statement in (
            'SELECT student_id, total_tuition FROM enrollments WHERE id = 937002',
            'SELECT date, session_code, final_teacher_cost, final_institute_share FROM session_logs WHERE id = 937002',
            'SELECT session_id, student_id, status, is_billed FROM attendances WHERE id = 937002',
            'SELECT enrollment_id, date, amount, remittance_number, share_teacher, share_institute '
            'FROM transactions WHERE id = 937002',
        ))


def verify_new_schema(database: Path) -> None:
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
        # The session-deletion approval workflow must work on migrated customer data,
        # not only on a database created by the current build.
        connection.execute('SELECT id, session_id, status, decided_by_user_id FROM session_deletion_requests LIMIT 1')
        connection.execute('SELECT operation_id, transaction_id FROM payment_operation_receipts LIMIT 1')
        connection.execute('SELECT receipt_class_snapshot FROM transactions LIMIT 1')
        connection.execute('SELECT id, course_id, date, status, session_id FROM missed_session_requests LIMIT 1')


def verify_rounding_worker(app: Path, database: Path) -> None:
    """Run the very worker the popup uses, on an isolated, pre-existing debt."""
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.executescript("""
            INSERT INTO students (id, first_name, branch_id, wallet_teacher, wallet_institute, wallet_balance)
                VALUES (937003, 'Rounding fixture', 937002, -196000, 0, -196000);
            INSERT INTO enrollments (id, student_id, course_id, branch_id, total_tuition, total_paid, register_date)
                VALUES (937003, 937003, 937002, 937002, 0, 20500, '1405/06/01');
            INSERT INTO session_logs (id, course_id, date, session_code, attendee_count, final_teacher_cost, final_institute_share)
                VALUES (937003, 937002, '1405/06/14', 937003, 1, 216500, 0);
            INSERT INTO attendances (id, session_id, student_id, status, is_billed)
                VALUES (937003, 937003, 937003, 'Present', 0);
            INSERT INTO transactions (id, course_id, student_id, branch_id, enrollment_id, session_id,
                                      amount, type, share_teacher, share_institute, is_deleted, is_reversed)
                VALUES (937003, 937002, 937003, 937002, 937003, 937003, -216500, 'session_charge', 216500, 0, 0, 0);
            INSERT INTO transactions (id, course_id, student_id, branch_id, enrollment_id,
                                      amount, type, target_wallet, remittance_number, is_deleted, is_reversed)
                VALUES (937004, 937002, 937003, 937002, 937003, 20500, 'deposit', 'teacher', 937004, 0, 0);
        """)
    args = ('powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(app / 'RoundOldSessions.ps1'), '-Worker')

    def worker(*extra: str) -> dict:
        result = subprocess.run([*args, *extra], capture_output=True, encoding='utf-8', errors='replace', timeout=140, check=False)
        if result.returncode:
            raise RuntimeError(f'Rounding worker failed: {result.stderr}')
        return json.loads(result.stdout)

    window = subprocess.run([*args[:-1], '-UiSmoke'], capture_output=True, encoding='utf-8', errors='replace',
                            timeout=40, check=False)
    if window.returncode or 'ROUNDING_PREVIEW_VISIBLE' not in window.stdout:
        raise RuntimeError(f'Admin preview window did not display the eligible fixture: {window.stderr}')
    preview = worker()
    if preview['wallets'] != [{'student_id': 937003, 'before': [-196000, 0], 'after': [-196500, 0]}]:
        raise RuntimeError(f'Unexpected rounding preview: {preview}')
    assert_service_healthy()
    applied = worker('-Confirmation', preview['confirmation'])
    if applied['students_updated'] != 1 or not (database.parent / 'backups' / applied['backup']).is_file():
        raise RuntimeError('Rounding did not produce the expected wallet update and backup')
    with closing(sqlite3.connect(database)) as connection:
        snapshot = connection.execute('SELECT id, amount FROM transactions WHERE id IN (937003,937004) ORDER BY id').fetchall()
        if snapshot != [(937003, -217000), (937004, 20500)]:
            raise RuntimeError('Rounding changed the receipt or posted the wrong charge')
    deadline = time.monotonic() + 35
    while True:
        try:
            assert_service_healthy()
            break
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.25)
    if worker()['wallets']:
        raise RuntimeError('Previously corrected charges were offered again')


def main() -> None:
    if os.name != 'nt' or os.environ.get('GITHUB_ACTIONS') != 'true':
        raise RuntimeError('This test needs a clean Windows GitHub Actions runner')
    setup, *previous_updates, update = (Path(value).resolve(strict=True) for value in sys.argv[1:])
    if not previous_updates:
        raise RuntimeError('Provide at least one previous production updater')
    data = Path(os.environ['PROGRAMDATA']) / 'KharazmiServer'
    if data.exists() or run('sc.exe', 'query', SERVICE).returncode == 0:
        raise RuntimeError('Refusing to test over an existing data directory or service')
    config, database = data / '.env', data / 'gaj_db.db'
    args = ('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
    with tempfile.TemporaryDirectory(prefix='kharazmi-production-update-', ignore_cleanup_errors=True) as tmp:
        app = Path(tmp) / 'customer application fixture'
        if run(str(update), *args, f'/DIR={app}').returncode == 0 or data.exists() or app.exists():
            raise RuntimeError('The updater must reject a fresh machine without writing data or application files')
        import winreg

        try:
            if run(str(setup), *args, f'/DIR={app}').returncode or not database.is_file():
                raise RuntimeError('Previous production installer failed on the fixture VM')
            config_hash = hashlib.sha256(config.read_bytes()).digest()
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute('INSERT INTO students (id, first_name, last_name, wallet_teacher, wallet_institute) '
                                   'VALUES (?, ?, ?, ?, ?)', FIXTURE)
            for previous_update in previous_updates:
                verify_update(previous_update, data, config_hash, args)
            seed_ledger(database)
            ledger_before = ledger_snapshot(database)
            if any(row is None for row in ledger_before):
                raise RuntimeError('Synthetic pre-existing ledger was not created')
            backups_before = set((data / 'backups').glob('*.sqlite3'))
            verify_update(update, data, config_hash, args)
            verify_new_schema(database)
            notifier = app / 'KharazmiUpdateNotifier.exe'
            if not notifier.is_file() or not (app / 'UpdateNotifier.ps1').is_file():
                raise RuntimeError('Production installer did not include the window launcher and script')
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'Software\Microsoft\Windows\CurrentVersion\Run',
                                access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                command = winreg.QueryValueEx(key, 'KharazmiServerUpdateNotifier')[0]
            if command.casefold() != f'"{notifier}"'.casefold():
                raise RuntimeError('Logon registration did not use the console-free launcher')
            candidates = set((data / 'backups').glob('*.sqlite3')) - backups_before
            if ledger_snapshot(database) != ledger_before or not all(ledger_snapshot(backup) == ledger_before for backup in candidates):
                raise RuntimeError('Upgrade or backup changed a prior receipt, enrollment, session or attendance record')
            verify_rounding_worker(app, database)
            print('Verified production Setup -> previous Update -> new Update: healthy service, unchanged configuration, '
                  'intact balances, migrated tables and readable backups at every stage')
        finally:
            uninstaller = app / 'unins000.exe'
            if uninstaller.is_file():
                run(str(uninstaller), *args)


if __name__ == '__main__':
    main()
