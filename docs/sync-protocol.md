# Synchronisation protocol v1

For Phase 8, follow the [approved manual exchange contract](phase-8-plan.md#manual-exchange) and [acceptance gates](phase-8-plan.md#implementation-stages). They narrow the wider design below to four exchange endpoints, native editing restrictions, laptop conflict decisions, bounded atomic requests and manual retry. Test successor edits after interruption. PDF transfers and automatic triggers belong to later phases.

The [Stage 8.2 wire reference](phase-8-laptop-exchange.md) describes the implemented laptop exchange and takes precedence over older sketches below. Phase 7 implemented the pairing exchange, authenticated status and initial snapshot. POST pair begins with a one-use code and nonce, then confirms with an expiring enrollment handle and matching identifier after laptop approval. Continuations use the X-Page header. Both approvals are repeated for credential replacement. The applied cursor stops at the snapshot high-water mark. See the [Phase 7 runbook](android-pairing.md).

Design for one laptop and one Android phone. No sync endpoints exist in Phase 2. See [architecture](android-architecture.md) and [migration and recovery](android-roadmap.md).

## Guarantees and identity

Both replicas accept local work independently. Android initiates authenticated HTTPS pull and push when the laptop is reachable. Use durable at-least-once delivery, deduplication and atomic commits. No device clock selects the winning edit. A locally committed unsent edit survives an arbitrary offline interval, subject to available storage and device integrity.

Preserve every existing UUID, including deterministic seed IDs. Use UUIDv4 for new records, transactions, operations and device identities. Identify a record by (kind, UUID). The server assigns increasing per-record revisions starting at 1, with base 0 for creation. Tombstones retain the final revision. A separate monotonic server sequence orders the journal. Dataset UUID identifies the workspace. A new epoch marks a replaced history, including a full restore. Key cursors and receipts by dataset and epoch.

### Side tables

Keep metadata outside the eight domain documents. Proposed version 2 additions follow.

| Laptop storage | Durable information |
| --- | --- |
| sync_dataset | dataset UUID, epoch, environment, protocol version |
| sync_devices and sync_pairing | device registrations, credential hashes, revocation, acknowledged cursors, expiring one-use challenges |
| sync_records | kind, ID, revision, deleted flag, parent identity, last sequence, source device and document hash |
| sync_changes | ordered sequence, transaction ID, source device and operation ID, kind, ID, revision, action, canonical document or tombstone |
| sync_operations | authenticated device and operation UUID, payload hash and original result, including assigned revisions |
| sync_conflicts | base, competing versions, dependency context, revisions, resolution and history |

Android maintains `sync_state` (paired environment, dataset, epoch, device, applied cursor and local generation), `sync_records` (acknowledged revision, base document and deletion state), `sync_outbox`, `sync_conflicts`, `attachment_cache`, `attachment_transfers` and `device_settings`. Outbox records contain immutable operation and transaction IDs, kind, entity ID, action, base revision and document, proposed document, predecessor and dependency IDs, send state and retry information. Keep the visible working copy separate from the acknowledged base. Store credentials outside SQLite.

## Transport and pairing

Use a separately approved private [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) HTTPS route with tailnet grants limited to the intended devices. Keep Docker on loopback. Expose only the sync routes through the new listener, with explicit host and route checks. Verify the actual proxy path and deny access to browser API, exports, static fallback and administration on that listener. Existing browser access has its own trust boundary and remains unchanged during development. Never enable Funnel or public/LAN binds.

Use native HTTPS with normal certificate and hostname validation, an exact allowed destination and no credential-bearing redirects. Keep browser restrictions and `X-Tracker: local` on writes. That header alone is not authentication. Do not relax CORS or origin checks for the WebView. Reject unknown hosts, excessive payloads and incompatible protocol or dataset identity. Redact secrets, pairing codes and study content from logs.

1. From local laptop Settings, issue a cryptographically random one-use manual pairing secret (at least 128 bits, encoded for entry), valid for five minutes. Store only its hash. Rate-limit attempts. QR entry is deferred.
2. On a fresh phone, enter the approved HTTPS address and secret. Verify the deployment environment and intended dataset before enrollment. A DEV APK accepts only an allowlisted DEV server and the development server accepts only DEV enrollment. Use distinct provisioning secrets and credential namespaces. Never infer trust solely from a client-supplied environment string.
3. Atomically consume the challenge and register one active phone. Issue a random per-device bearer token bound to the environment, dataset and device. Store only a hash on the laptop and protect the phone copy with [Android Keystore](https://developer.android.com/privacy-and-security/keystore). Derive device identity from authentication. Require authorization for every data or file request. Revoke locally, reject further requests and retain unsent phone work. Confirm device replacement explicitly.
4. Refuse initial replacement of a populated phone, including pending edits or a different pairing. Offer a recovery export. Unmodified built-in seed rows alone count as empty. Do not silently combine or reset datasets. Reauthentication for the same known dataset must preserve the queue.

### Versioned API

All paths below are relative to `/api/sync/v1`. Only the pairing exchange can use a one-time secret instead of a registered credential. Pairing administration is laptop-local.

| Method and path | Purpose |
| --- | --- |
| POST /pair | Validate deployment and exchange challenge |
| GET /status | Authenticated protocol, environment, dataset, epoch and high-water mark |
| GET /snapshot | Consistent initial export with page token and cursor |
| GET /changes?after=… | Complete ordered transaction groups after applied sequence |
| POST /push | Submit one or more groups of operations |
| POST /ack | Report a durably applied contiguous cursor |
| GET /conflicts | List preserved competing changes |
| POST /conflicts/{id}/resolve | Conditional resolution with expected revisions and operation ID |
| GET /attachments/{id}/content | Authorized individual download |
| PUT /attachments/{digest}/content | Verified staging of phone-originated bytes |
| POST /papers/{id}/thresholds/fetch | Request online laptop lookup |

## Bootstrap and writes

Produce an immutable snapshot under one consistent read including records, revisions, tombstones, metadata and a high-water sequence. Release the database before sending pages. Scope tokens to device and epoch. Restart expired exports safely. Validate references, uniqueness, completeness and identity in staging. Atomically activate with its cursor, then pull changes after that cursor. No attachment bytes in the snapshot. Interrupted bootstrap preserves the prior local database.

Every laptop write goes through a shared transaction-aware service. Commit validated domain writes, revision metadata, journal entries and applicable operation receipts together. Include ordinary edits, draft autosaves, completion, mistake changes, deletes, cascades, attachment changes, applied imports and Cambridge cache writes. Keep preview-only and failed writes out of the journal. Preserve browser `_previous` checks and add expected versions for generic deletes. Full restores start a new epoch.

On Android commit the working document or deletion intent, preserved base, outbox entry and generation in one transaction. Never show a successful local save before commit. Combine repeated unsent autosaves only when no send attempt has begun. Persist the immutable send payload **before** network I/O. A later edit goes into a successor linked to that operation. Do not reuse an operation ID for a changed payload.

## Exchange

Manual Sync now, startup, resume, foreground connectivity restoration and debounced local edits trigger the same serialized runner. Coalesce simultaneous triggers, and run again if edits arrived during a pass. Retry transient failures with bounded exponential backoff and jitter while active. Check authenticated reachability, since network connectivity alone does not establish Tailscale or laptop availability. No background execution guarantee in the MVP.

1. Check credentials, protocol, environment, dataset and epoch. Pause on mismatch. Retry an uncertain previous send with its original ID when necessary to recover the receipt.
2. Pull from the last applied cursor. Process entire transaction groups in sequence. Keep dirty local copies and incoming versions recoverable. Apply clean changes directly. Never enqueue a downloaded change as a new local mutation.
3. Stage required pending uploads. Select operations whose predecessors and parent dependencies are satisfied. Push bounded groups, initially up to 100 operations or 1 MiB of ordinary JSON per request. Use an explicitly bounded larger single-group request or staged transfer for valid larger groups. Never split an atomic transaction into independently committed fragments.
4. Apply each result locally in a SQLite transaction. Update the acknowledged base, retire the exact submitted operation, rebase eligible successors, persist any conflict and increment generation together. A crash before commit must leave an intact retryable operation. A crash after commit must leave an intact successor.
5. Pull again for remaining changes. Advance the cursor only through contiguous fully applied groups, including any durably preserved conflicts. Commit the cursor with the group. Send `/ack` after local commit. Neither a push response nor an individual echoed entry can skip intervening journal records.
6. Notify React after commits, release ownership and report pending count, conflicts, last success and actionable errors. On resume check the durable generation even if a notification was missed.

### Push contract and replay

A push includes protocol version, environment, dataset ID, epoch, device ID and operations. Each operation supplies operation ID, transaction ID, kind, record ID, action, base revision and proposed document or reviewed delete preconditions. Validate types and IDs against the authenticated workspace. The server returns a per-operation outcome with operation ID, assigned revision, sequence and canonical saved document where applicable.

| Outcome | Handling |
| --- | --- |
| accepted or duplicate | Apply the original receipt exactly once |
| conflict | Persist competing versions and block only dependent writes |
| invalid | Keep the proposal and show validation feedback |
| dependency_missing | Defer for a missing pending parent or surface a deleted-parent conflict |
| epoch_mismatch | Pause and start reviewed recovery |

Look up receipts before checking stale revisions. Scope by dataset, epoch, authenticated device and operation ID. An identical replay returns the stored outcome. Reject reuse with different payload or changed group membership. Commit the group and its receipts atomically. Failures must never leave a partially accepted group. Preserve receipts and tombstones indefinitely for v1. Measure journal growth before introducing compaction or expiry.

### In-flight edits and journal echoes

Suppose the phone sends A against revision 7, then saves B before A returns. Keep B visible and durable. Acceptance of A at revision 8 sets the acknowledged base to the returned document, retires A and prepares B against revision 8. Preserve B's actual changes if the server normalized A. If reconciliation is ambiguous, preserve a conflict. Do not replace B with A. If A conflicts, retain the whole successor chain for review.

Match journal echoes by authenticated source device, operation ID and entity. An echo arriving before the HTTP result may reconcile via the same receipt path after a complete group is available. An echo arriving later advances journal progress without regressing the base or overwriting newer local edits. Repeated delivery must not duplicate work or create a spurious conflict.

## Conflicts, dependencies and deletion

Accept a mutation when the expected revision matches and the server validates the resulting record. Equivalent canonical content can be acknowledged without a new write. Different concurrent content, edit versus delete, duplicate natural keys with different UUIDs and incompatible threshold sets require review. Preserve distinct retakes. Attempt rows have no independent IDs, so keep the entire attempt as the conflict unit.

Persist the common base, phone proposal and successors, laptop version or tombstone, revisions, transaction and dependency context and device IDs. Display both versions and offer keep laptop, keep phone where valid, or defer. Retain resolution history. Require current expected revisions and an idempotent resolution ID. On another edit refresh the comparison without discarding either proposal. Defer advanced manual merging. Do not silently resurrect deleted identities. Recover deleted work under new IDs only through an explicitly reviewed recovery flow.

Create subjects before components, topics and exams, then papers before attempts, thresholds and attachments. Delete in reverse dependency order. Check embedded topic links. Preserve identity-in-use restrictions. Compare reviewed dependent IDs and revisions as well as the paper revision for a confirmed cascade. Re-preview if any member changed. Commit child and parent tombstones as one group.

Before applying a remote deletion examine **local pending dependents**, including new children absent from the server preview and topic links inside attempts. If any would be orphaned, preserve the affected local subtree, outbox, incoming deletion group and required files together in a recoverable blocked state. Do not delete the parent locally or upload orphaned children. Independent records may continue after the group is durably accounted for.

## Files and failure handling

Sync metadata automatically. Fetch bytes only on user selection. For phone-created files validate, hash and retain a private copy, stage bytes by digest when reachable, then commit metadata only after server verification. Protect pending, referenced and conflict files. Clean abandoned staging files after a grace period and a locked reference check. Never delete the laptop original on local cache removal.

Retry dropped requests with their original IDs. Low storage, corrupt data or invalid groups must leave previous state intact and display recovery guidance. Stop ordinary sync on revocation, incompatible protocol or changed history. Preserve local edits and use the [recovery procedure](android-roadmap.md). A failed sync does not invalidate a committed local save.

## Mandatory protocol tests

Use two isolated replicas, synthetic data, controlled delivery and crash injection. Assert both visible data and durable metadata after reopening.

| Injection | Required result |
| --- | --- |
| Edit B while A is in flight, including after restart | B remains visible and pending against A's accepted base, or the whole chain is preserved on conflict |
| Deliver an accepted local operation through the journal before and after its receipt, twice and alongside unrelated edits | No duplicate, regression, lost successor or skipped remote record |
| Delete a remote parent with unsent local children or embedded references | Recoverable subtree and pending work, no orphan or silent cascade |
| Edit again during conflict resolution | Stale resolution rejected, comparison refreshed and both proposals retained |
| Kill execution after receiving acknowledgement, during each local acknowledgement write and just after commit | Atomic rollback or full commit, deterministic replay, one server mutation and intact successors |
| Disconnect after server commit or interrupt pull halfway through a group | Retry receipt or replay group with correct cursor and no partial state |
| Concurrent independent retakes, duplicate natural keys, different marks, stale cascade preview and skewed clocks | Independent records converge, incompatible edits require review |
| Laptop absent for weeks, rapid sync triggers, missing parent or low disk | Durable queue, one runner, unrelated work proceeds where safe |
| Reused code, revoked token, mismatched DEV environment, dataset or epoch | Fail closed before transfer, local state preserved |
| Partial or corrupt PDF, shared digest, pending upload and local removal | No corrupt offline file, no loss of original or shared bytes |
| Missed native notification, resume and sync during active marking | React refreshes committed changes without overwriting unsaved work |

Add randomized interleavings, then drain both directions and reconcile conflicts. Compare UUIDs, parent links, canonical records, tombstones and calculated results. Retain failing seeds for reproduction.
