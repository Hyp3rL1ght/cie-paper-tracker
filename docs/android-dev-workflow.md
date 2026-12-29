# Historical Android development workflow

Android remains paused at the [Stage 8.3 checkpoint](android-roadmap.md#resuming-android). The older commands and verification notes below are retained for reference.

## Phase 7 · isolated pairing test

Follow the [Phase 7 runbook](android-pairing.md) for disposable startup, shutdown, builds, recovery and verification. The pairing test APK has a separate ID and signer. Eight-character enrolment passed on the approved private route. Physical replacement across distinct devices and live denial from a second peer remain deferred. Keep existing DEV and production resources untouched.

## Phase 6 · standalone Android DEV

Use the [standalone tracker guide](android-standalone.md) for the DEV APK, installation, offline use, automated tests, CSV transfer, portable JSON and full Android recovery. The phone needs no laptop service. Use synthetic data only. Leave production and the original DEV database untouched. Physical verification passed on the Motorola Edge 60 Fusion. The marking regression fix also passed physical verification.

## Phase 5 · disposable laptop databases

Use the [Phase 5 startup, backup and recovery guide](laptop-journal.md) for this checkout. Run v2 only on disposable test storage. **Keep the original DEV container and volume on v1.** The historical Compose and Phase 4 commands below document the existing environment. They do not apply to Phase 5 write tests or to the desktop preview.

## Android branch development (port 8081)

On `feature/android-offline-sync`, use only this standalone project and synthetic records.
The [production Docker instructions](legacy-docker.md) target a different workspace. Do not combine the two
Compose files, run bare Compose commands, or point Tailscale Serve at this instance.

From the repository root, check the branch and render the configuration before starting.

```sh
git branch --show-current
cp --no-clobber .env.android-dev.example .env.android-dev
tracker_android_dev() {
  test "$(git branch --show-current)" = feature/android-offline-sync || return 1
  docker compose --env-file .env.android-dev --project-name cie-tracker-android-dev \
    --file compose.android-dev.yaml "$@"
}
tracker_android_dev config
```

Verify the project is `cie-tracker-android-dev`, both Tailscale values are empty,
the only published port is `127.0.0.1:8081:8080` and the only mount is the
named volume `cie-tracker-android-dev-data` at `/data`. Stop on any mismatch.
On first setup check that this volume name is unused. On subsequent runs verify
it belongs to this project. Never reuse a production volume or bind mount.

```sh
tracker_android_dev up --build -d
tracker_android_dev ps
docker inspect --format '{{json .Mounts}}' "$(tracker_android_dev ps -q tracker)"
```

Confirm the effective mount before writing. Open [the development tracker](http://127.0.0.1:8081).
For hot reload, run `npm run dev` with this backend running. Vite proxies `/api`
only to port 8081. Stop Vite with Ctrl+C.

| Development operation | Command |
| --- | --- |
| Stop and keep data | `tracker_android_dev stop` |
| Start after checking config | `tracker_android_dev start` |
| Restart to check persistence | `tracker_android_dev restart tracker` |
| View logs | `tracker_android_dev logs --tail=100 tracker` |
| Update after backing up and checking config | `tracker_android_dev up --build -d` |

Use Settings on **8081** to export a full JSON backup before changes. Restore only
synthetic development backups through the preview and confirmation flow on that
same instance. Keep exports out of Git. Never remove the volume as part of an update.

See the [Android architecture](android-architecture.md), [sync protocol](sync-protocol.md)
and [phased roadmap](android-roadmap.md). The [Phase 3 DEV prototype](android-prototype.md)
packages a read-only preview and an independent SQLite diagnostic. It cannot sync or edit study data.

### Phase 4 browser parity

The desktop React provider uses the [browser repository and file services](android-architecture.md#phase-4-browser-implementation). The backend API, schema, desktop PDFs and export formats are unchanged. Android remains the Phase 3 read-only DEV prototype.

1. Run the [verification commands](development.md#verification). The frontend tests include adapter request and error contracts, subscriber notifications, overlapping writes, stale reads and a check that API paths and HTTP calls stay inside the adapter.
2. After verifying the DEV container and mount above, run `npm run dev` and open the printed loopback URL. Use a uniquely named synthetic subject, component and paper. Save a zero-mark draft, edit it and navigate immediately, then resume and complete it. Check the discard prompt on a completed edit. Verify the same results in Papers, Dashboard, Topics and Analytics.
3. Check manual thresholds, attachment upload/download/removal, export links, import previews and cancellation. Test replacement restores only in disposable databases. Compare state across `tracker_android_dev restart tracker`. Delete only the test records via reviewed deletion and confirm the starting state is restored.
4. Follow the [DEV build and physical check](android-prototype.md#build-and-verify). Verify the package and signing identity before installing over the existing prototype. Check the DEV badge, read-only navigation, offline launch, unchanged marker and increasing counter after force-stop. Record host checks and actual phone results separately.
