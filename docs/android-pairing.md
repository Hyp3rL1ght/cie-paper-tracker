# Phase 7 · Secure device pairing and initial bootstrap

The isolated test build supports one laptop and one phone. Phase 7 stops at the initial snapshot. Subsequent changes stay on their originating device. There is no incremental delivery, PDF download, automatic connection or background worker.

**Phase 7 release verification passed with two deferred physical checks.** The dedicated 8443 route was authorised and exercised in December. Leave production, existing Serve routes, both Compose projects, the original DEV database and the installed Phase 6 application untouched.

## Build and check

Use the [project-local Android toolchain](android-prototype.md) and the existing project virtual environment. Run from the checkout root. Keep the test key and password together in restricted ignored storage. Create them only on first setup. Losing them prevents an in-place update of the test package.

```bash
test "$(git branch --show-current)" = feature/android-offline-sync || exit 1
source scripts/android-env.sh
umask 077
mkdir -p tmp/phase7
if test ! -e tmp/phase7/test.p12 && test ! -e tmp/phase7/test.pass; then
  openssl rand -hex 32 >tmp/phase7/test.pass
  keytool -genkeypair -keystore tmp/phase7/test.p12 -storepass:file tmp/phase7/test.pass \
    -alias pairing -keyalg RSA -keysize 3072 -validity 3650 -dname CN=PairingTest
fi
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/ruff check backend tests
npm test
npm run lint
npm run build
npm run android:sync
(cd android && ./gradlew --offline :probe:test :tracker:test :app:testDebugUnitTest \
 :app:testPairingUnitTest :app:assembleDebug :app:assemblePairing :app:lintDebug :app:lintPairing)
.venv/bin/python tests/pairing_tls.py
apk=android/app/build/outputs/apk/pairing/app-pairing.apk
tools="$ANDROID_HOME/build-tools/35.0.0"
"$tools/apksigner" verify --print-certs "$apk"
"$tools/zipalign" -c -P 16 4 "$apk"
"$tools/aapt" dump badging "$apk" | head
sha256sum "$apk"
```

The default pairing APK disables transport. It uses package `org.ciepapertracker.pairingtest.dev` and label **CIE Tracker PAIRING DEV**. Only this variant includes the native pairing plugin and INTERNET permission. The Phase 6 DEV package must never be used as a pairing test target.

## Disposable laptop startup and shutdown

Use a new workspace for each independent test. Check both proposed loopback ports are unused. These commands configure only the test processes. Use the synthetic hostname for local UI tests. After separate network approval, provision the reviewed host and port in place of the synthetic value and rebuild the pairing variant with the same environment as both processes. The deployment identifier is a public namespace. The pairing secret is issued separately by the local laptop.

```bash
umask 077
unset TRACKER_TAILSCALE_HOST TRACKER_TAILSCALE_ORIGIN
export TRACKER_DATA="$(mktemp -d "$PWD/tmp/phase7/work.XXXXXXXX")"
export PAIR_HOST=fixture.synthetic.ts.net:8443
export PAIR_DEPLOYMENT="$(openssl rand -hex 16)"
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 18444 --no-proxy-headers --no-access-log &
desktop=$!
# Wait for the local application to finish initialization before starting the second listener.
.venv/bin/python -m uvicorn backend.pairing:remote --host 127.0.0.1 --port 18443 --no-proxy-headers --no-access-log &
pairing=$!
```

