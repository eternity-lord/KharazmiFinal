"""Use the real production install/upgrade chain in a clean Windows CI VM, with synthetic data only."""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import urllib.request
from contextlib import closing
from pathlib import Path

from smoke_installer import SERVICE, run

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'Kharazmi_Server'))
from server_version import VERSION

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


def assert_server_version(expected: str) -> None:
    with urllib.request.urlopen('http://127.0.0.1:8000/updates/status?channel=redesign', timeout=5) as response:
        if response.status != 200 or json.load(response).get('serverVersion') != expected:
            raise RuntimeError(f'Running server did not report the expected version {expected}')


def verify_new_schema(database: Path) -> None:
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
        # The session-deletion approval workflow must work on migrated customer data,
        # not only on a database created by the current build.
        connection.execute('SELECT id, session_id, status, decided_by_user_id FROM session_deletion_requests LIMIT 1')
        connection.execute('SELECT operation_id, transaction_id FROM payment_operation_receipts LIMIT 1')
        connection.execute('SELECT receipt_class_snapshot FROM transactions LIMIT 1')
        connection.execute('SELECT id, teacher_id, pending_password FROM teacher_password_recoveries LIMIT 1')
        connection.execute('SELECT course_id, day, start_minute, end_minute FROM course_weekly_slots LIMIT 1')


def main() -> None:
    if os.name != 'nt' or os.environ.get('GITHUB_ACTIONS') != 'true':
        raise RuntimeError('This test needs a clean Windows GitHub Actions runner')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous-redesign-update', type=Path)
    parser.add_argument('--delivered-redesign-update', type=Path)
    parser.add_argument('--latest-redesign-update', type=Path)
    parser.add_argument('--previous-release-update', type=Path)
    parser.add_argument('--redesign-1-0-25-update', type=Path)
    parser.add_argument('--redesign-1-0-26-update', type=Path)
    parser.add_argument('installers', nargs='+', type=Path)
    release = parser.parse_args()
    setup, *previous_updates, update = (path.resolve(strict=True) for path in release.installers)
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
        try:
            if run(str(setup), *args, f'/DIR={app}').returncode or not database.is_file():
                raise RuntimeError('Previous production installer failed on the fixture VM')
            config_hash = hashlib.sha256(config.read_bytes()).digest()
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute('INSERT INTO students (id, first_name, last_name, wallet_teacher, wallet_institute) '
                                   'VALUES (?, ?, ?, ?, ?)', FIXTURE)
            for previous_update in previous_updates:
                verify_update(previous_update, data, config_hash, args)
            assert_server_version('1.0.19')
            if release.previous_redesign_update is not None:
                verify_update(release.previous_redesign_update.resolve(strict=True), data, config_hash, args)
                assert_server_version('1.0.20')
            seed_ledger(database)
            ledger_before = ledger_snapshot(database)
            if any(row is None for row in ledger_before):
                raise RuntimeError('Incomplete synthetic ledger fixture')
            for delivered, version in ((release.delivered_redesign_update, '1.0.22'),
                                       (release.latest_redesign_update, '1.0.23'),
                                       (release.previous_release_update, '1.0.24'),
                                       (release.redesign_1_0_25_update, '1.0.25'),
                                       (release.redesign_1_0_26_update, '1.0.26')):
                if delivered is None:
                    continue
                verify_update(delivered.resolve(strict=True), data, config_hash, args)
                assert_server_version(version)
                if ledger_snapshot(database) != ledger_before:
                    raise RuntimeError(f'Upgrade through Redesign {version} changed the existing ledger')
            backups_before = set((data / 'backups').glob('*.sqlite3'))
            verify_update(update, data, config_hash, args)
            assert_server_version(VERSION)
            verify_new_schema(database)
            new_backups = set((data / 'backups').glob('*.sqlite3')) - backups_before
            if ledger_snapshot(database) != ledger_before or not all(ledger_snapshot(backup) == ledger_before for backup in new_backups):
                raise RuntimeError('Upgrade or backup changed a prior receipt, enrollment, session or attendance record')
            print('Verified production Setup -> previous Update -> new Update: healthy service, unchanged configuration, '
                  'intact balances, migrated tables and readable backups at every stage')
        finally:
            uninstaller = app / 'unins000.exe'
            if uninstaller.is_file():
                run(str(uninstaller), *args)


if __name__ == '__main__':
    main()
