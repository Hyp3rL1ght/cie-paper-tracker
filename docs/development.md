# Desktop development and verification

## Storage and maintenance

FastAPI serves the Vite production bundle and validates mutations with Pydantic. SQLite stores typed record documents with generated foreign keys, uniqueness constraints and transactional writes. Edits check the previously loaded record to catch stale tabs. A schema version in `PRAGMA user_version` controls migrations. PDF filenames on disk are content hashes. User filenames are download labels.

Paper deletion shows the counts of completed attempts, drafts, question rows, mistakes, PDF attachments and threshold sets. Confirm to remove these records and the paper in one SQLite transaction. If the paper or any affected record changes while the dialog is open, refresh the counts before confirming again. Shared subjects, components and topics are preserved. Physical PDF cleanup runs after the database commit and removes a file only after its last reference is gone. Backups retain their own copy.

Each tracker instance serves one workspace. The [legacy Docker guide](legacy-docker.md#private-access-with-tailscale-serve) documents optional private access for that deployment. Keep the documented loopback binding. The API checks the host and any supplied origin, requires a tracker header for writes, and serves PDFs as downloads.

React and TypeScript provide the seven desktop views. Vite and Tailwind build the stylesheet and assets locally. Recharts draws score trends and Lucide provides icons. The landscape and sleeping cat are original SVGs. Runtime fonts use the system stack. Frontend versions and transitive dependencies are locked in `package-lock.json`; Python runtime requirements are pinned in `requirements.txt`.

## Verification

```sh
.venv/bin/python -m pip install -r requirements-test.txt ruff==0.17.6
.venv/bin/python -m unittest discover -s tests -v
npm test
npm run lint
npm run build
.venv/bin/ruff check backend tests
```

Tests use temporary directories. They cover marking validation, exact grade boundaries, variant and verification mismatches, drafts, partial tracking, retakes, ordinal averages, topic aggregation, dependency protection, cascading deletion, cancellation, rollback, shared PDFs, official link and component matching, unavailable PDFs, offline cache reuse, stale updates, CSV preview and conflict rollback, full backup/restore with PDFs and persistence across processes. The build includes the TypeScript check.

Desktop Preview 2 was verified in native Linux Firefox using disposable workspaces. A new workspace started with zero subjects and showed an empty state instead of statistics on the study pages. All nine subjects were enabled and populated in Settings, then checked after restart and portable restore. The native updater rebuilt a Preview 1 checkout and preserved the workspace’s subjects, syllabus links, paper, marks, note, attached PDF and countdown setting. Firefox also retained its automatic threshold preference. The Python suite passed 85 of 86 tests. The sole failure was the existing Android pairing rollback test.

The desktop onboarding wizard is covered by temporary-workspace regression tests, including migration from schema 5, rollback, retries, and backup and restore. To run the browser scenario, build the app and provide a test-only Playwright installation. The scenario starts and stops its own tracker on an available loopback port. Set `ONBOARDING_SCREENSHOTS` to save captures. To verify without replacing a running tracker’s build, build with `npm run build -- --outDir "$isolated_build/dist"` and set `TRACKER_BUILD_ROOT="$isolated_build"` when running the scenario. The browser tests use their own appearance preference file.

```sh
browser_tools=$(mktemp -d)
npm install --prefix "$browser_tools" playwright@1.66.1
PLAYWRIGHT_BROWSERS_PATH="$browser_tools/browsers" "$browser_tools/node_modules/.bin/playwright" install chromium
PLAYWRIGHT_MODULE="$browser_tools/node_modules/playwright/index.mjs" \
  PLAYWRIGHT_BROWSERS_PATH="$browser_tools/browsers" \
  ONBOARDING_SCREENSHOTS=tmp/onboarding-screenshots node tests/onboarding.browser.mjs
```

## Update troubleshooting

- The launcher records successful preparation under the checkout's ignored `.desktop/` directory. It compares actual file contents, so it handles several pulls, local changes and reversions.
- Documentation-only changes need no installation, build or restart. Backend and syllabus catalogue changes need a restart. Frontend source and build configuration changes rebuild the bundle. Changes to pinned Python requirements run pip. Changes to the JavaScript manifest or lockfile run `npm ci` and rebuild. Missing or changed files in the bundle trigger a rebuild.
- Existing checkouts without preparation metadata run the full preparation once. The normal launch command stays offline and skips the toolchain. The update command uses Node.js only for frontend work and may need registry access when dependencies change.

If preparation fails or is interrupted, read the terminal output, let any still-running install or build finish, and rerun the same update command. The last successful preparation is kept and interrupted install or build steps are retried, even if you revert the checkout. If the background server fails to start after preparation, check the existing `.desktop/<port>.log` or run the launcher in the foreground.

## macOS preview verification

The final manual smoke tests passed on native macOS at `ab230bc` on `public/desktop`. The macOS testing preview is ready for distribution.

- The frontend built and launched. Existing study data was preserved.
- Syllabus topic selection and question tagging worked.
- The Error Log opened, and error classification and filtering worked.
- LaTeX Edit and Preview, repeated calligraphic equations, and mhchem worked.
- PDF and Markdown exports worked.
- The tracker worked offline, and saved data was still present after restart.

### Known limitations

- Automatic threshold extraction failed for at least one February/March 2026 paper. Other exam sessions worked. The cause is unconfirmed. [Manual threshold entry](desktop-guide.md#cambridge-threshold-retrieval)
- Windows 11 x64 source installations passed W1 verification. [Native results and commands](windows-testing.md)
- Source ZIP setup and launch were verified on Linux. The ZIP installation path has not been verified independently on macOS.
- The Android pairing rollback test that failed during earlier previews passed in the W1 CI matrix. Android development remains paused at Stage 8.3.
- Android development remains [paused at Stage 8.3](android-roadmap.md#resuming-android).

## macOS preview checklist

Use this checklist to repeat the smoke tests. Verify that your checkout includes `ab230bc` or the newer checkpoint you intend to test.

1. Follow the [macOS setup steps](../README.md#macos). Confirm that `python3` is 3.13 or 3.14, `node` and `npm` are available, and `pdftotext -v` works. Run setup from the checkout. Stop any running tracker from this checkout before updating.

2. Start a fresh test workspace. In Terminal, from the checkout, run:

   ```sh
   preview_workspace="$(mktemp -d /tmp/cie-preview.XXXXXX)"
   printf 'Preview workspace: %s\n' "$preview_workspace"
   ./start.sh --update --data-dir "$preview_workspace" --port 8082
   ```

   Use the printed workspace path when reopening in another Terminal window. Keep personal workspaces out of the preview.

3. Open [the preview on port 8082](http://127.0.0.1:8082). If your workspace starts empty, [enable a subject in Settings](../README.md#enable-your-subjects-on-first-launch). Populate syllabus topics, create a paper, and save a detailed draft. Give a full-mark question a multiline note with inline math, for example `$V = \mathcal{E} - Ir$` repeated in sentences. Include a display equation, `$$\ce{2 H2 + O2 -> 2 H2O}$$`, a price such as `$5.50` and an invalid command. Give a lower-scoring question a classification without a note. Verify **Preview**, then switch to **Edit** and check the original text.

4. Stop with **Ctrl+C** and reopen the same test workspace with `./start.sh --data-dir "$preview_workspace" --port 8082`. Check the saved draft and topic tags. Filter the Error Log, follow a question link back to Mark paper, and export both formats under the same filters. In the PDF, check equation placement and page margins. Confirm that invalid math shows its source and a warning. In Markdown, check the original LaTeX delimiters.

5. If testing thresholds, use a paper with an official threshold PDF. Check that the tracker extracts the marks as well as finding the PDF. Use [the backup guide](workspaces.md#back-up-and-restore) to test a full restore into another empty workspace. Stop the preview when finished.
