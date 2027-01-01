import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import HTTPException

from backend import domain, main, recovery, store, syllabus, transfer


class SyllabusTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.enterContext(patch.object(store, "ROOT", self.root))
        store.initialize()
        self.assertEqual(main.state()["subjects"], [])
        self.subjects = {
            code: self.create("subjects", code=code, name=name)["id"]
            for code, name in main.syllabus_options()["names"].items()
        }

    def create(self, kind, **fields):
        uid = uuid4()
        return main.write(kind, uid, {"id": str(uid), **fields})

    def selection(self, code, year=2028, stage="AS", papers=None):
        entry = syllabus.edition_for(code, year)
        return main.SyllabusSelection(
            year=year, stage=stage, papers=papers or entry["routes"][stage][0]
        )

    def apply(self, code, selection, choices=None, *, add_components=False):
        uid = UUID(self.subjects[code])
        plan = main.preview_syllabus(uid, selection)
        return main.apply_syllabus(
            uid,
            main.SyllabusApply(
                **selection.model_dump(),
                revision=plan["revision"],
                choices=choices or {},
                addComponents=add_components,
            ),
        )

    def test_catalogue_has_ordered_unique_nodes_and_verified_applicability(self):
        self.assertEqual(set(syllabus.CATALOGUE["subjects"]), set(self.subjects))
        for code, editions in syllabus.CATALOGUE["subjects"].items():
            seen_years = set()
            for entry in editions:
                self.assertFalse(seen_years.intersection(entry["years"]))
                seen_years.update(entry["years"])
                ordered = {}
                for node in entry["topics"]:
                    self.assertNotIn(node["key"], ordered)
                    if node["parent"]:
                        self.assertLessEqual(
                            set(node["papers"]), set(ordered[node["parent"]]["papers"])
                        )
                    self.assertGreater(node["page"], 0)
                    ordered[node["key"]] = node
                self.assertEqual(
                    set(entry["years"]),
                    {year for doc in entry["sources"] for year in doc["years"]},
                )
            self.assertIn(2028, seen_years, code)
        self.assertNotIn(2027, syllabus.edition_for("9701", 2028)["years"])

    def test_offline_population_for_original_subjects(self):
        as_skills = ["p3/measure", "p3/data", "p3/evaluation"]
        a2_skills = ["p5/planning", "p5/evaluation"]
        expected = {
            "9702": (
                [*map(str, range(1, 12)), *as_skills],
                [*map(str, range(12, 26)), *a2_skills],
            ),
            "9701": (
                [*map(str, range(1, 23)), *as_skills],
                [*map(str, range(23, 38)), *a2_skills],
            ),
            "9618": ([*map(str, range(1, 13))], [*map(str, range(13, 21))]),
        }
        for code, (as_topics, a2_topics) in expected.items():
            uid = UUID(self.subjects[code])
            for stage, keys in (("AS", as_topics), ("A2", a2_topics)):
                selection = self.selection(code, stage=stage)
                plan = main.preview_syllabus(uid, selection)
                self.assertEqual(
                    [row["node"] for row in plan["rows"]], keys, (code, stage)
                )
                titles = {
                    n["key"]: n["title"]
                    for n in syllabus.edition_for(code, 2028)["topics"]
                }
                self.assertEqual(
                    [row["label"] for row in plan["rows"]],
                    [titles[key] for key in keys],
                )
                self.assertEqual(self.apply(code, selection)["added"], len(keys))
                self.assertEqual(self.apply(code, selection)["added"], 0)
        with self.assertRaisesRegex(ValueError, "No verified syllabus"):
            main.preview_syllabus(
                UUID(self.subjects["9701"]),
                main.SyllabusSelection(year=2024, stage="AS", papers=[1, 2, 3]),
            )
        with self.assertRaisesRegex(ValueError, "official paper combination"):
            self.apply("9709", self.selection("9709", papers=[1, 6]))

    def test_chemistry_editions_preserve_separate_topics_and_links(self):
        code = "9701"
        database_id = self.subjects[code]
        for years, edition in [
            ([2025, 2026, 2027], "9701-2025-2027"),
            ([2028, 2029, 2030], "9701-2028-2030"),
        ]:
            for year in years:
                self.assertEqual(syllabus.edition_for(code, year)["edition"], edition)
            options = main.syllabus_options()["subjects"][code]
            self.assertEqual(
                next(row for row in options if row["edition"] == edition)["years"],
                years,
            )
        older, newer = (
            {node["key"]: node for node in syllabus.edition_for(code, year)["topics"]}
            for year in (2027, 2028)
        )
        self.assertIn("first set", older["28.2"]["title"])
        self.assertIn("first row", newer["28.2"]["title"])
        self.assertEqual(older["29.4"]["title"], "Isomerism: optical")
        self.assertEqual(newer["29.4"]["title"], "Optical isomerism")
        self.apply(code, self.selection(code, 2028, "A"))
        with store.database(write=False) as db:
            before = syllabus.metadata(db)
            topics = {row["id"]: row for row in store.snapshot(db)["topics"]}
        result = self.apply(code, self.selection(code, 2027, "A"))
        self.assertEqual(result["added"], len(before["links"]))
        self.assertEqual(result["unresolved"], 0)
        with store.database(write=False) as db:
            after = syllabus.metadata(db)
            self.assertIn(
                {
                    "subject": database_id,
                    "year": 2027,
                    "stage": "A",
                    "edition": "9701-2025-2027",
                    "papers": [1, 2, 3, 4, 5],
                },
                after["selections"],
            )
            self.assertTrue(all(row in after["links"] for row in before["links"]))
            self.assertEqual(
                {
                    row["id"]: row
                    for row in store.snapshot(db)["topics"]
                    if row["id"] in topics
                },
                topics,
            )
            payload = transfer.backup(db)
        with store.database() as db:
            transfer.restore(db, payload, True)
            self.assertEqual(syllabus.metadata(db), after)

    def test_mathematics_all_component_combinations(self):
        configurations = {
            "9709": {1: 8, 2: 6, 3: 9, 4: 5, 5: 5, 6: 5},
            "9231": {1: 7, 2: 6, 3: 6, 4: 5},
        }
        for code, counts in configurations.items():
            entry = syllabus.edition_for(code, 2028)
            subject = self.subjects[code]
            imported = set()
            for stage, routes in entry["routes"].items():
                for papers in routes:
                    with self.subTest(code=code, stage=stage, papers=papers):
                        choice = self.selection(code, stage=stage, papers=papers)
                        plan = main.preview_syllabus(UUID(subject), choice)
                        expected = [
                            f"{p}.{i}"
                            for p in sorted(papers)
                            for i in range(1, counts[p] + 1)
                        ]
                        self.assertEqual(
                            [row["node"] for row in plan["rows"]], expected
                        )
                        self.assertEqual(
                            [row["label"] for row in plan["rows"]],
                            [
                                n["title"]
                                for n in entry["topics"]
                                if n["key"] in expected
                            ],
                        )
                        self.assertEqual(
                            self.apply(code, choice)["added"],
                            len(set(expected) - imported),
                        )
                        self.assertEqual(self.apply(code, choice)["added"], 0)
                        imported.update(expected)
            component = self.create(
                "components", subject=subject, stage="AS", name="1", variant="2"
            )
            nodes = {node["key"]: node for node in entry["topics"]}
            titles = Counter(
                node["title"] for node in syllabus.population_topics(entry)
            )
            views = main.state_with_versions()["_syllabusTopicViews"]
            for year in (2028, 2023):
                paper = self.create(
                    "papers", component=component["id"], year=year, session="May/Jun"
                )
                options = main.syllabus_for_paper(UUID(paper["id"]))["topics"][
                    "eligible"
                ]
                self.assertEqual(
                    [item["key"] for item in options],
                    [
                        f"{paper_number}.{i}"
                        for paper_number, count in counts.items()
                        for i in range(1, count + 1)
                    ],
                )
                self.assertEqual(
                    len({item["id"] for item in options}), sum(counts.values())
                )
                for item in options:
                    node = nodes[item["key"]]
                    self.assertEqual(item["label"], node["title"])
                    self.assertEqual(item["parent"], node["parent"])
                    self.assertEqual(
                        item["parentLabel"], nodes[node["parent"]]["title"]
                    )
                    view = views[item["id"]][0]
                    self.assertEqual(view["label"], node["title"])
                    self.assertEqual(view["historicalLabel"], node["title"])
                    self.assertEqual(
                        view["context"],
                        nodes[node["parent"]]["title"]
                        if titles[node["title"]] > 1
                        else None,
                    )
            self.assertEqual(
                len([t for t in main.state()["topics"] if t["subject"] == subject]),
                sum(counts.values()),
            )
        self.assertEqual(
            self.apply("9709", self.selection("9709", year=2027))["added"], 0
        )

    def test_review_preserves_names_uuids_and_marking(self):
        subject = self.subjects["9709"]
        legacy = self.create(
            "topics",
            subject=subject,
            version="2028",
            name="1. Pure Mathematics 1 (for Paper 1)",
        )
        matched = self.create(
            "topics", subject=subject, version="2028", name="1.1 Quadratics"
        )
        review = self.create(
            "topics", subject=subject, version="School notes", name="Functions"
        )
        custom = self.create(
            "topics", subject=subject, version="School notes", name="Revision questions"
        )
        with store.database() as db:
            edition = syllabus.edition_for("9709", 2028)["edition"]
            db.executemany(
                "INSERT INTO syllabus_links VALUES (?,?,?,?)",
                [
                    (subject, edition, "1", legacy["id"]),
                    (subject, edition, "1.1", matched["id"]),
                ],
            )
        component = self.create(
            "components", subject=subject, stage="AS", name="1", variant="2"
        )
        paper = self.create(
            "papers", component=component["id"], year=2028, session="May/Jun"
        )
        attempt = self.create(
            "attempts",
            paper=paper["id"],
            day="2026-12-28",
            mode="Detailed",
            status="Completed",
            rows=[
                {"label": "1", "earned": 2, "maximum": 3, "topic": legacy["id"]},
                {"label": "2", "earned": 1, "maximum": 2, "topic": matched["id"]},
            ],
        )
        selection = self.selection("9709")
        plan = main.preview_syllabus(UUID(subject), selection)
        self.assertEqual(
            next(r["action"] for r in plan["rows"] if r["node"] == "1.1"), "present"
        )
        self.assertEqual(
            next(r["action"] for r in plan["rows"] if r["node"] == "1.2"), "review"
        )
        self.assertEqual(
            self.apply("9709", selection, {"1.2": review["id"]})["linked"], 1
        )
        with self.assertRaises(HTTPException) as caught:
            main.apply_syllabus(
                UUID(subject),
                main.SyllabusApply(**selection.model_dump(), revision=plan["revision"]),
            )
        self.assertEqual(caught.exception.status_code, 409)
        state = main.state()
        self.assertEqual(state["attempts"], [attempt])
        self.assertTrue(
            all(t in state["topics"] for t in (matched, review, custom, legacy))
        )
        self.assertEqual(self.apply("9709", selection)["added"], 0)
        result = main.syllabus_for_paper(UUID(paper["id"]))["topics"]
        self.assertEqual(
            [item["id"] for item in result["eligible"][:2]],
            [matched["id"], review["id"]],
        )
        self.assertEqual(
            [item["label"] for item in result["eligible"][:2]],
            ["Quadratics", "Functions"],
        )
        self.assertIn(legacy["id"], result["managed"])
        self.assertNotIn(legacy["id"], [item["id"] for item in result["eligible"]])
        views = main.state_with_versions()["_syllabusTopicViews"]
        self.assertTrue(views[legacy["id"]][0]["historicalGroup"])
        self.assertTrue(views[legacy["id"]][0]["legacy"])
        self.assertFalse(views[matched["id"]][0]["legacy"])
        self.assertNotEqual(
            views[legacy["id"]][0]["group"], views[matched["id"]][0]["group"]
        )
        self.assertNotIn(custom["id"], views)
        with store.database() as db:
            payload = transfer.backup(db)
            self.assertTrue(
                any(
                    link["topic"] == legacy["id"]
                    for link in payload["syllabus"]["links"]
                )
            )
            self.assertEqual(recovery.stage(payload)[0]["attempts"], [attempt])

    def test_picker_offers_populated_topics_in_subject_edition_order(self):
        for code in ("9618", "9702", "9701"):
            for stage in ("AS", "A2"):
                self.apply(code, self.selection(code, stage=stage))
            component = self.create(
                "components",
                subject=self.subjects[code],
                stage="A2",
                name="4",
                variant="1",
            )
            paper = self.create(
                "papers", component=component["id"], year=2028, session="May/Jun"
            )
            topics = main.syllabus_for_paper(UUID(paper["id"]))["topics"]
            self.assertEqual(
                [item["key"] for item in topics["eligible"]],
                [
                    node["key"]
                    for node in syllabus.population_topics(
                        syllabus.edition_for(code, 2028)
                    )
                ],
            )

    def test_old_practical_heading_and_existing_skill_remain_linked(self):
        subject = self.subjects["9702"]
        edition = syllabus.edition_for("9702", 2028)["edition"]
        old = self.create(
            "topics",
            subject=subject,
            version=edition,
            name="Paper 3 · Advanced Practical Skills",
        )
        skill = self.create(
            "topics",
            subject=subject,
            version=edition,
            name="Paper 3 · Presentation of data and observations",
        )
        with store.database() as db:
            db.executemany(
                "INSERT INTO syllabus_links VALUES (?,?,?,?)",
                [
                    (subject, edition, "p3", old["id"]),
                    (subject, edition, "p3/data", skill["id"]),
                ],
            )
        component = self.create(
            "components", subject=subject, stage="AS", name="3", variant="1"
        )
        paper = self.create(
            "papers", component=component["id"], year=2028, session="May/Jun"
        )
        attempt = self.create(
            "attempts",
            paper=paper["id"],
            day="2028-06-01",
            mode="Detailed",
            status="Completed",
            rows=[{"label": "1", "earned": 2, "maximum": 3, "topic": old["id"]}],
        )
        selection = self.selection("9702")
        self.apply("9702", selection)
        self.assertEqual(self.apply("9702", selection)["added"], 0)
        options = main.syllabus_for_paper(UUID(paper["id"]))["topics"]
        self.assertEqual(
            [row["label"] for row in options["eligible"] if row["parent"] == "p3"],
            [
                "Manipulation, measurement and observation",
                "Presentation of data and observations",
                "Analysis, conclusions and evaluation",
            ],
        )
        self.assertEqual(
            next(row["id"] for row in options["eligible"] if row["key"] == "p3/data"),
            skill["id"],
        )
        self.assertIn(old["id"], options["managed"])
        state = main.state_with_versions()
        self.assertTrue(state["_syllabusTopicViews"][old["id"]][0]["historicalGroup"])
        self.assertEqual(state["attempts"], [attempt])
        self.assertIn(old, state["topics"])
        with store.database() as db:
            self.assertEqual(
                recovery.stage(transfer.backup(db))[0]["attempts"], [attempt]
            )

    def test_additional_subject_routes_components_and_backup(self):
        expected = {
            "9700": ([1, 2, 3], [40, 60, 40, 100, 30], "3", "6", "p3/1"),
            "9708": ([1, 2], [30, 60, 30, 60], "1", "4", "1.1"),
            "9609": ([1, 2], [40, 60, 60, 40], "1", "3", "1.1.1"),
            "9990": ([1, 2], [60, 60, 60, 60], "1", "3", "1.1.1"),
        }
        for code, (as_papers, maxima, number, variant, topic_key) in expected.items():
            with self.subTest(code=code):
                subject = self.subjects[code]
                full = list(range(1, len(maxima) + 1))
                assessment = main.syllabus_options()["assessments"][code]
                papers = list(assessment["papers"].values())
                self.assertEqual([paper["maximum"] for paper in papers], maxima)
                self.assertAlmostEqual(
                    sum(paper["aLevelWeight"] for paper in papers), 100
                )
                self.assertEqual(sum(paper["asWeight"] or 0 for paper in papers), 100)
                local = self.create(
                    "components",
                    subject=subject,
                    stage="AS",
                    name=number,
                    variant=variant,
                )
                as_setup = self.selection(code, stage="AS")
                a2_setup = self.selection(code, stage="A2")
                full_setup = self.selection(code, stage="A")
                self.assertEqual(as_setup.papers, as_papers)
                self.assertEqual(a2_setup.papers, full[len(as_papers) :])
                self.assertEqual(full_setup.papers, full)
                for selection in (as_setup, a2_setup):
                    result = self.apply(code, selection, add_components=True)
                    self.assertGreater(result["componentsAdded"], 0)
                    self.assertEqual(result["unresolved"], 0)
                self.assertEqual(
                    self.apply(code, full_setup, add_components=True),
                    {"added": 0, "linked": 0, "unresolved": 0, "componentsAdded": 0},
                )
                paper = self.create(
                    "papers", component=local["id"], year=2028, session="May/Jun"
                )
                response = main.syllabus_for_paper(UUID(paper["id"]))
                self.assertEqual(response["maximum"], maxima[int(number) - 1])
                self.assertIn(
                    topic_key, {item["key"] for item in response["topics"]["eligible"]}
                )
                previous = self.selection(code, year=2025, stage="A")
                self.assertEqual(self.apply(code, previous)["unresolved"], 0)
                after = main.syllabus_for_paper(UUID(paper["id"]))
                self.assertEqual(
                    after["topics"]["eligible"], response["topics"]["eligible"]
                )
        with store.database() as db:
            payload = transfer.backup(db)
        with patch.object(store, "ROOT", self.root / "restored"):
            store.initialize()
            with store.database() as db:
                transfer.restore(db, payload, True)
                self.assertEqual(transfer.backup(db), payload)

    def test_non_mathematics_historical_subtopics_keep_numbered_labels(self):
        entry = syllabus.edition_for("9702", 2028)
        nodes = {node["key"]: node for node in entry["topics"]}
        self.assertEqual(
            syllabus.display_label("9702", nodes["1.2"], nodes), "1.2 SI units"
        )

    def test_v4_migration_and_backup_round_trip(self):
        with patch.object(store, "ROOT", self.root / "old"):
            with store.database() as db:
                legacy_migrations = (domain.create_v1, *store.MIGRATIONS[1:4])
                for version, migrate in enumerate(legacy_migrations, 1):
                    migrate(db)
                    db.execute(f"pragma user_version={version}")
                before = domain.snapshot(db)
                legacy = transfer.backup(db)
            store.initialize()
            with store.database() as db:
                self.assertEqual(domain.snapshot(db), before)
                self.assertEqual(syllabus.metadata(db), {"selections": [], "links": []})
                self.assertEqual(transfer.backup(db), legacy)
        self.apply("9702", self.selection("9702"))
        with store.database() as db:
            payload = transfer.backup(db)
            self.assertEqual(payload["format"], "cie-backup-v2")
        with patch.object(store, "ROOT", self.root / "restored"):
            store.initialize()
            with store.database() as db:
                transfer.restore(db, payload, False)
                self.assertFalse(syllabus.metadata(db)["links"])
                transfer.restore(db, payload, True)
                self.assertEqual(transfer.backup(db), payload)
            store.initialize()
            with store.database() as db:
                manifest = recovery.capture(db, store.ROOT)
                recovery.restore_copy(manifest, self.root / "physical-copy")
                transfer.restore(db, legacy, True)
                self.assertFalse(syllabus.metadata(db)["links"])
