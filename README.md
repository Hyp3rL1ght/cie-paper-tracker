# CIE Past Paper Tracker

A single-user, offline study journal for Cambridge International AS and A-level past papers. The six pages cover the dashboard, paper library, marking, topics, analytics and settings. All study records and PDFs stay on your machine.

## Start with Docker Compose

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

**Update** by downloading a full backup in Settings, putting the reviewed application update in the project directory, then running `docker compose up --build -d` again. The server applies versioned SQLite migrations during startup.

## Start directly on this machine

Use Python 3.13 or 3.14 with SQLite, and Node 22.18 or newer with npm. Run these commands from the repository root.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci
npm run build
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8080
```

Open [localhost:8080](http://localhost:8080). Stop with **Ctrl+C** in the server terminal. To restart, run the final command again. To update, back up from Settings, stop the server, apply the application update, repeat the dependency installation and build commands, then restart.

The native server stores records in `data/tracker.sqlite3` and attachments in `data/attachments/`. Set `TRACKER_DATA` before launch to use a different directory. The native installation and Compose volume have separate workspaces. To move between them, export a full backup from the first, stop it, start the second and restore the backup.

## Mark your first paper

1. Choose **Papers → Add paper**. Select a configured component or enter the subject, component number, variant and stage from your paper. Enter its exam year and session. Only the five requested subjects are preloaded.
2. Choose **New attempt**. For quick marking, enter total earned and maximum marks. Detailed marking calculates the total from question rows. Partial tracking uses a separate overall total and displays question coverage. Entering a zero records a scored response. A blank earned mark can stay in a draft.
3. Optionally create versioned topics in **Settings → Syllabus topics** and select one per question. Add mistake categories and notes while marking. The journal in Analytics lets you resolve mistakes.
4. Wait for **Draft saved** or use **Save draft**. Resume from **Mark paper**. Mode changes preserve entered values. Only the selected mode contributes to calculations.
5. Choose **Complete attempt** to include the result in analytics. The completion date defaults to the current local date and can be set manually. Open the paper to edit an attempt, add a retake or attach a local PDF. Each attachment has a 20 MiB limit.
6. Use **Settings → Grade thresholds** to enter verified raw boundaries for the exact paper. You can add thresholds after marking. Scores and grades recalculate from the saved records.

Topical practice uses a source paper and its component for context. Choose **Topical practice** in the marking form, then select that attempt type in Analytics or Topics to review it separately.

## Calculation conventions

- Dashboard counts completed full-paper attempts, including retakes. Its average score is the arithmetic mean of individual, unrounded percentages. Display rounds to one decimal place.
- Grades use the highest available A–E boundary met by raw earned marks. Below all supplied boundaries the grade is U. The threshold set belongs to a single syllabus, year, session and component/variant. Missing or unverified sets and topical practice yield N/A.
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

Identical sets are skipped. Edit existing thresholds in Settings to resolve a conflict. Verification is manual and the application makes no requests to Cambridge.

## Storage and maintenance

FastAPI serves the Vite production bundle and validates mutations with Pydantic. SQLite stores typed record documents with generated foreign keys, uniqueness constraints and transactional writes. Edits check the previously loaded record to catch stale tabs. A schema version in `PRAGMA user_version` controls migrations. PDF filenames on disk are content hashes. User filenames are download labels.

Deletion requires confirmation. Remove dependent attempts, attachments and thresholds before deleting a paper. Referenced subjects, components and topics are protected. A deleted attachment releases its content file when the last reference is removed. Backups retain their own copy.

The application is designed for a trusted, single-user machine. It has no account system or LAN mode. Keep the documented loopback binding. The API checks hosts and mutation origins and serves PDFs as downloads.

React and TypeScript provide the six views. Vite and Tailwind build the stylesheet and assets locally. Recharts draws score trends and Lucide provides icons. The landscape and sleeping cat are original SVGs. Runtime fonts use the system stack. Frontend versions and transitive dependencies are locked in `package-lock.json`; Python runtime requirements are pinned in `requirements.txt`.

## Verification

```sh
.venv/bin/python -m unittest discover -s tests -v
node --experimental-strip-types tests/analytics.test.mjs
npm run lint
npm run build
.venv/bin/python -m pip install ruff==0.17.6
.venv/bin/ruff check backend tests
```

Tests use temporary directories. They cover marking validation, exact grade boundaries, variant and verification mismatches, drafts, partial tracking, retakes, ordinal averages, topic aggregation, dependency protection, stale updates, CSV preview and conflict rollback, full backup/restore with PDFs and persistence across processes. The build includes the TypeScript check.
