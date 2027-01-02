"""Exercise an assembled payload on Windows x64 with an isolated PATH."""

import argparse
import ctypes
import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

TESTS = Path(__file__).resolve().parent
CONTROL = "/api/desktop/instance"

IMPORT_PROBE = """
import ctypes, importlib.metadata, json, msvcrt, os, shutil, sqlite3, ssl, sys
from pathlib import Path
from importlib import import_module

payload = Path(sys.executable).parent.parent
manifest = json.loads((payload / 'build-manifest.json').read_text(encoding='utf-8'))
assert sys.flags.isolated and sys.flags.dont_write_bytecode, sys.flags
assert sys.version.split()[0] == manifest['inputs']['python']['version']
assert all(Path(entry).is_relative_to(payload) for entry in sys.path), sys.path
for tool in ('python', 'py', 'npm', 'node', 'git', 'docker', 'pdftotext'):
    assert shutil.which(tool) is None, (tool, os.environ['PATH'])
for name, metadata in manifest['inputs']['wheels'].items():
    assert importlib.metadata.version(name) == metadata['version'], name
    module = import_module(name.replace('-', '_'))
    assert Path(module.__file__).is_relative_to(payload), module.__file__
from pydantic_core import _pydantic_core
assert Path(_pydantic_core.__file__).is_relative_to(payload)
assert sqlite3.connect(':memory:').execute("select json_valid('{}')").fetchone() == (1,)
assert ssl.create_default_context().cert_store_stats()['x509_ca'] > 0
assert ctypes.WinDLL('kernel32')
print(f'Native imports OK. SQLite {sqlite3.sqlite_version}, {ssl.OPENSSL_VERSION}')
"""

PDF_PROBE = """
import os, subprocess, sys
from pathlib import Path

tool = Path(sys.executable).parent.parent / 'tools' / 'pdftotext.exe'
version = subprocess.run([str(tool), '-v'], capture_output=True, text=True, timeout=10)
assert version.returncode == 99 and 'pdftotext version 4.06' in version.stdout, version
os.environ['TRACKER_BUNDLED_PDFTOTEXT'] = str(tool)
sys.path.append(sys.argv[1])
from test_cambridge import CambridgeTest

tests = CambridgeTest()
tests.check_reference_pdf_layouts()
tests.test_pdf_extraction_errors_preserve_official_review_link()
print('All four Cambridge component fixtures and failure-to-review behavior passed.')
"""

LEGACY_FIXTURE = """
import sys
sys.path.append(sys.argv[1])
from test_migrations import fixture, store

with store.database() as db:
    fixture(db)
"""

LEGACY_RECOVERY = """
import sys
from pathlib import Path
from backend import recovery, store

(point,) = (store.ROOT / 'recovery').glob('*/manifest.json')
restored = Path(sys.argv[1])
recovery.restore_copy(point.parent, restored)
assert recovery.offline_schema(restored) == 1
assert recovery.offline_schema(store.ROOT) == len(store.MIGRATIONS)
"""


