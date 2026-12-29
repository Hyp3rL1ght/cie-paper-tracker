# CIE Past Paper Tracker

A single-user, offline study journal for Cambridge International AS and A-level past papers. The six pages cover the dashboard, paper library, marking, topics, analytics and settings. All study records and PDFs stay on your machine.

Desktop development uses the default branch, `public/desktop`. See the [desktop roadmap and progress record](docs/desktop-roadmap.md). Android is paused at Stage 8.3. See the [Android resumption instructions](docs/android-roadmap.md#resuming-android).

## Start directly on this machine

Install Python 3.13 or 3.14 with SQLite and Node.js 22.18 or newer with npm. Clone the repository on its default branch.

```sh
git clone https://github.com/Hyp3rL1ght/cie-paper-tracker.git
cd cie-paper-tracker
```

Setup needs access to the Python and npm package registries. After setup, the tracker runs offline without Node.js.

**Windows**

```powershell
py -3 desktop.py setup
.\start.cmd
```

If `py -3` selects a newer Python, use `py -3.14 desktop.py setup` (or `py -3.13`).

**macOS and Linux**

```sh
python3 desktop.py setup
./start.sh
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080) after startup. Stop with **Ctrl+C** in the launch terminal. To restart, run only the launch command. If the tracker is already running, reuse its browser tab. If another service owns port 8080, stop that service or launch with `--port 8082` and open the URL printed by the launcher.

The launcher binds only to loopback. Records and PDFs live in `data/` by default. Set `TRACKER_DATA` before launch to choose another workspace. Relative paths resolve from the checkout. On Windows, use a writable local NTFS directory for the workspace. Attachment publishing and recovery require directory flushes, so an unsupported filesystem or insufficient permissions can cause these writes to fail.

### Run without a terminal

On Windows, double-click `launch-desktop.cmd` to open the tracker in the system browser and `stop-desktop.cmd` to shut it down. For a workspace other than `data/`, create a shortcut to `launch-desktop.cmd` with `--data-dir "path-to-workspace"` appended to the target, or run the script with that argument. On Linux and macOS, use these commands.

```sh
./start.sh --background --data-dir data-native
./start.sh --stop
```

The background launcher reopens an existing healthy tracker for the selected workspace. A different workspace on the same port must be stopped first or use a different `--port`. Pass the same port when stopping a background instance. Startup and shutdown messages are written to `.desktop/8080.log` for the default port. Use the foreground launcher for troubleshooting or **Ctrl+C** to stop a foreground session.

### Update a desktop checkout

On Linux or macOS:

```sh
git pull
./start.sh --update
```

On Windows:

```powershell
git pull
.\start.cmd --update
```

Pass your usual options, for example `./start.sh --update --background --no-browser --port 8082 --data-dir data-native`. The updater reuses a current instance on the selected port and workspace. It gracefully stops a matching background instance when a restart is needed. Stop a foreground instance with **Ctrl+C** and rerun the command when prompted. Stop other instances of this checkout before updating shared dependencies or the frontend. Use the same port and workspace as the instance you intend to update.

- The launcher records successful preparation under the checkout's ignored `.desktop/` directory. It compares actual file contents, so it handles several pulls, local changes and reversions.
- Documentation-only changes need no installation, build or restart. Backend and syllabus catalogue changes need a restart. Frontend source and build configuration changes rebuild the bundle. Changes to pinned Python requirements run pip. Changes to the JavaScript manifest or lockfile run `npm ci` and rebuild. Missing or changed files in the bundle trigger a rebuild.
- Existing checkouts without preparation metadata run the full preparation once. The normal launch command stays offline and skips the toolchain. The update command uses Node.js only for frontend work and may need registry access when dependencies change.

If preparation fails or is interrupted, read the terminal output, let any still-running install or build finish, and rerun the same update command. The last successful preparation is kept and interrupted install or build steps are retried, even if you revert the checkout. If the background server fails to start after preparation, check the existing `.desktop/<port>.log` or run the launcher in the foreground.

### Upgrade a desktop workspace schema

The update command checks the SQLite schema of the selected workspace even when the checkout is already prepared. If an older database needs upgrading, stop all processes using it, including any older launcher, Docker instance or external process, and run the update again with an explicit `--data-dir`. For the default desktop workspace:

```sh
./start.sh --update --data-dir data
```

On Windows, use `.\start.cmd --update --data-dir data`. Use your actual workspace path in place of `data` if you normally use a custom directory. The in-place upgrade creates and verifies a recovery point under `<workspace>/recovery/<id>/` before applying the existing transactional migrations. It verifies the study records and sync history, and keeps the PDFs and existing recovery points. The Compose path `/data` remains protected by the copy workflow.

If an upgrade is interrupted, rerun the same command with the same explicit path. Keep any SQLite sidecars with their database. When the updater reports sidecars from outside its own interrupted migration, stop the application that opened the workspace and close it cleanly before retrying. If verification fails repeatedly, preserve the workspace and its recovery directory. Start the new release against a new empty workspace, then preview and restore the recovery point's `portable.json` via [Settings](#back-up-and-restore). Keep the physical recovery point alongside the portable backup for full history recovery. Use the copy workflow below when you want to leave the original workspace intact.

### Migrate an older native workspace

Stop every tracker process using the source workspace. From the checkout, create a verified, migrated copy in a new directory and launch it.

```sh
./start.sh --migrate-copy data-native
./start.sh --data-dir data-native
```

On Windows use `.\start.cmd` in place of `./start.sh`. The copy command reads the default `data/` workspace or the source specified by `TRACKER_DATA` or `--data-dir`. It copies the database, attachments, backups and recovery points, verifies the copy, then runs the existing guarded migrations on the destination. It refuses existing destinations and SQLite sidecar files. If sidecars remain, stop the original application cleanly or export a full backup from it. Keep the sidecars with the original database.

After successful verification, use `--data-dir data-native` each time you start, or set `TRACKER_DATA` to the new workspace. A failed migration leaves an incomplete copy for inspection. Retry from the original with a new destination.

### Move from Docker to native

The Compose service keeps its data in the named volume mounted at `/data` inside the container. The repository's `data/` folder is a separate native workspace. If the original Docker service is stopped, start its existing container with `docker compose start tracker`. Export **Settings → Backup & data transfer → Full backup**, then stop the service with `docker compose stop tracker`, which retains its volume.

Choose a new, unused native workspace directory, such as `data-from-docker`. Start it with `./start.sh --data-dir data-from-docker` (Windows `.\start.cmd --data-dir data-from-docker`), then preview and confirm the full restore in Settings. Verify the restored records and PDFs before relying on the new workspace. Keep the Docker volume and any earlier native workspace, which may contain different records. A full restore replaces the contents of its destination.

## Phase 7 · isolated pairing test

Follow the [Phase 7 runbook](docs/android-pairing.md) for disposable startup, shutdown, builds, recovery and verification. The pairing test APK has a separate ID and signer. Eight-character enrolment passed on the approved private route. Physical replacement across distinct devices and live denial from a second peer remain deferred. Keep existing DEV and production resources untouched.

## Phase 6 · standalone Android DEV

Use the [standalone tracker guide](docs/android-standalone.md) for the DEV APK, installation, offline use, automated tests, CSV transfer, portable JSON and full Android recovery. The phone needs no laptop service. Use synthetic data only. Leave production and the original DEV database untouched. Physical verification passed on the Motorola Edge 60 Fusion. The marking regression fix also passed physical verification.

## Phase 5 · disposable laptop databases

Use the [Phase 5 startup, backup and recovery guide](docs/laptop-journal.md) for this checkout. Run v2 only on disposable test storage. **Keep the original DEV container and volume on v1.** The older Compose and Phase 4 commands below document the existing environment. Do not run its build, update or write tests during Phase 5.

## Android branch development (port 8081)

On `feature/android-offline-sync`, use only this standalone project and synthetic records.
The production instructions below target a different workspace. Do not combine the two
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

See the [Android architecture](docs/android-architecture.md), [sync protocol](docs/sync-protocol.md)
and [phased roadmap](docs/android-roadmap.md). The [Phase 3 DEV prototype](docs/android-prototype.md)
packages a read-only preview and an independent SQLite diagnostic. It cannot sync or edit study data.

### Phase 4 browser parity

The desktop React provider uses the [browser repository and file services](docs/android-architecture.md#phase-4-browser-implementation). The backend API, schema, desktop PDFs and export formats are unchanged. Android remains the Phase 3 read-only DEV prototype.

1. Run the [verification commands](#verification). The frontend tests include adapter request and error contracts, subscriber notifications, overlapping writes, stale reads and a check that API paths and HTTP calls stay inside the adapter.
2. After verifying the DEV container and mount above, run `npm run dev` and open the printed loopback URL. Use a uniquely named synthetic subject, component and paper. Save a zero-mark draft, edit it and navigate immediately, then resume and complete it. Check the discard prompt on a completed edit. Verify the same results in Papers, Dashboard, Topics and Analytics.
3. Check manual thresholds, attachment upload/download/removal, export links, import previews and cancellation. Test replacement restores only in disposable databases. Compare state across `tracker_android_dev restart tracker`. Delete only the test records via reviewed deletion and confirm the starting state is restored.
4. Follow the [DEV build and physical check](docs/android-prototype.md#build-and-verify). Verify the package and signing identity before installing over the existing prototype. Check the DEV badge, read-only navigation, offline launch, unchanged marker and increasing counter after force-stop. Record host checks and actual phone results separately.

## Production installation with Docker Compose (port 8080)

Install Docker Engine with the Compose v2 plugin (or Docker Desktop), start Docker, then run this command from the repository root.

```sh
docker compose up --build -d
```

Open **[localhost:8080](http://localhost:8080)**. The first build downloads dependencies and base images. Subsequent starts of the built image work offline. The single service serves the API and frontend from the same origin. Compose publishes only on IPv4 loopback.

| Operation | Command |
| --- | --- |
| Inspect status | `docker compose ps` |
| Read server logs | `docker compose logs --tail=100 tracker` |
| Stop | `docker compose stop` |
| Start again | `docker compose start` |
| Restart | `docker compose restart tracker` |
| Remove the container and retain data | `docker compose down` |

SQLite, PDFs and pre-restore backups live under `/data` in the Compose-managed `tracker-data` named volume. Use the same project directory and Compose project name on subsequent starts. **Removing the volume deletes its contents.**

**Update** by downloading a full backup in Settings, putting the reviewed application update in the project directory, then running `docker compose up --build -d` again. The server applies versioned SQLite migrations during startup. The Android sync development branch protects existing laptop data by requiring migrations to run on a disposable copy outside the live data path. See [laptop journal and recovery](docs/laptop-journal.md) and the [Phase 8 verification record](docs/phase-8-progress.md).

For isolated exchange development and held PDF recovery, see the [Stage 8.2 runbook](docs/phase-8-laptop-exchange.md).

## Private access with Tailscale Serve

With Tailscale Serve already proxying to `http://127.0.0.1:8080`, add these entries to a local `.env` file beside `compose.yaml`. Replace the example hostname in both entries with your own Serve hostname. Use the HTTPS origin without a trailing slash.

```dotenv
TRACKER_TAILSCALE_HOST=tracker.example-tailnet.ts.net
TRACKER_TAILSCALE_ORIGIN=https://tracker.example-tailnet.ts.net
```

From the same project directory and with the same Compose project name, apply the configuration.

```sh
docker compose up --build -d tracker
```

Open the Serve HTTPS URL on your phone while connected to the tailnet. Localhost stays available. Both addresses serve the same container, database and PDFs from the existing volume. With both settings empty, access defaults to localhost.

Docker still publishes only on `127.0.0.1`. Use private Serve and restrict access to trusted devices or users in your tailnet policy. Everyone allowed to reach the Serve endpoint can read and edit the single workspace. Keep the local `.env` file out of version control. The repository already ignores it.

## Mark your first paper

1. Choose **Papers → Add paper**. Select a configured component or enter the subject, component number, variant and stage from your paper. Enter its exam year and session. Only the five requested subjects are preloaded.
2. Choose **New attempt**. For quick marking, enter total earned and maximum marks. Detailed marking calculates the total from question rows. Partial tracking uses a separate overall total and displays question coverage. Entering a zero records a scored response. A blank earned mark can stay in a draft.
3. Optionally create versioned topics in **Settings → Syllabus topics** and select one per question. Add mistake categories and notes while marking. The journal in Analytics lets you resolve mistakes.
4. Wait for **Draft saved** or use **Save draft**. Resume from **Mark paper**. Mode changes preserve entered values. Only the selected mode contributes to calculations.
5. Choose **Complete attempt** to include the result in analytics. The completion date defaults to the current local date and can be set manually. Open the paper to edit an attempt, add a retake or attach a local PDF. Each attachment has a 20 MiB limit.
6. Use **Fetch Cambridge thresholds** in the paper detail or marking form to look up the exact component. You can also enter boundaries manually in the paper detail or **Settings → Grade thresholds**. Adding verified boundaries updates grades for existing attempts.

Topical practice uses a source paper and its component for context. Choose **Topical practice** in the marking form, then select that attempt type in Analytics or Topics to review it separately.

### Populate syllabus topics

Open **Settings → Subjects → Set up syllabus**, choose the exam year, stage and paper combination, then preview and apply. Mathematics and Further Mathematics use the topics directly beneath each selected paper heading. Their subtopic labels omit numbering and use the paper heading to distinguish repeated titles. Physics and Chemistry use main theory topics and the official practical skill headings for Papers 3 and 5. Computer Science uses main topics. Where a possible match needs review, choose the existing topic to link or leave it for later.

In marking, **Primary topic** offers all populated topics for the subject's edition in syllabus order, grouped under their headings where applicable. It uses the paper's exam year when it matches a populated edition and falls back to the nearest configured edition for older papers. Custom topics, Untagged and the question's saved tag are also available.

Previously populated subtopics and generic paper headings appear under **Historical syllabus tags** in Settings when they are outside the current topic list. Their question assignments stay intact. Topics and Analytics roll older subtopic marks into their parent topic where applicable. Marks tagged only to a paper heading appear separately as historical component tags. Run syllabus setup again to add missing topics for your chosen papers.

The bundled catalogue is available offline. It covers 2028 in all five standard subjects and shares entries with other verified years where the topic structure and component mapping match. You can add topics for other syllabus versions in **Settings → Syllabus topics**. Full JSON backups include syllabus selections and links. CSV carries topic records and marking tags. Use a current desktop build to restore a backup with catalogue metadata.

Syllabus selections and topic links require SQLite schema 5. See [desktop workspace upgrades](#upgrade-a-desktop-workspace-schema) and [the copy workflow](#migrate-an-older-native-workspace).

## Cambridge threshold retrieval

Use **Fetch Cambridge thresholds** for an individual paper. To look up missing thresholds automatically when opening a full-paper attempt, enable the checkbox in **Settings → Grade thresholds**. Automatic lookup starts off, and the preference is stored in the current browser. Marking, saves and completion work independently of the lookup.

The server matches Cambridge’s official [AS & A Level grade threshold index](https://www.cambridgeinternational.org/programmes-and-qualifications/cambridge-advanced/cambridge-international-as-and-a-levels/grade-threshold-tables/) by syllabus and exam series, then checks the PDF’s identity and exact component row. It stores the source, page, A–E boundaries and raw maximum in SQLite, and includes them in backups and record CSV exports. A saved verified set works offline and updates the marking form, previously recorded results and grade statistics. An existing threshold set is preserved. Review an unverified set from Settings before using it.

When a document or component row is unavailable, ambiguous or unreadable, the app shows the lookup result and links to the official source when available. In the paper detail, choose **Review and enter boundaries** to fill in and confirm the raw values from the PDF. Manual entry and threshold CSV import remain available. Automatic parsing supports text-based PDFs with a recognisable component table. A native installation needs `pdftotext` from Poppler for PDF parsing. Docker installs it during build. The tracker leaves the grade as N/A while waiting for verified boundaries.

## Question notes and Error Log

In **Mark paper**, choose Detailed or Partial tracking and expand **Notes** under any question or subquestion. Enter up to 4,000 characters of plain text, including line breaks. Drafts autosave. On a completed attempt, choose **Save changes** after editing or clearing a note.

Open **Error Log** to review questions that lost marks or have notes, including questions from saved drafts and retakes. Marks lost are shown when both marks are recorded and valid. Filter by subject, topic, component/variant or whether an entry has a note. Search matches note text. Topic sections follow the linked syllabus catalogue order. Custom topics follow the catalogue topics for their subject, and untagged entries appear at the end. Historical syllabus tags use the same topic grouping as Analytics. Click the paper reference to open that specific attempt. Each question contributes at most one entry. If you switch an attempt to Quick totals, its saved question entries remain visible in the log. Switch back to Detailed or Partial tracking to edit them.

**Error type** is optional. Choose a preset, use **Other** for a custom label, or choose **Unclassified** to clear it. Legacy custom values open under **Other** with their text intact. In Error Log, the **Other** filter includes all custom labels.

### Write equations in question notes

Expand **Notes** in Detailed or Partial marking mode. Type inline math as `$x^2$` and display math as `$$\frac{a}{b}$$`. Use **Preview** to check the result and **Edit** to return to the plain-text field. **LaTeX help** lists examples offline, including matrices, integrals and chemical notation such as `\ce{2 H2 + O2 -> 2 H2O}`. Keep inline delimiters adjacent to the expression. Prices such as `$5.50` stay literal. You can also write `\$` to explicitly escape a dollar sign.

The Error Log renders equations and searches the original note text. Notes autosave and back up as plain text. Unmatched delimiters stay literal, and invalid expressions, unavailable glyphs and expressions beyond the rendering limits appear with their source and a rendering message. Advanced commands that require HTML, a network fetch or a user-defined macro package are unavailable. [MathJax supported commands](https://docs.mathjax.org/en/stable/input/tex/macros/index.html)

### Export the Error Log

Choose **Export**, then PDF or Markdown. **Current filtered results** applies the page filters. **Entire selected subject** requires a subject on the page and exports all its entries. **All subjects** exports the workspace grouped by subject. The two broader scopes ignore the page filters. The export dialog's summary and notes-only options apply to every scope. Check the unique entry count and choose **Download**. Exports use the current saved data and leave the study workspace untouched.

Both formats share topic ordering, retake identification and statistics. Untagged questions appear last under each subject, and the represented-topic count excludes untagged questions. Total marks lost uses recorded, valid marks. PDF output is A4 portrait with page numbers. Markdown exports preserve raw LaTeX with its dollar delimiters for editing and rendering in apps such as Obsidian. Notes without equations retain the literal-text blocks.

PDF generation uses [pdfmake 0.3.16](https://github.com/bpampuch/pdfmake/releases/tag/0.3.16) and bundled DejaVu Sans fonts. The app and PDF share the lazy-loaded MathJax 4.1.3 SVG renderer and matching mhchem font extension. PDF equations are vectors. Long display equations break at supported operators or scale to fit the page. PDF equation paths remain sharp when zoomed. Ordinary text remains selectable. The PDF text font covers Latin, Greek, Cyrillic and many mathematical symbols. Characters outside its coverage are displayed as Unicode code points in the PDF. Markdown retains the original characters.

Question notes and error types use the existing attempt format. Full backups preserve both and the syllabus links. Run the normal [desktop update](#update-a-desktop-checkout) to install the pinned frontend dependency and rebuild. There is no database migration for this feature. On a system with no npm cache, the update needs internet access for the dependency install. Exports work offline after the update.

For Linux and macOS verification, run `./start.sh --update --data-dir /path/to/disposable-workspace --port 8082`. Record two attempts of one paper. Give a full-mark question a multiline note with inline and display equations, a literal price and an invalid command. Give a lower-scoring question a classification without a note. Check Edit and Preview, stop with Ctrl+C, and restart with the same workspace and port. Filter Error Log, export both formats under identical settings, and open the PDF to inspect the equations and margins. Check the original dollars and commands in Markdown. Follow [Back up and restore](#back-up-and-restore) to restore a full backup into another disposable workspace.

## Calculation conventions

- Dashboard counts completed full-paper attempts, including retakes. Its average score is the arithmetic mean of individual, unrounded percentages. Display rounds to one decimal place.
- Grades use the highest available A–E boundary met by raw earned marks. Below all supplied boundaries the grade is U. The threshold set belongs to a single syllabus, year, session and component/variant. Missing or unverified sets and topical practice yield N/A. If the threshold set includes an official raw maximum, the recorded maximum must match it for a grade.
- Average component grade maps U, E, D, C, B, A to 0 through 5, averages known grades and rounds to the nearest integer with halves rounded up. This is a descriptive summary. Qualification grades, A* and qualification weighting are outside the tracker’s scope.
- Trends use local completion dates. The analytics rolling mean uses up to five consecutive filtered attempts, ordered by date and insertion order within the same day. The activity grid ends today and covers the last 112 days. Each cell has a date and count on hover.
- Topic accuracy divides total tagged earned marks by total tagged possible marks. Coverage divides tagged possible marks by all possible marks in the selection. Revision priorities rank marks lost first, then lower accuracy. Question counts and history show the sample behind each result.
- Library status and grade filters can match any single attempt on a paper. The latest result column always summarizes the latest attempt.

## Back up and restore

1. Open **Settings → Backup & data transfer → Full backup**. Store the downloaded `cie-tracker.json` somewhere private, preferably on another drive. It contains a versioned logical database snapshot and all referenced PDFs with SHA-256 checksums.
2. To restore, choose **Full backup · restore**, select the JSON file and choose **Preview import**. Check the record and attachment counts.
3. Choose **Confirm restore** and accept the replacement prompt. Validation checks record types, identities, references, marks and attachment contents. A failed import rolls back. A successful restore retains a full copy of the previous workspace in `backups/pre-restore-*.json` inside the data directory.
4. For native use, select the recovery file from `data/backups/` to undo a restore. For Docker, copy the recovery folder out of the running service first.

```sh
docker compose cp tracker:/data/backups ./backups
```

Imports default to 256 MiB. A larger full backup can be restored with the native server by setting `TRACKER_IMPORT_MIB` to a sufficient size before launch, or by setting that variable in the Compose service environment and recreating the service. Allow enough memory for the JSON document and decoded PDFs.

### CSV transfers

**Export CSV** writes UTF-8 columns `table,id,record_json`. Each row carries the record UUID and its structured fields, including question rows. This supports round trips for subjects, components, topics, exams, papers, attempts and thresholds. Use the full backup to transfer PDFs. Choose **Record CSV · merge** and preview before confirming. Identical records are skipped. Conflicting UUIDs, duplicate natural keys, missing references or invalid marks reject the entire import.

**Threshold CSV · exact paper match** accepts the following UTF-8 header. Create the corresponding library papers first. Fill one row per paper from an official source, keep component and variant in separate columns, and use the session spelling shown in the library. Leave unavailable boundary cells empty. Set `verified` to `true` only after checking the referenced document.

```csv
syllabus,year,session,component,variant,source,provenance,verified,A,B,C,D,E
```

Identical sets are skipped. Edit existing thresholds in Settings to resolve a conflict. For threshold CSV, verification is set by the person preparing the import.

## Storage and maintenance

FastAPI serves the Vite production bundle and validates mutations with Pydantic. SQLite stores typed record documents with generated foreign keys, uniqueness constraints and transactional writes. Edits check the previously loaded record to catch stale tabs. A schema version in `PRAGMA user_version` controls migrations. PDF filenames on disk are content hashes. User filenames are download labels.

Paper deletion shows the counts of completed attempts, drafts, question rows, mistakes, PDF attachments and threshold sets. Confirm to remove these records and the paper in one SQLite transaction. If the paper or any affected record changes while the dialog is open, refresh the counts before confirming again. Shared subjects, components and topics are preserved. Physical PDF cleanup runs after the database commit and removes a file only after its last reference is gone. Backups retain their own copy.

The application uses a single shared workspace and relies on Tailscale for private remote access when configured. Keep the documented loopback binding. The API checks the host and any supplied origin, requires a tracker header for writes, and serves PDFs as downloads.

React and TypeScript provide the seven desktop views. Vite and Tailwind build the stylesheet and assets locally. Recharts draws score trends and Lucide provides icons. The landscape and sleeping cat are original SVGs. Runtime fonts use the system stack. Frontend versions and transitive dependencies are locked in `package-lock.json`; Python runtime requirements are pinned in `requirements.txt`.

## Verification

```sh
.venv/bin/python -m unittest discover -s tests -v
npm test
npm run lint
npm run build
.venv/bin/python -m pip install ruff==0.17.6
.venv/bin/ruff check backend tests
```

Tests use temporary directories. They cover marking validation, exact grade boundaries, variant and verification mismatches, drafts, partial tracking, retakes, ordinal averages, topic aggregation, dependency protection, cascading deletion, cancellation, rollback, shared PDFs, official link and component matching, unavailable PDFs, offline cache reuse, stale updates, CSV preview and conflict rollback, full backup/restore with PDFs and persistence across processes. The build includes the TypeScript check.
