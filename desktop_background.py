"""Start, discover and stop this checkout's detached desktop server."""

import hashlib
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser
from contextlib import closing
from pathlib import Path

from desktop_console import report

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".desktop"
HOST = "127.0.0.1"
CONTROL = "/api/desktop/instance"
START_TIMEOUT = 15


def identifier(path):
    return hashlib.sha256(os.fsencode(os.path.normcase(path))).hexdigest()


def token_path(port):
    return RUNTIME / f"{port}.token"


def publish_token(port):
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    token = secrets.token_hex(32)
    with tempfile.NamedTemporaryFile(mode="w", dir=RUNTIME, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(token)
    try:
        temporary.replace(token_path(port))
    finally:
        temporary.unlink(missing_ok=True)
    return token


def request(port, method="GET", token=None):
    headers = {"X-Tracker": "local"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    with closing(http.client.HTTPConnection(HOST, port, timeout=0.5)) as connection:
        try:
            connection.request(method, CONTROL, headers=headers)
            response = connection.getresponse()
            if response.status == 200:
                value = json.loads(response.read(2048))
                if isinstance(value, dict) and value.get("checkout") == identifier(
                    ROOT
                ):
                    return value
        except (OSError, http.client.HTTPException, ValueError):
            pass
    return None


def use_instance(instance, workspace, port, open_browser):
    if instance.get("workspace") != identifier(workspace):
        raise RuntimeError(
            f"The tracker on port {port} uses a different workspace. Stop it or choose another port."
        )
    url = f"http://{HOST}:{port}"
    report(f"Tracker is ready at {url}")
    if open_browser and not webbrowser.open(url):
        raise RuntimeError(f"The tracker is running. Open {url} in your browser.")


def launch(port, workspace, open_browser):
    instance = request(port)
    if instance is not None:
        use_instance(instance, workspace, port, open_browser)
        return
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    log = RUNTIME / f"{port}.log"
    detached = (
        {
            "creationflags": subprocess.CREATE_NO_WINDOW
            | subprocess.CREATE_NEW_PROCESS_GROUP
        }
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    with log.open("ab") as stream:
        process = subprocess.Popen(
            [
                sys.executable,
                "-u",
                str(ROOT / "desktop.py"),
                "start",
                "--background-child",
                "--port",
                str(port),
                "--data-dir",
                str(workspace),
            ],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            **detached,
        )
    deadline = time.monotonic() + START_TIMEOUT
    exited = False
    while time.monotonic() < deadline:
        instance = request(port)
        if instance is not None:
            use_instance(instance, workspace, port, open_browser)
            return
        if not exited and process.poll() is not None:
            # Another launcher may have won the bind and still be starting.
            deadline = min(deadline, time.monotonic() + 1)
            exited = True
        time.sleep(0.1)
    raise RuntimeError(
        f"The tracker did not become ready on port {port}. Check {log} or try the foreground launcher."
    )


def stop(port, *, wait=False):
    instance = request(port)
    if instance is None:
        report(f"No healthy tracker from this checkout is listening on port {port}.")
        return
    if not instance.get("background"):
        raise RuntimeError(
            "This tracker was started in the foreground. Press Ctrl+C in its terminal."
        )
    path = token_path(port)
    try:
        token = path.read_text(encoding="ascii")
    except OSError as exc:
        raise RuntimeError(
            f"Shutdown token is unavailable. Check permissions on {path}."
        ) from exc
    if len(token) != 64 or any(char not in "0123456789abcdef" for char in token):
        raise RuntimeError(f"Invalid shutdown token in {path}.")
    if request(port, "POST", token) is None:
        raise RuntimeError(
            f"The tracker did not accept the stop request. Check {RUNTIME / f'{port}.log'}."
        )
    report(f"Tracker on port {port} is shutting down gracefully.")

    if wait:
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline:
            if is_available(port):
                return
            time.sleep(0.1)
        raise RuntimeError(
            f"Tracker on port {port} did not stop in time. Stop it and retry."
        )


def is_available(port):
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as listener:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((HOST, port))
        except OSError:
            return False
        return True
