# Database upgrade status

**Step 1 (safe DB upgrade) in progress: not ready for upgrading real databases.**

Do not use this branch to upgrade an existing production database. Back up data externally and wait until migrations, restore, and synthetic tests are complete and green.

The legacy unique `uq_transactions_idempotency_key` index is retained. New keyed payments use a separate operation record and receipt links; historic duplicate-key groups are reported by count and are not merged or backfilled into operations. Receipt-number backfill skips duplicate-key groups and deposits with an unclear wallet destination. Skipped records require manual review; do not infer or rewrite payment history. This does not replace a verified external backup or a tested rollback.
