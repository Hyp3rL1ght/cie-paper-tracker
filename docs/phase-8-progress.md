# Phase 8 progress

## Stage 8.1 · Persistence and protocol foundations

Baseline `feature/android-offline-sync` at `df3926a` (approved plan on top of Phase 7). Working-tree changes are confined to Stage 8.1. Fixtures are synthetic. Laptop verification uses temporary SQLite directories and Android verification uses temporary JVM stores with bundled SQLite. Local fallback build output lives under ignored `tmp/phase8/`.

| Checkpoint | Verification |
| --- | --- |
| Protocol contracts | Shared golden JCS UTF-8 bytes and SHA-256 fingerprints in `tests/fixtures/phase8-contract.json`. Python and JVM consume the same file. Tests exercise UTF-16 key order, nested rows, Unicode, escapes, exponent boundaries, negative zero and strict input rejection. |
| Laptop persistence | SQLite v4, source-scoped receipts, conflict and PDF hold tables. Verified prior-version migration, rollback, repeat initialization, source-distinct replay, no-op receipts and physical copy recovery. |
| Android persistence | SQLite v3, immutable outbox plus delivery metadata, baseline-seeded remote versions, durable cursor and source provenance. Verified pending v1/v2 migrations, rollback, legacy recovery and v3 round trips with frozen, conflicted, acknowledged and pending state. |
| Stage boundary | Full applicable suites passed using the commands below. |

Laptop initialization retains the existing live-path migration guard. Android v3 exports use `cie-android-recovery-v3`; v1 and v2 remain supported on import. A verified pre-restore point precedes activation. Restored credentials remain disconnected because activation changes. The installation UUID stays local while the original logical source is preserved in v3 for future provenance checks.

The exchange listener, route changes, conditional PDF deletion, network runner and UI review belong to later stages. No physical Android testing, DEV upgrade, live migration, listener or Compose changes took place during Stage 8.1.

### Stage 8.1 checks

- `.venv/bin/python -m unittest discover -s tests` passed all 54 tests.
- `npm test` passed all 3 tests. `npm run lint` and `npm run build` passed, including TypeScript.
- `.venv/bin/ruff check backend tests` and `git diff --check` passed.
- The full tracker and probe JVM suites passed all 32 tests. Gradle failed before task execution with “Could not determine a usable wildcard IP for this machine.” The fallback compiled the tracker and probe sources and tests using the repository JDK, then ran `org.junit.runner.JUnitCore` from `android/tracker` with the cached Gson, AndroidX SQLite, Kotlin and JUnit dependencies. The local command is `bash tmp/phase8/jvm.sh org.ciepapertracker.store.SyncContractTest org.ciepapertracker.store.TrackerTest org.ciepapertracker.dev.StorageProbeTest`. It emitted a compile warning for a missing AndroidX annotation on the fallback classpath. Gradle APK assembly and Android lint remain unverified.
- The shared accepted replay fixture is `tests/fixtures/phase8-replay.json`. The laptop verifies a single journal effect and identical receipts. The JVM verifies the returned source, identities, fingerprint, sequence and document.

Stage 8.1 stopped at its review boundary.

## Stage 8.2 · Laptop exchange

Branch verified as `feature/android-offline-sync`. HEAD was `df3926a` (approved plan) above `5a742a5` (Phase 7). Stage 8.1 was present as uncommitted work from the previous session and had no separate checkpoint commits. This stage preserves those changes in the working tree. No commit or push made.

Stage 8.1 review confirmed ordered v1–v4 migration, verified history copies, shared JCS bytes, source-scoped replay and v3 recovery fixtures. Stage 8.2 adds the missing dependency and deletion preconditions around the existing receipt core. The Gradle startup failure, unverified APK assembly and unverified Android lint carry forward to Android integration. They do not affect the laptop exchange gate.

| Checkpoint | Evidence |
| --- | --- |
| Authentication and contracts | Phase 8 opt-in is confined to `tmp/phase8/`. Exact method, path, host and query checks, separate pairing throttle, redacted errors, bounded body reads, and auth recheck after body streaming. A revocation during an upload left the group unapplied. |
| Journal and conflict handling | Repeatable complete pages, fixed high-water, unknown and mid-group cursor rejection, sequence gaps, source-scoped receipts across re-enrollment, altered membership and operation reuse rejection, no-op receipts, independent group continuation, durable conflicts and idempotent reports. Acknowledgement returned a seeded decision without a new journal row. |
| Conditional deletion and recovery | GC checks holds under the write lock. Reviewed cascades rejected changed revisions and missing PDF confirmation. Injected journal failure rolled back both tombstones and holds. A verified recovery copy preserved a held PDF after its last live reference was deleted, and private extraction refused an overwrite. Pull carried metadata only. |
| Boundary verification | 66 Python tests, including 12 Stage 8.2 exchange tests. 32 JVM tests using the previously documented JDK fallback, and 3 Node test files. Ruff, ESLint, TypeScript, the Vite production build and `git diff --check` passed. |

