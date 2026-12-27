"""Opt-in laptop transfer measurements. Run one case per process for peak RSS."""

import json
import resource
import sys
from time import perf_counter
from unittest.mock import patch

from test_sync import Exchange

from backend import journal, store, sync, sync_contract, transfer


def draft(paper, rows, note):
    return {
        "id": journal.uid(),
        "paper": paper["id"],
        "day": "2026-10-04",
        "mode": "Detailed",
        "rows": [
            {"label": str(i + 1), "earned": 1, "maximum": 2, "note": note}
            for i in range(rows)
        ],
    }


def record(name, response, elapsed, operations, sent=0):
    print(
        json.dumps(
            {
                "case": name,
                "operations": operations,
                "request_bytes": sent,
                "response_bytes": len(response.content),
                "status": response.status_code,
                "milliseconds": round(elapsed * 1000),
                "process_peak_rss_kib": resource.getrusage(
                    resource.RUSAGE_SELF
                ).ru_maxrss,
            }
        ),
        flush=True,
    )


def push(fixture, name, groups=(), reports=(), expected=200):
    raw = sync_contract.canonical(
        {
            "scope": fixture.scope,
            "device": fixture.device,
            "registration": fixture.registration,
            "groups": list(groups),
            "reports": list(reports),
        }
    )
    start = perf_counter()
    response = fixture.client.post(
        "/api/sync/v1/push", headers=fixture.headers, content=raw
    )
    record(
        name,
        response,
        perf_counter() - start,
        sum(len(g["operations"]) for g in (*groups, *reports)),
        len(raw),
    )
    assert response.status_code == expected, response.text[:500]
    return response.json()


def pull(fixture, name, after, operations, expected=200):
    through = fixture.status()["cursor"]
    start = perf_counter()
    response = fixture.pull(after, through)
    record(name, response, perf_counter() - start, operations)
    assert response.status_code == expected, response.text[:500]
    if response.status_code == 200:
        assert response.json()["next"] == through


def everyday(fixture, case, paper):
    count, rows, notes = {
        "daily": (5, 12, 72),
        "weeks": (100, 10, 90),
        "detailed": (1, 1000, 3600),
        "import": (210, 45, 635),
    }[case]
    note = ("α mistake · review\n " * notes)[:notes]
    docs = [draft(paper, rows, note) for _ in range(count)]
    if case == "weeks":
        for doc in docs[::2]:
            doc.update(status="Completed", earned=rows, maximum=2 * rows)
    ops = [fixture.operation("attempts", d) for d in docs]
    cursor = fixture.status()["cursor"]
    groups = (
        [fixture.group(op) for op in ops]
        if case in ("daily", "weeks")
        else [fixture.group(*ops)]
    )
    response = push(fixture, case + " push", groups)
    assert all(item["status"] == "accepted" for item in response["outcomes"])
    pull(fixture, case + " pull", cursor, count)
    if case == "import":
        with store.database(write=False) as db:
            csv = transfer.export_csv(db).encode()
        print(
            json.dumps(
                {"case": "import equivalent CSV", "bytes": len(csv), "records": count}
            )
        )


def cascade(fixture, paper):
    count = 601
    with store.database() as db:
        journal.apply(
            db,
            [
                journal.Change("attempts", (doc := draft(paper, 0, ""))["id"], doc)
                for _ in range(count - 1)
            ],
        )
        attempts = [key for (key,) in db.execute("SELECT id FROM attempts ORDER BY id")]
    members = [{"table": "attempts", "id": key, "revision": 1} for key in attempts]
    members.append({"table": "papers", "id": paper["id"], "revision": 1})
    ops = [
        fixture.operation(m["table"], action="delete", key=m["id"], base=1)
        for m in members
    ]
    review = {
        "papers": [{"paper": paper["id"], "members": members, "attachments": None}]
    }
    cursor = fixture.status()["cursor"]
    result = push(fixture, "cascade push", [fixture.group(*ops, review=review)])
    assert result["outcomes"][0]["status"] == "accepted"
    pull(fixture, "cascade pull", cursor, count)


