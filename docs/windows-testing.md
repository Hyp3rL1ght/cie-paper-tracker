# W1 native Windows verification

## Local evidence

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
& $python -m unittest discover -s tests -p desktop_lifecycle.py -v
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

## Pending native evidence

- GitHub Actions matrix on Windows x64 (Python 3.13 and 3.14), Linux and macOS. The workflow was checked locally for YAML parsing and matrix configuration.
- Windows dependency resolution and fresh source build, PowerShell and Explorer launch, default-browser opening, foreground Ctrl+C, interrupted update recovery, forced termination and reboot.
- Actual standard-user NTFS file and directory durability. Preserve any Windows errors and launcher logs in `.desktop` within the disposable checkout. Poppler PDF fixture tests require `pdftotext` on PATH and report a skip if it is absent.
