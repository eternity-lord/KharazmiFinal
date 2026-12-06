"""Standalone startup protection primitive; not yet wired to the application.

The caller must ensure exclusive ownership of the database across this entire
operation. The callback must use only the supplied SQLAlchemy connection.
"""
import os
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import TypeVar

from sqlalchemy.engine import Connection, Engine

from services.sqlite_backup import backup_database, prune_backups, restore_database

T = TypeVar('T')


class StartupUpgradeError(RuntimeError):
    """Initialization failed; the caller must refuse to start the application."""


def _checked_out(engine: Engine) -> int:
    count = getattr(engine.pool, 'checkedout', None)
    return int(count()) if callable(count) else 0


def run_guarded_startup(engine: Engine, db_path: Path, initialize: Callable[[Connection], T]) -> T:
    """Back up first; close the owned connection and dispose before restoration.

    Other processes and unmanaged connections must be excluded by the caller;
    Engine.dispose cannot close connections that another caller has checked out.
    """
    path = db_path.resolve()
    url = engine.url
    if (url.get_backend_name() != 'sqlite' or not url.database or url.database == ':memory:'
            or url.query or Path(url.database).resolve() != path):
        raise StartupUpgradeError('A matching SQLite database file is required')
    if _checked_out(engine):
        raise StartupUpgradeError('Database engine already has checked-out connections')
    try:
        keep = int(os.environ.get('KHARAZMI_BACKUP_KEEP', '10'))
        if keep < 1:
            raise ValueError('invalid retention')
    except (TypeError, ValueError):
        raise StartupUpgradeError('Backup retention must be a positive integer') from None

    backup = None
    existed_before_startup = path.exists()
    if existed_before_startup:
        try:
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)) as source:
                backup = backup_database(source, path)
        except Exception:
            raise StartupUpgradeError('Startup backup failed; no migration was run') from None
    try:
        with engine.connect() as conn:
            conn.info['startup_database_existed'] = existed_before_startup
            result = initialize(conn)
        if backup is not None:
            prune_backups(path, keep=keep)
        return result
    except BaseException:
        if backup is not None:
            print(f'Startup upgrade failed. Backup: {backup}', flush=True)
        else:
            print('Startup upgrade failed; no prior database backup exists.', flush=True)
        try:
            if _checked_out(engine):
                raise StartupUpgradeError('Cannot restore while engine connections are checked out')
            engine.dispose()
            if backup is not None:
                restore_database(backup, path)
        except BaseException:
            raise StartupUpgradeError('Startup stopped; restore could not be verified') from None
        raise StartupUpgradeError('Startup stopped after initialization failure') from None
