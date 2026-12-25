# Phase 8 · Manual two-way synchronisation

**Approved plan · implementation pending**

Baseline `feature/android-offline-sync` at `5a742a5f74656bfaea06d071de0f7765c6163901`.

One person uses one laptop and one Android phone. Both accept study work offline for weeks. A manual exchange brings them up to date. After review and retry, both replicas must agree on study records, tombstones, grades and analytics.

## Handoff for 6.2 Sol

1. When authorised to implement, start at **8.1**. Check the branch and working tree against the [roadmap operating limits](android-roadmap.md#operating-limits). Read `AGENTS.md`, `SPEC.md`, both visual references, the [architecture](android-architecture.md) and [protocol](sync-protocol.md). This approved five-stage plan governs Phase 8 where the wider design differs.
2. Freeze shared Python/JVM fingerprint and replay fixtures first. Reuse the [laptop journal](laptop-journal.md), [native tracker](android-standalone.md), bootstrap, private transport and typed adapters. Prove migration and recovery before networking. Test the native write gate, cancellation and uncertain receipts before wiring up React.
3. Use synthetic replicas and ignored `tmp/phase8/` storage. Scope the disposable listener configuration explicitly to Phase 8. Preserve production, both Compose projects, the original DEV installation and Phase 7 evidence. Follow the [five stage gates](#implementation-stages) and record actual limits, results and remaining issues.
4. [Phase 7 is complete](android-pairing.md#release-verification). Its two physical deferrals are accepted. PAIRING DEV is disconnected with a protected edit and no baseline. Verify backup before its in-place upgrade. Obtain separate approval for workspace replacement and the private test route.

## Approved scope

| Decision | Phase 8 behaviour |
| --- | --- |
| Conflict review | Resolve on the laptop. Show affected records, reasons and both version summaries on Android. |
| Offline decisions | Defer until the laptop is available. |
| Conflicted records | Keep affected records readable and temporarily read-only on Android until reconciled. |
| Active marking | Save and close before syncing. |
| Android editing | Pause mutations in the native service during the exchange. |
| Large groups | Use bounded atomic requests. Validate the proposed 16 MiB ceiling during implementation. |
| Conflict history | Retain competing versions and resolution evidence in durable conflict records. |
| Retry | Explicit manual Retry after a failed exchange. |
| PDF deletion | Require a separate warning and hold recoverable laptop copies indefinitely. |
| Delivery | Five independently verifiable stages. |

Consider phone-side resolution, offline decision queues, concurrent editing, chunked staging, a conflict timeline, detailed progress, automatic retries and quarantine management only if experience justifies them. PDF byte transfer belongs to Phase 9 and automatic sync triggers to Phase 10. Multi-phone operation, populated-workspace merging, field-level merging and production rollout are outside this phase.

## User workflow

- Offer **Sync now** globally on Android and a compact Settings panel with pending count, conflicts, last successful sync, last outcome, Cancel, Retry and recovery access. Show simple states for syncing, success, partial completion, offline, reauthentication and incompatible history. Report actual upload and download counts. Distinguish local save confirmation from remote acceptance.
- During marking offer **Save and sync** or **Cancel**. Drain pending saves, require explicit confirmation for completed edits and close the session only after a successful save. Keep invalid or failed edits visible. Finish or dismiss other unsaved forms, import previews and deletion dialogs before starting. Never discard a form to start sync.
- The laptop remains editable. Provide **Refresh workspace** and conflict review in Settings. Refresh with appropriate unsaved-edit guards. Keep browser `_previous` checks and require expected versions for generic deletes. Check the reviewed paper cascade token again inside the write transaction.
- Resume Android editing after every exit and reload committed state. Display remaining pending work or conflicts explicitly. Record a complete success only after processing the chosen boundaries, reconciling outstanding results and receiving acknowledgement. A failed exchange never invalidates a confirmed local save.

## Storage and invariants

The laptop assigns server revisions and journal order. Android initiates every exchange and owns its working copy until explicit reconciliation. Clocks never select a winner. Preserve existing UUIDs and generate UUIDv4 identities for new records, operations, transactions, reports and resolutions. Identify records by table and UUID.

### Laptop v4

Use the ordered migration runner and verified pre-upgrade recovery copy. Preserve the eight domain tables, dataset, epoch, registrations, journal and original receipt formats. Generalise `backend/journal.py` to use the authenticated device UUID throughout group application, journal insertion and receipt lookup. Keep the existing laptop origin for desktop calls.

- Reuse `sync_operations` for immutable per-operation receipts sharing an ordered group fingerprint. Commit domain changes, revisions, journal and receipts together. Keep no-op receipts for explicitly submitted operations. Retain receipts and tombstones indefinitely.
- Add `sync_conflicts` for complete competing versions, dependencies and conditional resolution evidence. Add `sync_pdf_holds` for recoverable attachment references. The phone's durable cursor controls pull. Any server-side acknowledged cursor is diagnostic only.
- Extend schema checks, history verification and physical recovery to v4. Check equivalence before commit and after reopening. Preserve v1–v3 migration paths. Full laptop replacement revokes registrations and starts a fresh epoch in one transaction.

### Android v3

Preserve `sync_baseline` as the bootstrap anchor. Keep `sync_outbox` immutable because it doubles as recovery history. Preserve operation order, UUIDs, groups, predecessors and dependencies. Derive outstanding counts from delivery state, including during recovery previews.

| Storage | Responsibility |
| --- | --- |
| `sync_state` | Activation, generation, durable applied journal cursor and last successful sync |
| `sync_records` | Local editor revision, working deletion state and acknowledged server base |
| `sync_remote_records` | Server versions observed through contiguous journal delivery |
| `sync_delivery` | Pending, blocked, frozen, acknowledged, conflicted or resolved state, effective bases, frozen requests, errors and receipts |
| `sync_conflicts` | Preserved proposals, incoming versions, report status and decisions |

Local revisions protect editors. An acknowledged base can be ahead of the contiguous remote journal version. Never advance the pull cursor from a push receipt. Initialise remote versions and cursor from the installed baseline. A populated unpaired phone retains offline use and the existing bootstrap guard.

Commit every local mutation, operation, delivery metadata and generation together. Remote application creates no outgoing edit. Publish notifications only after commit. Retain the original baseline order for same-day attempts, then use canonical server creation order for new attempts. Preserve order across edits and verify latest results and rolling averages after convergence.

## Manual exchange

### Native ownership, timeouts and cancellation

Use one process-wide native coordinator shared by the tracker, pairing bridge and sync runner, including separate tracker connections. Acquire a unique run token for the current activation after outstanding saves drain. Serialize acquisition and mutation admission through the same native gate. Recheck ownership and activation inside each write transaction.

- Reject competing starts and user mutations while owned, including autosaves, compound saves, imports, deletes, restore and bootstrap activation. Only the current runner can apply sync writes. Reject outstanding picker callbacks and stale requests at execution time. After release, enforce conflict restrictions on affected records, cascades and dependent writes. Keep unrelated work editable. UI disabling mirrors these checks.
- Release SQLite locks before network I/O. Bound every request, including status, upload, download and acknowledgement. Start with the existing 7-second connect and 12-second read timeouts. Use a 60-second absolute request deadline covering DNS, connection, TLS, writing and reading, including slow trickle responses. Bound listener body reads too. Measure these initial budgets with the proposed transfer sizes.
- Cancel from outside the blocked network worker. Invalidate the run token, interrupt the active transport and stop scheduling requests. Check cancellation before applying responses and between groups. Allow a committing atomic transaction to finish or roll back. Treat an unanswered upload as uncertain.
- Route success, cancellation, timeout, exceptions and plugin teardown through one idempotent native cleanup path. Fence late callbacks, close resources, release only the matching owner in `finally` and notify React to reload committed state. A stale callback cannot unlock a later run. A hung network worker must not retain ownership. Process restart begins unlocked with durable frozen requests intact.
- Startup and resume refresh local state only. Saving, reconnection and app lifecycle events never start a sync.

### Four exchange endpoints

Keep the existing pairing and snapshot routes. Extend the exact method, path and query allowlists under `/api/sync/v1`. Retain native HTTPS, exact provisioned endpoint, TLS verification, redirect rejection, Keystore-protected credentials, private listener isolation, redacted errors and desktop same-origin controls. Keep pairing throttling separate from sync traffic. Never expose administration, browser APIs, arbitrary URLs or credentials through the private exchange or WebView.

| Request | Contract |
| --- | --- |
| GET `/status` | Return scope, authenticated device, registration, journal high-water cursor and incremental-sync capability. |
| GET `/changes?after=A&through=B` | Return ordered complete groups in (A, B], with `after`, `through`, `next` and `hasMore`. |
| POST `/push` | Submit complete mutation groups or idempotent conflict reports. Return one outcome per group or report. |
| POST `/ack` | Supply the durable cursor and bounded batches of outstanding conflict IDs. Return acknowledged progress and current decisions, including resolutions with no domain change. |

Authenticate every request. Compare protocol, environment, deployment, endpoint, dataset UUID and epoch against the installed baseline and native configuration. Verify device and active registration on every exchange. Derive the source from authentication. Stop ordinary sync on missing capability, incompatible identity, epoch change or a server cursor behind durable progress. Preserve work and offer recovery or reauthentication as appropriate.

1. **Recover uncertain sends.** After status validation replay frozen requests first. A lost response may follow a successful laptop commit.
2. **Pull.** Capture a fixed high-water mark. Validate group boundaries, source, transaction, sequence order, operation IDs, record identities, actions, revisions and canonical documents or tombstones. Reject future, unknown or mid-group cursors. Check ordered boundary continuity while allowing legitimate global sequence gaps. Process a complete group with its remote versions, visible changes or durable conflict evidence, generation and cursor in one SQLite transaction. Incomplete groups leave the previous boundary intact.
3. **Report and push.** Deliver locally preserved conflicts with stable report IDs. Select ready groups in dependency order. Resolve predecessor receipts first. Create parents before children and delete in reverse order. Check embedded topic references. Skip blocked dependencies while allowing independent work through.
4. **Finish.** Pull again through a fresh fixed boundary. Acknowledge only durable progress. Reconcile known conflict outcomes after their required journal boundary is applied. Retain outstanding IDs when a decision is newer than that boundary. A lost acknowledgement is safe to repeat. Refresh the workspace and release ownership on every exit.

### Atomic push and replay

Send scope, device, registration and ordered groups. Each group contains `transaction`, ordered `operations` and nullable `review`. Each operation contains `operation`, `table`, `id`, `action`, `baseRevision`, `document`, `predecessor` and `dependencies`. Use explicit null for a missing predecessor or deleted document and an empty array for no dependencies. Base zero requires an unused identity. Validate domain data, relationships, natural keys and reviewed deletes under the write lock.

Freeze and persist the logical bytes and fingerprint before transmission. Scope receipts by dataset, epoch, authenticated source and operation UUID. Look up the complete ordered group before testing current revisions. Return the original outcomes for identical replay. Reject altered payloads, partial membership, reused IDs or contradictory receipts. Roll back every failed member's group. A conflict preserves the whole proposal. Retain invalid proposals with actionable errors. Defer missing dependencies and flag deleted parents for review.

Accepted and duplicate outcomes carry the transaction, fingerprint, operation and record identities, revision, sequence and canonical document or tombstone. Equivalent content can receive a no-op receipt with null sequence. In one phone transaction check activation and fingerprint, store receipts, advance acknowledged bases, retire exactly covered operations, prepare eligible successors and update generation. Never replace a newer working copy.

If A was accepted at revision 8, its response was lost and B was saved after interruption, recover A's receipt and prepare B against 8. Preserve ambiguous normalization as a conflict. Match echoes by authenticated source, transaction, operation and entity. Require complete group evidence before reconciliation. Recover missing receipts by identical replay. A later echo advances journal history without regressing a base or duplicating an attempt.

### Canonical fingerprints and reauthentication

Use [RFC 8785 JCS](https://www.rfc-editor.org/rfc/rfc8785.html) for new logical sync requests. Preserve the original journal, bootstrap and recovery encodings.

- Strict UTF-8 JSON, no BOM, padding or trailing newline. Reject duplicate keys, invalid Unicode, non-finite numbers and unsafe integer counters. Require lowercase hyphenated UUIDs. Preserve exact Unicode without normalization. Sort object keys recursively by unsigned UTF-16 code units. Preserve array order. Use JCS escaping and binary64 number rendering. Missing and null fields differ.
- Hash the JCS bytes of an object with exactly `version` (1), `type` (`push`, `conflict-report` or `resolve`), `scope` (the six fields above), `source` (stable device UUID or local laptop origin) and `payload` (one complete group, report or decision including target ID). Use SHA-256 as 64 lowercase hex digits. Include all IDs, expected revisions, ordered members, documents, dependencies and reviewed preconditions. Exclude bearer, registration, headers, batch boundaries, retry counts and transport timestamps. Recompute independently on the laptop before domain normalization.
- Share golden bytes and digests across Python and Java for nested rows, Unicode keys, escapes, nulls, decimals, exponents, negative zero and reordered keys. Different row order or deletion preconditions must change the digest.
- On unpair, revocation or replacement, cancel the old session and preserve frozen requests, receipts, bases and cursor. With the same device UUID and scope, verify the new registration, then reuse the original logical bytes with fresh authentication. Return stored receipts even across registration changes. Process an unseen request once under normal preconditions.
- A new device UUID cannot inherit the old source's receipts, frozen sends or progress. Revoke the former registration, keep its history, block foreign pending replay and preserve disconnected recovery for review. A fresh eligible replacement bootstraps independently. Never reset or rebase across incompatible history.

### Transfer limits to validate

| Unit | Proposed limit |
| --- | --- |
| Ordinary push batch | 100 operations and 1 MiB |
| Ordinary pull page | 1 MiB target |
| Exceptional single atomic group in either direction | 16 MiB and 50,000 operations |

Measure encoded UTF-8 bytes including envelopes. Bound reads before buffering. Send an exceptional group alone. Reject over-limit transfers with a clear size error, preserve pending work and keep the incoming cursor at the last safe boundary. Continue independent outgoing groups where safe. Never split an atomic group. An oversized incoming group can block subsequent pull until addressed. Offer recovery export.

**Implementation gate.** Measure typical daily marking, weeks of offline drafts and retakes, large detailed attempts with notes, paper cascades and representative imports near Android's 8 MiB CSV limit. Include JSON expansion, conflict reports and receipts. Exercise both directions, just below, at and above the bounds. Record bytes, operation counts, duration and peak memory on the laptop and phone. Confirm safe rejection and successful retry. Adjust and document limits and deadlines from evidence before acceptance. Revisit staging only if realistic groups cannot fit safely.

## Conflict review and safe deletion

Apply clean remote edits and upload uncontested local edits. Acknowledge equivalent canonical content safely. Preserve independent retakes. Different edits to one attempt, edit versus delete, incompatible thresholds, duplicate natural keys with different UUIDs and broken dependencies require review. An attempt includes all rows, notes, mistake flags, status and marks as one unit.

1. Persist the conflict UUID, version, reason, scope, identity, base, laptop version or tombstone, phone proposal and successors, covered operations, dependent records and revisions. Preserve the whole affected subtree when a remote parent deletion would orphan a local child or embedded topic link. Keep the incoming group and block dependent uploads. Advance the cursor only after preservation commits.
2. Report through `/push` and retry with the same ID after interruption. Show both summaries and the reason on Android. Keep the affected records readable. On the laptop show complete comparisons, dependency impact and consequences through local Settings routes.
3. Offer **Keep laptop**, **Keep phone** where valid, **Keep both** for compatible live attempts, or **Defer**. Keep both retains the laptop attempt and creates a separate UUID for the phone proposal. Generate it once in the decision and warn that counts, grades and retake analytics may change.
4. Require a resolution UUID, reviewed conflict version, covered operation IDs, expected current revisions and deletion preconditions. Check the stored decision fingerprint before replay. Commit the decision, preserved evidence and resulting journal mutations atomically. A stale choice refreshes review. Retain both versions and all newer work. A later phone successor outside the reviewed boundary gets its own comparison if needed.
5. Reconcile the decision through `/ack`, including Keep laptop when no journal row was written. Retire only the reviewed local chain. Release restrictions after durable reconciliation. Retain evidence on both replicas, including through recovery.

### Tombstones and PDF holds

Every delete carries the reviewed server revision, transaction and operation IDs. Preserve tombstones indefinitely. Keep the existing reviewed laptop CSV recovery exception and handle its authenticated `recover` action. Reject ordinary reuse of deleted identities.

For a paper cascade compare the exact reviewed paper and child IDs and revisions, including drafts, attempts, thresholds and attachment references. Resolve pending predecessor receipts first. Require renewed review if membership or any revision changes. Delete children and parent as one group. Phone-originated attachment changes are limited to these reviewed deletions.

When a phone deletion includes attachments, require a second confirmation bound to the reviewed attachment set. Explain that sync removes the PDFs from the tracker and keeps recoverable laptop copies. Insert a hold for each digest in the same laptop transaction as deletion. Record original filename, role, paper identity, scope and deletion transaction. Keep bytes in the private content-addressed directory. Every cleanup path must check both live references and holds under the write lock. Preserve shared files, including after the last live reference disappears. No automatic expiry or purge.

Document and rehearse recovering a held file to a new private destination with digest verification. Physical laptop recovery includes holds and bytes. Document that portable study exports include referenced study PDFs only. Verify zero PDF bytes cross the sync connection.

## Android recovery

Introduce `cie-android-recovery-v3`. Include the working documents, local revisions and tombstones, original baseline, remote versions, acknowledged bases, immutable operation history, delivery state, frozen requests and source provenance, receipts, conflicts and decisions, cursor, generation, settings and dataset scope. Exclude credentials, installation secrets and transient ownership. Keep v1 and v2 imports compatible.

Validate restored state against its baseline, remote versions and retained local history in isolated staging. Check identities, relationships, group boundaries, receipts and outstanding counts. Keep preview, explicit confirmation, verified automatic pre-restore recovery and atomic activation. Restore disconnected with a fresh activation. Validate scope and device provenance before replay. Any failure preserves the original workspace.

## Implementation stages

### 8.1 · Persistence and protocol foundations

**Modules** — `backend/journal.py`, `backend/store.py`, `backend/recovery.py`, Android `Store.java`, `Tracker.java`, `Bootstrap.java`, `Recovery.java`, `Transfer.java` and shared fixtures.

Freeze schemas, fingerprints and replay outcomes. Add migrations, source attribution, delivery state and recovery support. Gate on byte-identical Python/JVM fixtures, rollback and repeat initialization, migration equivalence for supported versions, preserved pending identities and verified recovery round trips.

### 8.2 · Laptop exchange

**Modules** — `backend/pairing.py`, new `backend/sync.py`, `backend/journal.py`, `backend/main.py`, `backend/transfer.py` and domain validation.

Implement the four endpoints, atomic push, bounded group delivery, conditional desktop deletion and PDF holds. Gate on complete ordered pages, single-effect replay, failed-group rollback, stale cascade rejection, authenticated route isolation, zero PDF transfer and measured server limits.

### 8.3 · Android manual runner

**Modules** — new `SyncRunner.java` and `SyncStore.java`, `Tracker.java`, `Store.java`, `Transport.java`, `PairingPlugin.java`, `TrackerPlugin.java` and native bridge registration.

Build the native gate and cancellation path first. Implement frozen replay, pull, push, conflict preservation, acknowledgement and reauthentication. Gate on independent offline edits, correct successors and echoes, atomic restart, native rejection of competing writes, bounded stalled requests, cancellation followed by immediate editing and retry, and zero automatic exchanges.

### 8.4 · Review and interface

**Modules** — laptop sync and local routes, `src/repository.ts`, `src/android.ts`, `src/http.ts`, `src/main.tsx`, `src/Catalog.tsx`, `src/Mark.tsx`, `src/PaperDeletion.tsx`, new `src/Sync.tsx` and `src/Conflicts.tsx`, and `src/style.css`.

Implement laptop decisions, Android visibility, Save and sync, Cancel, Retry, recovery guidance and the second PDF warning. Gate on functional controls, preserved failed edits, clear partial results, stale review rejection, one additional attempt on repeated Keep both, desktop and narrow-phone usability.

### 8.5 · Reliability and physical acceptance

Run existing regression suites and focused tests with the real Python and JVM stores, deterministic failures and a few reproducible mixed sequences. Use temporary databases. Record test commands, results, workload measurements, physical evidence, limitations, shutdown and rollback instructions. Update the roadmap only with verified results.

| Automated check | Required evidence |
| --- | --- |
| Migration and recovery | Reopen after injected failure. Restore legacy formats and v3 with pending, frozen and conflicted work. |
| Exchange and convergence | Create, edit, delete and retake on both sides. Compare UUIDs, canonical records, relationships, tombstones, acknowledged bases, grades and analytics after review and a repeated no-op sync. |
| Interrupted delivery | Lose response after server commit. Crash before, during and after local receipt commit. Save B after uncertain A. Deliver echoes before and after receipts and twice. One mutation, intact successor, correct cursor. |
| Pagination and limits | Repeat a page, interrupt a cascade, reject a malformed boundary and exercise representative workloads and oversized groups. No partial mutation or skipped entry. |
| Conflicts | Competing marks, thresholds, duplicate keys, edit/delete, pending children and embedded links. Exercise every decision, stale review and replay. |
| Native ownership | Race starts and attempt direct native writes, imports and delayed picker results. Stall connection, upload and response. Cancel during I/O and around commit. Verify prompt unlock, no late mutation, next-run ownership and restart recovery. |
| Identity | Revoke mid-run, renew registration on the same device, reject foreign replay, wrong deployment, dataset, epoch and cursor rewind. |
| PDF recovery | Roll back failed deletion, retain shared and held digests, verify private recovery and zero transferred PDF bytes. |

**Physical acceptance checklist**

- [ ] Verify the PAIRING DEV package, signer and independent full recovery export. Upgrade in place and verify the protected workspace before any separately approved replacement.
- [ ] Use a fresh synthetic fixture and approved private test route. Create offline records, force-stop after saving and compare pending work after restart.
- [ ] Exchange independent edits and retakes, repeat sync, resolve competing marks on the laptop and exercise Keep both. Verify Android restrictions clear after reconciliation.
- [ ] Interrupt and cancel transfers, retry, restart both peers and verify convergence. Check Save and sync, failed saves and immediate editing after cancellation.
- [ ] Test realistic payload sizes and timings on the phone. Propagate deletion, verify the extra confirmation and recover a held synthetic PDF on the laptop.
- [ ] Verify recovery export, restore the agreed phone workspace, stop disposable listeners and confirm the private route configuration matches its saved baseline.

Close Phase 8 when reviewed replicas converge after retry and restart, recovery is verified and physical results are recorded. Report any outstanding limitation for explicit acceptance.