class Qualification:
    def __init__(self, payload, scratch):
        self.payload = payload
        self.scratch = scratch
        self.profile = scratch / "Local Åpp 雪" / "CIE Paper Tracker"
        self.workspace = self.profile / "workspace"
        self.cwd = scratch / "unrelated cwd"
        self.cwd.mkdir()
        self.port = 0
        self.launch_times = {}
        self.logs = self.profile / "logs"
        windows = Path(os.environ["SystemRoot"])
        self.cmd = windows / "System32" / "cmd.exe"
        self.python = payload / "runtime" / "python.exe"
        self.env = {
            **os.environ,
            "LOCALAPPDATA": str(self.profile.parent),
            # Hosted images can install py.exe in Windows itself. Absolute
            # commands and Windows' standard DLL loader need no PATH entries.
            "PATH": str(self.cwd),
            "TEMP": str(scratch),
            "TMP": str(scratch),
            "PYTHONPATH": str(scratch / "wrong import path"),
            "PYTHONHOME": str(scratch / "wrong Python home"),
            "TRACKER_FRONTEND_DIR": str(scratch / "wrong frontend path"),
            "TRACKER_APPEARANCE_FILE": str(scratch / "wrong appearance file"),
            "TRACKER_BUNDLED_PDFTOTEXT": str(scratch / "wrong PDF tool"),
            "PAIR_DEPLOYMENT": "1",
            "HTTP_PROXY": "http://127.0.0.1:1",
            "HTTPS_PROXY": "http://127.0.0.1:1",
            "NO_PROXY": "localhost,127.0.0.1",
        }
        self.env.pop("TRACKER_DATA", None)
        self.http = build_opener(ProxyHandler({}))

    def invoke(self, command, *, workspace=None, success=True, **env):
        child_env = {**self.env, **env}
        if workspace is not None:
            child_env["TRACKER_DATA"] = str(workspace)
        result = subprocess.run(
            command,
            check=False,
            cwd=self.cwd,
            env=child_env,
            capture_output=True,
            timeout=40,
        )
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        assert (result.returncode == 0) == success, (result.returncode, output)
        return output

    def run_python(self, code, *args, **kwargs):
        return self.invoke([str(self.python), "-B", "-u", "-c", code, *args], **kwargs)

    def launch(self, *args, workspace=None, stop=False, success=True):
        script = self.payload / ("Stop Tracker.cmd" if stop else "Launch Tracker.cmd")
        # The environment substitution preserves spaces and literal percent signs.
        flags = " ".join([f"--port {self.port}", *args])
        return self.invoke(
            f'"{self.cmd}" /d /v:off /s /c ""%CIE_TEST_LAUNCHER%" {flags}"',
            workspace=workspace,
            success=success,
            CIE_TEST_LAUNCHER=str(script),
        )

    def request(self, path, method="GET", data=None, *, status=200, headers=None):
        request = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data
            if isinstance(data, bytes)
            else json.dumps(data).encode()
            if data is not None
            else None,
            headers={
                "X-Tracker": "local",
                "Content-Type": "application/json",
                **(headers or {}),
            },
            method=method,
        )
        try:
            response = self.http.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            body = response.read()
            assert response.code == status, (method, path, response.code, body[:1000])
            return body

    def state(self):
        return json.loads(self.request("/api/state"))

    def write(self, kind, **fields):
        uid = str(uuid4())
        return json.loads(
            self.request(f"/api/records/{kind}/{uid}", "PUT", {"id": uid, **fields})
        )

    def start(self, label, workspace=None):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        clock = time.perf_counter()
        self.launch("--no-browser", workspace=workspace)
        self.launch_times[label] = round((time.perf_counter() - clock) * 1000)
        assert json.loads(self.request(CONTROL))["background"]

    def stop(self):
        if self.port:
            self.launch(stop=True)
            with socket.socket() as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                listener.bind(("127.0.0.1", self.port))
            self.port = 0

    def fresh_and_restart(self):
        self.start("fresh workspace")
        home = self.request("/").decode()
        assert "<html" in home
        assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', home)
        assert {Path(asset).suffix for asset in assets} >= {".js", ".css"}
        assert all(self.request(asset) for asset in assets)
        self.request("/", status=400, headers={"Host": "example.test"})
        assert self.state()["subjects"] == []
        onboarding = self.state()["_onboarding"]
        assert onboarding["status"] == "fresh"
        options = json.loads(self.request("/api/onboarding"))
        papers = options["subjects"]["9709"]["years"]["2026"]["routes"]["AS"][0]
        selection = {"code": "9709", "year": 2026, "stage": "AS", "papers": papers}
        self.request(
            "/api/onboarding/finish",
            "POST",
            {"epoch": onboarding["epoch"], "subjects": [selection]},
        )
        state = self.state()
        assert state["_onboarding"]["status"] == "completed"
        component = state["components"][0]["id"]
        paper = self.write("papers", component=component, year=2026, session="May/Jun")
        attempt = self.write(
            "attempts",
            paper=paper["id"],
            day="2026-06-01",
            status="Completed",
            earned=7,
            maximum=10,
            notes="Packaged runtime smoke test",
        )
        pdf = (TESTS / "fixtures" / "cambridge" / "march-2026-9709.pdf").read_bytes()
        query = urlencode({"role": "Question paper", "name": "Étude 雪.pdf"})
        attachment = json.loads(
            self.request(f"/api/pdf/{paper['id']}?{query}", "POST", pdf)
        )
        pdf_path = f"/api/pdf/{attachment['id']}"
        assert self.request(pdf_path) == pdf
        token = self.profile / "run" / f"{self.port}.token"
        original_token = token.read_bytes()
        self.launch("--no-browser")
        assert token.read_bytes() == original_token
        self.request(CONTROL, "POST", status=403)
        assert "different workspace" in self.launch(
            "--no-browser", workspace=self.scratch / "another workspace", success=False
        )
        backup = self.request("/api/export/json")
        self.stop()

        self.start("restart existing workspace")
        assert self.state()["attempts"] == [attempt]
        assert self.request(pdf_path) == pdf
        assert (self.workspace / "tracker.sqlite3").is_file()
        self.stop()
        print(
            "Fresh onboarding, frontend serving, paper, attachment, duplicate launch and restart passed."
        )
        return attempt, pdf_path, pdf, backup

    def restore_backup(self, attempt, pdf_path, pdf, backup):
        restored = self.scratch / "restored workspace"
        self.start("blank restore workspace", workspace=restored)
        preview = json.loads(self.request("/api/import/json", "POST", backup))
        assert preview["attachments"] == 1 and preview["records"] > 1
        assert self.state()["attempts"] == []
        self.request("/api/import/json?apply=true", "POST", backup)
        assert self.state()["attempts"] == [attempt]
        assert self.request(pdf_path) == pdf
        assert list((restored / "backups").glob("pre-restore-*.json"))
        assert list((restored / "recovery").glob("*/manifest.json"))
        self.stop()
        print("Portable backup preview, restore and pre-restore recovery point passed.")

    def migrate_legacy(self):
        workspace = self.scratch / "source Étude 雪"
        self.run_python(LEGACY_FIXTURE, str(TESTS), workspace=workspace)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        assert "needs an upgrade" in self.launch(
            "--foreground", workspace=workspace, success=False
        )
        self.port = 0
        self.invoke(
            [
                str(self.python),
                "-B",
                "-u",
                str(self.payload / "app" / "windows_runtime.py"),
                "--migrate",
                "--data-dir",
                str(workspace),
            ]
        )
        self.run_python(
            LEGACY_RECOVERY, str(self.scratch / "legacy recovery"), workspace=workspace
        )
        self.start("migrated workspace", workspace=workspace)
        state = self.state()
        assert any(row["notes"] == "Draft" for row in state["attempts"])
        assert (
            self.request(f"/api/pdf/{state['attachments'][0]['id']}")
            == b"%PDF-test shared"
        )
        self.stop()
        print(
            "Historical workspace startup guard, migration and verified physical recovery passed."
        )


