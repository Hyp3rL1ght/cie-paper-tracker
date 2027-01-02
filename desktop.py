"""Set up and run the local desktop tracker from a source checkout."""

import argparse
import errno
import os
import socket
import sqlite3
import subprocess
import sys
from contextlib import ExitStack, closing
from pathlib import Path

import desktop_background
import desktop_update
from desktop_console import report

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
WINDOWS = sys.platform == "win32"
PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
HOST = "127.0.0.1"
MIGRATING = ".desktop-migrating"


def setup():
    # The embeddable runtime uses the serving path. Only source setup needs venv.
    import venv

    if sys.version_info[:2] not in ((3, 13), (3, 14)):
        raise RuntimeError("Run setup with Python 3.13 or 3.14.")
    with desktop_update.lock(desktop_background.RUNTIME / "prepare.lock"):
        desktop_update.idle_ports()
        preparation = desktop_update.Preparation(ROOT)
        if not PYTHON.is_file():
            report("Creating the project virtual environment.")
            venv.create(VENV, with_pip=True)
            preparation.python = True
        preparation.prepare(PYTHON)
        preparation.finish()
    launcher = r".\start.cmd" if WINDOWS else "./start.sh"
    report(f"Setup complete. Run {launcher} to start the tracker.")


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

    report(
        f"Copying {source} to {destination} for migration from schema {version} to {target}.",
    )
    recovery.copy_offline_workspace(source, destination)
    store.initialize()
    (destination / recovery.COPY_MARKER).unlink()
    recovery.sync_dir(destination)
    launcher = r".\start.cmd" if WINDOWS else "./start.sh"
    report(
        f'Migration verified. Start the copy with {launcher} --data-dir "{destination}"'
    )


def workspace_schema(workspace, *, recover_journal=False):
    from backend import recovery, store

    if (workspace / recovery.COPY_MARKER).exists():
        raise RuntimeError(
            "This migration copy is incomplete. Retry from the original workspace with a new destination."
        )
    db = workspace / recovery.WORKSPACE_DB
    sidecars = recovery.sqlite_sidecars(workspace)
    if not (db.exists() or db.is_symlink() or sidecars):
        return None, len(store.MIGRATIONS)
    if recover_journal and sidecars and db.is_file() and not db.is_symlink():
        # Open the existing file only. SQLite can perform normal crash recovery
        # before checking the schema. Never delete a journal or WAL manually.
        with closing(sqlite3.connect(db.as_uri() + "?mode=rw", uri=True)) as connection:
            version = connection.execute("pragma user_version").fetchone()[0]
    else:
        version = recovery.offline_schema(workspace)
    if not 1 <= version <= len(store.MIGRATIONS):
        raise RuntimeError(f"Unsupported schema {version} in {workspace}.")
    return version, len(store.MIGRATIONS)


def migrate_workspace(workspace, explicit_workspace):
    from backend import recovery, store

    if not workspace.exists():
        return
    with desktop_update.workspace_lock(workspace):
        marker = workspace / MIGRATING
        interrupted = marker.exists()
        if interrupted and not explicit_workspace:
            raise RuntimeError(
                f'Retry --update with --data-dir "{workspace}" to resume migration.'
            )
        if interrupted and not (workspace / recovery.WORKSPACE_DB).is_file():
            raise RuntimeError(
                f"The database is missing from the interrupted migration in {workspace}."
            )
        if interrupted or explicit_workspace:
            # Previous launcher versions only published leases for background
            # processes via their control endpoint.
            desktop_update.require_workspace_stopped(workspace)
        version, target = workspace_schema(workspace, recover_journal=interrupted)
        if not interrupted and (version is None or version == target):
            return
        if not explicit_workspace:
            raise RuntimeError(
                f"Schema {version} in {workspace} needs migration. "
                f'Rerun --update with --data-dir "{workspace}" to select it explicitly.'
            )
        if workspace == Path("/data").resolve():
            raise RuntimeError("Use --migrate-copy for the protected /data workspace.")
        if not interrupted:
            recovery.write_file(marker, b"Desktop schema migration in progress\n")
        report(
            f"Verifying schema {version} to {target} in {workspace}. "
            "An upgrade creates a verified recovery point.",
        )
        store.initialize(desktop_migration=True)
        marker.unlink()
        recovery.sync_dir(workspace)


def update(port, workspace, explicit_workspace):
    with desktop_update.lock(desktop_background.RUNTIME / "prepare.lock"):
        instance = desktop_background.request(port)
        if instance is not None and instance.get(
            "workspace"
        ) != desktop_background.identifier(workspace):
            raise RuntimeError(
                f"The tracker on port {port} uses a different workspace."
            )
        preparation = desktop_update.Preparation(ROOT)
        shared_changes = preparation.python or preparation.node or preparation.frontend
        restart = instance is not None and (
            shared_changes or instance.get("source") != preparation.current["runtime"]
        )
        if shared_changes:
            desktop_update.idle_ports(selected=port)
        if restart:
            desktop_background.stop(port)
            desktop_update.wait_for_server_stop(port)
            instance = None

        # Refuse a port conflict before touching any workspace.
        if instance is None:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
                bind(listener, port)
        preparation.prepare(PYTHON)
        if instance is None:
            load_app()
            migrate_workspace(workspace, explicit_workspace)

        preparation.finish()
        report("Desktop preparation is current.")
        return instance


