"""Set up and run the local desktop tracker from a source checkout."""

import argparse
import errno
import os
import shutil
import socket
import subprocess
import sys
import venv
from pathlib import Path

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


def serve(port):
    if Path(sys.prefix).resolve() != VENV or not (ROOT / "dist/index.html").is_file():
        raise RuntimeError(
            "Desktop setup is incomplete. Run the README setup command, then use the launch script."
        )
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError(
            "Python dependencies are missing. Run the README setup command again."
        ) from exc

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
            from backend.store import ROOT as workspace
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
    args = parser.parse_args()
    if args.command == "start" and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    os.chdir(ROOT)
    try:
        if args.command == "setup":
            setup()
        else:
            serve(args.port)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Tracker: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130 if args.command == "setup" else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
