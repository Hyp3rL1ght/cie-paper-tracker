# CIE Paper Tracker · Desktop Preview 2.5

- **Start with guided setup.** A fresh workspace opens an offline wizard for appearance, subjects and syllabus choices. Existing workspaces retain their records and skip first-run setup. The wizard is also available from Settings.
- **Personalise the desktop.** Choose light, dark or system appearance and give a workspace a display name without moving its files.
- **Manage one subject at a time.** Settings filters Components & variants and Syllabus topics by subject. Add forms start with the selected subject, topic counts include historical tags, and Paper 3 practical controls remain available across subjects.
- **Use revised Cambridge tables.** Automatic threshold lookup supports the newer raw component layout and Windows file-based PDF extraction. Uncertain results still require manual review.
- **Run from source on Windows.** W1 covers the Windows 11 x64 Git install, PowerShell and Explorer launchers, authenticated shutdown, updates and NTFS recovery. Python 3.13 and 3.14 x64 passed native CI. Use Python 3.14 and Node.js 24 LTS for a fresh install. [Native verification](windows-testing.md)

Use the [Git installation or update instructions](../README.md#update-an-existing-git-installation). Export a full backup before moving an older workspace to the current SQLite schema. An older database requires an explicit workspace path during update. [Workspace and recovery guide](workspaces.md)

Windows still uses a source checkout with separately installed tools. W2 standalone runtime packaging is next. Windows 10 and installer behavior have yet to be qualified. The macOS source ZIP has yet to receive an independent smoke test. Android development remains paused at Stage 8.3.
