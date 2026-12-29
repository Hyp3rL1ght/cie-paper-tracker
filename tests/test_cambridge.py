import unittest
from dataclasses import replace
from unittest.mock import patch

from backend import cambridge

PAPER = cambridge.PaperIdentity("9709", 2025, "May/Jun", "1", "2")
SOURCE = cambridge.ORIGIN + "/Images/123-math-9709-june-2025-grade-threshold-table.pdf"
TEXT = """
Grade thresholds taken for Syllabus 9709 (Fixture) in the June 2025 examination.
                                     Minimum raw mark required for grade:
              Maximum raw
                  mark               A     B     C     D     E
                available
Component 11     100                 95    80    60    40    20
Component 12      75                 60    50    –     25    15
Component 13      75                 59    49    39    29    19

The overall thresholds for the different grades were set as follows.
Option      Maximum mark after weighting   Combination of components    A*  A   B   C   D   E
A1          125                           12, 21                       110 90  80  70  60  50
"""


class CambridgeTest(unittest.TestCase):
    def test_exact_link_host_and_series(self):
        href = SOURCE.removeprefix(cambridge.ORIGIN)
        self.assertEqual(
            cambridge.find_pdf(
                f'<a href="{href}">here</a><a href="https://example.org{href}">wrong host</a>',
                PAPER,
            ),
            SOURCE,
        )
        for bad in (
            href.replace("9709", "9702"),
            href.replace("2025", "2024"),
            "//example.org" + href,
            href.replace("june", "march"),
        ):
            with self.subTest(bad=bad), self.assertRaises(cambridge.LookupIssue):
                cambridge.find_pdf(f'<a href="{bad}">wrong</a>', PAPER)

    def test_component_table_parser(self):
        self.assertEqual(
            cambridge.parse_component(TEXT, PAPER),
            (75, {"A": 60, "B": 50, "D": 25, "E": 15}, 1),
        )
        self.assertEqual(
            cambridge.parse_component(TEXT, replace(PAPER, variant="1"))[0], 100
        )
        for different in (
            replace(PAPER, syllabus="9702"),
            replace(PAPER, year=2024),
            replace(PAPER, session="Oct/Nov"),
            replace(PAPER, variant="9"),
            replace(PAPER, component="2"),
        ):
            with (
                self.subTest(paper=different),
                self.assertRaises(cambridge.LookupIssue),
            ):
                cambridge.parse_component(TEXT, different)

    def test_ambiguous_and_unreadable_documents_require_review(self):
        for text in (
            TEXT.replace("Component 12", "Component 11"),
            TEXT.replace("Component 13", "Component 12"),
            TEXT.replace("60    50    –", "60    50"),
            TEXT.replace("60    50    –", "76    50    –"),
            TEXT.replace("60    50    –", "50    60    –"),
            TEXT.replace("Minimum raw mark", "Minimum weighted mark"),
            TEXT.split("Component 11")[0] + TEXT[TEXT.index("The overall") :],
        ):
            with (
                self.subTest(text=text),
                self.assertRaises(cambridge.LookupIssue) as error,
            ):
                cambridge.parse_component(text, PAPER)
            self.assertEqual(error.exception.status, "review")

    def test_official_november_2025_spacing_and_component_boundaries(self):
        # Raw Paper 12 rows from Cambridge's November 2025 tables.
        for syllabus, name, cells in (
            ("9700", "Biology", [40, 30, 27, 23, 21, 17]),
            ("9609", "Business", [40, 36, 33, 30, 27, 25]),
            ("9708", "Economics", [30, 25, 22, 19, 16, 14]),
            ("9990", "Psychology", [60, 40, 36, 30, 27, 21]),
        ):
            with self.subTest(syllabus=syllabus):
                text = (
                    f"Grade thresholds taken f or Syllabus {syllabus} ({name}) "
                    "in the November 2025 examination.\n"
                    "             Minimum raw mark required for grade:\n"
                    "Maximum raw\nmark         A  B  C  D  E\navailable\n"
                    "Component 12 " + "  ".join(map(str, cells))
                )
                identity = cambridge.PaperIdentity(syllabus, 2025, "Oct/Nov", "1", "2")
                self.assertEqual(
                    cambridge.parse_component(text, identity),
                    (cells[0], dict(zip("ABCDE", cells[1:])), 1),
                )

    def test_pdf_extraction_errors_preserve_official_review_link(self):
        with (
            patch.object(
                cambridge,
                "download",
                side_effect=[
                    f'<a href="{SOURCE}">fixture</a>'.encode(),
                    b"%PDF-1.4 fixture",
                ],
            ),
            patch.object(cambridge.subprocess, "run", side_effect=FileNotFoundError),
            self.assertRaises(cambridge.LookupIssue) as error,
        ):
            cambridge.retrieve(PAPER)
        self.assertEqual(error.exception.status, "review")
        self.assertEqual(error.exception.source, SOURCE)
