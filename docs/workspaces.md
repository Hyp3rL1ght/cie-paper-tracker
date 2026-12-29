# Workspaces, backups and migration

A workspace contains the SQLite database, PDFs and local recovery files. Start with the [desktop workspace instructions](../README.md#workspaces-and-migration). Keep backups private and out of Git.

`--data-dir` chooses a workspace for a single launch and takes priority over the `TRACKER_DATA` environment variable. Without either, the launcher uses `data/` in the app folder. Relative paths resolve from the app folder. On Windows use a writable local NTFS folder, since the app must be able to confirm attachment and recovery writes have reached disk.

## Update from a Release ZIP

1. Open the old tracker with your usual workspace. In **Settings → Backup & data transfer**, choose **Full backup** and save the JSON file somewhere private outside the old app folder.
2. Stop the old tracker. Download the newer **Source code (zip)** from [GitHub Releases](https://github.com/Hyp3rL1ght/cie-paper-tracker/releases) and extract it to a new folder. Keep the entire old folder and workspace.
3. In the new folder, run the [setup command](../README.md#2-clone-and-set-up-the-tracker). Start with an unused workspace, for example `./start.sh --data-dir data-from-zip` on macOS or Linux, or `.\start.cmd --data-dir data-from-zip` on Windows. This also avoids using an old workspace selected by `TRACKER_DATA`.
4. In the new tracker, [preview and confirm a full restore](#back-up-and-restore). Verify the imported records and open a PDF before relying on the new copy. Keep the backup and the old workspace as recovery options. Use the same new `--data-dir` for later launches.

`--update` prepares files already in the current app folder. It does not download a newer ZIP. A restore replaces the destination workspace, so check that you opened the new folder before confirming.

## Upgrade a desktop workspace schema

The update command checks the SQLite schema of the selected workspace even when the checkout is already prepared. If an older database needs upgrading, stop all processes using it, including any older launcher, Docker instance or external process, and run the update again with an explicit `--data-dir`. For the default desktop workspace:

```sh
./start.sh --update --data-dir data
```

On Windows, use `.\start.cmd --update --data-dir data`. Use your actual workspace path in place of `data` if you normally use a custom directory. The in-place upgrade creates and verifies a recovery point under `<workspace>/recovery/<id>/` before applying the existing transactional migrations. It verifies the study records and sync history, and keeps the PDFs and existing recovery points. The Compose path `/data` remains protected by the copy workflow.

If an upgrade is interrupted, rerun the same command with the same explicit path. Keep any SQLite sidecars with their database. When the updater reports sidecars from outside its own interrupted migration, stop the application that opened the workspace and close it cleanly before retrying. If verification fails repeatedly, preserve the workspace and its recovery directory. Start the new release against a new empty workspace, then preview and restore the recovery point's `portable.json` via [Settings](#back-up-and-restore). Keep the physical recovery point alongside the portable backup for full history recovery. Use the copy workflow below when you want to leave the original workspace intact.

## Migrate an older native workspace

Stop every tracker process using the source workspace. From the checkout, create a verified, migrated copy in a new directory and launch it.

```sh
./start.sh --migrate-copy data-native
./start.sh --data-dir data-native
```

On Windows use `.\start.cmd` in place of `./start.sh`. The copy command reads the default `data/` workspace or the source specified by `TRACKER_DATA` or `--data-dir`. It copies the database, attachments, backups and recovery points, verifies the copy, then runs the existing guarded migrations on the destination. It refuses existing destinations and SQLite sidecar files. If sidecars remain, stop the original application cleanly or export a full backup from it. Keep the sidecars with the original database.

After successful verification, use `--data-dir data-native` each time you start, or set `TRACKER_DATA` to the new workspace. A failed migration leaves an incomplete copy for inspection. Retry from the original with a new destination.

## Move from Docker to native

The Compose service keeps its data in the named volume mounted at `/data` inside the container. The repository's `data/` folder is a separate native workspace. If the original Docker service is stopped, start its existing container with `docker compose start tracker`. Export **Settings → Backup & data transfer → Full backup**, then stop the service with `docker compose stop tracker`, which retains its volume.

Choose a new, unused native workspace directory, such as `data-from-docker`. Start it with `./start.sh --data-dir data-from-docker` (Windows `.\start.cmd --data-dir data-from-docker`), then preview and confirm the full restore in Settings. Verify the restored records and PDFs before relying on the new workspace. Keep the Docker volume and any earlier native workspace, which may contain different records. A full restore replaces the contents of its destination.

## Back up and restore

1. Open **Settings → Backup & data transfer → Full backup**. Store the downloaded `cie-tracker.json` somewhere private, preferably on another drive. It contains a versioned logical database snapshot and all referenced PDFs with SHA-256 checksums.
2. To restore, choose **Full backup · restore**, select the JSON file and choose **Preview import**. Check the record and attachment counts.
3. Choose **Confirm restore** and accept the replacement prompt. Validation checks record types, identities, references, marks and attachment contents. A failed import rolls back. A successful restore retains a full copy of the previous workspace in `backups/pre-restore-*.json` inside the data directory.
4. For native use, select the recovery file from `backups/` inside the active workspace (`data/backups/` for the default workspace) to undo a restore. For Docker, copy the recovery folder out of the running service first.

```sh
docker compose cp tracker:/data/backups ./backups
```

Imports default to 256 MiB. A larger full backup can be restored with the native server by setting `TRACKER_IMPORT_MIB` to a sufficient size before launch, or by adding that variable to the Compose service environment in an override and recreating the service with the same project and volume. Allow enough memory for the JSON document and decoded PDFs.

### CSV transfers

**Export CSV** writes UTF-8 columns `table,id,record_json`. Each row carries the record UUID and its structured fields, including question rows. This supports round trips for subjects, components, topics, exams, papers, attempts and thresholds. Use the full backup to transfer PDFs. Choose **Record CSV · merge** and preview before confirming. Identical records are skipped. Conflicting UUIDs, duplicate natural keys, missing references or invalid marks reject the entire import.

**Threshold CSV · exact paper match** accepts the following UTF-8 header. Create the corresponding library papers first. Fill one row per paper from an official source, keep component and variant in separate columns, and use the session spelling shown in the library. Leave unavailable boundary cells empty. Set `verified` to `true` only after checking the referenced document.

```csv
syllabus,year,session,component,variant,source,provenance,verified,A,B,C,D,E
```

Identical sets are skipped. Edit existing thresholds in Settings to resolve a conflict. For threshold CSV, verification is set by the person preparing the import.
