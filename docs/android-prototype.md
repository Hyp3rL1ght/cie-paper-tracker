# Phase 3 · CIE Tracker DEV

This is a feasibility build for one Android phone. The read-only Dashboard, Topics
and Analytics screens use bundled React assets and an empty workspace. Only the
native storage diagnostic writes data. It cannot pair, sync, import or edit papers.
Neither Compose project needs to be running. Never use production data for this test.

## Project-local setup on EndeavourOS

Use Bash in the checkout root on `feature/android-offline-sync`. All SDK paths below
are inside ignored `.android-tools/`. The environment lasts for the current shell.
Keep the debug signing key private and retain it to allow upgrades.

| Component | Prototype choice |
| --- | --- |
| Node and npm | Node 22.18+ and npm with the repository lockfile |
| Capacitor | CLI, core and Android 8.7.1 |
| Java | Temurin JDK 21 at `.android-tools/jdk` |
| Android SDK | Command-line tools 19.0 at `.android-tools/sdk/cmdline-tools/19.0`, platform 36, Build Tools 35.0.0 and platform-tools |
| Build | Gradle wrapper 8.14.3, Android Gradle plugin 8.13.0 |
| Native database | AndroidX SQLite bundled 2.6.2, Android and JVM variants |
| Phone | Android 7 (API 24) minimum, target API 36, current Android System WebView |

