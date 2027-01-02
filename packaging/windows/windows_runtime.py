"""Launch the prebuilt Windows desktop runtime using its private CPython."""

import argparse
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import desktop
import desktop_background as background
import desktop_update
from desktop_console import report

APP = Path(__file__).resolve().parent
PAYLOAD = APP.parent
PYTHON = PAYLOAD / "runtime" / "python.exe"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--data-dir", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stop", action="store_true")
    mode.add_argument("--foreground", action="store_true")
    mode.add_argument(
        "--migrate",
        action="store_true",
        help="Migrate a stopped, explicitly selected workspace",
    )
    mode.add_argument("--background-child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.migrate and args.data_dir is None:
        parser.error("--migrate requires --data-dir")

    try:
        if (
            sys.platform != "win32"
            or Path(sys.executable).resolve() != PYTHON.resolve()
            or not sys.flags.isolated
        ):
            raise RuntimeError("Start the packaged tracker with Launch Tracker.cmd.")

        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data or not Path(local_app_data).is_absolute():
            raise RuntimeError("The Windows Local AppData directory is unavailable.")
        profile = (Path(local_app_data) / "CIE Paper Tracker").resolve()
        if profile.is_relative_to(PAYLOAD) or PAYLOAD.is_relative_to(profile):
            raise ValueError(
                "Keep the runtime folder separate from CIE Paper Tracker's Local AppData folder."
            )
        profile.mkdir(parents=True, exist_ok=True)
        background.RUNTIME = profile / "run"

        workspace = (
            args.data_dir
            or Path(os.environ.get("TRACKER_DATA") or profile / "workspace")
        ).resolve()
        reserved = (
            PAYLOAD,
            profile,
            profile / "run",
            profile / "logs",
            profile / "settings",
        )
        if any(path.is_relative_to(workspace) for path in reserved) or any(
            workspace.is_relative_to(path) for path in reserved if path != profile
        ):
            raise ValueError(
                "Select a workspace outside the runtime, settings and log directories."
            )

        os.environ["TRACKER_DATA"] = str(workspace)
        os.environ["TRACKER_APPEARANCE_FILE"] = str(profile / "settings" / "appearance")
        os.environ["TRACKER_BUNDLED_PDFTOTEXT"] = str(
            PAYLOAD / "tools" / "pdftotext.exe"
        )
        if args.stop:
            if background.stop(args.port):
                desktop_update.wait_for_server_stop(args.port)
        elif args.migrate:
            with desktop_update.lock(background.RUNTIME / "prepare.lock"):
                desktop.migrate_workspace(workspace, explicit_workspace=True)
        elif args.foreground or args.background_child:
            desktop.serve(
                args.port,
                workspace,
                background=args.background_child,
                migration_hint="Launch Tracker.cmd --migrate",
            )
        else:
            background.launch(
                args.port,
                workspace,
                not args.no_browser,
                child_command=[str(PYTHON), "-B", "-u", str(Path(__file__).resolve())],
                log_dir=profile / "logs",
            )
    except (
        ImportError,
        OSError,
        RuntimeError,
        ValueError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        report(f"Tracker: {exc}", error=True)
        return 1
    except KeyboardInterrupt:
        return 130 if args.migrate else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
