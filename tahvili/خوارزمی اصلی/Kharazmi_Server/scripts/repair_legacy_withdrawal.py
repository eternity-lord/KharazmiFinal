"""Preview or repair proven historical withdrawal accounting on an explicit SQLite file."""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.legacy_withdrawal_repair import apply_repair, plan_repair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path)
    parser.add_argument('--apply', type=int, metavar='ENROLLMENT_ID')
    parser.add_argument('--backup', type=Path, help='New backup path, required with --apply')
    args = parser.parse_args()
    if (args.apply is None) != (args.backup is None):
        parser.error('--apply and --backup must be supplied together')
    source = args.database.resolve(strict=True).as_uri()
    mode = 'ro' if args.apply is None else 'rw'
    with closing(sqlite3.connect(f'{source}?mode={mode}')) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN' if args.apply is None else 'BEGIN IMMEDIATE')
        candidates = db.execute('SELECT * FROM enrollments WHERE is_deleted=1 AND total_paid>0 ORDER BY id').fetchall()
        if args.apply is None:
            for candidate in candidates:
                plan = plan_repair(db, candidate)
                if plan:
                    print(json.dumps(plan, sort_keys=True))
                elif not candidate['withdrawal_session_basis']:
                    print(json.dumps({'enrollment_id': candidate['id'], 'status': 'manual_review'}))
            return 0
        old = next((row for row in candidates if row['id'] == args.apply), None)
        plan = plan_repair(db, old) if old is not None else None
        if plan is None:
            sys.stderr.write('No proven repair for this registration; database unchanged.\n')
            return 1
        # Reserve a new private file without overwriting anything. Back up via a
        # separate reader while the repair connection prevents concurrent writes.
        args.backup.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(f'{source}?mode=ro')) as reader, closing(sqlite3.connect(args.backup)) as backup:
            reader.backup(backup)
        apply_repair(db, plan)
    print(json.dumps(plan, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
