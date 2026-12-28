"""Set up and run the local desktop tracker from a source checkout."""

import argparse
import errno
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import venv
from pathlib import Path

import desktop_background

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
WINDOWS = sys.platform == "win32"
PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
HOST = "127.0.0.1"


def setup():
    if sys.version_info[:2] not in ((3, 13), (3, 14)):
        raise RuntimeError("Run setup with Python 3.13 or 3.14.")
    npm = shutil.which("npm.cmd" if WINDOWS else "npm")
    node = shutil.which("node")
    if not node or not npm:
        raise RuntimeError(
            "Install Node.js 22.18 or newer with npm and reopen the terminal."
        )
    version = subprocess.check_output([node, "--version"], text=True).strip()
    if tuple(map(int, version.removeprefix("v").split(".")[:2])) < (22, 18):
        raise RuntimeError(f"Found Node.js {version}. Install Node.js 22.18 or newer.")

    if not PYTHON.is_file():
        print("Creating the project virtual environment.", flush=True)
        venv.create(VENV, with_pip=True)
    steps = (
        (
            [
                str(PYTHON),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "-r",
                "requirements.txt",
            ],
            "Installing pinned Python dependencies failed. Check the error above and your package index access.",
        ),
        (
            [npm, "ci", "--no-audit", "--no-fund"],
            "Installing locked frontend dependencies failed. Check the error above and your npm registry access.",
        ),
        (
            [npm, "run", "build"],
            "Building the frontend failed. Check the build output above.",
        ),
    )
    for command, failure in steps:
        try:
            subprocess.run(command, check=True)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(failure) from exc
    launcher = r".\start.cmd" if WINDOWS else "./start.sh"
    print(f"Setup complete. Run {launcher} to start the tracker.")


def require_setup():
    if Path(sys.prefix).resolve() != VENV:
        raise RuntimeError(
            "Desktop setup is incomplete. Run the README setup command, then use the launch script."
        )


def migrate_copy(source, destination):
    from backend import recovery, store

    if store.protected_path(destination):
        raise ValueError("Choose a new destination outside the protected live paths.")
    if destination.exists():
        raise ValueError(
            f"Destination already exists: {destination}. Choose a new directory."
        )
    if (source / recovery.COPY_MARKER).exists():
        raise ValueError(
            "The source is an incomplete migration copy. Use the original workspace."
        )
    version = recovery.offline_schema(source)
    target = len(store.MIGRATIONS)
    if not 1 <= version < target:
        raise ValueError(
            f"Schema {version} cannot be migrated by this release (schema {target})."
        )

    print(
        f"Copying {source} to {destination} for migration from schema {version} to {target}.",
        flush=True,
    )
    recovery.copy_offline_workspace(source, destination)
    store.initialize()
    (destination / recovery.COPY_MARKER).unlink()
    recovery.sync_dir(destination)
    launcher = r".\start.cmd" if WINDOWS else "./start.sh"
    print(
        f'Migration verified. Start the copy with {launcher} --data-dir "{destination}"'
    )