### Laptop measurements

The repeatable ASGI harness uses real SQLite and reports HTTP payload sizes including envelopes. Durations exclude constructing the client request. RSS is Linux process high-water including fixture and client allocations. It is cumulative within each case and does not represent phone memory or TLS performance.

| Case | Operations | Push request / receipt bytes | Pull bytes | Push / pull ms | Peak RSS KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Daily draft marking | 5 | 10,288 / 14,931 | 14,015 | 9 / 2 | 55,992 |
| Offline drafts and completed retakes | 100 | 194,963 / 275,960 | 256,823 | 104 / 5 | 58,848 |
| Detailed draft with 1,000 notes | 1 | 4,189,678 / 4,239,997 | 4,239,848 | 251 / 34 | 124,200 |
| Records equivalent to an 8,202,446-byte CSV | 210 | 7,421,637 / 7,945,989 | 7,912,615 | 713 / 66 | 138,980 |
| Paper cascade | 601 | 170,013 / 203,266 | 107,730 | 99 / 4 | 59,044 |

Push accepted report envelopes at one byte below and exactly 1 MiB and 16 MiB, rejected one byte above each limit, and accepted a corrected retry. At 16 MiB the report took 179 ms with 235,940 KiB process peak RSS. Pull accepted exactly 16 MiB (72 ms, 182,188 KiB peak) and one byte below, then rejected one byte above. At 1 MiB plus one byte, pull returned the preceding whole-group page and the second page completed the range. A 601-operation cascade passed at normal limits. Both conflict report upload and journal pull accepted 49,999 and 50,000 operations and rejected 50,001. At 50,000 the report was 1,950,498 request bytes (129 ms) and the pull page was 12,839,422 response bytes (324 ms and 152,072 KiB process peak RSS). The count benchmark exposed a nested history scan in the receipt reuse check. An explicit join order now probes the source-scoped receipt primary key once per submitted operation. Phone performance remains unmeasured. Keep the approved ceilings and the listener's initial 60-second body deadline pending integration measurements.

The Stage 8.2 server gate passed on isolated laptop fixtures. The [laptop exchange runbook](phase-8-laptop-exchange.md) pins the wire shape, exact test commands, developer trace and hold recovery rehearsal. `graphify update .` refreshed the existing local code graph and the Stage 8.2 symbols were verified against current source. Graphify fell back to sequential extraction and reported partial Gradle-script coverage. No Android source was changed in this stage.

**Review boundary.** The server contract is ready for Stage 8.3 after review. Android runner, reauthentication and cancellation integration, manual conflict decisions, live HTTPS routing, physical tests and production rollout remain outside this checkpoint. No existing workspace, listener configuration or installed app was modified.

## Stage 8.3 · Native manual exchange

Base is `0fc48b9`. Use only synthetic workspaces. The ignored learning files and the installed DEV builds are outside this work.

### Milestone A · Ownership and bounded transport

`SyncRunner` provides the process-wide gate, activation fence, one supervised request per owner and idempotent cancellation. Tracker transactions and bootstrap activation use that gate. Picker previews carry a native ticket and cannot apply after an intervening run. The private incremental transport uses the provisioned HTTPS endpoint, a fixed route allowlist, JCS request bodies, bounded reads and strict JSON responses. Its request worker can be detached on timeout or cancellation. No bridge action invokes incremental exchange at this milestone.

Verification used `SyncRunnerTest` and `SyncContractTest`. Tests covered separate connections, competing starts, stale picker callbacks, bounded timeout, a worker ignoring interruption, edit after cancellation and late cleanup fencing. Offline Gradle reproduced the wildcard IP failure inside the sandbox. The approved unsandboxed run passed `:tracker:test :app:assembleDebug :app:lintDebug` on the base. The milestone compiled with `:app:compilePairingJavaWithJavac` and its focused Gradle tests passed. No APK was installed. A signed PAIRING APK and live TLS transfer were not checked.

Resume with frozen-group persistence and receipt application in a separate `SyncStore` module. Read the approved plan's native runner and replay sections, the laptop wire reference and the existing Delivery verifier before adding write paths. Continue with atomic remote group application, conflict handling, reauthentication, acknowledgement and manual bridge wiring. Keep runner activation unavailable until those behaviors are integrated and tested.

### Milestone B · Frozen replay and exact receipts

