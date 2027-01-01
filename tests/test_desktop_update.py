import io
import subprocess
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_migrations import fixture

import desktop
import desktop_background as background
import desktop_update as update
from backend import domain, recovery, store
from desktop_console import report


class DesktopUpdate(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp)
        self.runtime = self.root / ".desktop"
        self.runtime.mkdir()
        self.enterContext(patch.object(background, "RUNTIME", self.runtime))
        for name in (
            "requirements.txt",
            "package-lock.json",
            "package.json",
            "src/app.tsx",
            "backend/main.py",
            "backend/syllabus_catalogue.json",
            "dist/index.html",
            "dist/assets/index.js",
            "node_modules/.package-lock.json",
            "node_modules/vite/package.json",
            "node_modules/typescript/package.json",
        ):
            self.write(name, "original")
        self.plan().finish()

    def write(self, path, value):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")

    def plan(self):
        return update.Preparation(self.root)

    def check_changes(self, *, python=False, node=False, frontend=False, runtime=False):
        plan = self.plan()
        self.assertEqual(
            (plan.python, plan.node, plan.frontend), (python, node, frontend)
        )
        previous = update.read_state(plan.state)
        self.assertEqual(previous["runtime"] != plan.current["runtime"], runtime)

    def test_no_change_and_docs_skip_toolchain(self):
        for path in ("README.md", "docs/desktop-roadmap.md", "src/README.md"):
            self.write(path, "edited")
        self.check_changes()
        with patch.object(
            update.shutil, "which", side_effect=AssertionError("Toolchain used")
        ):
            self.plan().prepare("python")
            self.plan().finish()

    def test_selective_actions_accumulate_since_last_success(self):
        self.write("backend/main.py", "first pull")
        self.check_changes(runtime=True)
        self.write("backend/syllabus_catalogue.json", "second pull")
        self.check_changes(runtime=True)
        self.write("src/app.tsx", "third pull")
        self.check_changes(frontend=True, runtime=True)
        self.write("requirements.txt", "fourth pull")
        self.check_changes(python=True, frontend=True, runtime=True)
        self.write("package-lock.json", "fifth pull")
        self.check_changes(python=True, node=True, frontend=True, runtime=True)

    def test_missing_build_or_node_artifact(self):
        (self.root / "dist/assets/index.js").unlink()
        self.check_changes(frontend=True)
        (self.root / "dist/index.html").unlink()
        self.check_changes(frontend=True)
        (self.root / "node_modules/vite/package.json").unlink()
        self.check_changes(node=True, frontend=True)

    def test_failed_or_interrupted_build_retries_even_after_revert(self):
        for error in (subprocess.CalledProcessError(1, "npm"), KeyboardInterrupt()):
            with self.subTest(error=type(error)):
                self.write("src/app.tsx", "edited")
                plan = self.plan()
                before = plan.state.read_bytes()
                with (
                    patch.object(update.shutil, "which", side_effect=lambda cmd: cmd),
                    patch.object(
                        update.subprocess, "check_output", return_value="v22.18.0"
                    ),
                    patch.object(update.subprocess, "run", side_effect=error) as run,
                    self.assertRaises((RuntimeError, KeyboardInterrupt)),
                ):
                    plan.prepare("python")
                self.assertEqual(run.call_args.args[0][-2:], ["run", "build"])
                self.assertEqual(plan.state.read_bytes(), before)
                self.write("src/app.tsx", "original")
                self.check_changes(frontend=True)
                with (
                    patch.object(update.shutil, "which", side_effect=lambda cmd: cmd),
                    patch.object(
                        update.subprocess, "check_output", return_value="v22.18.0"
                    ),
                    patch.object(update.subprocess, "run"),
                ):
                    retry = self.plan()
                    retry.prepare("python")
                    retry.finish()
                self.assertFalse(retry.pending.exists())
                self.check_changes()

    def test_preparation_write_failure_preserves_state(self):
        plan = self.plan()
        before = plan.state.read_bytes()
        with (
            patch.object(update.os, "fsync", side_effect=OSError("disk")),
            self.assertRaisesRegex(OSError, "^disk$"),
        ):
            update.write_state(plan.state, {})
        self.assertEqual(plan.state.read_bytes(), before)
        self.assertEqual(list(self.runtime.iterdir()), [plan.state])

    def test_stop_waits_for_lease_even_if_socket_is_free(self):
        with ExitStack() as server:
            server.enter_context(update.lock(self.runtime / "8082.server"))
            server.enter_context(update.workspace_lock(self.root / "study"))

            def finish_shutdown(_delay):
                available.assert_not_called()
                server.close()

            with (
                patch.object(
                    background, "is_available", return_value=True
                ) as available,
                patch.object(
                    update.time, "sleep", side_effect=finish_shutdown
                ) as sleep,
            ):
                update.wait_for_server_stop(8082)
            sleep.assert_called_once()
            available.assert_called_once_with(8082)

    def test_diagnostics_escape_unrepresentable_paths(self):
        with (
            io.TextIOWrapper(
                io.BytesIO(), encoding="cp1252", errors="strict", newline="\n"
            ) as out,
            io.TextIOWrapper(
                io.BytesIO(), encoding="cp1252", errors="strict", newline="\n"
            ) as err,
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            report("Study path: Étude 雪")
            report("Could not open Étude 雪", error=True)
            self.assertEqual(out.buffer.getvalue(), b"Study path: \xc9tude \\u96ea\n")
            self.assertEqual(
                err.buffer.getvalue(), b"Could not open \xc9tude \\u96ea\n"
            )

    def test_workspace_migration_requires_explicit_selection_and_is_retryable(self):
        workspace = self.root / "study workspace"
        self.enterContext(patch.object(store, "ROOT", workspace))
        with store.database() as db:
            fixture(db)
            original = domain.snapshot(db)
        with self.assertRaisesRegex(RuntimeError, "select it explicitly"):
            desktop.migrate_workspace(workspace, False)
        self.assertEqual(recovery.offline_schema(workspace), 1)

        with update.workspace_lock(workspace), self.assertRaises(update.Busy):
            desktop.migrate_workspace(workspace, True)

        def fail(db):
            store.migrate_v2(db)
            raise RuntimeError("injected migration failure")

        with (
            patch.object(
                store, "MIGRATIONS", (store.MIGRATIONS[0], fail, *store.MIGRATIONS[2:])
            ),
            self.assertRaisesRegex(RuntimeError, "injected migration failure"),
        ):
            desktop.migrate_workspace(workspace, True)
        self.assertEqual(recovery.offline_schema(workspace), 1)
        self.assertTrue((workspace / desktop.MIGRATING).exists())
        (point,) = (workspace / "recovery").glob("*/manifest.json")
        recovered = self.root / "recovered workspace"
        recovery.restore_copy(point.parent, recovered)
        self.assertEqual(
            recovery.workspace_hashes(recovered)["tracker.sqlite3"],
            recovery.workspace_hashes(point.parent)["tracker.sqlite3"],
        )

        desktop.migrate_workspace(workspace, True)
        self.assertEqual(recovery.offline_schema(workspace), len(store.MIGRATIONS))
        self.assertFalse((workspace / desktop.MIGRATING).exists())
        with store.database(write=False) as db:
            self.assertEqual(domain.snapshot(db), original)
        self.assertTrue(point.exists())


if __name__ == "__main__":
    unittest.main()
