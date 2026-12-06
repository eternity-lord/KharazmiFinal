"""SQLite online backups; caller must prevent concurrent writes during reset."""
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path


def backup_database(source: sqlite3.Connection, database_path: Path) -> Path:
    folder = database_path.parent / 'backups'
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = folder / f'{database_path.stem}-{stamp}-{uuid.uuid4().hex}.sqlite3'
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:
        with sqlite3.connect(path) as target:
            source.backup(target)
            if target.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise RuntimeError('Backup integrity check failed')
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path