def bind(listener, port):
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


def serve(port, workspace, background=False, *, migration_hint="--update"):
    with ExitStack() as leases:
        with desktop_update.lock(desktop_background.RUNTIME / "prepare.lock"):
            listener = leases.enter_context(
                socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            )
            bind(listener, port)
            leases.enter_context(
                desktop_update.lock(desktop_background.RUNTIME / f"{port}.server")
            )
            leases.enter_context(desktop_update.workspace_lock(workspace))
            if (desktop_background.RUNTIME / "preparing.json").exists():
                raise RuntimeError(
                    "Desktop preparation was interrupted. Retry with --update."
                )
            if (workspace / MIGRATING).exists():
                raise RuntimeError(
                    f'Retry {migration_hint} with --data-dir "{workspace}" to resume migration.'
                )
            version, target = workspace_schema(workspace, recover_journal=True)
            if version is not None and version < target:
                raise RuntimeError(
                    f'Workspace schema {version} needs an upgrade. Run {migration_hint} --data-dir "{workspace}" '
                    + (
                        "or use --migrate-copy to keep the original untouched."
                        if migration_hint == "--update"
                        else "after making a verified backup."
                    )
                )
        run_server(listener, port, workspace, background)


def load_app():
    # Desktop startup is loopback-only even in an Android or Docker dev shell.
    for name in (
        "PAIR_DEPLOYMENT",
        "TRACKER_TAILSCALE_HOST",
        "TRACKER_TAILSCALE_ORIGIN",
    ):
        os.environ.pop(name, None)

    os.environ["TRACKER_FRONTEND_DIR"] = str(ROOT / "dist")

    from backend.main import app

    return app


def run_server(listener, port, workspace, background):
    if not (ROOT / "dist/index.html").is_file():
        raise RuntimeError("Frontend build is missing. Run the launcher with --update.")
    import uvicorn

    app = load_app()
    report(
        f"Tracker at http://{HOST}:{port} after startup. Press Ctrl+C to stop.",
    )
    report(f"Workspace directory: {workspace}")
    server = uvicorn.Server(uvicorn.Config(app, proxy_headers=False, lifespan="on"))
    app.state.desktop_instance = {
        "checkout": desktop_background.identifier(ROOT),
        "workspace": desktop_background.identifier(workspace),
        "background": background,
        "source": desktop_update.runtime_source(ROOT),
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
        "--update",
        action="store_true",
        help="Prepare changed files and safely upgrade the selected workspace",
    )
    start.add_argument(
        "--no-browser",
        action="store_true",
        help="Skip opening the browser in background mode",
    )
    args = parser.parse_args()
    if args.command == "start" and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if (
        args.command == "start"
        and args.update
        and (args.stop or args.migrate_copy is not None or args.background_child)
    ):
        parser.error("--update can be combined with foreground or background launch")
    os.chdir(ROOT)
    try:
        if args.command == "setup":
            setup()
        else:
            require_setup()
            workspace = (
                args.data_dir or Path(os.environ.get("TRACKER_DATA", "data"))
            ).resolve()
            os.environ["TRACKER_DATA"] = str(workspace)
            if args.update:
                instance = update(args.port, workspace, args.data_dir is not None)
                if instance is not None:
                    desktop_background.use_instance(
                        instance,
                        workspace,
                        args.port,
                        args.background and not args.no_browser,
                    )
                    return 0
            if args.migrate_copy is not None:
                if args.migrate_copy.is_symlink() or args.migrate_copy.is_junction():
                    raise ValueError(
                        "Choose a new destination that is not a filesystem link."
                    )
                destination = args.migrate_copy.resolve()
                os.environ["TRACKER_DATA"] = str(destination)
                if not workspace.is_dir():
                    raise ValueError(f"Source workspace does not exist: {workspace}")
                with desktop_update.workspace_lock(workspace):
                    desktop_update.require_workspace_stopped(workspace)
                    if (workspace / MIGRATING).exists():
                        raise RuntimeError(
                            "Resume the interrupted in-place update before copying this workspace."
                        )
                    migrate_copy(workspace, destination)
            elif args.stop:
                if desktop_background.stop(args.port):
                    desktop_update.wait_for_server_stop(args.port)
            elif args.background:
                desktop_background.launch(args.port, workspace, not args.no_browser)
            else:
                serve(args.port, workspace, background=args.background_child)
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
        return (
            0
            if args.command == "start" and args.migrate_copy is None and not args.update
            else 130
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