def check_payload(payload):
    manifest_path = payload / "build-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = {
        path.relative_to(payload).as_posix(): {
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        for path in payload.rglob("*")
        if path.is_file() and path != manifest_path
    }
    assert files == manifest["files"], "Payload contents differ from build manifest"
    return sum(item["bytes"] for item in files.values()) + manifest_path.stat().st_size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    args = parser.parse_args()
    assert platform.system() == "Windows" and platform.machine().lower() == "amd64"
    payload = args.payload.resolve()
    with tempfile.TemporaryDirectory(prefix="cie-w21b-") as directory:
        scratch = Path(directory).resolve()
        isolated = scratch / "Tracker Étude 雪 & 25% runtime"
        shutil.copytree(payload, isolated)
        installed_bytes = check_payload(isolated)
        smoke = Qualification(isolated, scratch)
        try:
            print(smoke.run_python(IMPORT_PROBE).strip())
            # Invoke the packaged extractor using the same resolution as the server.
            print(smoke.run_python(PDF_PROBE, str(TESTS)).strip())
            smoke.restore_backup(*smoke.fresh_and_restart())
            smoke.migrate_legacy()
            assert check_payload(isolated) == installed_bytes
        except Exception:
            for log in sorted(smoke.logs.glob("*.log")):
                print(log.read_text(encoding="utf-8", errors="replace"))
            raise
        finally:
            if smoke.port and (smoke.profile / "run" / f"{smoke.port}.token").is_file():
                smoke.stop()

    metrics = {
        "windows": platform.platform(),
        "architecture": platform.machine(),
        "processor": platform.processor(),
        "elevated_runner": bool(ctypes.windll.shell32.IsUserAnAdmin()),
        "runner_image": os.environ.get("ImageVersion", "local"),
        "payload_bytes": installed_bytes,
        "startup_to_ready_ms_including_launcher": smoke.launch_times,
    }
    report = json.dumps(metrics, indent=2)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write(
                f"### Windows runtime smoke measurements\n\n```json\n{report}\n```\n"
            )
    print(report)


if __name__ == "__main__":
    main()
