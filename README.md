# CIE Past Paper Tracker

Track Cambridge International AS and A-level past papers on your own computer. Save marks and drafts, tag questions with syllabus topics, and review your progress. The Error Log collects missed marks and revision notes. It exports PDF and Markdown and supports LaTeX equations. Your study data stays on your device.

| Platform | Testing status |
| --- | --- |
| Linux | Native launcher, updates and the latest LaTeX fix verified in Firefox. |
| macOS | Native smoke tests passed on `ab230bc`. The testing preview is ready to share. |
| Windows | Native setup is documented. The complete Windows workflow still needs testing. |

Development is on `public/desktop`. The latest verified application checkpoint is `ab230bc`. At least one February/March 2026 paper failed automatic threshold extraction during Mac testing. Other sessions worked, and the cause is still unknown. [Verification results and limits](docs/development.md#macos-preview-verification)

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

```powershell
py -3.14 desktop.py setup
```

### Optional: install from a Release ZIP

On the [GitHub Releases page](https://github.com/Hyp3rL1ght/cie-paper-tracker/releases), choose a published release and download **Assets → Source code (zip)**. Extract it into a new folder. In Terminal or PowerShell, type `cd ` followed by the full path of the extracted folder in quotes and press Enter. Run the setup command above from the folder that contains `desktop.py`.

The source ZIP was tested on Linux. It still needs a separate test on macOS. You can skip the Git install and the `git clone` command for this option. Install the other required tools, then start the tracker below.

A ZIP folder cannot use `git pull`. To move to a new release, download and extract it into another folder and [transfer your records with a full backup](docs/workspaces.md#update-from-a-release-zip). Keep the old folder until you check your records and PDFs in the new one.

## 3. Start and stop the tracker

**Start in the terminal** with `./start.sh` on macOS or Linux, or `.\start.cmd` on Windows. Open [http://127.0.0.1:8080](http://127.0.0.1:8080) in your browser. Press **Ctrl+C** in the terminal to stop. After setup, the tracker runs offline.

### Run in the background

This is optional. Stop the terminal session before trying it. The first command starts the tracker and opens your browser. The second command stops it when you are done.

| | Start in the background | Stop the background tracker |
| --- | --- | --- |
| macOS and Linux | `./start.sh --background` | `./start.sh --stop` |
| Windows | `.\start.cmd --background` | `.\start.cmd --stop` |

On Windows you can also double-click `launch-desktop.cmd` and `stop-desktop.cmd`. If port 8080 is busy, add `--port 8082` when starting and stopping, and use the browser address shown by the launcher. Background logs are in `.desktop/8080.log` by default.

## Update the tracker

1. Stop the tracker. Use **Ctrl+C** for a terminal session or the background stop command above. Wait for it to stop.
2. In the tracker folder, paste the commands for your system. The first downloads published changes. The second prepares the update and starts the tracker in the background.

   **macOS and Linux**

   ```sh
   git pull --ff-only
   ./start.sh --update --background
   ```

   **Windows**

   ```powershell
   git pull --ff-only
   .\start.cmd --update --background
   ```

If you normally use another workspace or port, add the same `--data-dir` and `--port` to the update command. On macOS, if an update still fails after stopping the old instance, try the full workspace path. For the default workspace, run `./start.sh --update --background --data-dir "$PWD/data"` from the tracker folder. This was a workaround in initial testing. The cause is still unknown. [Update troubleshooting](docs/development.md#update-troubleshooting)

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
