# Desktop roadmap

`feature/desktop-first` starts at `bc242ec`, the host-verified Android Stage 8.3 checkpoint. The browser build uses the existing HTTP API. Pairing is opt-in and the incremental exchange listener requires explicit Stage 8 configuration and an isolated workspace. Keep the SQLite migrations, journal and shared data contracts compatible where practical. Android feature parity is outside the desktop roadmap.

1. **Docker-free desktop operation.** Add native startup, automated project dependency setup and a GitHub clone-and-run workflow. Keep Docker optional.
2. **Desktop distribution.** Prioritise Windows, then macOS and Linux, with minimal installation steps.
3. **Automatic topic population.** Use a versioned syllabus catalogue to populate topics by subject in official syllabus order.
4. **Error log.** Support a question-level Notes field and compile topic and subject error logs in syllabus order, with PDF export.
5. **Classmate beta.** Gather feedback from classmates using the desktop build.

Automatic synchronisation, handwritten notes and further Android work are deferred. Stages 8.4 and 8.5 remain pending. [Android resumption instructions](android-roadmap.md#resuming-android)

## Docker-free desktop progress

The [native setup and launch scripts](../README.md#start-directly-on-this-machine) build the frontend during setup and run the existing FastAPI app on loopback. SQLite, attachment paths, backup format and migration guards are shared with Docker. Native startup bypasses optional pairing and private hosting configuration.

Attachment and recovery writes propagate directory flush errors. Windows uses a directory handle with `FlushFileBuffers` and other supported platforms use directory `fsync`. Physical recovery copies flush file contents and directories before publication. [Windows directory flush reference](https://sqlite.org/bugs/artifact/f3c68ddcbc54c93f)

- Linux passed fresh and repeated setup, a loopback-only launch without Node on PATH, port conflict and repeated launch checks, marking, PDF attachment, restart persistence, restore and clean shutdown. The default workspace rejected a legacy database, and a disposable v1 copy migrated to v4 with a verified recovery point.
- 39 focused Python tests and two frontend suites passed. Ruff, ESLint, TypeScript and the Vite production build passed. The loaded dashboard was checked in Firefox at 1440 and 390 pixels. Graphify was refreshed incrementally.
- Pinned Python wheels resolved for Windows x64 with Python 3.14. Native Windows setup and NTFS recovery, and native macOS startup, still need smoke tests. Standalone packaging follows in desktop distribution.

### Legacy workspace startup fix

The repository's native workspace was on SQLite schema 1. The launcher now points users at `--migrate-copy` when a protected workspace needs schema 4. The command verifies a fresh copy, applies the existing migrations to it and retains the recovery point. Use `--data-dir` to launch the new workspace. The README also records the Docker full-backup transfer to native. [Migration and transfer instructions](../README.md#migrate-an-older-native-workspace)

The real source was inspected read-only. An isolated copy migrated from 1 to 4 and served the original study records before clean shutdown. Original file contents and modification times matched. The 38 focused migration and storage tests passed, including portable restore with shared PDFs. Graphify was refreshed incrementally.

### Docker source and background launcher

Read-only inspection confirmed that the production Docker named volume and the repository's native data are different workspaces. The production records remain in the Docker volume, and the native workspace also has distinct records. Restore Docker's full export into a new native workspace and retain both original workspaces. [Docker transfer instructions](../README.md#move-from-docker-to-native)

The background launcher opens the system browser, reuses a healthy tracker for the selected workspace, logs under `.desktop/` and provides authenticated graceful shutdown. The foreground launcher remains available. Linux smoke checks covered launch, browser invocation, foreground and background reuse, workspace and port conflicts, and graceful shutdown. Fifteen focused Python tests passed. The Windows launch and stop scripts still need native verification. [Background launch instructions](../README.md#run-without-a-terminal)
