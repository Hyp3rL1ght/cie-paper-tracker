# Desktop roadmap

The default branch, `public/desktop`, starts at `bc242ec`, the host-verified Android Stage 8.3 checkpoint. The browser build uses the existing HTTP API. Pairing is opt-in and the incremental exchange listener requires explicit Stage 8 configuration and an isolated workspace. Keep the SQLite migrations, journal and shared data contracts compatible where practical. Android feature parity is outside the desktop roadmap.

1. **Docker-free desktop operation.** Add native startup, automated project dependency setup and a GitHub clone-and-run workflow. Keep Docker optional.
2. **Desktop distribution.** W1 Windows source compatibility is complete. W2 standalone Windows runtime packaging is next. [Approved Windows roadmap](windows-roadmap.md)
3. **Automatic topic population.** Use a versioned syllabus catalogue to populate topics by subject in official syllabus order.
4. **Error Log.** Compile lost marks and multiline question notes in syllabus order. Support optional error classification and offline PDF and Markdown exports.
5. **Classmate beta.** Gather feedback from classmates using the desktop build.
6. **UI/UX polish.** Add application-wide light, dark and system-default theme preferences. Persist the preference and apply changes immediately across pages, charts, dialogs, and navigation. Verify contrast, focus visibility and accessible states in each theme. Keep PDF exports printer-friendly across themes.

