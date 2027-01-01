import asyncio
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi import FastAPI

from backend import journal, store, transfer
from backend import pairing as p

HOST = "phone.synthetic.ts.net:8443"


class TestClient:
    """Exercise ASGI in process without a blocking thread portal."""

    __test__ = False

    def __init__(self, app, base_url, client=("127.0.0.1", 5000)):
        self.url = base_url
        self.transport = httpx.ASGITransport(app=app, client=client)

    async def request(self, method, path, kwargs):
        async with httpx.AsyncClient(
            transport=self.transport, base_url=self.url
        ) as client:
            return await client.request(method, path, **kwargs)

    def get(self, path, **kwargs):
        return asyncio.run(self.request("GET", path, kwargs))

    def post(self, path, **kwargs):
        return asyncio.run(self.request("POST", path, kwargs))


class Pairing(unittest.TestCase):
    def setUp(self):
        parent = Path("tmp/phase7")
        parent.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=parent))).resolve()
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(
            patch.dict(os.environ, PAIR_HOST=HOST, PAIR_DEPLOYMENT="a" * 32)
        )
        store.initialize()
        p.attempts.clear()
        p.pages.clear()
        self.client = TestClient(p.remote, base_url="https://" + HOST)
        self.device = journal.uid()

    def admin(self, action, **kwargs):
        with store.database() as db:
            return p.admin(db, {"action": action, **kwargs})

    def issue(self):
        displayed = self.admin(
            "issue", registration=self.admin("inspect").get("registration")
        )["code"]
        group = r"[0123456789ABCDEFGHJKMNPQRSTVWXYZ]{4}"
        self.assertRegex(displayed, rf"^{group}-{group}$")
        self.code = displayed.replace("-", "")
        with store.database() as db:
            self.scope = p.identity(db)
        self.request = {
            "action": "begin",
            "code": self.code,
            "nonce": journal.uid(),
            "device": self.device,
            "scope": self.scope,
        }

    def send(self, body):
        return self.client.post(p.PREFIX + "pair", json=body)

    def begin(self):
        self.issue()
        result = self.send(self.request)
        self.assertEqual(result.status_code, 200)
        handle = result.json()["handle"]
        match = self.admin("inspect")["match"]
        digest = p.sha(
            "|".join(
                [
                    self.code,
                    self.device,
                    self.request["nonce"],
                    handle,
                    self.scope["dataset"],
                    self.scope["epoch"],
                    self.scope["deployment"],
                ]
            )
        )
        self.assertEqual(match, f"{int(digest[:12], 16) % 100000000:08d}")
        self.confirm = {
            "action": "confirm",
            "device": self.device,
            "scope": self.scope,
            "handle": handle,
            "match": match,
        }

    def approve(self):
        self.admin(
            "approve",
            match=self.confirm["match"],
            candidate=self.device,
            registration=self.admin("inspect").get("registration"),
        )

    def enroll(self):
        self.begin()
        self.approve()
        auth = self.send(self.confirm).json()
        return {"Authorization": "Bearer " + auth["token"]}

    def test_both_approvals_and_replay(self):
        self.begin()
        self.assertRegex(self.confirm["handle"], r"^[A-Za-z0-9_-]{43}$")
        with store.database() as db:
            self.assertEqual(
                db.execute("SELECT challenge FROM sync_pairing").fetchone()[0], ""
            )
        self.assertEqual(self.send(self.confirm).status_code, 409)
        self.assertEqual(self.send(self.request).status_code, 401)
        self.approve()
        self.assertEqual(self.send({**self.confirm, "match": "wrong"}).status_code, 401)
        self.assertEqual(
            self.send({**self.confirm, "device": journal.uid()}).status_code, 401
        )
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(self.send, [self.confirm, self.confirm]))
        self.assertEqual(sorted(r.status_code for r in responses), [200, 401])
        token = next(r.json()["token"] for r in responses if r.status_code == 200)
        self.assertRegex(token, r"^[A-Za-z0-9_-]{43}$")
        raw = (self.root / "tracker.sqlite3").read_bytes()
        for secret in [
            self.code,
            self.confirm["handle"],
            token,
        ]:
            self.assertNotIn(secret.encode(), raw)

    def test_expiration_and_limits(self):
        self.issue()
        with patch.object(p.time, "time", return_value=p.time.time() + 301):
            self.assertEqual(self.send(self.request).status_code, 401)
        wrong = ("0" if self.code[0] != "0" else "1") + self.code[1:]
        for _ in range(5):
            self.assertEqual(
                self.send({**self.request, "code": wrong}).status_code, 401
            )
        self.assertEqual(self.send(self.request).status_code, 401)
        with store.database() as db:
            self.assertEqual(
                db.execute("SELECT failures,challenge FROM sync_pairing").fetchone(),
                (5, ""),
            )
        self.issue()
        self.admin("cancel")
        self.assertEqual(self.send(self.request).status_code, 401)
        for _ in range(13):
            last = self.send({})
        self.assertEqual(last.status_code, 429)

    def test_code_verifier_and_legacy_code_rejection(self):
        self.issue()
        with store.database() as db:
            challenge = db.execute("SELECT challenge FROM sync_pairing").fetchone()[0]
            self.assertRegex(challenge, r"^scrypt:[0-9a-f]{32}:[0-9a-f]{64}$")
            legacy = "A" * 26
            db.execute("UPDATE sync_pairing SET challenge=?", (p.sha(legacy),))
        self.assertEqual(self.send({**self.request, "code": legacy}).status_code, 401)
        self.assertEqual(self.send(self.request).status_code, 401)
        self.begin()

    def test_scope_and_revocation(self):
        self.issue()
        for field in self.scope:
            self.assertEqual(
                self.send(
                    {**self.request, "scope": {**self.scope, field: "wrong"}}
                ).status_code,
                409,
            )
        auth = self.enroll()
        status = p.PREFIX + "status"
        self.assertEqual(
            self.client.get(status, headers=auth).json()["device"], self.device
        )
        new = self.enroll()
        self.assertEqual(self.client.get(status, headers=auth).status_code, 401)
        current = self.client.get(status, headers=new).json()
        self.device = journal.uid()
        self.assertNotEqual(self.device, current["device"])
        self.begin()
        self.approve()
        self.assertEqual(self.client.get(status, headers=new).json(), current)
        response = self.send(self.confirm)
        self.assertEqual(response.status_code, 200)
        other = {"Authorization": "Bearer " + response.json()["token"]}
        self.assertEqual(self.client.get(status, headers=new).status_code, 401)
        replacement = self.client.get(status, headers=other)
        self.assertEqual(replacement.status_code, 200)
        self.assertEqual(replacement.json()["device"], self.device)
        self.assertNotEqual(replacement.json()["registration"], current["registration"])
        self.admin("revoke", registration=self.admin("inspect")["registration"])
        self.assertEqual(self.client.get(status, headers=other).status_code, 401)

    def test_v2_rollback_and_repeat(self):
        # Build the old schema directly so later migrations cannot leak into the fixture.
        self.enterContext(patch.object(store, "ROOT", self.root / "v2"))
        with patch.object(store, "MIGRATIONS", store.MIGRATIONS[:2]):
            store.initialize()
        with store.database() as db:
            initial = list(db.iterdump())

        def fail(db):
            journal.registration_schema(db)
            raise RuntimeError("injected failure")

        with (
            patch.object(store, "MIGRATIONS", (*store.MIGRATIONS[:2], fail)),
            self.assertRaisesRegex(RuntimeError, "injected failure"),
        ):
            store.initialize()
        with store.database() as db:
            self.assertEqual(initial, list(db.iterdump()))
        store.initialize()
        auth = self.enroll()
        store.initialize()
        self.assertEqual(
            self.client.get(p.PREFIX + "status", headers=auth).status_code, 200
        )

    def test_corrupt_baseline_blocked(self):
        with store.database() as db:
            store.save(
                db,
                "subjects",
                {"id": journal.uid(), "code": "9709", "name": "Mathematics"},
            )
        auth = self.enroll()
        with store.database() as db:
            db.execute("UPDATE sync_records SET doc_hash='broken'")
        self.assertEqual(
            self.client.get(p.PREFIX + "snapshot", headers=auth).status_code, 409
        )

    def test_restore_revokes(self):
        auth = self.enroll()
        self.issue()
        with store.database() as db:
            transfer.restore(db, transfer.backup(db), True)
        self.assertEqual(
            self.client.get(p.PREFIX + "status", headers=auth).status_code, 401
        )
        self.assertEqual(self.send(self.request).status_code, 409)

    def test_isolation(self):
        for path in [
            "/",
            "/api/state",
            "/api/pairing-admin",
            "/api/export/json",
            "/docs",
            "/api/pdf/a",
            p.PREFIX + "changes",
            p.PREFIX + "push",
            p.PREFIX + "status?token=1",
        ]:
            self.assertEqual(self.client.get(path).status_code, 404)
        for h in [{"Host": "localhost"}, {"Origin": "https://" + HOST}]:
            self.assertEqual(
                self.client.get(p.PREFIX + "status", headers=h).status_code, 404
            )
        self.assertEqual(
            self.client.post(p.PREFIX + "pair", content="x" * 4097).status_code, 413
        )
        app = FastAPI()
        p.install_admin(app)
        client = TestClient(
            app, base_url="http://127.0.0.1:18444", client=("127.0.0.1", 321)
        )
        for headers, expected in [
            ({}, 403),
            ({"Origin": "http://127.0.0.1:18444"}, 200),
            ({"Origin": "http://127.0.0.1:18444", "Forwarded": "x"}, 403),
        ]:
            self.assertEqual(
                client.post(
                    "/api/pairing-admin", json={"action": "inspect"}, headers=headers
                ).status_code,
                expected,
            )

    def test_pages(self):
        with store.database() as db:
            key = store.save(
                db,
                "subjects",
                {"id": journal.uid(), "code": "9709", "name": "Mathematics"},
            )["id"]
            journal.apply(db, [journal.Change("subjects", key, None)])
            for n in range(1000):
                store.save(
                    db,
                    "subjects",
                    {"id": journal.uid(), "name": "漢" * 100, "code": str(n)},
                )
        auth = self.enroll()
        path = p.PREFIX + "snapshot"
        first = self.client.get(path, headers=auth).json()
        self.assertTrue(first["next"])
        with store.database() as db:
            store.save(
                db, "subjects", {"id": journal.uid(), "name": "Later", "code": "later"}
            )
        headers = {**auth, "X-Page": first["next"]}
        second = self.client.get(path, headers=headers).json()
        self.assertEqual(first["header"], second["header"])
        rows = json.loads(first["data"]) + json.loads(second["data"])
        self.assertEqual(len(rows), 1001)
        self.assertEqual(sum(x["deleted"] for x in rows), 1)
        self.assertEqual(
            first["header"]["digest"],
            p.sha(p.sha(first["data"]) + p.sha(second["data"])),
        )
        self.assertEqual(self.client.get(path, headers=headers).status_code, 410)
        page = self.client.get(path, headers=auth).json()["next"]
        with patch.object(p, "pages", {}):
            self.assertEqual(
                self.client.get(path, headers={**auth, "X-Page": page}).status_code, 410
            )