def limits(fixture, paper):
    base = {
        "scope": fixture.scope,
        "device": fixture.device,
        "registration": fixture.registration,
        "groups": [],
    }
    report = {
        "id": journal.uid(),
        "version": 1,
        "reason": "Synthetic size test",
        "operations": [journal.uid()],
        "evidence": {"proposal": ""},
    }
    empty = len(sync_contract.canonical({**base, "reports": [report]}))
    for delta in (-1, 0, 1):
        report = {
            **report,
            "id": journal.uid(),
            "evidence": {"proposal": "x" * (sync.EXCEPTION_BYTES - empty + delta)},
        }
        push(
            fixture,
            f"exceptional report {delta:+d}",
            reports=[report],
            expected=413 if delta > 0 else 200,
        )
    retry = {**report, "evidence": {"proposal": "small retry"}}
    assert (
        push(fixture, "rejected report retry", reports=[retry])["outcomes"][0]["status"]
        == "reported"
    )

    # Find the exact encoded ordinary boundary using fixed-length IDs.
    reports = [
        {**report, "id": journal.uid(), "evidence": {"proposal": ""}} for _ in range(2)
    ]
    overhead = len(sync_contract.canonical({**base, "reports": reports}))
    for delta in (-1, 0, 1):
        r = [{**item, "id": journal.uid()} for item in reports]
        r[0]["evidence"] = {"proposal": "x" * (sync.ORDINARY_BYTES - overhead + delta)}
        push(
            fixture,
            f"ordinary report batch {delta:+d}",
            reports=r,
            expected=413 if delta > 0 else 200,
        )

    # A laptop import can create a group larger than the transfer limit. The
    # first page stops before that group, so the earlier cursor remains usable.
    cursor = fixture.status()["cursor"]
    docs = [draft(paper, 1000, "x" * 4000) for _ in range(5)]
    with store.database() as db:
        journal.apply(db, [journal.Change("attempts", d["id"], d) for d in docs])
    pull(fixture, "oversized laptop group", cursor, len(docs), expected=413)


def pull_limits(fixture, paper):
    with store.database() as db:
        db.execute("UPDATE sqlite_sequence SET seq=10000 WHERE name='sync_changes'")
        store.save(db, "subjects", fixture.subject("measure"))

    for cap, units, rows, note in (
        (sync.ORDINARY_BYTES, 2, 200, 2400),
        (sync.EXCEPTION_BYTES, 5, 1000, 3200),
    ):
        ordinary = cap == sync.ORDINARY_BYTES

        def insert(db, docs, *, ordinary=ordinary):
            changes = [journal.Change("attempts", d["id"], d) for d in docs]
            if ordinary:
                for change in changes:
                    journal.apply(db, [change])
            else:
                journal.apply(db, changes)
            return db.execute("SELECT max(seq) FROM sync_changes").fetchone()[0]

        for delta in (-1, 0, 1):
            info = fixture.status()
            cursor = info["cursor"]
            docs = [draft(paper, rows, "x" * note) for _ in range(units)]
            with store.database() as db:
                db.execute("SAVEPOINT measure")
                through = insert(db, docs)
                with patch.object(sync, "ORDINARY_BYTES", cap * 2):
                    size = len(
                        sync.changes(db, {**info, "cursor": through}, cursor, through)
                    )
                db.execute("ROLLBACK TO measure")
                db.execute("RELEASE measure")
                extra = cap + delta - size
                assert extra >= 0
                for d in docs:
                    for row in d["rows"]:
                        n = min(4000 - note, extra)
                        row["note"] += "x" * n
                        extra -= n
                assert extra == 0
                through = insert(db, docs)
            start = perf_counter()
            response = fixture.pull(cursor, through)
            record(f"pull {cap} {delta:+d}", response, perf_counter() - start, units)
            if delta > 0 and not ordinary:
                assert response.status_code == 413
            elif delta > 0:
                result = response.json()
                assert result["hasMore"] and result["next"] < through
                retry = fixture.pull(result["next"], through)
                assert retry.json()["next"] == through
            else:
                assert (
                    response.status_code == 200 and len(response.content) == cap + delta
                )
                assert response.json()["next"] == through


def count_limits(fixture):
    for delta in (-1, 0, 1):
        count = sync.EXCEPTION_OPS + delta
        report = {
            "id": journal.uid(),
            "version": 1,
            "reason": "Synthetic operation count",
            "operations": [journal.uid() for _ in range(count)],
            "evidence": {"base": None},
        }
        push(
            fixture,
            f"report operation count {delta:+d}",
            reports=[report],
            expected=413 if delta > 0 else 200,
        )
        cursor = fixture.status()["cursor"]
        with store.database() as db:
            docs = [fixture.subject(f"{delta}/{i}") for i in range(count)]
            journal.apply(db, [journal.Change("subjects", d["id"], d) for d in docs])
        pull(
            fixture,
            f"pull operation count {delta:+d}",
            cursor,
            count,
            expected=413 if delta > 0 else 200,
        )


def main():
    case = sys.argv[1]
    fixture = Exchange()
    try:
        fixture.setUp()
        paper = fixture.paper()
        if case == "count-limits":
            count_limits(fixture)
        elif case == "pull-limits":
            pull_limits(fixture, paper)
        elif case == "limits":
            limits(fixture, paper)
        elif case == "cascade":
            cascade(fixture, paper)
        else:
            everyday(fixture, case, paper)
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
