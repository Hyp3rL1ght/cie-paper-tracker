# Stage 8.2 laptop exchange

The [approved plan](phase-8-plan.md) governs scope. This document records the Stage 8.2 wire shape and provides a source-reading guide for the next implementation stage.

## Running isolated checks

From the repository root:

```sh
.venv/bin/python -m unittest discover -s tests -p test_sync.py -v
for case in daily weeks detailed import cascade limits pull-limits count-limits; do
  PYTHONPATH=. .venv/bin/python tests/measure_phase8.py "$case" || break
done
```

The tests create and remove their own synthetic workspaces under `tmp/phase8/`. They exercise HTTP through ASGI without a listening socket. The private listener only enables incremental endpoints when `PAIR_STAGE=8` and `TRACKER_DATA` resolves below `tmp/phase8/`. The existing Phase 7 configuration continues to use its original workspace guard. Keep access logs off for any separately approved listener rehearsal. Live HTTPS route configuration and physical device testing require separate authorization.

## Wire shape

All routes are under `/api/sync/v1` on the private listener. Supply the bearer on every exchange. Responses carry `scope`, `device` and `registration` so a future client can verify the response against its baseline and credential context. The bearer binds GET requests to the active registration and current workspace. POST bodies additionally supply those three identity fields and use canonical UTF-8 JSON.

