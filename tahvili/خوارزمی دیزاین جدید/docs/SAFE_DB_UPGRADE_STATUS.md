# Database upgrade status

**Step 1 startup verification:** the user confirmed on Windows with Python 3.10 and commit `ba44013` that a fresh database started with 93 migrations and seeds, and the second start created a backup and applied no migrations or seeds.

This confirms those observed scenarios only: an old-database upgrade, manual restore, Windows file-locking behavior, and physical-device behavior remain **UNVERIFIED** on that PC. Before any upgrade, make a verified independent backup on another disk or USB, test restore, and follow [the upgrade test guide](UPGRADE_TEST_GUIDE.md).

The legacy unique `uq_transactions_idempotency_key` index is retained. New keyed payments use a separate operation record and receipt links; historic duplicate-key groups are reported by count and are not merged or backfilled into operations. Receipt-number backfill skips duplicate-key groups and deposits with an unclear wallet destination. Skipped records require manual review; do not infer or rewrite payment history. This does not replace a verified external backup or a tested rollback.
