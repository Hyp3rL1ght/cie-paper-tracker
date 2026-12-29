"""Exercise the isolated ASGI listener and the real SQLite writer."""

import asyncio
import json
import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import HTTPException
from test_pairing import HOST, TestClient

from backend import (
    journal,
    main,
    pairing,
    recovery,
    store,
    sync,
    sync_contract,
    transfer,
)


class Exchange(unittest.TestCase):
    def setUp(self):
        parent = Path("tmp/phase8")
        parent.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=parent))).resolve()
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(
            patch.dict(
                os.environ, PAIR_STAGE="8", PAIR_HOST=HOST, PAIR_DEPLOYMENT="8" * 32
            )
        )
        store.initialize()
        self.client = TestClient(pairing.remote, base_url="https://" + HOST)
        pairing.attempts.clear()
        self.device = journal.uid()
        self.register(self.device)
        self.before = self.status()["cursor"]

    def register(self, device):
        self.headers = {
            "Authorization": "Bearer "
            + ("a" if not hasattr(self, "headers") else "b") * 43
        }
        with store.database() as db:
            journal.revoke(db)
            self.scope = pairing.identity(db)
            self.registration = journal.uid()
            db.execute(
                """INSERT INTO sync_devices(registration,device,deployment,dataset,epoch,token_hash,registered)
                VALUES(?,?,?,?,?,?,1)""",
                (
                    self.registration,
                    device,
                    self.scope["deployment"],
                    *journal.scope(db),
                    pairing.sha(self.headers["Authorization"][7:]),
                ),
            )

    def status(self):
        result = self.client.get(pairing.PREFIX + "status", headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()["incremental"])
        return result.json()

    def post(self, path, **fields):
        body = {
            "scope": self.scope,
            "device": self.device,
            "registration": self.registration,
        }
        body.update(fields)
        return self.client.post(
            pairing.PREFIX + path,
            headers=self.headers,
            content=sync_contract.canonical(body),
        )

    def push(self, *groups, reports=()):
        result = self.post("push", groups=list(groups), reports=list(reports))
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["outcomes"]

    def pull(self, after, through):
        return self.client.get(
            f"{pairing.PREFIX}changes?after={after}&through={through}",
            headers=self.headers,
        )

    def operation(
        self, table, doc=None, *, action="create", base=0, key=None, pred=None, deps=()
    ):
        return {
            "operation": journal.uid(),
            "table": table,
            "id": key or doc["id"],
            "action": action,
            "baseRevision": base,
            "document": doc,
            "predecessor": pred,
            "dependencies": list(deps),
        }

    def group(self, *ops, review=None):
        return {"transaction": journal.uid(), "operations": list(ops), "review": review}

    def subject(self, code="QZ"):
        return {"id": journal.uid(), "code": code, "name": "Synthetic"}

    def add(self, kind, **fields):
        with store.database() as db:
            return store.save(db, kind, dict(id=journal.uid(), **fields))

    def paper(self):
        subject = self.add("subjects", code="SYN", name="Fixture")
        component = self.add(
            "components", subject=subject["id"], name="1", variant="2", stage="AS"
        )
        return self.add(
            "papers", component=component["id"], year=2025, session="May/Jun"
        )

    def test_private_routes_allow_exact_requests_and_separate_throttle(self):
        for path in (
            "changes",
            "changes?through=0&after=0",
            "changes?after=0&through=0&after=1",
            "changes?after=00&through=0",
            "%63hanges?after=0&through=0",
        ):
            result = self.client.get(pairing.PREFIX + path, headers=self.headers)
            self.assertIn(result.status_code, (400, 404))
        for path in (
            "/api/state",
            "/api/export/json",
            "/api/pairing-admin",
            "/api/pdf/example",
            pairing.PREFIX + "push/",
            "/docs",
        ):
            self.assertEqual(
                self.client.get(path, headers=self.headers).status_code, 404
            )
        self.assertEqual(
            self.client.get(
                pairing.PREFIX + "status", headers={"Origin": "null", **self.headers}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                pairing.PREFIX + "status", headers={"Host": "localhost", **self.headers}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(pairing.PREFIX + "changes?after=0&through=0").status_code,
            401,
        )
        self.assertEqual(
            self.client.post(pairing.PREFIX + "push", content=b"{}").status_code, 401
        )
        for _ in range(22):
            self.assertEqual(self.post("ack", cursor=0, conflicts=[]).status_code, 200)
        self.assertEqual(len(pairing.attempts), 0)
        self.assertEqual(
            self.post(
                "ack", cursor=0, conflicts=[], registration=journal.uid()
            ).status_code,
            409,
        )
        self.assertEqual(
            self.post(
                "ack",
                cursor=0,
                conflicts=[],
                scope={**self.scope, "epoch": journal.uid()},
            ).status_code,
            409,
        )

    def test_pages_repeat_fixed_boundary_global_gaps_and_exceptional_group(self):
        first = self.group(
            *(self.operation("subjects", self.subject(code)) for code in ("U0", "U1"))
        )
        [outcome] = self.push(first)
        middle, end = (r["seq"] for r in outcome["receipts"])
        with store.database() as db:
            db.execute(
                "UPDATE sqlite_sequence SET seq=seq+10 WHERE name='sync_changes'"
            )
        [second] = self.push(self.group(self.operation("subjects", self.subject("U2"))))
        high = second["receipts"][0]["seq"]
        self.push(self.group(self.operation("subjects", self.subject("U3"))))
        self.assertGreater(high, end + 1)
        for cursor in (middle, end + 1, high + 100):
            self.assertEqual(self.pull(self.before, cursor).status_code, 409)
            self.assertEqual(self.pull(cursor, high).status_code, 409)
        with patch.object(sync, "ORDINARY_BYTES", 500):
            page = self.pull(self.before, high)
            self.assertEqual(page.content, self.pull(self.before, high).content)
            result = page.json()
            self.assertEqual(result["after"], self.before)
            self.assertEqual(result["next"], end)
            self.assertTrue(result["hasMore"])
            self.assertEqual(
                [e["sequence"] for e in result["groups"][0]["entries"]], [middle, end]
            )
            tail = self.pull(end, high).json()
            self.assertEqual(tail["next"], high)
            self.assertFalse(tail["hasMore"])
            self.assertEqual(tail["groups"][0]["after"], end)
        with patch.object(sync, "EXCEPTION_BYTES", 400):
            self.assertEqual(self.pull(self.before, high).status_code, 413)
        self.assertEqual(self.pull(high, high).json()["groups"], [])

    def test_receipt_replay_across_registration_and_restart(self):
        subject = self.subject()
        op = self.operation("subjects", subject)
        group = self.group(op)
        [accepted] = self.push(group)
        self.assertEqual(accepted["status"], "accepted")
        old = self.headers.copy()
        store.initialize()
        self.register(self.device)
        self.assertEqual(
            self.client.get(pairing.PREFIX + "status", headers=old).status_code, 401
        )
        [duplicate] = self.push(group)
        self.assertEqual(duplicate["status"], "duplicate")
        self.assertEqual(duplicate["receipts"], accepted["receipts"])
        [changed] = self.push(
            {
                **group,
                "operations": [{**op, "document": {**subject, "name": "Changed"}}],
            }
        )
        self.assertEqual(changed["status"], "invalid")
        [reused] = self.push(self.group(op))
        self.assertEqual(reused["status"], "invalid")
        self.assertEqual(self.status()["cursor"], self.before + 1)
        self.assertEqual(
            self.push(
                self.group(self.operation("subjects", subject, action="update", base=1))
            )[0]["receipts"][0]["seq"],
            None,
        )

    def test_partial_group_rolls_back_and_persists_conflict(self):
        self.add("subjects", code="9709", name="Mathematics")
        independent, first = self.subject("IN"), self.subject("AA")
        group = self.group(
            self.operation("subjects", first),
            self.operation("subjects", self.subject("9709")),
        )
        [conflict, accepted] = self.push(
            group, self.group(self.operation("subjects", independent))
        )
        self.assertEqual(
            [conflict["status"], accepted["status"]], ["conflict", "accepted"]
        )
        with store.database() as db:
            self.assertEqual(journal.version(db, "subjects", first["id"]), (0, 0))
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM sync_operations WHERE source=?",
                    (self.device,),
                ).fetchone(),
                (1,),
            )
            stored = db.execute(
                "SELECT evidence FROM sync_conflicts WHERE conflict=?",
                (group["transaction"],),
            ).fetchone()
            self.assertEqual(json.loads(stored[0])["proposal"], group)
            self.assertEqual(
                json.loads(stored[0])["related"][0]["document"]["code"], "9709"
            )
        self.assertEqual(self.push(group)[0], conflict)
        self.assertEqual(
            self.push(self.group(group["operations"][0]))[0]["status"], "invalid"
        )

    def test_parent_dependency_and_embedded_topic_tombstone(self):
        subject = self.subject()
        parent = self.operation("subjects", subject)
        component = self.operation(
            "components",
            {
                "id": journal.uid(),
                "subject": subject["id"],
                "name": "1",
                "variant": "2",
                "stage": "AS",
            },
            deps=[parent["operation"]],
        )
        self.assertEqual(
            self.push(self.group(component))[0]["status"], "dependency_missing"
        )
        self.assertEqual(
            self.push(self.group(parent, component))[0]["status"], "accepted"
        )
        paper = self.add(
            "papers", component=component["id"], year=2025, session="May/Jun"
        )
        topic = self.add(
            "topics", subject=subject["id"], name="Fixture", version="fixture"
        )
        with store.database() as db:
            journal.apply(db, [journal.Change("topics", topic["id"], None, 1)])
        draft = {
            "id": journal.uid(),
            "paper": paper["id"],
            "day": "2026-01-01",
            "rows": [{"label": "1", "topic": topic["id"]}],
        }
        [result] = self.push(self.group(self.operation("attempts", draft)))
        self.assertEqual(result["status"], "conflict")

    def test_conflict_report_acknowledges_no_mutation_and_is_source_scoped(self):
        report = {
            "id": journal.uid(),
            "version": 1,
            "reason": "Diverged",
            "operations": [journal.uid()],
            "evidence": {"base": None, "incoming": None, "proposal": self.subject()},
        }
        [stored] = self.push(reports=[report])
        self.assertEqual(stored["status"], "reported")
        self.assertEqual(self.push(reports=[report])[0]["status"], "duplicate")
        self.assertEqual(
            self.push(reports=[{**report, "reason": "Different"}])[0]["status"],
            "invalid",
        )
        self.assertEqual(
            self.post("ack", cursor=self.before + 1, conflicts=[]).status_code, 409
        )
        decision = {
            "resolution": journal.uid(),
            "choice": "keep-laptop",
            "cursor": self.before,
        }
        with store.database() as db:
            db.execute(
                "UPDATE sync_conflicts SET version=2,decision=? WHERE conflict=?",
                (json.dumps(decision), stored["conflict"]),
            )
        first = self.post("ack", cursor=self.before, conflicts=[report["id"]])
        self.assertEqual(
            first.json()["conflicts"],
            [{"id": report["id"], "version": 2, "decision": decision}],
        )
        self.assertEqual(
            first.content,
            self.post("ack", cursor=self.before, conflicts=[report["id"]]).content,
        )
        self.device = journal.uid()
        self.register(self.device)
        self.assertIsNone(
            self.post("ack", cursor=self.before, conflicts=[report["id"]]).json()[
                "conflicts"
            ][0]["version"]
        )

    def test_failed_commit_safe_retry_and_request_limits(self):
        group = self.group(self.operation("subjects", self.subject()))
        with patch.object(
            journal,
            "_receipt",
            side_effect=sqlite3.OperationalError("synthetic disk error"),
        ):
            self.assertEqual(
                self.post("push", groups=[group], reports=[]).status_code, 503
            )
        self.assertEqual(self.status()["cursor"], self.before)
        body = sync_contract.canonical(
            {
                "scope": self.scope,
                "device": self.device,
                "registration": self.registration,
                "groups": [group],
                "reports": [],
            }
        )
        with patch.object(sync, "EXCEPTION_BYTES", len(body) - 1):
            self.assertEqual(
                self.post("push", groups=[group], reports=[]).status_code, 413
            )
        for malformed in (body + b"\n", b'{"scope":{},"scope":{}}', b'{"x":1e999}'):
            self.assertEqual(
                self.client.post(
                    pairing.PREFIX + "push", headers=self.headers, content=malformed
                ).status_code,
                400,
            )
        # An exact-size request can still produce a larger receipt envelope.
        with patch.object(sync, "EXCEPTION_BYTES", len(body)):
            self.assertEqual(
                self.post("push", groups=[group], reports=[]).status_code, 413
            )
        self.assertEqual(self.status()["cursor"], self.before)
        [result] = self.push(group)
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(self.status()["cursor"], self.before + 1)

    def test_revocation_during_body_read_blocks_commit(self):
        group = self.group(self.operation("subjects", self.subject()))
        raw = sync_contract.canonical(
            {
                "scope": self.scope,
                "device": self.device,
                "registration": self.registration,
                "groups": [group],
                "reports": [],
            }
        )

        async def upload():
            yield raw[: len(raw) // 2]
            with store.database() as db:
                journal.revoke(db)
            yield raw[len(raw) // 2 :]

        response = self.client.post(
            pairing.PREFIX + "push", headers=self.headers, content=upload()
        )
        self.assertEqual(response.status_code, 401)
        with store.database() as db:
            self.assertEqual(
                journal.version(db, "subjects", group["operations"][0]["id"]), (0, 0)
            )

    def test_operation_ceiling_preserves_group_boundary(self):
        small = self.group(self.operation("subjects", self.subject("QZ1")))
        large = self.group(
            *(
                self.operation("subjects", self.subject(code))
                for code in ("QZ2", "QZ3", "QZ4")
            )
        )
        with (
            patch.object(sync, "ORDINARY_OPS", 2),
            patch.object(sync, "EXCEPTION_OPS", 3),
        ):
            self.assertEqual(
                self.post("push", groups=[small, large], reports=[]).status_code, 413
            )
            self.assertEqual(self.push(large)[0]["status"], "accepted")
        high = self.status()["cursor"]
        with patch.object(sync, "EXCEPTION_OPS", 2):
            self.assertEqual(self.pull(self.before, high).status_code, 413)
        self.assertEqual(
            len(self.pull(self.before, high).json()["groups"][0]["entries"]), 3
        )

    def test_body_timeout(self):
        class Slow:
            async def stream(self):
                yield b"{"
                await asyncio.sleep(1)

        with (
            patch.object(sync, "BODY_SECONDS", 0.001),
            self.assertRaises(HTTPException) as failure,
        ):
            asyncio.run(sync.read_request(Slow(), 1024))
        self.assertEqual(failure.exception.status_code, 408)

    def test_cascade_confirmation_and_pdf_holds(self):
        paper = self.paper()
        other = self.add(
            "papers", component=paper["component"], year=2024, session="May/Jun"
        )
        with store.database() as db:
            digest = transfer.put_blob(b"%PDF-synthetic secret marker")
            docs = [
                store.save(
                    db,
                    "attachments",
                    {
                        "id": journal.uid(),
                        "paper": p["id"],
                        "name": "fixture.pdf",
                        "role": "Mark scheme",
                        "digest": digest,
                    },
                )
                for p in (paper, other)
            ]
            attempt = store.save(
                db,
                "attempts",
                {"id": journal.uid(), "paper": paper["id"], "day": "2026-01-01"},
            )
        tables = [("attachments", docs[0]), ("attempts", attempt), ("papers", paper)]
        members = [{"table": t, "id": d["id"], "revision": 1} for t, d in tables]

        def cascade(confirm, revisions=members):
            return self.group(
                *(
                    self.operation(
                        m["table"], key=m["id"], action="delete", base=m["revision"]
                    )
                    for m in revisions
                ),
                review={
                    "papers": [
                        {
                            "paper": paper["id"],
                            "members": revisions,
                            "attachments": confirm,
                        }
                    ]
                },
            )

        confirmation = [{"id": docs[0]["id"], "revision": 1, "digest": digest}]
        self.assertEqual(self.push(cascade(None))[0]["status"], "conflict")
        with store.database() as db:
            changed = store.save(db, "attempts", {**attempt, "notes": "after review"})
        self.assertEqual(self.push(cascade(confirmation))[0]["status"], "conflict")
        members[1]["revision"] = 2
        group = cascade(confirmation)
        with patch.object(
            journal,
            "_receipt",
            side_effect=sqlite3.OperationalError("synthetic failure"),
        ):
            self.assertEqual(
                self.post("push", groups=[group], reports=[]).status_code, 503
            )
        with store.database() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM sync_pdf_holds").fetchone(), (0,)
            )
            self.assertEqual(
                sync.current_record(db, "attempts", attempt["id"])["document"], changed
            )
        result = self.push(group)[0]
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(self.push(group)[0]["status"], "duplicate")
        self.assertNotIn(
            b"%PDF", self.pull(self.before, self.status()["cursor"]).content
        )
        token = main.state_with_versions()["_deleteVersions"][
            "attachments/" + docs[1]["id"]
        ]
        from uuid import UUID

        main.delete("attachments", UUID(docs[1]["id"]), True, token)
        with store.database() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM sync_pdf_holds").fetchone(), (1,)
            )
            self.assertEqual(recovery.portable(db, self.root)["files"], {})
            point = recovery.capture(db, self.root)
        copy = self.root / "physical-copy"
        recovery.restore_copy(point, copy)
        self.assertEqual(
            recovery.read_pdf(copy, digest), b"%PDF-synthetic secret marker"
        )

    def test_generic_delete_rejects_stale_version_and_missing_precondition(self):
        from uuid import UUID

        doc = self.add("subjects", code="S", name="Fixture")
        version = main.state_with_versions()["_deleteVersions"]["subjects/" + doc["id"]]
        self.push(
            self.group(
                self.operation(
                    "subjects", {**doc, "name": "Phone edit"}, action="update", base=1
                )
            )
        )
        for supplied, expected in ((None, 428), (version, 409)):
            with self.assertRaises(HTTPException) as rejected:
                main.delete("subjects", UUID(doc["id"]), True, supplied)
            self.assertEqual(rejected.exception.status_code, expected)
        self.assertIn(
            "Phone edit", {record["name"] for record in main.state()["subjects"]}
        )
