# Android roadmap and data recovery

Phases 1–6 passed verification. Phase 7 passed the release regression suite and physical eight-character enrolment. The release retains two deferred physical checks. See the [Phase 7 release verification](android-pairing.md#release-verification).

[Architecture](android-architecture.md) · [Protocol and failure tests](sync-protocol.md) · [Development commands](android-dev-workflow.md#android-branch-development-port-8081)

## Resuming Android

Android development is paused indefinitely at the host-verified Stage 8.3 checkpoint `bc242ec`. Stages 8.4 and 8.5 are pending. The [Stage 8.3 acceptance record](phase-8-progress.md#stage-83-acceptance--manual-android-exchange) records the host checks and outstanding handset verification.

1. After explicit approval to resume, switch to `feature/android-offline-sync` from a clean working tree and verify the branch and checkpoint. Review the shared schema and API changes from desktop development before integrating any of them.
2. Use the [isolated pairing runbook](android-pairing.md) and [Stage 8 laptop exchange guide](phase-8-laptop-exchange.md#running-isolated-checks) with synthetic workspaces. Preserve existing DEV data, installations, signing material and private routing.
3. Resume with [8.4 review and interface](phase-8-plan.md#84--review-and-interface), using the [decision envelope](phase-8-laptop-exchange.md#decision-envelope-consumed-by-android). Follow it with [8.5 reliability and physical acceptance](phase-8-plan.md#85--reliability-and-physical-acceptance) once approved. Before touching an installed pairing build, verify its package, signer and independent recovery export using the physical checklist.

## Operating limits

Work only in this checkout on `feature/android-offline-sync`. Check `git branch --show-current` and `git status --short` before each phase. Stop on a branch mismatch. No worktree, merge, push, production migration or Serve reconfiguration is part of development. Preserve the existing references, deployment, production SQLite, volumes and records. Use synthetic data and temporary test databases. Do not import real backups into development.

| Development resource | Required value |
| --- | --- |
| Project and file | `cie-tracker-android-dev` and standalone `compose.android-dev.yaml` |
| Environment | `--env-file .env.android-dev`, separate from production `.env` |
| Published port | `127.0.0.1:8081` to container port 8080 |
| Only mount | volume `cie-tracker-android-dev-data` at `/data` |
| Vite API | `http://127.0.0.1:8081` only |
| Tailscale | Both settings empty until separate approval for a private test route |
| Future phone | distinct `.dev` application ID, DEV label, separate secrets and development-only pairing |

Use the explicit project, file and environment flags in the README. Before starting, inspect rendered Compose configuration, check for port and resource ownership conflicts and stop on any discrepancy. After startup inspect the actual container and volume before writing. Do not use bare Compose commands or combine files. Stop only this project to roll back deployment changes. Retain its volume.

## Independently testable phases

Phases 1–5 are complete. The [read-only prototype](android-prototype.md) is historical. Phase 6 has a [standalone DEV build and physical checklist](android-standalone.md).

### 1. Inspection and design

Review SPEC, both UI references, current source, schema, security, deployment and tests. Identify existing UUIDs, dependencies, embedded rows, mutation paths and API coupling. Deliver these three design documents. Accept when isolation, integrity risks, platform choices, MVP boundaries and migration gates are explicit.

### 2. Development isolation and baseline

- Create the standalone project, ignored local environment, tracked example, Git exclusions, Vite isolation and documented commands. Leave `compose.yaml` and backend code unchanged.
- Run Python and TypeScript tests, Ruff, ESLint, TypeScript and a production frontend build. Build and start only the checked development service.
- Verify the served application, sole volume, project label and loopback mapping. Use Vite to create a synthetic subject, component, paper and draft, complete the attempt, reject a stale update, compare direct and proxied snapshots and restart the development service. Compare the entire state again and remove only the test's own records through normal confirmed operations.
- Accept when checks pass, port 8081 serves the isolated application, saves survive restart and development traffic has no fallback to production. Report files, runtime evidence, warnings and outstanding work. Stop before Phase 3.

### 3. Feasibility and storage decision gate

Verify the EndeavourOS toolchain and use a DEV-only APK in the existing repository. Package local assets and test airplane-mode launch, SQLite feature compatibility, atomic rollback, reopen after process death and serialized native access without the WebView. Check app ID, visible DEV indicator and independent storage. Compare a maintained integration against the narrow native bridge criteria in the architecture. Record evidence and choose a supported path before implementing the repository. If neither works, pause for design review. WorkManager is deferred.

### 4. Shared repository and browser parity

Introduce typed repositories, change subscription, platform file services and shared calculations. Replace direct API calls and links in screens. Keep the HTTP adapter compatible. Test all six sections, imports, previews, PDFs, draft guards, thresholds and analytics through the adapter. Accept when screens no longer construct backend URLs and desktop behaviour and tests remain intact.

The [browser implementation](android-architecture.md#phase-4-browser-implementation) preserves the Phase 3 APK's read-only scope. Follow the [verification checklist](android-dev-workflow.md#phase-4-browser-parity) and record the physical regression results separately from host tests.

### 5. Migration and laptop journaling

Implement ordered migrations, immutable journal, record versions, tombstones, operation receipts and transaction-aware mutation services. Exercise every write path including imports, Cambridge caching and cascades. Require version 1 migration equivalence, repeat initialization, deliberate failure rollback and verified recovery. No changes to production.

See the [Phase 5 implementation and recovery procedure](laptop-journal.md). Keep the original DEV volume on v1. Reviewed CSV recovery in a single laptop epoch is an explicit exception to ordinary UUID reuse. Mandatory browser delete versions remain deferred.

### 6. Independently usable Android tracker

Implement selected native storage, local validation, outbox, generation notifications, safe draft persistence, settings, local record CSV transfer, threshold CSV import and JSON backup/restore. Defer Android PDF workflows to Phase 9. Preserve all desktop file workflows. Test airplane-mode CRUD, paper deletion previews, quick/detailed/partial marking, retakes, mistake resolution, exams, manual and imported thresholds, N/A, topics, charts and backup recovery. Kill and restart after saves. Verify resume refreshes missed changes and preserves active forms. Accept when saved work and pending operations survive without the laptop.

Android CSV imports reject the entire file when any row matches a local tombstone. Keep portable study JSON and full Android recovery separate. Verify a full private recovery point before activating either replacement.

### 7. Manual pairing and bootstrap

Use an independently approved private test route with no changes to existing Serve routes. Implement short-lived manual pairing, device revocation, deployment and dataset checks, Keystore protection and staged snapshot activation. Test expired and reused codes, wrong environment, wrong dataset, revoked devices, inaccessible legacy routes, interrupted bootstrap and a populated phone. Require complete metadata, no bulk bytes and unchanged prior data on failure.

### 8. Manual two-way sync and conflict preservation

Follow the [approved five-stage plan and 6.2 Sol handoff](phase-8-plan.md). Implement Android-initiated manual exchange, replayable push, paginated pull, atomic groups and laptop conflict review. Use the [Phase 8 acceptance gates](phase-8-plan.md#implementation-stages) for the applicable [protocol scenarios](sync-protocol.md#mandatory-protocol-tests). Require convergence after review, no duplicate attempts and no lost conflicting versions.

### Provisional post-Phase-8 priorities · 28 December 2026

These priorities amend the proposed order after Phase 8 review. The later proposals below are retained for reference. Phase 8 scope is unchanged.

1. **Docker-free desktop operation.** Provide native execution, simpler dependency setup and a GitHub clone-and-run workflow. Retain Docker as an option.
2. **Automatic topic population.** Use a versioned syllabus catalogue to populate subjects with topics in official syllabus order.
3. **Error log.** Label the detailed question-marking field **Notes**. Compile topic and subject error logs in syllabus order and support PDF export. Leave room for future handwriting support.
4. **Beta distribution.** Simplify desktop distribution and test with classmates.

Automatic synchronisation and handwritten notes are deferred.

### 9. Individual offline files

Support individual downloads, verification, private storage, safe opening, upload of phone additions, retry, storage reporting and local removal. Test question papers, mark schemes and completed work offline. Verify interrupted, corrupt, duplicate and low-space transfers preserve originals and shared files. Metadata sync alone downloads zero PDFs.

### 10. Foreground automatic sync

Trigger the same serialized runner at startup, resume, foreground reconnection and after debounced local changes. Expose pending count, conflicts, last success, offline status and immediate manual retry. Test offline weeks, laptop restarts, network flapping, repeated triggers and interrupted app execution. Require a fresh React snapshot on resume even without a notification. Background scheduling is outside the MVP.

### 11. Mobile refinement and regression

Verify all sections at 360, 390, 412, 768 and 1440 CSS pixels and on a physical device. Check keyboard, touch, Android Back, safe areas, chart readability, reduced motion, DEV visibility, download and conflict workflows. Compare desktop and mobile screenshots with both references. Preserve functionality, local assets and visual identity.

### 12. Recovery and release readiness

Rehearse the recovery procedures below, test a signed APK upgrade with the same application ID and key, and verify data retention and device isolation. Document installation, shutdown, update, troubleshooting, signing-key custody and recovery. Require a physical-device acceptance pass and a separately approved release-signing strategy. Production rollout, production backups and any change to existing remote access require separate authorization.

**After MVP reliability is demonstrated**, separately scope QR pairing, advanced manual merging, populated-phone import, multi-device support and WorkManager. Reuse the protocol, generation tracking and headless native access. Do not require those features for MVP acceptance.

### 13. Public distribution (proposal only)

Start only after Phase 12 and separate approval to distribute publicly. Decide the supported desktop platforms, permanent Android application ID, signing custody, project license and publication policy before the first release. This proposal creates no workflow, tag or public artifact.

- **Desktop distribution.** Offer a versioned Compose bundle with a tested local service, bundled UI, startup and shutdown commands and persistent storage outside the installation directory. Evaluate native installers per platform. Bind to loopback by default. Test clean installation, offline restart, upgrades preserving records and PDFs, backup and rollback on each supported OS.
- **Signed APKs.** Use a stable release ID and protected signing key distinct from DEV. Back up the key securely, increment the Android version code and verify the certificate fingerprint and APK signature. Exclude the probe, test helpers and debug configuration. Test a clean install, coexistence with DEV and an update over the previous signed release.
- **Onboarding and optional sync.** Let users start offline on either device without an account or network. Explain local storage, how to record a first attempt, missing thresholds and backup. Offer private authenticated pairing separately. Explain Tailscale prerequisites, revocation, conflicts and individual PDF downloads. Verify declining sync leaves local features usable and no listener publicly exposed.
- **Licensing.** Obtain owner approval for the project license. Inventory distributed code, libraries, fonts, artwork and tools, include required notices and review redistribution rights. Exclude unlicensed exam materials, personal records, credentials and developer-only assets. Document the project's relationship to Cambridge accurately.
- **Documentation.** Publish requirements, installation and signature checks, first use, storage paths, privacy, optional sync setup, troubleshooting, backup, restore, upgrade and rollback instructions. Include a changelog and a desktop, Android, schema and protocol compatibility table.
- **Automated GitHub releases.** Propose a GitHub Actions workflow for approved version tags. Test the tagged commit using synthetic fixtures, build platform packages, sign in a protected job and verify outputs. Produce SHA-256 checksums, notices, compatibility notes and a draft GitHub Release. Restrict publishing permissions to the release job. Require maintainer review before publication and leave failures unpublished.

**Acceptance:** rehearse a draft release from a clean checkout. Verify candidate files against checksums and signing identity, then follow the public instructions on clean devices and an upgrade fixture. Confirm data preservation, offline use, optional sync and recovery. Reject packages containing secrets, user data or DEV components. Obtain explicit approval before making any release public.

## Backup, migration and rollback runbook

These procedures apply to isolated fixtures during development. Any future real-data operation requires explicit authorization and a maintenance window.

### Establish recovery points

1. Pause sync and writes. Record application revision, schema version, environment, dataset and epoch. Export a full JSON backup from Settings. CSV omits files and cannot recover a complete workspace.
2. Make an independent consistent physical backup using SQLite's backup API under a write freeze. Include referenced attachment files and existing recovery archives. Never copy just a live SQLite main file while journals may be active.
3. Save a manifest of file SHA-256 values, per-table counts, UUID sets, canonical document hashes and relationships. Keep private snapshots outside Git with restricted access. Confirm sufficient free space for both backups and staging.
4. Verify each recovery path in an empty isolated destination. Run `PRAGMA integrity_check` (expect `ok`) and `PRAGMA foreign_key_check` (expect no rows). Verify attachment digests, embedded topic links, row order, marks, completion dates, drafts, thresholds, retakes and computed analytics against the manifest. Do not migrate if validation fails.

### Upgrade v1 to v2

- Open with foreign keys enabled. Check `PRAGMA user_version` and reject unknown newer versions. Perform schema creation, metadata backfill and version update in one transaction. Run foreign key and consistency checks before committing.
- Preserve domain documents and UUIDs. Do not reseed existing databases. Initialize dataset identity and epoch, revision 1 for every live record and a consistent parent-first baseline journal with a high-water cursor. Never fabricate historical deletions.
- Compare the manifest, integrity checks and representative grading and analytics after reopening. Re-run initialization to prove idempotence. Inject failures at each milestone and verify v1 remains usable on rollback.

### Restore and rollback

- Preserve legacy `cie-backup-v1` import. Validate format, record types, IDs, parent links, file sizes, signatures and hashes before activation. Preview changes and require explicit confirmation. Keep an automatic pre-restore backup. Stage files and database away from active data and switch only after complete verification.
- Future portable exports contain study data and included files. Laptop recovery includes journal and sync state. Android recovery includes pending operations, base versions, conflicts, interrupted transfer state and available files, with a list of undownloaded PDFs. Exclude reusable tokens, private signing keys and device credentials. Use bounded streaming archives for large datasets.
- On upgrade failure stop sync, preserve the failed database, files and newer edits separately, and open a verified pre-upgrade snapshot with the matching previous application version in isolated recovery storage. Verify before activation. Do not downgrade in place or discard edits made after backup.
- A full laptop restore or history rewind requires a fresh epoch before reconnecting. Revoke obsolete pairing credentials. A legacy server without epoch support must stay disconnected from sync. Phones detecting a mismatch freeze ordinary replay, preserve a recovery export and stage a fresh snapshot separately. Review unmatched work before accepting replacement. During the MVP block automatic populated-phone merges and leave divergent data recoverable for explicit reconciliation.

## Verification commands and release criteria

Run from the repository root using temporary databases. The frontend build runs TypeScript checking before Vite.

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/ruff check backend tests
npm test
npm run lint
npm run build
```

For the prototype use `npm run android:sync` to build and copy the Android-specific assets. Run the host and Android checks described in the [prototype guide](android-prototype.md).

Keep shared contract fixtures for validation, grading boundaries, missing or mismatched thresholds, topic aggregation, retakes, CSV, backup fidelity and corrupt input. Exercise transaction interruption, full-disk conditions and repeat delivery against isolated replicas. Report executed checks, skipped device tests and limitations separately. No production deployment until backup restore, rollback, migration equivalence, sync recovery, private access controls and device upgrades have all been demonstrated and approved.
