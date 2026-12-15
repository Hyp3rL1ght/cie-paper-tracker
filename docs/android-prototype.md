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
