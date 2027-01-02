# W1 native Windows verification

## W1 closure

W1 is complete for Windows 11 x64 source installations. User-led native Windows verification passed 30 of 30 checks. Native Python passed 105 of 105 tests and the real-launcher lifecycle suite passed all three scenarios. All four jobs passed at `f1cf980` on Windows with Python 3.13 and 3.14, Ubuntu with Python 3.13, and macOS with Python 3.14. CI used Node.js 24.11.1. The Settings filters at `5a05bbc` were subsequently verified on Linux by the user. [W1 CI run](https://github.com/Hyp3rL1ght/cie-paper-tracker/actions/runs/53184752467)

Use Python 3.14 x64 and Node.js 24 LTS for a new source installation. The Git checkout and source prerequisites are required for this preview. No bundled runtime, installer, installer upgrade or uninstall workflow is available yet. W2 will qualify a private runtime and resolve redistribution before installer work. Windows 10 support remains unevaluated.

## Earlier local evidence

Linux with Python 3.14.10, Node 26.14.0 and Poppler passed 101 Python tests, both real-launcher scenarios, all seven frontend test files, Ruff, ESLint and the Vite build with TypeScript checks. Chromium passed the onboarding, Settings, backup and marking workflow. Desktop and narrow screenshots were inspected. Local checks used an isolated checkout and existing installed dependencies. Fresh dependency installation is covered by the CI workflow.

The lifecycle test runs outside the checkout's working directory. It exercises a workspace path with spaces, Unicode and shell metacharacters, a schema-1 upgrade and verified physical recovery, frontend and PDF serving, draft and completed attempt persistence, authenticated stop, restart with stale runtime files, workspace locking and occupied-port handling.

## Windows commands

Use a standard Windows account on Windows 11 x64 and a writable local NTFS location. Install the [source prerequisites](install-dependencies.md#windows) first. Run the following in PowerShell from a Git checkout containing the W1 commits. Repeat with `$version = '3.13'` and `$version = '3.14'`. Each run creates a fresh checkout.

```powershell
$version = '3.14'
$source = (Get-Location).Path
$testRoot = Join-Path $env:TEMP ("cie-w1-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $testRoot | Out-Null
$checkout = Join-Path $testRoot 'source checkout'
git clone --no-local -- $source $checkout
Set-Location $checkout
$env:TRACKER_DATA = Join-Path $testRoot 'test fallback'
$env:TRACKER_APPEARANCE_FILE = Join-Path $testRoot 'appearance'
py "-$version" desktop.py setup
if ($LASTEXITCODE) { throw 'Source setup failed' }
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements-test.txt ruff==0.17.6
& $python tests/probe_pdftotext.py
& $python -W error::ResourceWarning -m unittest discover -s tests -p desktop_lifecycle.py -v
& $python -m unittest discover -s tests -v
& $python -m ruff check backend tests desktop.py desktop_background.py desktop_update.py
npm.cmd test
npm.cmd run lint
npm.cmd run build
```

Use the test checkout for manual checks. The probe below chooses a currently free port. If another process claims it before launch, choose a new port.

```powershell
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$listener.Start()
$port = $listener.LocalEndpoint.Port
$listener.Stop()
$workspace = Join-Path $testRoot 'Étude workspace'
.\start.cmd --port $port --data-dir "$workspace"
# Open http://127.0.0.1:<port> and stop the foreground server with Ctrl+C.
.\launch-desktop.cmd --port $port --data-dir "$workspace"
.\stop-desktop.cmd --port $port
# After shutdown, run the incremental update in the same workspace.
.\start.cmd --update --background --port $port --data-dir "$workspace"
.\stop-desktop.cmd --port $port
```

With the test installation stopped, inspect the Explorer launch and stop shortcuts by double-clicking the batch files in the test checkout. They use its default port and workspace unless the Explorer environment supplies a workspace override. Use the explicit commands above if port 8080 is already in use.

In the browser, create a paper, save a draft, complete a retake and attach a test PDF. Save a full backup through **Settings → Backup & data transfer**. Restart the tracker and check the records and PDF. Launch with a second disposable workspace on another free port and preview and restore the backup there. Verify that the source still opens intact. Test Task Manager termination and reboot recovery only for the disposable instance.

## First native CI run and W1 follow-up

The initial run at `ffe7bf2` passed Ubuntu and failed both Windows jobs. The Windows Python 3.14 log showed CP1252 encoding errors in migration diagnostics, a staging file left open during cleanup after a simulated disk error, and incorrectly decoded UTF-8 fixtures. Launcher diagnostics now escape characters outside the output stream's encoding. Atomic writes close their staging handles before replacement or cleanup and retain the original disk error when cleanup succeeds. The fixture readers specify UTF-8. CSV and canonical serialization are unchanged.

The same log showed four `pdftotext` failures with exit 99 in binary pipe mode. It did not record the runner executable path, version or stderr. The Windows extraction path now uses closed files in a private temporary directory. The diagnostic command above records the resolved executable, SHA-256, version and stderr for both modes. The regression suite still verifies the four exact expected threshold results and the manual-review outcome on extraction failure.

The follow-up passed 104 Python tests and the two launcher scenarios on Linux, including the forced CP1252 stream and Unicode workspace. The four PDF fixtures passed in both modes with local Poppler 26.11.0. The Android and canonical fixtures passed with implicit-encoding warnings treated as errors. Frontend tests, Ruff, ESLint, TypeScript and the production build also passed.

## Second native CI run and shutdown follow-up

The Windows Python 3.14 job at `ad2ab89` passed 103 of 104 Python tests, including migration, attachment cleanup, Android CSV, canonical bytes and all four threshold cases. The runner resolved Xpdf 4.06 from Git for Windows. The binary-pipe probe exited 99 with usage output, and the regular-file probe succeeded.

The remaining Python assertion compared an OS-dependent newline against LF. The test now gives its in-memory streams an explicit LF policy and still compares the actual CP1252 bytes and Unicode escape exactly.

The launcher log records the deliberate unauthenticated shutdown returning 403 and all three authenticated shutdowns returning 200. Migration, HTTP reads and restart had reached the final teardown. The warning came from the test leaving the expected HTTP error response open. The reported workspace cleanup error came from deleting temporary files after the port became available while the server could still hold the workspace lease. The launcher now waits for the server lease and port, and the test closes every response and verifies workspace ownership before requesting shutdown. Unexpected HTTP errors retain their original status and traceback with a response note.

Linux follow-up verification covered 105 Python tests and all three real-launcher scenarios, including cleanup after an unexpected HTTP error. The successful W1 CI run above subsequently confirmed the shutdown and newline regressions on native Windows.