On a fresh checkout first extract a verified [Temurin 21 JDK](https://adoptium.net/temurin/releases/?version=21)
and Google's [command-line tools](https://developer.android.com/studio#command-tools)
into those directories. The script expects `bin/java` and `bin/sdkmanager` beneath
the respective roots. Version 19.0 supports interactive license review. Follow the
[SDK Manager documentation](https://developer.android.com/tools/sdkmanager) and
review the required license personally. Do not automate acceptance.

```bash
source scripts/android-env.sh
java -version
sdkmanager --sdk_root="$ANDROID_HOME" --licenses
sdkmanager --sdk_root="$ANDROID_HOME" "platforms;android-36" "build-tools;35.0.0" "platform-tools"
npm ci --no-audit
```

Skip installation on an already provisioned checkout. No Android Studio, emulator,
global Gradle or system package change is needed. The first build needs network
access to download dependencies. See the [Capacitor 8 guide](https://capacitorjs.com/docs/updating/8-0)
and [AGP 8.13 compatibility table](https://developer.android.com/build/releases/agp-8-13-0-release-notes).

## Build and verify

```bash
source scripts/android-env.sh
npm run android:debug
(cd android && ./gradlew :probe:test :app:lintDebug)
apk=android/app/build/outputs/apk/debug/app-debug.apk
"$ANDROID_HOME/build-tools/35.0.0/apksigner" verify "$apk"
"$ANDROID_HOME/build-tools/35.0.0/aapt" dump badging "$apk" | head
sha256sum "$apk"
```

`android:debug` builds in Vite's android mode to `dist-android/`, copies assets
with Capacitor and invokes the wrapper. `android:sync` only refreshes build assets
and native configuration. The ordinary desktop build still uses `dist/`.

## Physical-device check

1. Enable developer options and USB debugging on the test phone. Connect with a
   data cable, unlock it and confirm the computer's debugging prompt. Follow
   [Android's USB setup guidance](https://developer.android.com/studio/run/device)
   if Linux reports missing permissions. Do not run ADB as root.
2. Run the commands below. If more than one device appears, use `adb -s SERIAL`
   for that phone instead of `adb -d`. Stop on an unexpected app ID or signing
   conflict. Do not uninstall an existing app to work around a failed update.

```bash
source scripts/android-env.sh
mkdir -p .android-tools/adb-home
HOME="$PWD/.android-tools/adb-home" adb start-server
adb devices
adb -d install -r android/app/build/outputs/apk/debug/app-debug.apk
adb -d shell am start -W -n org.ciepapertracker.dev/.MainActivity
```

3. Confirm the launcher name **CIE Tracker DEV**, the visible **DEV** badge and
   the successful SQLite check on the dashboard. Record the store marker and
   check counter. Navigate to Topics and Analytics.
4. For a manual airplane-mode test, disconnect Wi-Fi and mobile data on the
   phone yourself. Force-stop only the DEV app, reopen it and compare the
   results. The marker must stay the same and the counter must increase. Do not
   clear storage between launches. Restore your network settings after the test.

```bash
adb -d shell am force-stop org.ciepapertracker.dev
adb -d shell am start -W -n org.ciepapertracker.dev/.MainActivity
```

The counter counts completed checks, including successful retries or WebView
recreation. It is not a count of study attempts. Disable USB debugging when done.
An optional Android instrumentation test uses a temporary cache file and starts
no Activity. It requires permission for a separate test APK. Run it only on an
isolated test device, as Gradle's connected-test lifecycle can remove test apps.

## Storage decision gate

The Capacitor 8-compatible community SQLite plugin 8.1.1 declares SQLCipher
4.17.0 and AndroidX SQLite 2.4.0. It does not use the requested AndroidX bundled
driver. This comparison is based on the published Android build configuration.
The prototype uses the template's Java language to avoid adding a Kotlin compiler
plugin. Android and desktop tests share the exact same native probe source.

The bridge exposes just `StorageProbe.check()` with no path or SQL arguments.
The fixed file `phase3-probe.sqlite3` is in the DEV application's private
no-backup directory. A separate host test uses a temporary file. The probe checks
JSON creation and extraction, a stored generated parent, enforced foreign keys,
case-insensitive expression uniqueness, transactional initialization, commit,
data and schema rollback, integrity and reopen. Host tests also cover concurrent
callers and separate JVM processes. The Android test exercises the bundled
Android binary independently of React. The host tests alone cannot establish
Android ABI, WebView or process-restart compatibility.

### Physical feasibility results

The owner approved Phase 3 after all eight manual tests passed on the physical phone.

The debug build installed on a Motorola Edge 60 Fusion (API 37, ARM64, WebView
159). The APK signature and 16 KiB ZIP alignment verified. The package has no
`INTERNET` permission or remote server URL. On launch it showed the DEV badge
and SQLite 3.50.1 success. Force-stopping just the DEV package and cold-starting
it in a different process preserved the marker and increased the count from 1 to
2. This verifies offline startup by denying network capability at the app level.
Phone radio settings were unchanged. Other Android versions and ABIs remain untested.

Both JVM tests passed. The on-device `NativeStorageTest` also passed without
starting an Activity or WebView. It confirmed the network permission was denied,
used a separate disposable cache database, reopened it and verified deletion.
The test package required an explicit AndroidX Test Runner 1.7.0 dependency.
After the run, the helper was removed and the installed DEV package was verified.

The debug build's Android lint report had zero errors and
16 warnings about dependency updates, Android backup configuration and resources.
The prebuilt SQLite JNI library was packaged without stripping. The probe database
already uses no-backup storage. Review Android 12+ extraction rules before storing
study records or credentials.

**Recommendation:** retain Capacitor and the narrow AndroidX driver approach.
The diagnostic schema is disposable and must never be migrated into a tracker
database. Full repository interfaces, study CRUD, migrations, pairing and
background work remain future phases.

## Phase 4 physical regression · 2026-12-16

The browser refactor was verified on the Motorola Edge 60 Fusion, API 37,
WebView 159.0.8154.58. The installed APK matched the local debug build
with SHA-256 `90c3750d415e3cc873c8748d76189638cea99d5ab0bc945e041504458b0a6c64`.

| Check | Result | Evidence |
| --- | --- | --- |
| P4-01 | Pass | Matching DEV application ID and signing certificate. In-place install succeeded without clearing storage. |
| P4-02 | Pass | Cold launch succeeded with no network capability. Phone radio settings were unchanged. |
| P4-03 | Pass | CIE Tracker DEV package label and visible DEV badge. |
| P4-04 | Pass | Native SQLite 3.50.1 diagnostic passed. |
| P4-05 | Pass | Same store marker before and after the upgrade. Observed check 9 before and 11 after. |
| P4-06 | Pass | Navigated from Dashboard to Topics, Analytics and back to Dashboard. |
| P4-07 | Passed on retest | The initial review missed the sticky header clipping the drawer heading. The replacement build passed the physical checks below. |
| P4-08 | Pass | Force-stopped DEV and cold-launched in a new process. Same store marker, check 12. |
| P4-09 | Pass | Read-only notice and three navigation entries. No study editing, import or sync controls. |
| P4-10 | Pass | APK manifest and installed package permission list both exclude INTERNET. |

The host probe tests passed. Android lint reported zero errors and the same
16 warnings as Phase 3. Phase 4 used the installed app for device verification.
The separate Phase 3 instrumentation helper was not reinstalled.

### Phase 4 drawer correction

The replacement DEV APK has SHA-256
`7f3f2ef3fd16a1defd7338e671232bbcc2e7df234a158aad97dcf1c34e9c07a6`.
Firefox checks of the bundled Android frontend with a simulated Capacitor
bridge passed at widths of 360, 390, 412 and 760 CSS pixels and on resize
to 1440 pixels.

The replacement was installed in place on the Motorola Edge 60 Fusion. The
installed APK matched the hash above and retained the SQLite marker at check
13. With Dashboard scrolled, screenshots confirmed that the entire heading
was visible and the top bar was hidden. A backdrop tap and Android Back
(`KEYCODE_BACK`) each closed the drawer and restored the header and content
at their original scrolled positions. Selecting Topics and returning to
Dashboard restored the normal top-of-page layout.

Install the replacement over DEV using the in-place update command above.
Scroll down on Dashboard and open the menu. Confirm that the full CIE Tracker
heading appears above the cat artwork and the top bar disappears. Tap the
backdrop at the top right. Confirm that the header returns without shifting
the page. Reopen the drawer and use Android Back. The drawer should close
on the same screen at the same scroll position. Reopen and select Topics
to check normal navigation.

## Android lint review

Phase 3 recorded **0 errors and 16 warnings**. After loading the local environment,
run `npm run android:sync` and `(cd android && ./gradlew :app:lintDebug)`.
Compare `android/app/build/reports/lint-results-debug.txt` locally. The versions
below are suggestions from this report. Resource paths are relative to
`android/app/src/main/res/`.

| # | Lint ID | Finding and follow-up |
| --- | --- | --- |
| 1 | AndroidGradlePluginVersion | Gradle wrapper 8.14.3. Test 8.14.9 with Capacitor and AGP before updating the URL and checksum. |
| 2 | GradleDependency | AppCompat 1.7.1. Test 1.8.0 before updating the shared version in `android/variables.gradle`. |
| 3 | DataExtractionRules | The manifest relies on `allowBackup=false`. Before storing study data or credentials, define and test Android 12+ cloud backup and device transfer exclusions. |
| 4 | ObsoleteSdkInt | `drawable-v24/` matches the minimum SDK. Check for conflicts before moving retained files to `drawable/`. |
| 5 | UnusedResources | `layout/activity_main.xml`. Confirm the bridge supplies its own layout before removal. |
| 6 | UnusedResources | `xml/config.xml`. Check runtime Cordova lookups and Capacitor regeneration before changing this generated resource. |
| 7 | UnusedResources | `drawable/ic_launcher_background.xml`. Check the adaptive icon's color reference before removing the unused drawable. |
| 8 | UnusedResources | `drawable-v24/ic_launcher_foreground.xml`. Check the mipmap foreground and legacy launchers before removal. |
| 9 | UnusedResources | `values/strings.xml` → `package_name`. Check plugin lookups before removal. |
| 10 | UnusedResources | `values/strings.xml` → `custom_url_scheme`. Review alongside any planned deep links. |
| 11 | UnusedResources | `values/styles.xml` → `AppTheme.NoActionBar`. Check the Capacitor activity's theme selection and test cold launch before removal. |
| 12 | MonochromeLauncherIcon | `mipmap-anydpi-v26/ic_launcher.xml` lacks a monochrome layer. Add and test a themed icon. |
| 13 | MonochromeLauncherIcon | `mipmap-anydpi-v26/ic_launcher_round.xml` needs the same check on round launchers. |
| 14 | IconDipSize | Landscape `splash.png` resources have inconsistent density-independent sizes. Regenerate from a common design and test across densities. |
| 15 | IconDuplicatesConfig | `drawable-land-mdpi/splash.png` duplicates `drawable/splash.png`. Verify fallback behaviour before deduplicating. |
| 16 | IconLocation | `drawable/splash.png` has no density qualifier. Choose density-specific variants or `drawable-nodpi/` and test both orientations. |
