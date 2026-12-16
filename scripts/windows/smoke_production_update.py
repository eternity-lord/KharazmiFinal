"""Use the two real customer binaries in a clean Windows CI VM, with synthetic data only."""
import hashlib
import os
import sqlite3
import sys
import tempfile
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


def main() -> None:
    if os.name != 'nt' or os.environ.get('GITHUB_ACTIONS') != 'true':
        raise RuntimeError('This test needs a clean Windows GitHub Actions runner')
    previous, update = (Path(value).resolve(strict=True) for value in sys.argv[1:])
    data = Path(os.environ['ProgramData']) / 'KharazmiServer'
    if data.exists() or run('sc.exe', 'query', SERVICE).returncode == 0:
        raise RuntimeError('Refusing to test over an existing data directory or service')
    config, database = data / '.env', data / 'gaj_db.db'
    args = ('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
    with tempfile.TemporaryDirectory(prefix='kharazmi-production-update-', ignore_cleanup_errors=True) as tmp:
        app = Path(tmp) / 'customer application fixture'
        if run(str(update), *args, f'/DIR={app}').returncode == 0 or data.exists() or app.exists():
            raise RuntimeError('The updater must reject a fresh machine without writing data or application files')
        try:
            if run(str(previous), *args, f'/DIR={app}').returncode or not database.is_file():
                raise RuntimeError('Previous production installer failed on the fixture VM')
            config_hash = hashlib.sha256(config.read_bytes()).digest()
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute('INSERT INTO students (id, first_name, last_name, wallet_teacher, wallet_institute) '
                                   'VALUES (?, ?, ?, ?, ?)', FIXTURE)
            backups_before = set((data / 'backups').glob('*.sqlite3'))
            if run(str(update), *args).returncode:
                raise RuntimeError('Production update of previous installed version failed')
            if hashlib.sha256(config.read_bytes()).digest() != config_hash:
                raise RuntimeError('Updater changed existing configuration')
            assert_fixture(database)
            backups = set((data / 'backups').glob('*.sqlite3')) - backups_before
            if not backups:
                raise RuntimeError('No new database backup was created during the update')
            for backup in backups:
                assert_fixture(backup)
            with urllib.request.urlopen('http://127.0.0.1:8000/_installer/health', timeout=5) as response:
                if response.status != 200 or b'"ok"' not in response.read():
                    raise RuntimeError('Updated service did not return healthy status')
            print('Verified production 1.0.0 -> update: healthy service, unchanged configuration, intact balances and readable backup')
        finally:
            uninstaller = app / 'unins000.exe'
            if uninstaller.is_file():
                run(str(uninstaller), *args)


if __name__ == '__main__':
    main()
