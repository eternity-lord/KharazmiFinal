# Ten-wave App Test

Dispatch `app-test.yml` with `waves_acceptance=true`. Leave `waves_group=all` to run five independent emulator shards; use a single shard when diagnosing a failure. Each boots a debug APK against a disposable loopback service and SQLite fixture with synthetic staff and student records. No production account or FCM credential is used. The SMS test opens a composer but never sends a message.

- `desk`: real navigation, SMS review/handoff and debtor review, installment edit and timeline.
- `messages`: real staff messages and local notification, then the teacher guide and unsent support draft.
- `settings`: automation preview/history and no preview writes, institute print preview/review and save.
- `teacher`: publish then read a rate without changing pricing, open a personal profile and save a photo via the platform picker.
- `reports`: three tabs and validate a saved XLSX archive.

Only a passing journey writes its numbered PNG (`01.png`–`10.png`). The aggregation job publishes those PNGs and no other files in `ten-waves-screenshots`. Diagnostics and the optional `diagnostics_run` replay are separate. Existing Maestro smoke, broader CI, and the separate `gap_acceptance=true` suite exercise additional paths. They are not claims of exhaustive UI or real SMS/FCM delivery testing.

To package passing evidence from a full run plus targeted retries, dispatch with `evidence_runs` set to their comma-separated run IDs. It rejects different Android or server source trees, incomplete run IDs, and missing wave numbers; the resulting archive contains exactly ten PNGs.

## Redesign viewport audit

Use `waves_acceptance=true`, `waves_group=screens-all` to run the full inventory of
screen journeys (including the attendance picker), or select a group/case for a
focused retest. Pick `viewport` separately: `compact` (320 × 568 dp, 115% font),
`tablet` (800 × 1200 dp), `landscape` (731 × 411 dp), `large-text` (150% font),
or `reference`. The harness checks each passing PNG against the requested screen
pixel dimensions, and retains failed screens separately with their diagnostics.
A full run bundles passing PNGs under `redesign-viewport-<profile>` without
merging cases that share screenshot filenames. A failed journey is not counted
as a passing screenshot and may need UI or test-harness diagnosis. These named
emulator configurations are representative, not every Android device or test
of every conditional action in a screen.
