"""Versioned SQLite migration primitives; not yet wired into server startup.

Do not use on real data: backup/restore and the baseline upgrade are not ready.
"""
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass


class MigrationError(RuntimeError):
    """The migration history is invalid or incompatible with this program."""


Schema = dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[sqlite3.Connection, Schema], int]


def inspect_schema(conn: sqlite3.Connection) -> Schema:
    names = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    result = {}
    for (name,) in names:
        quoted = '"' + name.replace('"', '""') + '"'
        result[name] = tuple(row[1] for row in conn.execute(f'PRAGMA table_info({quoted})'))
    return result


def apply_migrations(conn: sqlite3.Connection, migrations: list[Migration]) -> list[tuple[int, str, int]]:
    """Apply a complete, contiguous migration list atomically to an idle connection.

    Each migration receives the inspected current schema, including for an
    unversioned legacy database. This primitive does not itself make a backup.
    """
    if conn.in_transaction:
        raise MigrationError('An idle connection is required')
    if [m.version for m in migrations] != list(range(1, len(migrations) + 1)):
        raise MigrationError('Migration versions must be contiguous and start at one')
    applied = []
    try:
        conn.execute('BEGIN IMMEDIATE')
        schema = inspect_schema(conn)
        if 'schema_version' in schema:
            if not {'version', 'name'} <= set(schema['schema_version']):
                raise MigrationError('Invalid schema_version table')
            recorded = conn.execute('SELECT version, name FROM schema_version ORDER BY version').fetchall()
            expected = [(m.version, m.name) for m in migrations[:len(recorded)]]
            if recorded != expected:
                raise MigrationError('Database migration history is incompatible')
        else:
            recorded = []
        if len(recorded) < len(migrations):
            conn.execute('CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, name TEXT NOT NULL)')
        for migration in migrations[len(recorded):]:
            count = migration.apply(conn, schema)
            conn.execute('INSERT INTO schema_version (version, name) VALUES (?, ?)', (migration.version, migration.name))
            applied.append((migration.version, migration.name, count))
            schema = inspect_schema(conn)
        conn.commit()
        return applied
    except BaseException:
        conn.rollback()
        raise
