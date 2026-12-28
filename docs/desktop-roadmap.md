# Desktop roadmap

`feature/desktop-first` starts at `bc242ec`, the host-verified Android Stage 8.3 checkpoint. The browser build uses the existing HTTP API. Pairing is opt-in and the incremental exchange listener requires explicit Stage 8 configuration and an isolated workspace. Keep the SQLite migrations, journal and shared data contracts compatible where practical. Android feature parity is outside the desktop roadmap.

1. **Docker-free desktop operation.** Add native startup, automated project dependency setup and a GitHub clone-and-run workflow. Keep Docker optional.
2. **Desktop distribution.** Prioritise Windows, then macOS and Linux, with minimal installation steps.
3. **Automatic topic population.** Use a versioned syllabus catalogue to populate topics by subject in official syllabus order.
4. **Error log.** Support a question-level Notes field and compile topic and subject error logs in syllabus order, with PDF export.
5. **Classmate beta.** Gather feedback from classmates using the desktop build.

Automatic synchronisation, handwritten notes and further Android work are deferred. Stages 8.4 and 8.5 remain pending. [Android resumption instructions](android-roadmap.md#resuming-android)

## Proposed Docker-free implementation

1. Reuse the README's native startup path. Build React with Vite and serve the output and API from one FastAPI process on `127.0.0.1:8080`. Keep pairing and private hosting off for native startup by default. Use the system browser.
2. Add a small project-local launcher with a Windows entry point. Check supported Python and Node versions, bootstrap `.venv`, install the pinned Python requirements and run `npm ci` and the frontend build during setup or updates. Launch offline after setup. Make paths independent of the caller's directory and report a busy port or missing setup clearly.
3. Keep SQLite, attachments and backups in the existing configurable workspace. Reuse backup, restore and migration guards. Windows needs a compatible approach to the POSIX directory flush in recovery and attachment writes. Verify filesystem failures and backup integrity on Windows before release. Test older schemas on disposable copies and document updates and transfer from Docker via full backup and restore.
4. Verify a fresh Windows clone through setup, marking, restart persistence, backup and restore using synthetic data. Repeat the smoke check on macOS and Linux before supporting them. Document startup, shutdown, updates and recovery. Installer packaging follows in the distribution phase.

Implementation awaits approval.