`SyncStore` now freezes ready ordinary groups and effective bases atomically, preserving canonical logical bytes across reconnect and reopen. Receipt application verifies source, fingerprint, ordered membership, actions, revisions, sequence and document identity. A receipt changes the acknowledged base and delivery state in one transaction without changing the working document or pull cursor. Dependencies and predecessor receipts gate readiness. This module is still internal and has no network entry point.

The focused Gradle test `TrackerTest.frozenReplayKeepsSuccessorAndNeverAdvancesCursor` passed. It freezes A, reopens SQLite, saves B, rejects altered and interrupted receipt applications, reopens again, accepts the original receipt, freezes B against the new base, and round-trips recovery v3 across activation. Ambiguous normalization currently leaves the complete group frozen. Reviewed cascades are deliberately deferred by this internal method until their review and attachment confirmation can be frozen with the group.

Next implement the pull transaction and its conflict branch. In `SyncStore.transact`, check each entry against the previous remote version and validate the full ordered group before advancing `applied_cursor`. Preserve dirty working copies and references with durable conflict evidence. Integrate conflict restrictions in Store/Tracker, ready-group scheduling and frozen reviewed deletes, reports and acknowledgement. Then wire the explicit pairing bridge start/cancel, credential changes, completion refresh, and end-to-end fixture tests. The existing `Transport.incremental` is package-private pending wiring.

### Milestone C · Atomic clean pull and receipt-backed echoes

`SyncStore.pullClean` verifies predecessor boundary, ordered sequences, unique operation IDs, record transitions, remote parents and embedded links. Verified groups update remote versions, visible clean records, generation and the cursor atomically. Echoes require exact durable receipts for the complete journal-producing membership and preserve a newer working document. A dirty overlap returns `NeedsReview` and rolls back the entire group to the preceding boundary. This is a safe stopping point, not the complete conflict path.

The focused clean-pull test passed. It covers a gapped sequence, bad-tail rollback, local/remote overlap, restart and v3 recovery. The frozen replay test now also applies the echo of A while keeping working B. Offline unsandboxed Gradle passed `:probe:test :tracker:test :app:assembleDebug :app:lintDebug :app:compilePairingJavaWithJavac` (35 tracker tests, two probe tests). After tightening echo membership validation the targeted tracker class passed 29 tests with the existing direct JVM fallback. Gradle startup works outside the sandbox. Signed PAIRING assembly, pairing lint, real TLS stalls and full Stage 8.3 acceptance remain unverified. No installation or endpoint reconfiguration was performed.

**Resume here.** The prior commits are `01948ff` (gate and transport) and `b3370dc` (outgoing custody). This checkpoint adds clean pull, with the transport and store still unreachable from the WebView. There is no separate unfinished patch to recover.

1. Extend `SyncStore.pullClean` with a durable conflict path. Preserve incoming group, working/base documents, predecessors and affected descendants on overlapping remote edits, FK or natural-key conflicts, and ambiguous normalized receipts. Advance the cursor only alongside verified preservation. Add native Store/Tracker restrictions so affected mutations reject after ownership is released.
2. Add a page-level validator and orchestration to `SyncRunner`. Recheck the entire scope, device, registration, capability and nonrewinding cursor on status. Recover frozen groups before first pull. Handle group outcomes, stable report IDs, ready dependencies and reviewed cascade confirmation. Pull again and reconcile acknowledgement decisions at their required boundaries. Reuse `SyncStore` transactions and the laptop wire reference.
3. Wire only explicit native start/cancel methods through `PairingPlugin`, using the activation-bound Vault and provisioned transport. Coordinate registration writes, unpair, bootstrap preview/activation and teardown with the same gate. Publish a completion refresh even on cancellation. Add fixtures for reauthentication, conflict reporting and reconciliation, network stalls, independent offline edits and zero automatic exchanges before marking the stage complete.

### Milestone D · Durable incoming conflicts

`SyncStore.pull` now attempts the visible projection at a savepoint. A conflict rolls that projection back, preserves the incoming group and phone evidence, then validates and writes remote versions and the cursor in the same transaction. Evidence includes prior server versions, working records, linked descendants, whole pending operation groups and dependent successors. Record and dependent writes are fenced after release. Recovery v3 verifies the archived identities and operation history and can prove the retained prior base. No bridge action invokes this code yet.

Focused verification ran `bash tmp/phase8/jvm.sh org.ciepapertracker.store.TrackerTest` (31 passing). New cases cover a malformed conflicting group leaving no evidence or cursor change, independent editing after a conflict, recovery round trips, and a server paper cascade preserving a pending phone child and attachment metadata. Overlapping groups without locally provable operation evidence fail closed at the preceding cursor. Conflict delivery, outgoing rejection and normalized receipts, review reconciliation, and end-to-end orchestration remain pending.

