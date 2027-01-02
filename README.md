# CIE Past Paper Tracker

Track Cambridge International AS and A-level past papers on your own computer. Save marks and drafts, tag questions with syllabus topics, and review your progress. The Error Log collects missed marks and revision notes. It exports PDF and Markdown and supports LaTeX equations. Your study data stays on your device.

**Desktop Preview 2.5** is available from the `public/desktop` branch. [Release notes](docs/desktop-preview-2-5.md)

| Platform | Testing status |
| --- | --- |
| Linux | Source installation and desktop regression coverage. |
| macOS | Source installation and launcher regressions pass in CI. Preview 1 also passed native browser smoke tests. |
| Windows | Windows 11 x64 source installation verified. Python 3.13 and 3.14 x64 passed native CI. [Verification record](docs/windows-testing.md) |

Grades are for individual papers. The tracker does not calculate an overall AS or A Level grade. Automatic threshold lookup requires internet access and a compatible `pdftotext` command. Use manual entry if a table needs review.

Android development is [paused at Stage 8.3](docs/android-roadmap.md#resuming-android).

## 1. Install the required tools

You need Python **3.13 or 3.14** with SQLite, and Node.js **22.18 or newer** with npm. Python runs the tracker. Node.js and npm build the browser app during setup and some updates. Git downloads the project and makes updates easier. Poppler provides `pdftotext`, which reads Cambridge threshold PDFs. Install it if you want automatic threshold extraction.

### macOS

1. Open **Terminal** from Applications → Utilities. Paste the Homebrew installer below and follow its prompts. [Official Homebrew instructions](https://brew.sh/)

   ```sh
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```

2. Make Homebrew available in Terminal. For the default Mac shell (zsh), paste this once. If you already followed Homebrew's **Next steps** to set up your shell, skip this block.

   ```sh
   if [ -x /opt/homebrew/bin/brew ]; then
     brew_bin=/opt/homebrew/bin/brew
   else
     brew_bin=/usr/local/bin/brew
   fi
   printf 'eval "$(%s shellenv)"\n' "$brew_bin" >> "$HOME/.zprofile"
   eval "$("$brew_bin" shellenv)"
   ```

3. Install the tools. The next lines put Homebrew's Python and Node.js first in your PATH, the list of folders Terminal searches for commands. This prevents an older system Python from taking priority.

   ```sh
   brew install git python@3.14 node@24 poppler
   printf '%s\n' 'export PATH="$(brew --prefix python@3.14)/libexec/bin:$(brew --prefix node@24)/bin:$PATH"' >> "$HOME/.zprofile"
   source "$HOME/.zprofile"
   ```

4. Check the tools in the same Terminal. `python3` should show **3.14.x** for the steps above. Node should show **v24.x**, and npm and `pdftotext` should print versions.

   ```sh
   git --version
   command -v python3
   python3 --version
   python3 -c 'import sqlite3; print(sqlite3.sqlite_version)'
   node --version
   npm --version
   pdftotext -v
   ```

If `python3` still picks an older version, use `"$(brew --prefix python@3.14)/bin/python3.14" desktop.py setup` in step 2 below. If `node` or `npm` is missing, setup cannot build the app. If `pdftotext` is missing, the tracker can find the official PDF but cannot read its marks. You can still enter thresholds by hand.

### Windows and Linux

Follow the numbered [Windows PowerShell](docs/install-dependencies.md#windows) or [Linux terminal](docs/install-dependencies.md#linux) steps, then return here.

## 2. Clone and set up the tracker

In **Terminal** on macOS or Linux, or **PowerShell** on Windows, paste these lines. They download the project and enter its folder. Run later commands from that folder.

```sh
git clone --branch public/desktop https://github.com/Hyp3rL1ght/cie-paper-tracker.git
cd cie-paper-tracker
```

Run setup once. It needs internet access and installs the app's Python packages inside this folder, in `.venv`. You can leave your system Python packages alone.

**macOS and Linux**

```sh
python3 desktop.py setup
```

**Windows**

Use Python 3.14 x64 with Node.js 24 LTS for a new installation. Python 3.13 x64 is also CI-qualified. Substitute `py -3.13` in the setup command if using it. Preview 2.5 runs from a Git checkout with the listed prerequisites. Windows installer packaging is the next stage.

```powershell
py -3.14 desktop.py setup
```

### Optional: install from a Release ZIP

On the [GitHub Releases page](https://github.com/Hyp3rL1ght/cie-paper-tracker/releases), choose a published release and download **Assets → Source code (zip)**. Extract it into a new folder. In Terminal or PowerShell, type `cd ` followed by the full path of the extracted folder in quotes and press Enter. Run the setup command above from the folder that contains `desktop.py`.

The source ZIP was tested on Linux. It still needs a separate test on macOS. You can skip the Git install and the `git clone` command for this option. Install the other required tools, then start the tracker below.

A ZIP folder cannot use `git pull`. To move to a new release, download and extract it into another folder and [transfer your records with a full backup](docs/workspaces.md#update-from-a-release-zip). Keep the old folder until you check your records and PDFs in the new one.

## 3. Start and stop the tracker

**Start in the terminal** with `./start.sh` on macOS or Linux, or `.\start.cmd` on Windows. Open [http://127.0.0.1:8080](http://127.0.0.1:8080) in your browser. Press **Ctrl+C** in the terminal to stop. After setup, the tracker runs offline.

### Enable your subjects on first launch

1. Choose **Light**, **Dark** or **System**. Changes take effect immediately.
2. Choose the subjects you study and select **Continue**.
3. Set the examination year, pathway, paper combination and optional series for each subject.
4. Review the syllabus editions and choose **Finish setup**. The tracker enables your subjects, adds documented past-paper variants and imports the applicable syllabus topics and subtopics.

Use **Skip setup** to start with an empty workspace. Reopen the wizard from **Settings → Subjects → Start subject setup** while the workspace is unused. Use **Settings → Subjects** to manage subjects in a workspace you already use. Updates keep your existing records and syllabus selections.

The wizard lists bundled examination years from the current local calendar year onward. Settings retains historical editions. For Biology, Chemistry and Physics, practical Paper 3 starts unchecked. Enable or disable it later in **Settings → Components & variants**. Disabling hides its presets when adding a paper and keeps recorded papers and attempts. It saves series as part of your setup choices. Variant presets come from historical Cambridge component tables, including the [November 2025 tables](https://www.cambridgeinternational.org/programmes-and-qualifications/cambridge-advanced/cambridge-international-as-and-a-levels/grade-threshold-tables/november-2025/). Confirm the exact code on each past paper and add it when needed.

| Subject | Bundled syllabus editions |
| --- | --- |
| Mathematics (9709) | 2026–2027, 2028–2030 |
| Physics (9702) | 2025–2027, 2028–2030 |
| Chemistry (9701) | 2025–2027, 2028–2030 |
| Further Mathematics (9231) | 2026–2027, 2028–2030 |
| Computer Science (9618) | 2026, 2027–2029 |
| Biology (9700) | 2025–2027, 2028–2030 |
| Economics (9708) | 2023–2025, 2026–2028, 2029 |
| Business (9609) | 2023–2025, 2026–2028, 2029 |
| Psychology (9990) | 2024–2026, 2027, 2028–2030 |

### Appearance and workspace name

**Settings → Appearance** changes the desktop installation’s appearance across workspaces. Dark is the default. System follows your operating system. The saved preference lives under the installation’s ignored `.desktop/` directory.

**Settings → Workspace** shows the active directory and lets you change the display name shown in the sidebar. It defaults to the folder name. A full backup carries a custom name to the restore destination. Backups without a custom name use the destination folder name.

### Run in the background

This is optional. Stop the terminal session before trying it. The first command starts the tracker and opens your browser. The second command stops it when you are done.

| | Start in the background | Stop the background tracker |
| --- | --- | --- |
| macOS and Linux | `./start.sh --background` | `./start.sh --stop` |
| Windows | `.\start.cmd --background` | `.\start.cmd --stop` |

On Windows you can also double-click `launch-desktop.cmd` and `stop-desktop.cmd`. If port 8080 is busy, add `--port 8082` when starting and stopping, and use the browser address shown by the launcher. Background logs are in `.desktop/8080.log` by default.

## Update an existing Git installation

If the tracker is running in a terminal, press **Ctrl+C** there first. In the tracker folder, run these commands in order. They stop any background instance, download the published changes, then prepare and start the updated tracker.

**macOS and Linux**

```sh
./start.sh --stop
git pull --ff-only
./start.sh --update
```

**Windows**

```powershell
.\start.cmd --stop
git pull --ff-only
.\start.cmd --update
```

If the workspace uses an older database schema, include its path explicitly. For the default workspace on Windows, run `.\start.cmd --update --data-dir data`. On Linux or macOS, run `./start.sh --update --data-dir data`. Export a full backup before upgrading an existing workspace. The migration also creates a verified recovery point.

Add `--background` to the update command if you want the tracker to run in the background. If you use another workspace or port, use the same `--data-dir` and `--port` when stopping and updating. On macOS, if the update still fails after stopping, use the full workspace path. For the default workspace, use `./start.sh --update --data-dir "$PWD/data"`. This helped during initial testing. The cause is still unknown. [Update troubleshooting](docs/development.md#update-troubleshooting)

## Workspaces and migration

A **workspace** is the folder that holds your records and PDFs. The default is `data/` inside the tracker folder. Use `--data-dir` to open a different folder. For instance, `./start.sh --data-dir data-preview --port 8082` opens a separate test workspace. On Windows, replace `./start.sh` with `.\start.cmd`. Changing folders does not copy or transfer your records.

Back up before moving study data or upgrading an older database. Stop every tracker that uses the source folder. Keep your original workspace and any recovery files until you have checked the new copy. A full restore replaces the data in its destination.

- [Back up and restore](docs/workspaces.md#back-up-and-restore)
- [Update an older database or make a safe migrated copy](docs/workspaces.md#upgrade-a-desktop-workspace-schema)
- [Move an existing Docker workspace to native desktop](docs/workspaces.md#move-from-docker-to-native)

## More help

- [Using the tracker: all seven tabs, syllabus topics, LaTeX and exports](docs/desktop-guide.md)
- [macOS preview smoke-test checklist](docs/development.md#macos-preview-checklist)
- [Desktop roadmap and verification history](docs/desktop-roadmap.md)
- [Legacy Docker and Tailscale setup](docs/legacy-docker.md)
