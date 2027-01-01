"""Local preparation state and process locks for the desktop launchers."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import desktop_background as background
from desktop_console import report

WINDOWS = sys.platform == "win32"


class Busy(RuntimeError):
    pass


@contextmanager
def lock(path):
    """The OS releases the lock on exit, including after a killed process."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            if WINDOWS:
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Busy(
                f"Tracker is using {path}. Stop the relevant tracker and retry."
            ) from exc
        yield


def workspace_lock(workspace):
    return lock(workspace / ".desktop.lock")


def wait_for_server_stop(port):
    deadline = time.monotonic() + background.START_TIMEOUT
    while time.monotonic() < deadline:
        try:
            # The listener can close before application shutdown. The server
            # lease is released after the workspace lease and proves both ended.
            with lock(background.RUNTIME / f"{port}.server"):
                if background.is_available(port):
                    return
        except Busy:
            pass
        time.sleep(0.1)
    raise RuntimeError(f"Tracker on port {port} did not release its locks and port.")


def idle_ports(selected=None):
    """Require other checkout instances to stop before changing shared artifacts."""
    runtime = background.RUNTIME
    for path in sorted(set(runtime.glob("*.server")) | set(runtime.glob("*.token"))):
        if not path.stem.isdecimal() or int(path.stem) == selected:
            continue
        port = int(path.stem)
        if path.suffix == ".token" and background.request(port) is not None:
            raise Busy(f"Stop the tracker on port {port} before updating shared files.")
        if path.suffix == ".server":
            with lock(path):
                pass


def require_workspace_stopped(workspace):
    for path in background.RUNTIME.glob("*.token"):
        if path.stem.isdecimal():
            instance = background.request(int(path.stem))
            if instance and instance.get("workspace") == background.identifier(
                workspace
            ):
                raise Busy(
                    f"Stop the tracker on port {path.stem} before migrating {workspace}."
                )


def digest(root, paths):
    checksum = hashlib.sha256()
    for path in sorted(set(paths)):
        if not path.is_file():
            continue
        checksum.update(path.relative_to(root).as_posix().encode())
        checksum.update(b"\0")
        with path.open("rb") as stream:
            checksum.update(hashlib.file_digest(stream, "sha256").digest())
    return checksum.hexdigest()


def files(root):
    return (
        path
        for path in root.rglob("*")
        if path.is_file()
        and path.suffix.lower() not in (".md", ".markdown")
        and "__pycache__" not in path.parts
        and path.suffix != ".pyc"
    )


def runtime_source(root):
    return digest(
        root,
        (
            *files(root / "backend"),
            *root.glob("desktop*.py"),
            root / "requirements.txt",
            root / "start.sh",
            root / "start.cmd",
        ),
    )


def fingerprints(root):
    return {
        "python": digest(root, [root / "requirements.txt"]),
        "node": digest(
            root, [root / "package.json", root / "package-lock.json", root / ".npmrc"]
        ),
        "frontend": digest(
            root,
            (
                root / "index.html",
                *root.glob("vite.config.*"),
                *root.glob("tsconfig*.json"),
                *files(root / "src"),
                *files(root / "public"),
            ),
        ),
        "runtime": runtime_source(root),
    }


def build_digest(root):
    dist = root / "dist"
    if (dist / "index.html").is_file():
        return digest(dist, (path for path in dist.rglob("*") if path.is_file()))
    return None


def read_state(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def write_state(path, value):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as staging:
            temporary = Path(staging.name)
            json.dump(value, staging, sort_keys=True)
            staging.flush()
            os.fsync(staging.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Preparation:
    def __init__(self, root):
        self.root = root
        self.state = background.RUNTIME / "prepared.json"
        self.pending = background.RUNTIME / "preparing.json"
        previous = read_state(self.state)
        dirty = read_state(self.pending)
        self.current = fingerprints(root)
        self.build = build_digest(root)
        self.python = "python" in dirty or self.current["python"] != previous.get(
            "python"
        )
        self.node = (
            "node" in dirty
            or self.current["node"] != previous.get("node")
            or not all(
                (root / "node_modules" / name).is_file()
                for name in (
                    ".package-lock.json",
                    "vite/package.json",
                    "typescript/package.json",
                )
            )
        )
        self.frontend = (
            "frontend" in dirty
            or self.node
            or self.current["frontend"] != previous.get("frontend")
            or self.build is None
            or self.build != previous.get("build")
        )

    def prepare(self, python):
        if not (self.python or self.node or self.frontend):
            return
        npm = None
        if self.node or self.frontend:
            npm = shutil.which("npm.cmd" if WINDOWS else "npm")
            node = shutil.which("node")
            if not node or not npm:
                raise RuntimeError(
                    "Install Node.js 22.18 or newer with npm to prepare the frontend."
                )
            version = subprocess.check_output([node, "--version"], text=True).strip()
            if tuple(map(int, version.removeprefix("v").split(".")[:2])) < (22, 18):
                raise RuntimeError(
                    f"Found Node.js {version}. Install Node.js 22.18 or newer."
                )

        # Retain the last successful state. Dirty steps must retry even if the
        # checkout is reverted after an interrupted install or build.
        write_state(
            self.pending,
            {
                name: True
                for name in ("python", "node", "frontend")
                if getattr(self, name)
            },
        )
        if self.python:
            self.run(
                "Installing pinned Python dependencies",
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "-r",
                    "requirements.txt",
                ],
            )
        if self.node:
            self.run(
                "Installing locked frontend dependencies",
                [npm, "ci", "--no-audit", "--no-fund"],
            )
        if self.frontend:
            self.run("Building the frontend", [npm, "run", "build"])
            self.build = build_digest(self.root)
            if self.build is None:
                raise RuntimeError(
                    "The frontend build did not produce dist/index.html."
                )

    def run(self, description, command):
        report(f"{description}.")
        try:
            subprocess.run(command, cwd=self.root, check=True)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                f"{description} failed. Check the output above and retry."
            ) from exc

    def finish(self):
        if fingerprints(self.root) != self.current:
            raise RuntimeError(
                "Application files changed during preparation. Retry the update."
            )
        value = {**self.current, "build": self.build}
        if read_state(self.state) != value:
            write_state(self.state, value)
        self.pending.unlink(missing_ok=True)