Automatic synchronisation, handwritten notes and further Android work are deferred. Stages 8.4 and 8.5 remain pending. [Android resumption instructions](android-roadmap.md#resuming-android)

## macOS testing preview · 29 December 2026

**Ready for distribution.** The final native macOS smoke tests passed on `ab230bc` on `public/desktop`. They covered the frontend build and launch, existing data preservation, syllabus topic selection and tagging, Error Log classification and filtering, LaTeX Edit and Preview, repeated calligraphic equations, mhchem, PDF and Markdown exports, offline operation, and restart persistence. [Verification record and known limitations](development.md#macos-preview-verification)

Initial Mac testing uncovered problems with an older Python first in the shell, missing Node.js or npm, and missing Poppler. The setup guide covers these prerequisites. Stopping the running instance before updating and selecting the workspace by absolute path was a workaround. Its cause is still unknown.

Linux Firefox verified LaTeX preview, Error Log, vector PDF and raw Markdown export, including the calligraphic glyph fix at `bd5a936`. A source ZIP from that checkpoint also passed clean setup and launch on Linux with a disposable workspace. The extracted folder had no `.git` directory, and Git was absent from the command search path.

At least one February/March 2026 threshold extraction failed during Mac testing while other sessions worked. The cause is unconfirmed. At that checkpoint native Windows verification and independent macOS source ZIP testing were pending. The Android pairing rollback test failure remains open, and Android stays paused at the host-verified Stage 8.3 checkpoint `bc242ec`.

## Docker-free desktop progress

The [native setup and launch scripts](../README.md#2-clone-and-set-up-the-tracker) build the frontend during setup and run the existing FastAPI app on loopback. SQLite, attachment paths, backup format and migration guards are shared with Docker. Native startup bypasses optional pairing and private hosting configuration.

Attachment and recovery writes propagate directory flush errors. Windows uses a directory handle with `FlushFileBuffers` and other supported platforms use directory `fsync`. Physical recovery copies flush file contents and directories before publication. [Windows directory flush reference](https://sqlite.org/bugs/artifact/f3c68ddcbc54c93f)

- Linux passed fresh and repeated setup, a loopback-only launch without Node on PATH, port conflict and repeated launch checks, marking, PDF attachment, restart persistence, restore and clean shutdown. The default workspace rejected a legacy database, and a disposable v1 copy migrated to v4 with a verified recovery point.
- 39 focused Python tests and two frontend suites passed. Ruff, ESLint, TypeScript and the Vite production build passed. The loaded dashboard was checked in Firefox at 1440 and 390 pixels. Graphify was refreshed incrementally.
- Pinned Python wheels resolved for Windows x64 with Python 3.14. At this earlier checkpoint, Windows setup and NTFS recovery and macOS startup were both pending. Standalone packaging follows in desktop distribution.

### Legacy workspace startup fix

The repository's native workspace was on SQLite schema 1. The launcher now points users at `--migrate-copy` when a protected workspace needs schema 4. The command verifies a fresh copy, applies the existing migrations to it and retains the recovery point. Use `--data-dir` to launch the new workspace. The workspace guide also records the Docker full-backup transfer to native. [Migration and transfer instructions](workspaces.md#migrate-an-older-native-workspace)

The real source was inspected read-only. An isolated copy migrated from 1 to 4 and served the original study records before clean shutdown. Original file contents and modification times matched. The 38 focused migration and storage tests passed, including portable restore with shared PDFs. Graphify was refreshed incrementally.

### Docker source and background launcher

Read-only inspection confirmed that the production Docker named volume and the repository's native data are different workspaces. The production records remain in the Docker volume, and the native workspace also has distinct records. Restore Docker's full export into a new native workspace and retain both original workspaces. [Docker transfer instructions](workspaces.md#move-from-docker-to-native)

The background launcher opens the system browser, reuses a healthy tracker for the selected workspace, logs under `.desktop/` and provides authenticated graceful shutdown. The foreground launcher remains available. Linux smoke checks covered launch, browser invocation, foreground and background reuse, workspace and port conflicts, and graceful shutdown. Fifteen focused Python tests passed. The Windows launch and stop scripts were later verified in W1. [Background launch instructions](../README.md#run-in-the-background)

### 2028 syllabus catalogue

The desktop bundle covers these official Cambridge editions. The catalogue records PDF checksums, revision numbers, correction-sheet links and topic page references. It contains headings and component applicability. It works offline.

| Subject | Bundled edition | Earlier years sharing entries |
| --- | --- | --- |
| Physics 9702 | [2028–2030](https://www.cambridgeinternational.org/Images/744626-2028-2030-syllabus.pdf) | 2025–2027 |
| Chemistry 9701 | [2028–2030](https://www.cambridgeinternational.org/Images/744624-2028-2030-syllabus.pdf) | None. The earlier edition differs. |
| Mathematics 9709 | [2028–2030](https://www.cambridgeinternational.org/Images/744634-2028-2030-syllabus.pdf) | 2026–2027 |
| Further Mathematics 9231 | [2028–2030](https://www.cambridgeinternational.org/Images/744603-2028-2030-syllabus.pdf) | 2026–2027 |
| Computer Science 9618 | [2027–2029](https://www.cambridgeinternational.org/Images/721397-2027-2029-syllabus.pdf) | 2027 in the same edition, plus 2026 |

The earlier-year comparison covered numbered headings, their hierarchy and paper availability. Typography-only changes do not create new entries. Official updates were checked for changes to syllabus content and assessment routes. Science practical papers use the practical-skill headings. Computer Science Paper 4 filters out the low-level and declarative programming entries.

Schema 5 adds subject selections and links to existing topic UUIDs. Guarded migration leaves study documents and journal history intact. Preview and apply reconcile existing topics without reassigning mark rows. Full backups round-trip the catalogue links and still accept older backups. All 47 focused Python tests and both frontend test suites passed. Firefox verified the 2028 Mathematics setup and ordered paper-specific marking choices over loopback at desktop and narrow widths. [Setup and upgrade instructions](desktop-guide.md#populate-syllabus-topics)

Population now uses main topics across all five subjects. The full catalogue still records the hierarchy. Existing subtopic links remain available as historical tags, and analytics groups their marks under the corresponding main heading. Ordinary labels omit edition details. This refinement uses the existing schema and backup format. All 43 focused Python tests and both frontend suites passed. Firefox verified the rollup and the saved subtopic in marking.

Mathematics and Further Mathematics now populate the topics directly beneath each selected paper heading. Existing links to those headings remain historical, with their marks reported separately from specific topics. The other three subjects retain main-topic population. Display labels use the official titles, while the catalogue retains numbering and order. All 44 focused Python tests and both frontend suites passed. Firefox verified the grouped preview, historical analytics and the saved marking tag.

The shared catalogue rule also expands science practical papers into their official skill headings. Physics and Chemistry use the stated skill groups for AS Paper 3 and A2 Paper 5. Biology has the same practical heading structure and remains outside the bundled catalogue. Topic labels keep official subheading numbers, with edition metadata available in syllabus setup. [Physics practical assessment](https://www.cambridgeinternational.org/Images/744626-2028-2030-syllabus.pdf#page=42) · [Chemistry practical assessment](https://www.cambridgeinternational.org/Images/744624-2028-2030-syllabus.pdf#page=58) · [Biology practical assessment](https://www.cambridgeinternational.org/Images/744622-2028-2030-syllabus.pdf#page=52)

Rebuilt the installed frontend and checked the Settings topic list in Firefox with disposable data. All 45 focused Python tests and both frontend suites passed. Existing practical-paper tags are retained for history and backup.

### Incremental desktop updates

Stop the running instance before pulling release changes. Run `./start.sh --update` on Linux or macOS, or `.\start.cmd --update` on Windows. Keep the usual workspace, port and launch options. The launcher fingerprints Python and Node dependency inputs, frontend sources and build output, backend code and the syllabus catalogue. It records successful preparation locally and retries interrupted steps. Documentation edits skip the toolchain. [Update and failure handling](../README.md#update-an-existing-git-installation)

An older SQLite database needs an explicit `--data-dir`. Stop all processes using that workspace and use the existing verified backup and migration path through `--update`. A matching background instance on the selected port can shut down automatically. Interrupted migrations can be retried against the same path. Keep the recovery point and use a new workspace for recovery if verification fails. [Migration and recovery](workspaces.md#upgrade-a-desktop-workspace-schema)

Linux smoke tests used disposable workspaces and covered background reuse and restart, foreground startup without Node on PATH, selective preparation, failed-build retry, and schema 1 to 5 migration with a verified recovery copy. The five updater regressions, three JavaScript suites, Ruff, ESLint, TypeScript and the production build passed. The full Python suite retained the existing pairing test failure in `test_v2_rollback_and_repeat`, reproduced on the starting commit.

- [ ] Verify macOS workspace locking, migration and recovery separately from the preview smoke tests.
- [x] W1 complete. Native Windows setup, batch launch and shutdown, incremental update, exclusive workspace locking and verified recovery on NTFS. [W1 verification record](windows-testing.md)

### Question notes and Error Log

The seventh desktop tab shows saved notes from question and subquestion rows. It includes drafts, full-mark answers and retakes. The page groups existing primary topic links in syllabus order, rolls historic subtopics into their catalogue groups, and links directly to the original attempts. Search and filters work offline. [Usage and verification steps](desktop-guide.md#question-notes-and-error-log)

The milestone uses the existing `attempts.rows[].note` string and the existing revision, SQLite schema and portable backup format. It needs no migration or incremental updater change. The shared record format remains compatible with the paused Android implementation. That build still has a single-line note editor, so multiline display and editing need validation before claiming Android support. Android UI, storage and synchronisation work remain deferred.

Firefox on Linux verified marking, draft restart, attempt links, source deletion and backup/restore at 1440 and 390 pixels using disposable data. The native incremental updater rebuilt the frontend and retained the notes at schema 5.

The marking picker now offers all populated topics for the subject's edition, including on older papers. Mathematics and Further Mathematics show unnumbered subtopic titles and use paper headings to distinguish repeated titles. Linux Firefox verified both subjects with disposable data, including topic changes reflected in Topics, Analytics and Error Log.

Desktop classification uses the existing question category string. Legacy custom labels appear under Other. PDF and Markdown share a single report with scope, filters, optional counts and notes-only selection. PDF uses pinned pdfmake and local fonts, so a normal incremental update installs the dependency and rebuilds the frontend. The SQLite schema and portable backup format need no changes.

Linux Firefox verified direct downloads in both formats for all three scopes. The reports matched on counts, topic order and question details. Long notes wrapped over numbered A4 pages, and the browser used only local resources. An isolated incremental update installed the dependency and retained saved classifications at schema 5.

- Basic mathematical notation is available in desktop question notes, the Error Log, vector PDF and editable Markdown. The shared, local MathJax renderer supports inline and display equations and mhchem. Stored notes remain plain text.
- Linux Firefox verified Edit and Preview, restart and backup restore, raw-text search, narrow layouts and offline downloads. The A4 PDF used vector paths and wrapped a long display equation. A disposable Linux update installed the locked dependencies and preserved raw notes at schema 5.
- [x] Native macOS testing preview smoke tests for marking, the Error Log, LaTeX and exports on `ab230bc`.
- [ ] Verify those workflows on native Windows.
- [ ] Visual equation editing, insertion toolbars, syntax highlighting, autocomplete, handwriting recognition, image notes, and full Markdown editing.
- [x] Desktop light, dark and system appearance settings.
- [ ] Automatic mistake analysis.

### Desktop Preview 2

The `feature/additional-subjects` branch adds Biology 9700, Economics 9708, Business 9609 and Psychology 9990. Each has offline syllabus topics and subtopics, AS and A2 setup, full A Level setup, and paper variants drawn from Cambridge's published tables. Cambridge's per-paper marks and weightings appear in syllabus setup. Individual grades continue to use verified raw component thresholds. [Subject coverage, sources and setup](additional-subjects.md)

Linux Firefox verified syllabus setup, detailed marking, Analytics, the Error Log and both exports for all four subjects. Threshold verification covered 143 raw component rows in 12 Cambridge PDFs from the March, June and November 2025 series, plus a live June lookup for each subject. A disposable workspace from the desktop release and its portable backup kept their records at schema 5. The existing Android pairing rollback test still fails. Native macOS and Windows checks for this feature are pending.

New workspaces now start with an empty subject list. Students enable subjects in Settings and choose the syllabus they want. Updating and restoring keep existing records and syllabus selections. [Preview 2 release notes](desktop-preview-2.md)

### Desktop Preview 2.5

Desktop onboarding, appearance and workspace settings, revised Cambridge threshold PDF support, subject-filtered Settings and W1 Windows source compatibility are included. Android remains paused at Stage 8.3. W2 installer packaging is next. [Preview 2.5 release notes](desktop-preview-2-5.md)
