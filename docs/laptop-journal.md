# Phase 5 laptop journal and recovery

The Phase 7 runner upgrades disposable v2 copies to v3. Registration and temporary challenges live outside the journal. A full JSON replacement revokes registrations in the epoch transaction. Keep the original DEV volume on v1. See the [Phase 7 runbook](android-pairing.md).

This branch is for isolated development. Keep the existing DEV volume and its running image on v1. Leave production closed. Use only disposable synthetic workspaces under ignored storage. Do not rebuild either Compose service from this checkout. The v2 initializer refuses an existing v1 database at `/data` or the repository's default `data` path.

## Run a disposable workspace

From the checkout root with the project virtual environment and locked npm dependencies installed, run these commands in Bash. The new directory starts empty. To rehearse an upgrade, use the physical recovery procedure below to create a **new copy** of a verified v1 fixture first and set `TRACKER_DATA` to that copy instead.

```bash
test "$(git branch --show-current)" = feature/android-offline-sync || exit 1
umask 077
mkdir -p tmp/phase5
export TRACKER_DATA="$(mktemp -d "$PWD/tmp/phase5/demo.XXXXXXXX")"
printf '%s\n' "$TRACKER_DATA"
npm run build
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 0
```

Open the loopback URL printed by Uvicorn. Stop with Ctrl+C. Repeat the last command in the same shell to verify persistence. Use the bundled desktop frontend here. Vite's development proxy still targets the original DEV service on port 8081. Never point Phase 5 verification writes at that service. Update a disposable environment by taking a recovery point, stopping the test process, rebuilding the frontend and restarting with the same disposable path.

## Schema and mutation rules

The ordered migrations in `backend/store.py` run under one SQLite write lock. A new database creates the v1 tables and deterministic seeds once. An existing v1 workspace gets a verified recovery point before migration. The runner checks the original schema, foreign keys, embedded links, PDF hashes and original documents, creates the side tables, and records one parent-first baseline group in deterministic UUID order. Schema changes, baseline and version advancement commit together. Reopening checks the result again. A second startup leaves records and history intact. Unrecognized schemas fail closed.

| Table | Invariant |
| --- | --- |
| `sync_dataset` | One active dataset UUID and epoch, environment `dev`, protocol 1 |
| `sync_records` | One latest revision per dataset, epoch, kind and UUID, including deleted identities |
| `sync_changes` | Append-only global sequence, one canonical document or tombstone per revision |
| `sync_operations` | Original operation result and ordered group fingerprint scoped to dataset, epoch and laptop origin |

The service in `backend/journal.py` uses the caller's transaction. Pass a list of `Change` values to `apply`. An optional expected revision of 0 requires an unused identity. A fresh committed record starts at 1. Every distinct update, deletion or reviewed recovery increments its revision. Attempt rows stay inside the attempt. Cascades use a reviewed token covering the epoch, paper and dependent documents and revisions. Children are deleted before the paper. A single failed member rolls back the group.

Internal retries must reuse the original `Group` and ordered changes including operation UUIDs. Identical replay returns the original receipts before checking current revisions. Changing a payload, precondition, membership or transaction fails. Browser requests retain their existing bodies, URLs, confirmation flags and `_previous` checks. Ordinary browser deletes still have no expected revision. A new HTTP request without a stable operation identity cannot replay a previous receipt. Preview, validation failure and unchanged documents create no change entries.

Record CSV preview identifies recoveries within the added count. The server signs the exact CSV, active workspace, deleted IDs, revisions and expiry with an in-memory key. The existing confirmation request carries the five-minute HttpOnly, SameSite Strict review cookie automatically. Use the single application process. Preview again after expiry, restart, another preview or a stale review. Only this reviewed CSV path can recover the same UUID within the current epoch. Ordinary creation cannot reuse a tombstone. Threshold CSV still requires an exact paper match.

