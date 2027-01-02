# Windows x64 standalone runtime qualification

W2.1b produces an unpacked qualification build. It bundles private CPython 3.14.11 x64, exact Windows wheels for the backend pins, the production frontend, Xpdf 4.06 and redistribution materials. Installers and automatic updates are tracked separately. See the [architecture decision](windows-packaging-decision.md).

## Build

Use a disposable source checkout with Python 3.14 and Node.js **24.11.1** with npm on PATH. Ensure the checkout has network access to the pinned upstream sources and the npm registry. Run these commands in PowerShell from the checkout.

```powershell
$revision = git rev-parse HEAD
python packaging/windows/build.py --output dist-windows --revision $revision
python tests/windows_runtime_smoke.py dist-windows
```

Choose a new output directory each time. The builder stages the complete payload before exposing it at that path. It verifies CPython, Xpdf binary and source archives and Windows wheels against [the input lock](../packaging/windows/inputs.json). npm validates the frontend lock integrity. The build cache defaults to `.cache/windows-runtime`. A mismatched download or cache entry fails the build. The manifest inventories all payload files with sizes and SHA-256 hashes. To qualify changes to Python dependencies, update the source pins and Windows wheel lock together. To compare builds, assemble the same revision into a second directory and compare the two `build-manifest.json` files.

## Run offline

Move the complete `dist-windows` folder to a location you control, such as under `%LOCALAPPDATA%\Programs`. Keep its files together. Double-click **Launch Tracker.cmd** to open the default browser at `http://127.0.0.1:8080` after startup. Double-click **Stop Tracker.cmd** for a graceful shutdown. The unpacked build uses only its private Python and PDF executable. Core workflows, attachments, cached thresholds and manual grading work offline. On-demand Cambridge retrieval still needs internet access.

From PowerShell in the payload folder:

```powershell
& '.\Launch Tracker.cmd' --no-browser
& '.\Stop Tracker.cmd'
& '.\Launch Tracker.cmd' --foreground --port 8082
# Press Ctrl+C to stop the foreground server.
```

Use the same `--port` on the stop command for a nondefault background instance. The app stores its default workspace at `%LOCALAPPDATA%\CIE Paper Tracker\workspace`. Runtime leases and tokens, logs, and appearance are in the sibling `run`, `logs`, and `settings` directories. A disposable or existing workspace can be selected with `--data-dir` or `TRACKER_DATA`. Use a writable local NTFS path and shut down other processes using that workspace. Backup and restore through **Settings → Backup & data transfer**.

For a rehearsal with original data, export a full backup from source and import it into a separate workspace, or copy a cleanly stopped source workspace to a new directory and leave the original in place. For an older schema that explicitly needs migration, run the following against the copy with all instances stopped. Migration uses the existing guarded recovery point.

```powershell
& '.\Launch Tracker.cmd' --migrate --data-dir 'C:\path\to\workspace copy'
& '.\Launch Tracker.cmd' --data-dir 'C:\path\to\workspace copy'
```

For a build refresh, stop the app, assemble to a different folder and verify the new build before launching it. The workspace resides outside both payloads. Retain the old payload for application rollback only while it supports the workspace schema. Follow the [workspace recovery guide](workspaces.md) to rehearse recovery into a new workspace.

## Verification and redistribution

The Windows Actions job assembles two payloads and compares manifests. It invokes the batch entry points on the hosted Windows x64 runner, with PATH pointing only to an empty directory, deliberately incorrect Python environment paths, a disallowed proxy for outbound HTTP, and an application path with spaces and Unicode. The smoke suite covers Python isolation, native imports, SQLite, SSL trust loading, frontend serving, onboarding via the existing API, papers and attachments, four Cambridge threshold fixtures, restart, backup restore, guarded migration and physical recovery, process reuse and authenticated stop. It reports payload size and launch-to-ready time, and checks the payload manifest after use.

The x64 Xpdf executable is from the publisher's 4.06 archive. Its PE import table references only `KERNEL32.dll`, `SHELL32.dll` and `ole32.dll`. The bundle runs it as a separate process and includes the matching upstream source archive, documentation and both GPL texts. See the [payload notice and public distribution gates](../packaging/windows/REDISTRIBUTION.md). The Git for Windows copy used in W1 is independent of this build. [Xpdf terms](https://www.xpdfreader.com/opensource.html) · [CPython embeddable package](https://docs.python.org/3.14/using/windows.html#the-embeddable-package)

A physical Windows 11 x64 or clean Windows 11 VM test remains required under a standard user account with the network disconnected. Verify Explorer launch and default browser behavior, machine-level dependencies, actual SmartScreen and Defender behavior where applicable, and the complete workflow with a disposable workspace. Hosted CI uses a Windows Server image and exercises the HTTP workflow with browser launch suppressed.
