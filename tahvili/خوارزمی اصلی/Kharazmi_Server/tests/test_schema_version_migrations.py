"""Versioned upgrade core exercises only temporary SQLite databases."""
import sqlite3

import pytest

from services.schema_migrations import Migration, MigrationError, apply_migrations


def test_unversioned_database_is_inspected_and_each_migration_runs_once(tmp_path):
    db = tmp_path / 'schema.sqlite3'
    observed = []
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE legacy (id INTEGER PRIMARY KEY, value TEXT)')
        conn.execute("INSERT INTO legacy VALUES (1, 'preserve')")
        conn.commit()

        def upgrade(connection, schema):
            observed.append(schema)
            connection.execute('ALTER TABLE legacy ADD COLUMN added INTEGER')
            return 1

        migrations = [Migration(1, 'add_column', upgrade)]
        assert apply_migrations(conn, migrations) == [(1, 'add_column', 1)]
        assert 'legacy' in observed[0]
        assert {'id', 'value'} <= set(observed[0]['legacy'])
        assert apply_migrations(conn, migrations) == []
        assert len(observed) == 1
        assert conn.execute('SELECT id,value FROM legacy').fetchone() == (1, 'preserve')
        assert conn.execute('SELECT version FROM schema_version').fetchall() == [(1,)]


def test_simulated_future_migration_runs_only_once(tmp_path):
    with sqlite3.connect(tmp_path / 'future.sqlite3') as conn:
        first = Migration(1, 'initial', lambda db, schema: 0)
        later = Migration(2, 'future', lambda db, schema: db.execute('CREATE TABLE future (id INTEGER)').rowcount)
        assert len(apply_migrations(conn, [first])) == 1
        assert [item[0] for item in apply_migrations(conn, [first, later])] == [2]
        assert apply_migrations(conn, [first, later]) == []
        assert conn.execute('SELECT version FROM schema_version ORDER BY version').fetchall() == [(1,), (2,)]


def test_unknown_future_version_refuses_downgrade(tmp_path):
    with sqlite3.connect(tmp_path / 'future.sqlite3') as conn:
        apply_migrations(conn, [Migration(1, 'initial', lambda db, schema: 0)])
        conn.execute("INSERT INTO schema_version(version, name) VALUES (9, 'future')")
        conn.commit()
        with pytest.raises(MigrationError):
            apply_migrations(conn, [Migration(1, 'initial', lambda db, schema: 0)])


def test_failed_migration_does_not_record_version_or_partial_schema(tmp_path):
    with sqlite3.connect(tmp_path / 'failure.sqlite3') as conn:
        conn.execute('CREATE TABLE existing (id INTEGER)')
        conn.commit()

        def fail(connection, schema):
            connection.execute('ALTER TABLE existing ADD COLUMN transient TEXT')
            raise RuntimeError('synthetic failure')

        with pytest.raises(RuntimeError):
            apply_migrations(conn, [Migration(1, 'fails', fail)])
        assert [row[1] for row in conn.execute('PRAGMA table_info(existing)')] == ['id']
        assert conn.execute("SELECT count(*) FROM sqlite_master WHERE name='schema_version'").fetchone() == (0,)
