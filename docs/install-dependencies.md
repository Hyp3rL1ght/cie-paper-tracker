# Install the tools on Windows or Linux

For a Mac, follow the [macOS steps in the README](../README.md#macos). After installing the tools, [clone the tracker and run setup](../README.md#2-clone-and-set-up-the-tracker). Setup installs the app's Python packages into its own environment. It does not need a global pip install.

## Windows

For Windows 11 x64, use Python 3.14 x64 and Node.js 24 LTS. The W1 CI matrix qualified both Python 3.13 and 3.14 x64 with Node.js 24.11.1. Poppler is optional for core offline use. Install it if you want automatic threshold PDF extraction.

1. Open **PowerShell** from the Start menu. Make sure WinGet is available by running `winget --version`. If Windows cannot find it, install or update App Installer and reopen PowerShell. [Microsoft's WinGet installation guide](https://learn.microsoft.com/windows/package-manager/winget/)

2. Paste these commands to install Git, the Python install manager, Node.js with npm, and Poppler. Review the installer prompts as they appear.

   ```powershell
   winget install --id Git.Git --exact --source winget
   winget install 9NQ7512CXL7T --exact --source msstore
   winget install --id OpenJS.NodeJS.LTS --exact --source winget
   winget install --id oschwartz10612.Poppler --exact --source winget
   ```

   [Git package](https://github.com/microsoft/winget-pkgs/tree/master/manifests/g/Git/Git) · [Python install manager](https://docs.python.org/3/using/windows.html) · [Node.js LTS package](https://github.com/microsoft/winget-pkgs/tree/master/manifests/o/OpenJS/NodeJS/LTS) · [Poppler package](https://github.com/microsoft/winget-pkgs/tree/master/manifests/o/oschwartz10612/Poppler)

3. Close and reopen PowerShell so it can find the new tools. Install the supported Python release and check the versions.

   ```powershell
   pymanager install 3.14
   git --version
   py -3.14 --version
   py -3.14 -c "import sqlite3; print(sqlite3.sqlite_version)"
   node --version
   npm.cmd --version
   pdftotext -v
   ```

   Python should show **3.14.x**, and Node.js should show **v22.18.0 or newer**. `npm.cmd` works even when PowerShell blocks the npm PowerShell script. If a Python command is missing, open **Manage app execution aliases** from Start, check the **Python install manager** and **Python (default)** entries, then reopen PowerShell. If `pdftotext` is missing, check the Poppler installation and make sure its executable folder is on your user **Path**. Reopen PowerShell and check again. You can also enter thresholds by hand.

4. Follow the [clone and setup steps](../README.md#2-clone-and-set-up-the-tracker). Use a writable local NTFS folder for study data. Recovery and attachment writes require the filesystem to confirm that data has reached disk. [Workspace and recovery guide](workspaces.md)

## Linux

1. Open **Terminal**. Choose the commands for your distribution. Use a supported Python version and leave your system's Python installation in place.

   **Debian 13:** Install Git, Python with its environment tools, and Poppler.

   ```sh
   sudo apt update
   sudo apt install git curl ca-certificates python3 python3-venv poppler-utils
   ```

   **Ubuntu 24.04:** Install the system tools, then install Python 3.14 for your user with uv. Ubuntu 24.04 ships an older system Python.

   ```sh
   sudo apt update
   sudo apt install git curl ca-certificates poppler-utils
   curl -LsSf https://astral.sh/uv/install.sh | sh
   export PATH="$HOME/.local/bin:$PATH"
   uv python install 3.14 --default
   ```

   [Debian Python environment package](https://packages.debian.org/trixie/python3.13-venv) · [uv installation and Python management](https://docs.astral.sh/uv/guides/install-python/)

   **Arch Linux and EndeavourOS:** Install Git, Python, Node.js, npm, and Poppler. If Python reports a version other than 3.13 or 3.14, use the uv steps above. You can skip step 2 if Node.js and npm are already installed at the required version.

   ```sh
   sudo pacman -Syu --needed git curl python nodejs-lts-krypton npm poppler
   ```

   [Arch Node.js package](https://archlinux.org/packages/extra/x86_64/nodejs-lts-krypton/)

2. **Debian and Ubuntu:** Install Node.js 24 and npm using nvm. nvm sets up Node.js for the current user. Run these lines in Bash.

   ```bash
   curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.7/install.sh | bash
   export NVM_DIR="$HOME/.nvm"
   . "$NVM_DIR/nvm.sh"
   nvm install 24
   ```

   If Node.js is missing when you open a new Terminal for a tracker update, load nvm again with the `export` and `. "$NVM_DIR/nvm.sh"` lines above. [Official nvm installation instructions](https://github.com/nvm-sh/nvm#install--update-script)

3. Check the tools before running tracker setup.

   ```sh
   git --version
   python3 --version
   python3 -c 'import sqlite3; print(sqlite3.sqlite_version)'
   node --version
   npm --version
   pdftotext -v
   ```

   Python should show **3.13.x or 3.14.x**, and Node.js should show **v22.18.0 or newer**. If an older system Python still takes priority after installing with uv, use `"$(uv python find --managed-python 3.14)" desktop.py setup` from inside the clone.

4. Follow the [clone and setup steps](../README.md#2-clone-and-set-up-the-tracker).