A full JSON restore validates the replacement in a separate SQLite database, verifies PDFs, creates a recovery point and pre-restore JSON archive, and publishes verified blobs before activating a new epoch and baseline in one transaction. Prior epochs remain local. No synchronization or pairing interfaces are present.

## Backup and recovery rehearsal

Keep a private copy of each recovery point on independent storage before any future approved real migration. During Phase 5 keep all exercises in disposable storage. The existing Settings export `cie-backup-v1` contains study records and PDF bytes. Use Settings → Backup & data transfer → Full backup, then preview and confirm JSON restore in a fresh test workspace. CSV omits files. Neither export carries journal history.

For an exact recovery point stop the test process, keep its disposable `TRACKER_DATA` exported and run the following command.

```bash
test -f "$TRACKER_DATA/tracker.sqlite3" || exit 1
.venv/bin/python - <<'PY'
from backend import recovery, store
from pathlib import Path
assert store.ROOT.is_relative_to(Path("tmp/phase5").resolve())
with store.database() as db:
    print(recovery.capture(db, store.ROOT))
PY
```

Record the printed directory. Each recovery point contains a SQLite backup created under a write freeze, the attachment directory, existing JSON backup archives, a portable export and a checksum manifest. Keep earlier recovery points separately. They are not recursively duplicated. Record the branch, application revision and any uncommitted changes alongside the test report.

To verify a trusted recovery point, set `POINT` to the printed absolute path. Use a previously unused destination.

```bash
export POINT
.venv/bin/python - <<'PY'
import os
from pathlib import Path
from backend import recovery
point = Path(os.environ["POINT"]).resolve()
assert point.is_relative_to(Path("tmp/phase5").resolve())
recovery.restore_copy(point, Path("tmp/phase5/recovered"))
PY
```

This checks file hashes, copies into a fresh directory, then verifies the schema version, SQLite integrity, foreign keys, record hashes, links, PDFs and v2 history as applicable. Preserve the verified copy. To rehearse migration, recover a second copy under a different name and run the test server with that second copy. Opening a v1 copy with the v2 server upgrades it. Use a matching v1 application for a v1 rollback exercise.

On failure stop the disposable process. Keep the failed directory, any newer edits, existing recovery points and SQLite sidecar files together. Check space, permissions, schema and diagnostics. A transaction interrupted before commit rolls back on reopening. A post-commit verification failure requires investigation against the pre-upgrade point. Never downgrade in place, delete the source, or overwrite newer edits. Restore into a separate destination and compare UUIDs, row order, grades, topics and file digests before retrying.

## Operational limits

Journal and receipt retention is indefinite, including historical marks and notes for deleted records. PDF history stores metadata only. Unreferenced PDF bytes can be reclaimed after commit. SQLite cannot roll back filesystem changes, so a crash can leave an unused digest file. Startup removes abandoned staging files under the write lock. Keep recovery points private. Database triggers enforce application-level immutability, without protection from an administrator rewriting the database.

Verification scans history and files. Portable JSON and restore staging require memory proportional to the dataset. Allow disk space for snapshots, staging and future journal growth. Measurements on small fixtures cannot predict long-term capacity. Automatic compaction, external delivery, Android writes and production rollout are outside Phase 5.

## Phase 5 rehearsal results

On 2026-12-16 the six-record v1 DEV copy grew from 90,112 to 139,264 bytes during migration. Startup including the verified backup took about 32 ms on this machine. The baseline contained six entries. Firefox exercised all six sections on a temporary loopback port, including drafting, completion, attachment handling, deletion, cancelled and confirmed CSV recovery, a full JSON restore and a test-server restart. After cleanup the visible snapshot matched the starting state. The database occupied 200,704 bytes with 40 changes across two epochs. The measurement includes the restored baseline and receipt storage.

One physical v1 recovery and two physical v2 recoveries passed integrity and relationship checks in separate destinations. A second read-only capture of the original development volume returned schema version 1, identical file hashes and an identical portable export. No existing Compose instance was restarted or upgraded.