| Request | Request and result |
| --- | --- |
| GET `/status` | Returns `cursor` and `incremental: true` along with the authenticated identity. |
| GET `/changes?after=A&through=B` | Use the query keys in this order. Returns `after, through, next, hasMore, groups`. Each group has `source, transaction, after, next, entries`, where `after` is the preceding complete boundary and `next` is its last sequence. Each entry has `sequence, operation, table, id, revision, action, document`. Actions include legacy `baseline` and reviewed `recover`. |
| POST `/push` | Identity plus `groups` and `reports` arrays. Groups use the [shared contract](phase-8-plan.md#atomic-push-and-replay). Reports carry `id, version` (1 when first reported), `reason, operations, evidence`. `operations` contains covered UUIDs. `evidence` preserves the incoming and local comparison and related records for later review. The server handles reports first, then groups in supplied order. |
| POST `/ack` | Identity plus `cursor` and `conflicts` (up to 100 UUIDs). Returns the supplied validated cursor and an ordered list of `{id, version, decision}` entries. Null version and decision indicate an unknown ID for this device. Decision data includes its required `cursor` when written by the later review stage. An acknowledgement never advances the phone's durable cursor. |

Push returns `outcomes` in processing order. Accepted groups return `transaction, fingerprint, status, receipts`. A duplicate carries the same receipts and the status `duplicate`. Each receipt carries the source, transaction, operation, table, id, fingerprint, revision, seq and document. Null seq indicates an accepted equivalent document without a new journal row. If an echoed group is missing receipt evidence, replay the original logical group to obtain its full ordered receipts. Conflicts carry the conflict ID and version. Invalid or deferred groups return a reason. The sender must retain its proposal for those outcomes. A lost response or transient HTTP error is safe to retry with the same logical group.

An ordinary push batch fits 100 operations and 1 MiB. An exceptional group or report is sent alone. The absolute body and exchange response ceiling is 16 MiB, with at most 50,000 operations per atomic group. Ordinary pull aims for 1 MiB and may return one larger complete group within the exceptional ceilings. Request and response limits include envelopes. A response size failure rolls back the current push batch. An oversized journal group returns 413 when it is first in the requested range, leaving the last safe cursor usable. Listener body reads have an initial 60-second absolute timeout.

### Decision envelope consumed by Android

The ACK entry's outer `id` identifies the conflict. The outer `version` advances after review. A decision includes `resolution` (UUID), `choice` (`keep-laptop`, `keep-phone`, `keep-both` or `defer`), `reviewedVersion`, `covered` (the reviewed operation UUIDs in report order), `cursor`, and `revisions`. The revision set contains `{table, id, revision, deleted}` for each reviewed record. Use revision zero with `deleted: true` for a phone-only identity absent from laptop history. The phone waits for the required cursor, checks the covered operations and revision evidence, then applies the durable remote projection. Later local operations outside the decision remain reviewable. The fixture supplies this envelope directly. Authoring decisions and the laptop review routes belong to Stage 8.4.

On a provisioned, paired Android build with an installed baseline, open **Settings → Device pairing → Sync now**. **Cancel sync** interrupts that manual exchange. Resume and local saves only reload or update local state. An accepted receipt cannot advance the download cursor. A PDF cascade requires the separate native confirmation and sends reference metadata only.

### Paper cascade review

A reviewed group carries `review: {papers: [...]}`. Each entry has `paper, members, attachments`. Members list the paper itself and every current attempt, threshold and attachment as `{table, id, revision}`. The operation list includes a delete at that revision for each member, with children before the paper. Other record deletes use the operation's base revision and a null review. A group that includes attachments requires an explicit second confirmation using the exact array of `{id, revision, digest}` values. With no PDFs, the confirmation can be null or empty.

Generic desktop deletes send `confirm=true` and a version obtained with the visible snapshot or a successful save. A stale or missing version requires reloading before deletion. Paper deletion keeps its existing cascade preview token and rechecks it inside the write transaction.

## Recovering a held PDF

Use a verified offline physical recovery point. Portable study exports contain live, referenced PDFs only. The hold survives deletion of the final live reference and survives dataset replacement. Locate the digest using the hold's original filename, role and paper ID in the recovery copy. Create a private destination and run the following from the repo root after setting `RECOVERY_POINT` to the verified point and `HELD_DIGEST` to the selected digest.

```sh
rehearsal="$(mktemp -d "$PWD/tmp/phase8/held-recovery.XXXXXXXX")"
.venv/bin/python - "$RECOVERY_POINT" "$HELD_DIGEST" "$rehearsal" <<'PY'
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from backend import recovery

point, digest, directory = sys.argv[1:]
private = Path(directory)
copy = private / "workspace"
recovery.restore_copy(Path(point), copy)
with closing(sqlite3.connect((copy / "tracker.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
    recovery.recover_held_pdf(db, copy, digest, private / "recovered.pdf")
PY
```

The recovery helper checks the source bytes and the output against the recorded digest, creates the file with mode 0600 and refuses to overwrite an existing file. The fixture rehearses this path after deleting both live references to a shared PDF.

## Developer learning

1. **Trust boundary and transaction admission.** Start with `PrivateListener.__call__`, `reject`, `authenticate` and `receive` in [pairing.py](../backend/pairing.py). Trace the two authentication checks around body buffering. The second check occurs in the same transaction as admission, preventing a stale request from writing after a registration is revoked while the body streams. This is a time-of-check/time-of-use race.
2. **Cursor versus revision.** Follow `boundary` and `changes` in [sync.py](../backend/sync.py) and `_append` in [journal.py](../backend/journal.py). A revision identifies a version of one record. A sequence orders entries across records. A cursor is valid only at a complete group boundary for one dataset and epoch. The fixed `through` value lets pages repeat even while later transactions append.
3. **Idempotency and savepoints.** Follow `push → apply_group → journal.apply_push → journal._apply`. The fingerprint binds the ordered payload to its source. Receipt lookup precedes current-revision checks. The SQLite savepoint lets one group's failure undo all of its writes while independent groups can still commit. The outer transaction commits before the listener sends a response. Walk through `test_receipt_replay_across_registration_and_restart` in [test_sync.py](../tests/test_sync.py).
4. **Optimistic concurrency and referential integrity.** Trace `check_member` and `reviewed_holds` in [sync.py](../backend/sync.py), and `check_topics` and `protect_links` in [domain.py](../backend/domain.py). Compare the proposed base with the server revision under the write lock. A stale proposal becomes evidence for review when content diverges. Foreign keys protect parent links and explicit validation checks JSON-embedded topics. Desktop version handling lives in `state_with_versions` and `delete` in [main.py](../backend/main.py) and `loadState` and `remove` in [http.ts](../src/http.ts).
5. **Evidence and recovery.** Follow `capture_conflict`, `report_conflict` and `acknowledge` in [sync.py](../backend/sync.py) and `capture`, `restore_copy` and `recover_held_pdf` in [recovery.py](../backend/recovery.py). A tombstone tracks the removed identity. A hold pins content-addressed bytes. Retaining both supports recovery after the record is gone. Read `release_unused` in [transfer.py](../backend/transfer.py) to see why cleanup also needs the write lock.