def serve(port, background=False):
    if not (ROOT / "dist/index.html").is_file():
        raise RuntimeError(
            "Frontend build is missing. Run the README setup command again."
        )
    try:
        import uvicorn

        from backend import recovery, store
    except ImportError as exc:
        raise RuntimeError(
            "Python dependencies are missing. Run the README setup command again."
        ) from exc

    workspace = store.ROOT
    if (workspace / recovery.COPY_MARKER).exists():
        raise RuntimeError(
            "This migration copy is incomplete. Retry from the original workspace with a new destination."
        )
    if (
        store.protected_path(workspace)
        and (workspace / recovery.WORKSPACE_DB).is_file()
        and not recovery.sqlite_sidecars(workspace)
    ):
        version = recovery.offline_schema(workspace)
        if 0 < version < len(store.MIGRATIONS):
            launcher = r".\start.cmd" if WINDOWS else "./start.sh"
            raise RuntimeError(
                f"Workspace schema {version} needs a verified migration copy (schema {len(store.MIGRATIONS)}). "
                f"Stop any tracker using this workspace, then run {launcher} --migrate-copy data-native. "
                f"Launch the new workspace with {launcher} --data-dir data-native."
            )

    # Desktop startup is loopback-only even in an Android or Docker dev shell.
    for name in (
        "PAIR_DEPLOYMENT",
        "TRACKER_TAILSCALE_HOST",
        "TRACKER_TAILSCALE_ORIGIN",
    ):
        os.environ.pop(name, None)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if WINDOWS:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((HOST, port))
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EADDRINUSE, 10013, 10048):
                raise RuntimeError(
                    f"{HOST}:{port} is in use or reserved. If the tracker is already open, "
                    f"use http://{HOST}:{port}. Otherwise stop the other service or pass --port 8082."
                ) from exc
            raise

        try:
            from backend.main import app
        except ImportError as exc:
            raise RuntimeError(
                "Python dependencies are incomplete. Run the README setup command again."
            ) from exc

        print(
            f"Tracker at http://{HOST}:{port} after startup. Press Ctrl+C to stop.",
            flush=True,
        )
        print(f"Workspace directory: {workspace}", flush=True)
        server = uvicorn.Server(uvicorn.Config(app, proxy_headers=False, lifespan="on"))
        app.state.desktop_instance = {
            "checkout": desktop_background.identifier(ROOT),
            "workspace": desktop_background.identifier(workspace),
            "background": background,
        }
        if background:
            token = desktop_background.publish_token(port)

            def shutdown():
                server.should_exit = True

            app.state.desktop_control = (token, shutdown)
        server.run(sockets=[listener])
        if not server.started:
            raise RuntimeError(
                "Workspace startup failed. See the error above for the database or storage issue."
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "setup", help="Install locked dependencies and build the frontend"
    )
    start = commands.add_parser("start", help="Run the local tracker in the foreground")
    start.add_argument(
        "--port", type=int, default=8080, help="Local port (default: 8080)"
    )
    start.add_argument(
        "--data-dir", type=Path, help="Workspace directory (overrides TRACKER_DATA)"
    )
    mode = start.add_mutually_exclusive_group()
    mode.add_argument(
        "--migrate-copy",
        type=Path,
        metavar="NEW_DIRECTORY",
        help="Copy and migrate a stopped workspace without starting a server",
    )
    mode.add_argument(
        "--background",
        action="store_true",
        help="Start or reopen the tracker in the system browser",
    )
    mode.add_argument(
        "--stop", action="store_true", help="Stop the background tracker on this port"
    )
    mode.add_argument("--background-child", action="store_true", help=argparse.SUPPRESS)
    start.add_argument(
        "--no-browser",
        action="store_true",
        help="Skip opening the browser in background mode",
    )
    args = parser.parse_args()
    if args.command == "start" and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    os.chdir(ROOT)
    try:
        if args.command == "setup":
            setup()
        else:
            require_setup()
            workspace = (
                args.data_dir or Path(os.environ.get("TRACKER_DATA", "data"))
            ).resolve()
            if args.migrate_copy is not None:
                if args.migrate_copy.is_symlink() or args.migrate_copy.is_junction():
                    raise ValueError(
                        "Choose a new destination that is not a filesystem link."
                    )
                destination = args.migrate_copy.resolve()
                os.environ["TRACKER_DATA"] = str(destination)
                migrate_copy(workspace, destination)
            elif args.stop:
                desktop_background.stop(args.port)
            elif args.background:
                desktop_background.launch(args.port, workspace, not args.no_browser)
            else:
                os.environ["TRACKER_DATA"] = str(workspace)
                serve(args.port, background=args.background_child)
    except (
        ImportError,
        OSError,
        RuntimeError,
        ValueError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        print(f"Tracker: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0 if args.command == "start" and args.migrate_copy is None else 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