Open [laptop Settings](http://127.0.0.1:18444/?pairing#settings). Use one worker per listener. The pairing process permits only POST pair, GET status and GET snapshot with the exact configured Host. The desktop service checks loopback peer, host, origin and tracker header. Never proxy the desktop listener.

To stop, verify the saved process IDs still belong to these two test processes and run `kill "$pairing" "$desktop"` in their original shell. Retain the disposable directory and deployment ID for restarts. Before updates capture a verified physical recovery point using the [laptop procedure](laptop-journal.md), substituting the Phase 7 disposable path. Stop both processes, rebuild, restart with the same configuration and check identities. A physical history rewind requires a new epoch and credential revocation before any reconnection. Keep rehearsals offline.

## Private route approval checklist

1. Record the existing Serve JSON, listeners, tailnet device identities and effective policy privately. Recheck ownership immediately before changes. Never expose the test listener through Funnel.
2. Review all grants and legacy ACLs covering TCP 8443, including wildcards, port ranges, groups, shared devices, same-owner access and both address families. Test acceptance for the exact phone and denial for every other source class, including another same-owner device. A broad existing allow cannot be cancelled by a narrower grant.
3. Stop if any access is ambiguous or if protecting this port requires changing existing service access. Obtain independent approval of the exact policy diff and route before activation.
4. The proposed listener command is `tailscale serve --bg --https=8443 http://127.0.0.1:18443`. Verify the forwarded Host includes the approved port. Check TLS, authorization, desktop route rejection, an actual denied device and preservation of existing routes. Stop immediately if any check fails.
5. For rollback remove only the new listener with `tailscale serve --https=8443 off`. Reverse only the approved Phase 7 policy addition after checking for concurrent edits. Compare the resulting Serve configuration and effective access with the saved baseline. Verify 8443 is closed and pre-existing services are intact. Never reset Serve globally.

## Pair and recover

Generate a five-minute laptop code and enter its eight characters in the test application's native dialog. The display groups the characters in two sets of four with an optional hyphen. Entry ignores case and accepts O for 0 and I or L for 1. Use a pairing APK built from the same revision as the laptop server for new enrollment. Generate a fresh code after updating.

Refresh registration on the laptop. Compare the separate eight-digit identifier, device UUID and dataset on both screens. Reject any mismatch. Approve on the laptop first and then Android. Replacement invalidates the old registration upon successful confirmation. If a response is lost, inspect and revoke the orphan registration before enrolling again.

Each code has 40 bits of entropy from eight independent, uniformly generated Base32 characters. Five failed guesses disable the code, giving a random online guess at most a 5 in 2⁴⁰ chance per issuance. The private listener also limits pairing POSTs to 20 per minute. A successful guess can claim the pending request. Issuing credentials still requires both confirmations. Generate a new code if an unexpected candidate claims the request. The laptop stores a salted scrypt verifier and clears it when claimed or locked out. The confirmation handle and bearer credential still use 32 random bytes each.

Use **Preview initial snapshot** on an untouched seeded test installation and inspect the counts. Explicit activation saves a verified private recovery point, replaces the workspace in one transaction and reloads the adapter. Interrupted downloads restart from the beginning. A changed local workspace blocks activation. An unpaired populated phone can export recovery data and continue offline. No automatic merge or reset is available.

**Check connection** is manual. Unpairing deletes local credential access. Revoke separately on the laptop, including after offline unpairing. Revocation cannot erase downloaded study data. Reauthenticate using a fresh code and both confirmations for the original dataset and epoch. Reauthentication keeps the baseline, local changes and cursor. A changed epoch requires recovery review.

Full Android recovery v2 includes the baseline, local history and dataset provenance. It preserves attachment metadata without PDF bytes. Phase 6 recovery v1 remains supported. Portable study JSON and record CSV omit attachment references and history. Full recovery restores disconnected. Credentials, Keystore material and installation identity stay outside exports. Store plaintext exports privately. Restore through Settings with preview, confirmation and automatic pre-restore recovery.

Snapshot data is capped at 64 MiB of encoded records and 1,024 pages. Both peers buffer snapshot content. Android also validates in private SQLite staging. Memory and free space can limit practical capacity. A failed activation must leave the previous workspace intact. Verify recovery before retrying.

## Verification log · 2026-12-17

Host checks passed on disposable data. Python ran 46 tests, Node ran 25 and the JVM ran 20 tracker and 2 probe tests. App variant unit test tasks had no separate sources. The Java HTTPS harness checked trusted TLS, an unknown CA, hostname mismatch and redirects against temporary loopback certificates. This exercised desktop Java TLS. Android network and Keystore behaviour require device checks.

Ruff, ESLint, TypeScript, desktop and Android Vite builds, both APK builds, signature checks and 16 KiB alignment passed. Android lint reported zero errors, 14 debug warnings and 11 pairing warnings. The default disconnected pairing build SHA-256 was `27e85b2c93a79504671d123eeec995498beea3d54d26e3304bbb04ccca06da8a`. Record the provisioned build hash separately.

### Physical evidence and restart point

The earlier phone test reached the private listener over both address families. Unauthenticated status returned 401. The desktop API, pairing administration and root returned 404. The effective laptop filter permitted TCP 8443 only from the two phone addresses. USB installation and cold launch of the separate pairing APK passed. Its provisioned SHA-256 was `e6f4b479d4b7152503e21afaae23165788aa6b07a3916c1b51d1684e6209f94c`. These checks precede app enrolment and Android Keystore verification.

The 24 December review found only the original 443 Serve listener active. The two Phase 7 processes were stopped. The existing fixture contained zero registrations and zero challenges. The absence of 8443 does not establish that rollback was rehearsed. For this physical acceptance run reuse the directory recorded in `tmp/phase7/current-physical`, its existing deployment identifier and the provisioned APK. The expected preview is 15 live records, one deletion and one attachment reference.

### Physical checkpoint at shutdown

- Passed on the test phone: enrolment and authenticated connection, matching-ID approvals, independent cancellation on both sides, expiry and replay rejection, cold-start credential persistence, revocation, offline unpairing and same-device replacement. Phone cancellation required clearing the pending request on the laptop.
- Initial activation matched all eight fixture tables: 15 live records, one revision-2 tombstone, one attachment reference, zero PDF bytes, cursor 17 and zero pending operations. The five-record automatic recovery point was readable.
- Offline cold start, paper creation/deletion, Quick and Partial grading, Detailed draft autosave and rapid numeric edits passed. CSV round trip skipped 14 existing records. Threshold import added one and skipped it on repeat. Portable and full exports, recovery previews and full restore passed. Restart and reauthentication preserved pending identities and order. Full restore preserved 17 live records, two tombstones, seven pending operations and cursor 17. Populated standalone history blocked enrolment.
- Restored the five seed records, enrolled again and authenticated. After a one-shot interruption the phone offered a preview. After cancellation the phone exported `Downloads/phase7-interrupted.json`. In the sustained test the server logged two truncated authenticated responses. The phone displayed an error and withheld activation. The normal server was restored.
- 25 December, before retrying or editing, exported `Downloads/phase7-after-interruption.json` from PAIRING DEV. USB comparison verified both SHA-256 checksums and identical full recovery contents, including all five seed subject IDs, empty operations and no baseline. Keep both files.
- After the operator confirmed the saved filter and Serve checks, live Serve matched the saved configuration plus only the approved 8443 route. The existing registration authenticated. The clean retry preview showed 15 records including one draft, one attachment reference, one deletion and no PDF files. Left unactivated. No second peer was available for a live denial test.
- Read-only Android package checks found separate app IDs, matching installed APK hashes for Phase 6 DEV and PAIRING DEV, and INTERNET permission only on PAIRING DEV. No Phase 6 data was accessed.
- After preview, opening Subjects closed the pairing panel. Saved the synthetic name `Mathematics P7Test` for 9709. Returning to Device pairing showed Check connection and Unpair locally. Neither preview nor activation was offered. This covers the normal UI path. No active preview survived navigation to submit a stale activation.
- With one pending operation and no baseline, a temporary loopback responder changed only the epoch in the authenticated status result after normal authentication. The phone reported a workspace or device mismatch. Both full recovery checksums verified and `Downloads/phase7-before-epoch.json` and `Downloads/phase7-after-epoch.json` matched byte for byte. They retain the edit and the pending operation. The normal server authenticated again after the responder stopped. This test covers a registered pre-bootstrap phone. It did not exercise a changed epoch against an installed baseline.
- **Pre-release checkpoint:** PAIRING DEV was registered with the synthetic edit, one pending operation and no baseline. The final release check below used a verified seed recovery for enrolment and restored the edited workspace afterward.
- Concurrent stale activation passed on the JVM with two connections to a disposable SQLite workspace. A save overlapped an activation request carrying the reviewed state. Activation was rejected and the edit, pending operation, original activation and empty baseline survived reopening the database.
- Stale-editor submission passed on the JVM with two connections. An editor submitted a different edit using a captured document and revision after the other connection saved. The native tracker rejected it and the full recovery state remained identical to the state after the first save. The existing adapter test verifies that refreshing the view retains the original editor revision for submission.
- Distinct-device replacement passed via the ASGI API with two device UUIDs. The old credential worked through laptop approval, then stopped working after confirmation. The new credential authenticated as the new UUID with a new registration. Physical replacement is deferred. Two installations have yet to verify the transition through Android Keystore and native confirmation on separate devices.
- Live Tailscale denial is deferred because a second peer is unavailable. The saved filter comparison confirms the configured rule. Live enforcement from a second peer remains unverified.
- Targeted automated checks cover the eight-character code, rejection of legacy codes, expiry, lockout, request limits, replay, dual approval, replacement and revocation. The earlier phone evidence used the previous code format. Physical distinct-device replacement and live peer denial remain deferred limitations.

### Release verification

- The final regression run passed 47 Python tests, three Node test files, 22 tracker JVM tests, two probe JVM tests and the TLS harness. Ruff, ESLint, TypeScript, both Vite builds, both APK builds, pairing APK signature verification and 16 KiB alignment passed. Android lint reported zero errors with 13 debug warnings and 11 pairing warnings.
- Provisioned APK SHA-256 `928399770b59af2246137fa79321e319c1de94b45efa1eac0aaf40223359f612`. The signer matched the previous PAIRING DEV APK. Installed in place via USB on the pairing-test package. Entered a lowercase, hyphenated eight-character code, matched the identifier, dataset and device with the laptop, then confirmed on both sides. The phone verified the authenticated connection.
- The original DEV APK, private data files and saved recovery exports matched their pre-release checksums. Both disposable listeners stopped. The full Serve configuration matched the saved baseline after removing port 8443.
- The PAIRING DEV workspace was restored from its pre-test export. A fresh full export passed checksum verification and matched the saved tables, records, pending operation and other workspace fields. Restore advanced the generation and left the workspace disconnected. The phone retains the pre-test and post-restore exports and the automatic recovery points.
- Physical distinct-device replacement and live denial from another Tailscale peer remain deferred.

### Shutdown and exact restart

25 December shutdown verified after the operator removed 8443. The complete live Serve configuration matched `tmp/phase7/serve-before.json`, including the original 443 listener. Both disposable Uvicorn processes stopped and loopback ports 18443 and 18444 refused connections. The final installed Phase 6 DEV APK hash still matched the saved Phase 6 hash and its package had no INTERNET permission.

Keep the phone installation, Downloads exports, fixture, deployment file, APK and test keys. Only restart when an outstanding test needs this route. From the checkout root:

1. Preserve the Downloads exports and the current edited workspace. Review the release checkpoint before any further pairing or recovery changes.
2. Restart only the existing fixture in a dedicated shell. Keep this shell open.

```bash
set -eu
test "$(git branch --show-current)" = feature/android-offline-sync
unset TRACKER_TAILSCALE_HOST TRACKER_TAILSCALE_ORIGIN
export TRACKER_DATA="$(cat tmp/phase7/current-physical)"
test -f "$TRACKER_DATA/tracker.sqlite3"
: "${PAIR_HOST:?Set PAIR_HOST to the approved phone-facing hostname with port 8443}"
export PAIR_HOST
export PAIR_DEPLOYMENT="$(cat "$TRACKER_DATA/deployment")"
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 18444 --no-proxy-headers --no-access-log &
desktop=$!
trap 'kill "$desktop" 2>/dev/null || true' EXIT
for attempt in {1..50}; do curl -fsS -o /dev/null http://127.0.0.1:18444/ && break; sleep .2; done
curl -fsS -o /dev/null http://127.0.0.1:18444/
.venv/bin/python -m uvicorn backend.pairing:remote --host 127.0.0.1 --port 18443 --no-proxy-headers --no-access-log
```

3. From a second shell verify the saved 443 baseline and the live effective filter before enabling the approved route. Stop on any difference and review it. Run in the checkout root.

```bash
set -euo pipefail
tailscale serve status --json | python3 -c 'import sys,json; assert json.load(sys.stdin)==json.load(open("tmp/phase7/serve-before.json"))'
sudo tailscale debug netmap | python3 -c 'import sys,json; f=json.load(open("tmp/phase7/effective-filter.json")); assert f and json.load(sys.stdin)["PacketFilter"]==f'
sudo tailscale serve --bg --https=8443 http://127.0.0.1:18443
tailscale serve status
```

4. Reconnect Tailscale on the test phone only when needed for an outstanding check. The clean retry and epoch refusal passed. Expect no bootstrap controls on this edited workspace. No fault injector needs to be restarted.
