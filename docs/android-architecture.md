# Android architecture

The [approved Phase 8 plan](phase-8-plan.md) defines the single-phone manual sync design, including [native ownership and cancellation](phase-8-plan.md#native-ownership-timeouts-and-cancellation) and [laptop conflict review](phase-8-plan.md#conflict-review-and-safe-deletion).

The pairing test variant adds a separate native HTTPS worker, Keystore-wrapped credential and staging database. Pairing status bypasses tracker notifications. Only snapshot activation replaces the adapter. The regular DEV variant retains offline permissions. See the [Phase 7 runbook](android-pairing.md).

This is the approved target design. Phase 2 established the isolated laptop baseline. See the [Phase 3 prototype results](android-prototype.md) for the limited Android build. [Roadmap and recovery](android-roadmap.md) · [Sync protocol](sync-protocol.md)

## Product boundary

A single user can work on a laptop or phone independently for weeks without contact. The MVP includes offline record management, marking and analytics, secure manual pairing, two-way sync, manual and foreground automatic sync, preservation of competing edits, individually downloaded PDFs and tested recovery. Local saves must never depend on laptop availability. A laptop outage can delay convergence indefinitely.

Defer QR pairing, advanced field-level conflict editing, combining a populated phone with another dataset, more than one paired phone and WorkManager. Keep device IDs, versioned interfaces and a native sync entry point so these additions do not require replacing the local store.

## Current system

React 19, TypeScript, Vite 7, Tailwind, custom CSS, Recharts and Lucide provide six screens. The packaged desktop frontend is served by FastAPI under the same origin. A browser needs that local service, even when the laptop has no internet. Docker stores SQLite and PDF files under `/data`. Pydantic validates documents, Python manages imports and Cambridge lookup, and Poppler extracts threshold text.

### Phase 4 browser implementation

The desktop React root provides one stable set of services through `ServiceContext`. The Android build supplies no desktop services. Its existing native probe and empty snapshot are separate from the browser repository. An unavailable probe cannot fall back to a laptop request.

- `src/repository.ts` defines the platform contracts and the workspace observer. The observer subscribes before loading the initial snapshot. Saves publish the canonical returned document so routine draft autosaves need no second request. Deletes, uploads, applied imports and lookups returning stored thresholds request an authoritative snapshot. Preview requests and failed writes publish nothing.
- `src/http.ts` implements the browser services. It owns same-origin API paths, `X-Tracker: local`, optimistic `_previous` writes, confirmed deletion, reviewed paper revisions, attachment and export URLs, raw file uploads and lookup opt-in storage. Native browser download links preserve streaming and server-provided filenames.
- The observer ignores superseded reads and errors, repeats a pending read if a save intervenes, and unsubscribes on disposal. A save response that overlaps another published change triggers a fresh read to avoid overwriting newer data. A failed refresh leaves the current view available with a retry action. The marking form owns the active working copy, its original saved value and navigation guards.

Notifications apply within one browser instance. Other tabs still rely on the desktop API's existing stale-write protections. There is no persistent change log, native repository or sync engine in Phase 4.

### Phase 5 laptop storage

The [Phase 5 migration runner and laptop journal](laptop-journal.md) upgrade disposable v1 copies to v2. Existing DEV remains v1. The four side tables store dataset identity, current revisions and tombstones, immutable changes and receipts. The original eight tables and browser document types remain unchanged. Tables store a UUID text primary key and validated JSON `doc`. Stored generated parent columns reference JSON-linked parents. Expression indexes enforce case-insensitive uniqueness.

| Table | Parent | Additional uniqueness |
| --- | --- | --- |
| subjects | — | code |
| components | subject | subject, name, variant |
| topics | subject | subject, version, name |
| exams | subject | — |
| papers | component | component, year, session |
| attempts | paper | — |
| thresholds | paper | one per paper |
| attachments | paper | — |

Question rows, mistake categories, notes and resolved flags are embedded in attempts. Topic references inside rows require explicit same-subject validation and deletion checks. Attachments point to shared files by SHA-256 digest. Foreign keys are enabled. Current database contexts use `BEGIN IMMEDIATE` even for reads. Avoid holding write locks over network operations. The existing full-state read is a useful initial contract, but large histories should be measured before introducing pagination.

## Platform choice and decision gate

Package the existing Vite build as local Capacitor assets. Never configure the installed app to load a remote development URL. Keep FastAPI and SQLite on the laptop. The phone owns a separate durable native SQLite database. Only the phone initiates connections to the laptop.

A PWA offers high UI reuse but less control over storage and later scheduled work. React Native or Flutter would require replacing much of the DOM and CSS interface. An embedded Python server adds another runtime and lifecycle. A hosted coordinator would introduce an external dependency. Capacitor with native SQLite best fits this project.

**Gate before committing to a custom bridge.** Prototype a maintained compatible Capacitor SQLite integration and evaluate its native access path. Compare with a narrow Kotlin bridge over [AndroidX bundled SQLite](https://developer.android.com/jetpack/androidx/releases/sqlite) if needed. Use a disposable database inside the same repository's Android module. Require JSON functions, stored generated columns, expression indexes, foreign keys, atomic migrations, durable reopen, rollback and serialized access from a native test without a WebView. Test offline APK startup and process death. Prefer the simpler maintained option if it meets all criteria. Document the measured decision and any blockers before building the full repository. Production WorkManager scheduling is outside this gate.

## Shared application boundary

Phase 4 supplies the browser contracts above. The following table describes the full target, including deferred capabilities. Keep the current DB snapshot and entity shapes. Hide all HTTP paths, native calls and file pickers behind adapters.

| Contract | Operations |
| --- | --- |
| TrackerRepository | loadState, saveRecord with previous value, deleteRecord with expected version, previewPaperDeletion, deletePaper with reviewed revision, subscribe to committed changes |
| File and transfer services | list, add, download, open, remove offline copy, export, preview import and apply reviewed import |
| Threshold service | read cached data, enter or import locally, request lookup when available |
| SyncService | pair, getStatus, syncNow, listConflicts, resolveConflict, subscribe to status |

The tracker in `createHttpServices()` retains the existing browser API. A future Android repository will call typed native operations. Do not expose arbitrary SQL, arbitrary file paths or arbitrary credential-bearing HTTP requests to the WebView. Keep sync metadata out of Pydantic domain documents. Protect generic deletes against stale state as part of later sync work.

Reuse Overview, UI controls, SVG art, types, grading, topic aggregation, statistics and chart calculations. Adapt Mark, Papers, PaperDeletion, Catalog, ThresholdLookup and routing to these interfaces. Share validation fixtures between TypeScript, Android and Pydantic. The laptop validates every incoming mutation. Keep grading formulas in TypeScript. Preserve blank versus zero, partial coverage, drafts, retakes, local dates, verified exact variant and raw maximum checks, topical practice rules and N/A for missing thresholds.

### Phase 6 Android local saves and React refresh

The [standalone Android repository](android-standalone.md) implements the shared tracker contract through a typed Capacitor plugin and the JVM-testable Java tracker module. Android supplies optional local file and compound save capabilities. Desktop retains the HTTP adapter. The Phase 3 diagnostic panel has been retired. The Android app has no network permission.

The pending outbox is the local operation history. Record revisions and tombstones reside in sync_records. Unpaired base revisions remain zero. A separate activation UUID fences writes across restore, even when record IDs, generations and documents would otherwise match. A workspace replacement retires the adapter and reloads the application. Phase 6 supports local saves and resume refresh. Remote acknowledgement, background work and PDF features below remain future design requirements.

- Commit each local mutation and its outbox change together. Show “Saved on this device” only after commit. Report remote acknowledgement separately. Preserve failed edits for retry.
- Keep draft saves prompt. Flush pending edits on navigation and pause where possible. The current browser debounce of 450 ms and unload handler alone cannot protect against Android process death. Test killing the app immediately after a confirmed save.
- Maintain a durable local generation counter incremented in each UI-visible transaction, including sync, conflict resolution, restore and cache changes. Emit a native notification after commit with generation and affected record IDs. Subscribe before loading. Read generation and snapshot consistently, discard stale asynchronous results and repeat if a newer generation arrived.
- On start and resume compare generation even if no notification arrived. Reload after dataset replacement and after later background work. Refresh inactive views and analytics. Preserve the active editor's working copy and original base if its record changed underneath it. Show a review prompt before replacing, deleting or re-saving it.
- Keep preferences, cache status and credentials device-local. Disable automatic platform backup of device identity, secrets and private tracker storage in favor of reviewed recovery exports.

## Offline files and lookup

Automatically sync attachment metadata only. Show availability, download progress, retry, unavailable, pending upload and verified offline states for question papers, mark schemes and completed work.

1. On explicit selection, stream to a temporary app-private file. Enforce the existing 20 MiB limit, PDF signature, length and SHA-256. Retry interrupted downloads safely from scratch. Never expose a partial file as available.
2. Atomically rename to durable app-private files storage keyed by digest. Commit cache state and reconcile orphan or missing files on startup. Open through a temporary read-only content URI with a compatible viewer. Explain when no viewer is installed.
3. Report storage use. Removing an offline copy affects only this device. Reclaim shared bytes after the last local reference disappears. Protect pending uploads and conflict evidence. Deleting tracker metadata is a separate confirmed operation.
4. For local additions preserve the original until the laptop acknowledges both bytes and metadata. See the [transfer protocol](sync-protocol.md).

Manual thresholds, local imports, cached verified thresholds and all calculations work offline. Keep official lookup and PDF parsing on the laptop, with explicit unavailable and manual-review states. Uncached retrieval needs laptop internet access. Do not overwrite an existing manual set. Preserve the opt-in preference per device.

## Mobile experience and isolation

Keep the existing midnight cards, restrained accents, typography, moon, stars and sleeping cat from both references. Use bundled or system assets. Retain all six sections with compact primary navigation and a More menu. Stack charts, adapt filters and marking rows, provide numeric keyboards and reachable completion actions. Handle safe areas, Android Back, reduced motion and keyboard resizing. Show last successful sync, pending count, conflicts, offline status and Sync now.

Use a distinct development application ID ending in `.dev`, distinct signing identity, DEV launcher name and persistent visible DEV badge. Separate private storage, Keystore aliases and pairing credentials. Restrict development builds to approved private development endpoints. Both peers must reject a mismatched environment before any record exchange. Bind credentials to the environment and dataset. Never import production credentials into development.

## EndeavourOS prerequisites for later phases

The [Capacitor 8 baseline](https://capacitorjs.com/docs/updating/8-0) uses Node 22+ (use a compatible LTS, at least 22.18 for this project's test command), npm, Android Studio Otter 2025.2.1 or newer, SDK platform 36, min SDK 24 and target SDK 36. Plan for JDK 21, SDK command-line tools, build tools, platform tools including ADB, the generated Gradle wrapper and compatible Kotlin tooling. Check actual device API and WebView support in the prototype.

Use SDK Manager for SDK packages. For USB testing check [Linux device permissions and udev rules](https://developer.android.com/studio/run/device) on EndeavourOS. Emulator testing optionally requires KVM and an Android system image. Lock Capacitor core, CLI and Android to compatible releases, pin the selected SQLite integration and retain the Gradle wrapper. Keep signing material outside Git. No Android dependencies are required for Phase 2.

Later, [WorkManager](https://developer.android.com/develop/background-work/background-tasks/persistent/getting-started/define-work) can call the same native engine with unique network-constrained work and a periodic fallback around 30 minutes. The periodic minimum is 15 minutes and Android can delay execution. No promise of immediate background delivery, especially after force-stop. The MVP uses foreground triggers and manual retries only.
