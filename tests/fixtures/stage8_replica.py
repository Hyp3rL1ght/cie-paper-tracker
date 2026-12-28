"""Run the real JVM runner and laptop exchange over an isolated HTTPS socket."""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import uvicorn

from backend import journal, pairing, store


def run(fixture, classpath):
    command = [
        "java",
        f"-Djdk.net.hosts.file={fixture / 'hosts'}",
        "-cp",
        classpath,
        "org.ciepapertracker.dev.Phase8TlsHarness",
        str(fixture),
    ]
    device = subprocess.check_output([*command, "identity"], text=True).strip()
    certificate, key = fixture / "cert.pem", fixture / "key.pem"
    for flags, output in ((["-nokeys"], certificate), (["-nocerts", "-noenc"], key)):
        descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            subprocess.run(
                [
                    "openssl",
                    "pkcs12",
                    "-in",
                    str(fixture / "loopback.p12"),
                    "-passin",
                    "pass:phase8fixture",
                    *flags,
                ],
                stdout=stream,
                check=True,
            )

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host = f"phone.synthetic.ts.net:{sock.getsockname()[1]}"
        deployment = "a" * 32
        os.environ.update(PAIR_STAGE="8", PAIR_HOST=host, PAIR_DEPLOYMENT=deployment)
        store.ROOT = fixture / "laptop"
        store.initialize()
        token = "A" * 43
        registration = journal.uid()
        with store.database() as db:
            scope = pairing.identity(db)
            db.execute(
                """INSERT INTO sync_devices
                (registration,device,deployment,dataset,epoch,token_hash,registered)
                VALUES(?,?,?,?,?,?,unixepoch())""",
                (
                    registration,
                    device,
                    deployment,
                    scope["dataset"],
                    scope["epoch"],
                    pairing.sha(token),
                ),
            )
        (fixture / "fixture-auth.json").write_text(
            json.dumps({"scope": scope, "registration": registration, "token": token})
        )
        server = uvicorn.Server(
            uvicorn.Config(
                pairing.remote,
                ssl_certfile=str(certificate),
                ssl_keyfile=str(key),
                access_log=False,
                proxy_headers=False,
                log_level="error",
            )
        )
        worker = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        worker.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started, "Isolated listener did not start"
            subprocess.run([*command, "bootstrap"], check=True, timeout=20)
            laptop = {
                "id": journal.uid(),
                "code": "7698",
                "name": "Independent laptop subject",
            }
            with store.database() as db:
                store.save(db, "subjects", laptop)
            for _ in range(2):
                subprocess.run([*command, "exchange"], check=True, timeout=20)
            with store.database() as db:
                assert (
                    db.execute(
                        "SELECT count(*) FROM subjects WHERE id=?",
                        ("6c27cb2d-6d39-49dc-81a3-4cb36d51af2d",),
                    ).fetchone()[0]
                    == 1
                )
                assert (
                    db.execute(
                        "SELECT count(*) FROM sync_operations WHERE source=?", (device,)
                    ).fetchone()[0]
                    == 1
                )
            subprocess.run([*command, "phone-conflict"], check=True, timeout=20)
            with store.database() as db:
                store.save(db, "subjects", {**laptop, "name": "Reviewed laptop edit"})
            subprocess.run([*command, "verify-conflict"], check=True, timeout=20)
            with store.database() as db:
                conflict, evidence = db.execute(
                    "SELECT conflict,evidence FROM sync_conflicts WHERE source=?",
                    (device,),
                ).fetchone()
                cursor = db.execute("SELECT max(seq) FROM sync_changes").fetchone()[0]
                revision, deleted, *_ = journal.version(db, "subjects", laptop["id"])
                decision = {
                    "resolution": journal.uid(),
                    "choice": "keep-laptop",
                    "cursor": cursor,
                    "reviewedVersion": 1,
                    "covered": json.loads(evidence)["report"]["operations"],
                    "revisions": [
                        {
                            "table": "subjects",
                            "id": laptop["id"],
                            "revision": revision,
                            "deleted": bool(deleted),
                        }
                    ],
                }
                db.execute(
                    "UPDATE sync_conflicts SET version=2,decision=? WHERE conflict=?",
                    (json.dumps(decision), conflict),
                )
            subprocess.run([*command, "verify-resolution"], check=True, timeout=20)
            with store.database() as db:
                assert (
                    db.execute("SELECT max(seq) FROM sync_changes").fetchone()[0]
                    == cursor
                )
        finally:
            server.should_exit = True
            worker.join(5)
        assert not worker.is_alive(), "Isolated listener did not shut down"
    print(
        "PASS actual laptop and JVM over HTTPS: independent offline writes, restart, single-effect replay, conflict report and decision without journal mutation"
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), sys.argv[2])
