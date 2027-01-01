"""Run after desktop.py setup, from a disposable checkout."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from test_migrations import fixture

import desktop_background as background
import desktop_update as update
from backend import recovery, store

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = sys.platform == "win32"


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


class DesktopLifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="cie-w1-"))
        ).resolve()
        self.workspace = self.tmp / "Étude 雪 & %USERNAME% data"
        self.other = self.tmp / "other data"
        self.port = free_port()
        self.env = {
            **os.environ,
            "TRACKER_DATA": str(self.workspace),
            "PYTHONIOENCODING": "cp1252:strict",
            "TRACKER_APPEARANCE_FILE": str(self.tmp / "appearance"),
        }
        self.opener = build_opener(ProxyHandler({}))
        self.addCleanup(self.verify_workspace_released)
        self.addCleanup(self.stop)

    def run_launcher(self, *args, launcher="start.cmd", workspace=None, port=None):
        env = self.env.copy()
        env.pop("TRACKER_PAUSE_ON_ERROR", None)
        env["TRACKER_DATA"] = str(workspace or self.workspace)
        port_args = ["--port", str(port or self.port)]
        command = [str(ROOT / "start.sh"), *port_args, *args]
        if WINDOWS:
            env["CIE_TEST_LAUNCHER"] = str(ROOT / launcher)
            command = (
                'cmd.exe /d /v:off /s /c ""%CIE_TEST_LAUNCHER%" '
                + " ".join([*port_args, *args])
                + '"'
            )
        return subprocess.run(
            command,
            check=False,
            cwd=self.tmp,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
        )

    def assert_ok(self, result):
        output = (result.stdout + result.stderr).decode(errors="replace")
        self.assertEqual(result.returncode, 0, output)
        return output

    def get(self, path, method="GET", *, status=200):
        request = Request(
            f"http://127.0.0.1:{self.port}{path}",
            headers={"X-Tracker": "local"},
            method=method,
        )
        try:
            with self.opener.open(request, timeout=5) as response:
                self.assertEqual(response.status, status)
                return response.read()
        except HTTPError as exc:
            with exc:
                body = exc.read(2048)
                if exc.code == status:
                    return body
                exc.add_note(f"Unexpected response to {method} {path}: {body!r}")
            raise

    def verify_workspace_released(self):
        if self.workspace.is_dir():
            with update.workspace_lock(self.workspace):
                pass

    def stop(self):
        instance = background.request(self.port)
        if instance is not None:
            self.assertEqual(
                instance["workspace"], background.identifier(self.workspace)
            )
            self.assertTrue(instance["background"])
            if WINDOWS:
                self.assert_ok(self.run_launcher(launcher="stop-desktop.cmd"))
            else:
                self.assert_ok(self.run_launcher("--stop"))
        if (background.RUNTIME / f"{self.port}.server").exists():
            # Also wait when the endpoint has already gone away.
            update.wait_for_server_stop(self.port)

    def launch(self):
        if WINDOWS:
            return self.run_launcher(
                "--no-browser",
                "--data-dir",
                '"%TRACKER_DATA%"',
                launcher="launch-desktop.cmd",
            )
        return self.run_launcher("--background", "--no-browser")

    def test_migrate_launch_reuse_conflicts_and_restart(self):
        with patch.object(store, "ROOT", self.workspace), store.database() as db:
            fixture(db)

        data_arg = '"%TRACKER_DATA%"' if WINDOWS else str(self.workspace)
        self.assert_ok(
            self.run_launcher(
                "--update", "--background", "--no-browser", "--data-dir", data_arg
            )
        )
        self.stop()
        self.assertEqual(recovery.offline_schema(self.workspace), len(store.MIGRATIONS))
        (point,) = (self.workspace / "recovery").glob("*/manifest.json")
        restored = self.tmp / "restored copy"
        recovery.restore_copy(point.parent, restored)
        self.assertEqual(recovery.offline_schema(restored), 1)

        self.assert_ok(self.launch())
        self.assertIn(b"<html", self.get("/"))
        state = json.loads(self.get("/api/state"))
        self.assertTrue(any(row["notes"] == "Draft" for row in state["attempts"]))
        self.assertTrue(any(row["status"] == "Completed" for row in state["attempts"]))
        pdf = f"/api/pdf/{state['attachments'][0]['id']}"
        self.assertEqual(self.get(pdf), b"%PDF-test shared")
        self.assertTrue(json.loads(self.get("/api/export/json")))
        token = background.token_path(self.port).read_bytes()
        self.assert_ok(self.launch())
        self.assertEqual(background.token_path(self.port).read_bytes(), token)

        denied = self.get(background.CONTROL, "POST", status=403)
        self.assertEqual(json.loads(denied), {"detail": "Forbidden"})
        conflict = self.run_launcher(
            "--background", "--no-browser", workspace=self.other
        )
        self.assertNotEqual(conflict.returncode, 0)
        self.assertIn(b"different workspace", conflict.stderr)
        locked = self.run_launcher(port=free_port())
        self.assertNotEqual(locked.returncode, 0)
        self.assertIn(b"Tracker is using", locked.stderr)
        self.assertFalse(self.other.exists())

        self.stop()
        self.assert_ok(self.launch())
        self.assertNotEqual(background.token_path(self.port).read_bytes(), token)
        self.assertEqual(
            json.loads(self.get("/api/state"))["attempts"], state["attempts"]
        )
        self.assertEqual(self.get(pdf), b"%PDF-test shared")

    def test_cleanup_after_unexpected_http_error(self):
        self.assert_ok(self.launch())
        with self.assertRaises(HTTPError) as failed:
            self.get("/api/does-not-exist")
        self.assertEqual(failed.exception.code, 404)
        self.assertTrue(failed.exception.fp.closed)
        self.assertIn("GET /api/does-not-exist", failed.exception.__notes__[0])
        # Teardown must stop the owned server and release the workspace lease.

    def test_foreign_port_is_left_alone(self):
        with socket.socket() as foreign:
            foreign.bind(("127.0.0.1", 0))
            foreign.listen()
            result = self.run_launcher(port=foreign.getsockname()[1])
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"is in use or reserved", result.stderr)
        self.assertFalse(self.workspace.exists())
