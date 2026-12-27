# Phase 6 · Standalone Android DEV tracker

Phase 6 and its marking correction passed verification. Pairing tests use a separate package and signing key. Keep this installed DEV workspace unchanged. See the [Phase 7 runbook](android-pairing.md).

Use branch `feature/android-offline-sync` and disposable synthetic records only. Leave production and the original DEV container and volume closed to these checks. No Compose project, proxy or laptop service is required. Physical checks passed on one phone.

## Build and host checks

Use the [existing project-local toolchain](android-prototype.md#project-local-setup-on-endeavouros). Keep the existing debug key private. From the repository root run the following in Bash.

```bash
test "$(git branch --show-current)" = feature/android-offline-sync || exit 1
source scripts/android-env.sh
npm test
npm run lint
npm run build
npm run android:sync
(cd android && ./gradlew --offline :probe:test :tracker:test :app:testDebugUnitTest :app:assembleDebug :app:lintDebug)
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/ruff check backend tests
apk=android/app/build/outputs/apk/debug/app-debug.apk
tools="$ANDROID_HOME/build-tools/35.0.0"
"$tools/apksigner" verify --print-certs "$apk"
"$tools/zipalign" -c -P 16 4 "$apk"
"$tools/aapt" dump badging "$apk" | head
sha256sum "$apk"
```

The npm Android asset command copies local Vite output into Capacitor. The JVM tracker tests write synthetic interoperability exports into the ignored tracker build directory. Running Python afterwards checks the Java exports against the desktop importer. For browser exercises use a new temporary workspace and an ephemeral loopback port as described in [laptop testing](laptop-journal.md#run-a-disposable-workspace). Avoid the existing Vite proxy.

## Install, use and stop

Check that the intended phone is authorized, that the installed application is the DEV package and that its signer matches the build. Use an in-place update only. A signature mismatch requires the original key. Never uninstall or clear storage to bypass it.

```bash
adb devices -l
adb -d install -r "$apk"
adb -d shell am start -W -n org.ciepapertracker.dev/.MainActivity
```

Use Settings to configure a subject, component, variant, topics and exam dates. In Papers add a paper, then start a marking session. Use Quick for totals, Detailed for scored rows and Partial for selected rows with overall totals. Leave unknown scores blank. Use **Save draft** and wait for **Saved on this device** before force-stopping. Backgrounding attempts a flush. Abrupt termination can lose uncommitted edits. Completed edits require explicit save.

Use Grade thresholds for manual entry or import exact matches locally. Missing or unverified sets and incompatible raw maxima yield N/A. Online lookup and PDF handling are unavailable on the phone. Existing desktop workflows remain available on desktop.

To stop and cold-start the DEV package after a confirmed save, run the following.

```bash
adb -d shell am force-stop org.ciepapertracker.dev
adb -d shell am start -W -n org.ciepapertracker.dev/.MainActivity
```

## Transfer and restore

Open **Settings → Backup & data transfer**. Choose local storage in Android's document picker. Exports are plaintext and can contain personal notes. Store them privately. Do not trust a partial file after an export error. Verify an independent full recovery export before updating the application. Automatic recovery points reside inside the application and are lost if its storage is erased.

| Choice | Behaviour |
| --- | --- |
| Record CSV | UTF-8 `table,id,record_json`. Merge in dependency order, skip identical rows, reject conflicts. Any local tombstone match blocks all rows and lists the affected logical CSV rows, types and UUIDs. No Android CSV recovery or remapping. |
| Threshold CSV | Exact syllabus, year, session, component and variant. Require source, provenance and true/false verification. Leave unavailable grades blank. Conflicting sets fail the entire import. |
| Portable study JSON | Desktop `cie-backup-v1` with all eight table collections and empty attachments and files. Replaces the workspace, preserves domain UUIDs and creates fresh unpaired history with pending records. PDF-bearing files are rejected. |
| Full Android recovery JSON | `cie-android-recovery-v3` includes working records, local revisions, tombstones, settings, the original baseline, remote versions, durable cursor, acknowledged bases, operation history, delivery state and conflict evidence. V1 and v2 remain importable. Credentials and activation are excluded. |

Threshold CSV header

```csv
syllabus,year,session,component,variant,source,provenance,verified,A,B,C,D,E
```

Choose the matching format, select the file, inspect the preview and explicitly confirm. A workspace change invalidates the preview. A JSON replacement first writes and verifies a private full recovery point. The new workspace activates in one transaction and reloads the UI. To undo replacement choose **Automatic pre-restore recovery**, review the timestamp and counts and confirm. That action also protects the outgoing workspace.

If validation, staging or backup fails, retain the original files, check free space and repeat the preview. If the app is interrupted, reopen and inspect the workspace before retrying. If initialization fails, preserve application storage and the matching APK. Do not downgrade the schema or reset the app.

## Storage and limits

The Java tracker module uses AndroidX bundled SQLite 2.6.2 and Gson 2.11.0. The Android schema starts at user version 1 independently of laptop versions. The app uses private no-backup storage for `tracker.sqlite3` and recovery points. The old diagnostic database is separate. Android backup and device transfer exclude tracker storage.

The native service serializes access. Domain writes, revision metadata, immutable pending operations and generation changes share one transaction. Every changed record gets an operation UUID. Paper cascades, a new component with its paper, and each CSV import share transaction IDs within their respective groups. Unpaired base revisions stay at zero. The five original seed subjects create no pending user operations.

A fresh activation UUID is assigned on every replacement, including a restore of an identical backup. SQLite checks this UUID inside each write transaction. React retires the old adapter, editors and timers and ignores late responses. Generation advances beyond both the prior and recovered values. Resume reloads a consistent snapshot even when events were missed.

CSV and portable JSON transfers are limited to 8 MiB per file. CSV parsing allows 50,000 logical rows including the header. Full recovery streams history and replays it against the recorded snapshot. Keep recovery JSON in its original order. The SHA-256 checksum detects corruption and provides no authentication. Only use trusted exports. Current snapshots and validation still require memory proportional to workspace size. Retained operations and private recovery points grow over time. No automatic pruning, pairing, network transport or delivery occurs.

## Physical verification checklist

Record the exact APK hash, signer, phone model, system and WebView versions. Leave unperformed items pending.

- [x] In-place upgrade, DEV badge, airplane mode with Wi-Fi off, cold launch, five subjects and all six sections.
- [x] Configure a synthetic subject, variant, topics and exam. Add, edit and filter papers. Check duplicate and linked-record rejection.
- [x] Exercise Quick, Detailed and Partial drafts, blank versus zero, notes, question order, duration, coverage, mode changes, completion, editing, topical practice and retakes.
- [x] Immediately force-stop after confirmed saves. Compare reopened records and pending history. Test Back, pause, resume, missed events and active editor preservation.
- [x] Check manual and imported thresholds, N/A cases, grade boundaries, dashboards, charts, topic statistics and mistake resolution.
- [x] Preview, cancel and confirm a cascade. Check dependency counts, remaining subjects and durable tombstones.
- [x] Export and merge CSV. Include valid rows alongside deleted IDs and verify the entire import fails with every deleted UUID listed.
- [x] Export both JSON formats. Check portable replacement, full recovery, automatic recovery, unchanged operation identities, rejected corrupt and PDF-bearing files, and persistence after restart.
- [x] Check drawer heading, artwork, backdrop and Back dismissal, stable scroll, numeric keyboard, charts and narrow layouts.


## Host verification · 2026-12-16

The Phase 6 candidate passed 38 Python tests, 20 Node tests and 19 JVM tests (17 tracker, 2 probe). The app unit-test target has no additional sources. Android lint reported 0 errors and 15 warnings. Ruff, ESLint, TypeScript, Vite, APK assembly, signature verification and 16 KiB alignment passed. The signer matched the earlier DEV APK. The package has no INTERNET permission.

The host tests include rollback at each cascade write, process interruption and restart, storage exhaustion, stale editor saves after identical restore, recovery replay, tampered staging and Java/Python CSV and JSON exchange. On a small synthetic fixture, 100 updates to a single draft yielded a 249,856-byte database and approximately 90 KB of recovery JSON. Larger attempts with many rows use more storage per operation.

Firefox exercised desktop workflows and restart against an isolated synthetic database. A simulated Android bridge exercised responsive layout and navigation. These checks do not establish physical WebView, native picker or lifecycle behaviour. See the separate device results below.

## Physical results · 2026-12-16

Motorola Edge 60 Fusion, API 37, WebView 159.0.8154.58, 433 CSS pixels wide. Updated org.ciepapertracker.dev from 0.3-dev to 0.6-dev (2) in place with matching certificate. Installed SHA-256 `1bf8fac601d27624c0d5d7f7d43a6f5fd56e757b1ba7e3c48d07de89d3ef3e02`. The probe file remained separate. The new database began with five subjects and generation zero.

Tests used synthetic records, ADB, physical WebView automation, native plugin calls for fixture setup and fault injection, and the system document picker. Confirmation callbacks were automated. Initial checks ran with Wi-Fi off and no app internet permission. A subsequent force-stop, cold launch, CSV merge, paper creation and editing, draft and lifecycle checks ran with airplane mode confirmed on and Wi-Fi off.

- Quick zero and Partial draft rows, notes and duration survived force-stop. Two completed full papers averaged 70%. The tagged question had 50% accuracy and two marks lost. Detailed topical practice stayed ungraded. Mistake resolution persisted. Manual entry changed N/A to A at 8/10. Threshold CSV changed 6/10 to C.
- Confirmed cancellation preserved three attempts. The reviewed cascade removed them together. A mixed import reported three deleted UUIDs and left generation 30 unchanged. A separate valid CSV added two records. Duplicate paper creation and linked component deletion were rejected.
- Portable restore, automatic pre-restore recovery and full Android recovery passed. After force-stop, a private database copy matched every exported table, revision, six tombstones and 34 pending operations. SQLite integrity and foreign-key checks passed. Malformed JSON and a nonempty file collection were rejected.
- Suppressing one WebView notification left the editor unchanged until resume. Resume surfaced the new revision while retaining 7 in the editor against 8 in storage. An independent stale save was blocked. Identical-backup delayed-save rejection was tested on the host.
- The numeric field opened the keyboard, the drawer heading remained visible, Back and backdrop closed it, and scrolling stayed stable. Dashboard and Analytics charts rendered without page overflow. Other devices and Android versions remain untested.

The DEV workspace, private recovery points and synthetic test files in Downloads were retained for review. Restore normal radio settings manually after testing.

### Android marking regression · 2026-12-16

Updated DEV APK SHA-256 `87ad5312dd8fe135185aba0117703d80d4b5e3dbf65f28203d5f15e7cb01d16c`, installed in place on the same phone. The adapter associates the submitted and canonical objects with the returned revision before publishing the saved record. It defers competing notifications until pending saves settle and requests a snapshot for generation gaps. The editor keeps its working copy and checks the acknowledged submission during the transition. Android save feedback uses a dedicated two-line region. The debounce remains 150 ms.

On the original APK a Quick sequence of 13 save calls produced 10 workspace reads, a false stale warning and up to 78 CSS pixels of vertical movement. Repeating the sequence on the updated phone in Quick and Detailed produced zero workspace reads per sequence, no false warning and stable input coordinates, scroll position, focus and keyboard viewport. The sequence included blank, zero, temporarily excessive marks, rapid edits and deletions. Android key events changed 60 to 40 by deleting and inserting before the final zero. A competing revision kept 40 in the editor, showed the warning and rejected an attempted overwrite of the stored 51. Adapter regressions cover both notification orders and an intervening newer generation.