### Milestone E · Internal exchange orchestration

`SyncExchange` implements an explicit in-process pass over an injected authenticated channel. It checks source, scope, registration, capability and the durable cursor before mutations. It replays frozen groups first, validates page boundaries, applies groups one at a time, repeats stable conflict reports, sends ready groups, pulls again and acknowledges the durable cursor with bounded ID batches. Known non-success outcomes retain the exact frozen proposal with a redacted diagnostic. A returned decision keeps the conflict restricted for later reconciliation. The app cannot start this exchange yet.

Gradle passed `:tracker:test :probe:test :app:compilePairingJavaWithJavac` outside the sandbox. Added fixtures replaying a lost committed upload under a renewed registration through its echo and acknowledgement, rejecting a wrong registration and incomplete page, and replaying a conflict report after its response was lost. The test with a future decision verifies that it cannot release a conflicted record. All databases were temporary.

**Milestone E handoff (superseded below).** Milestone D is `411e1d8`. The following items were open at the internal runner checkpoint. Continue in `SyncStore.accept`, `SyncExchange.push` and `SyncExchange.acknowledge`. Implement durable transitions for normalized receipts and server-declared conflicts, and reconcile eligible decisions against their exact covered operations and required cursor. Extend the conflict path for overlapping groups whose only anchors are existing conflicts. Then handle reviewed cascade freezing, including the separate attachment confirmation, and wire explicit native start/cancel with activation-bound credentials through `PairingPlugin`. Coordinate unpair/replacement, picker fencing, teardown and completion refresh under the native gate. Run the remaining Stage 8.3 acceptance scenarios through that bridge. Full acceptance, signed PAIRING assembly, pairing lint and real TLS stall verification remain open. Do not begin Stage 8.4.

### Stage 8.3 acceptance · Manual Android exchange

**Stage 8.3 complete at the host verification boundary.** Stage 8.4 remains unopened. The native runner is reachable from Settings → Device pairing on a provisioned and bootstrapped pairing build. Sync and cancellation are explicit actions. Native ownership starts after the tracker save queue drains. Completion refreshes the workspace. Unpairing and registration replacement retain durable history, and a restored foreign source cannot acquire credentials for replay.

Normalized receipts preserve the accepted journal evidence with the original proposal and working successors. Server-declared conflicts retain the reviewed operation identities and fence dependent work. Conflict decisions wait for their acknowledged journal boundary and covered history. Reconciliation keeps unrelated and newer local work, including another comparison when a successor falls outside the decision. A deferred journal group can extend an existing restriction without changing the reported fingerprint. Reviewed cascades freeze the exact ordered deletes and effective revisions, with a native confirmation for the attachment set and no PDF bytes in exchange. Historical attachment deletes without confirmation remain pending.

| Check | Evidence |
| --- | --- |
| Laptop regression | 66 Python tests and Ruff passed. The existing laptop receipt, authentication, rollback, hold and transfer-limit tests still pass. |
| Native regression | Offline Gradle passed 44 tracker tests and two probe tests. Includes replay after registration renewal, mid-transaction failure, nonrewinding and malformed cursor checks, pending successors, exact and normalized echoes, incoming cascades, decision replay and verified v3 recovery. |
| Bridge and frontend | Three Node suites passed, including load/resume/save without an automatic exchange. ESLint, TypeScript, desktop build and Android asset build passed. Pairing and debug Java compiled as part of APK assembly. The app unit-test tasks had no separate sources. |
| Live transport | `bash scripts/test-phase8-tls.sh` verified a trusted loopback TLS request, stalled response headers, a stalled upload, prompt cancellation and retry, and the 60-second absolute deadline against a slow trickle. The final `replica-only` rerun used the real Python private listener and Java Android store/transport, with independent offline edits, process reopen, a no-op retry, durable reporting and a Keep laptop decision without a new journal row. |
| APK | Offline debug and signed pairing assembly passed. Debug lint reported zero errors and 13 warnings; pairing lint reported zero errors and 11 warnings. Pairing `apksigner verify` and 16 KiB alignment passed. Default disconnected pairing APK SHA-256 was `192c966da0efbe0e5b106c2a7638fae6a56545e41673d45dc1b89c7a587eb711`. |
| Navigation | Graphify code graph refreshed incrementally. |

The live checks generated a test certificate and used fresh loopback fixtures only. They did not exercise an installed handset's Android Keystore, actual private route, physical cancellation timings or phone memory at transfer limits. Those checks remain for the separately approved Stage 8.5 physical run. No existing DEV data, application installation, routing setup or learning material changed. The [wire reference](phase-8-laptop-exchange.md#decision-envelope-consumed-by-android) defines the decision envelope for Stage 8.4's laptop authoring work.
