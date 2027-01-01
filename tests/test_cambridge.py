import shutil
import subprocess
import unittest
from dataclasses import replace
from pathlib import Path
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

    @unittest.skipUnless(shutil.which("pdftotext"), "Poppler required for PDF fixtures")
    def test_reference_pdf_layouts(self):
        for file_mode in {True} if cambridge.WINDOWS else (False, True):
            with (
                self.subTest(file_mode=file_mode),
                patch.object(cambridge, "WINDOWS", file_mode),
            ):
                self.check_reference_pdf_layouts()

    def check_reference_pdf_layouts(self):
        fixtures = Path(__file__).with_name("fixtures") / "cambridge"
        for name, original, year, session, code, expected in (
            (
                "march-2026-9702",
                "758533-physics",
                2026,
                "Feb/Mar",
                "33",
                [40, 32, 30, 27, 24, 21],
            ),
            (
                "march-2026-9702",
                "758533-physics",
                2026,
                "Feb/Mar",
                "42",
                [100, 63, 55, 45, 34, 23],
            ),
            (
                "march-2026-9709",
                "758531-mathematics",
                2026,
                "Feb/Mar",
                "62",
                [50, 44, 39, 32, 26, 20],
            ),
            (
                "november-2025-9231",
                "749711-further-mathematics-a-level",
                2025,
                "Oct/Nov",
                "12",
                [75, 45, 36, 30, 24, 18],
            ),
        ):
            month, _, syllabus = name.split("-")
            identity = cambridge.PaperIdentity(syllabus, year, session, *code)
            source = (
                cambridge.ORIGIN
                + f"/Images/{original}-{syllabus}-{month}-{year}-grade-threshold-table.pdf"
            )
            pdf = (fixtures / (name + ".pdf")).read_bytes()
            with (
                self.subTest(name=name, code=code),
                patch.object(
                    cambridge,
                    "download",
                    side_effect=[f'<a href="{source}">Thresholds</a>'.encode(), pdf],
                ) as download,
            ):
                self.assertEqual(
                    cambridge.retrieve(identity),
                    {
                        "source": source,
                        "provenance": f"Cambridge official PDF · page 1 · Component {code}",
                        "maximum": expected[0],
                        "bounds": dict(zip("ABCDE", expected[1:], strict=True)),
                        "verified": True,
                    },
                )
                self.assertEqual(download.call_args_list[0].args[0], identity.index_url)

    def test_revised_identity_and_raw_table_are_required(self):
        identity = cambridge.PaperIdentity("9702", 2026, "Feb/Mar", "1", "2")
        title = "Component grade thresholds for syllabus 9702 (Physics) in the March 2026 exam series."
        qualification = (
            "Syllabus grade thresholds for syllabus 9702 (Physics) in the March 2026 exam series.\n"
            "AS Level only\nStaged Assessment\nLinear Assessment\n"
            "Combination of components  Maximum weighted mark  A  B  C  D  E\n"
            "Component 12  260  200  190  180  170  160\n"
        )
        table = (
            "Minimum raw mark required for grade:\nMaximum raw\nComponent    A B C D E\nmark\n"
            "Component 12  40  31 28 24 21 18\n"
        )
        # A qualification page preceding the component table is ignored.
        self.assertEqual(
            cambridge.parse_component(
                qualification + "\f" + title + "\n" + table, identity
            ),
            (40, dict(zip("ABCDE", [31, 28, 24, 21, 18], strict=True)), 2),
        )
        for text in (
            title + "\n" + qualification,
            qualification + "\n" + table,
            title.replace("9702", "9701") + "\n" + table,
            title.replace("March", "June") + "\n" + table,
            title + "\n" + table + "\f" + title.replace("9702", "9701"),
            title + "\n" + table + "\nComponent 12  40  30 29 25 23 20\n",
            title + "\n" + table + "\f" + table,
            title + "\n" + table.replace("A B C D E", "A C B D E"),
            title + "\n" + table.replace("Component 12", "Component 13"),
        ):
            with (
                self.subTest(text=text),
                self.assertRaises(cambridge.LookupIssue) as error,
            ):
                cambridge.parse_component(text, identity)
            self.assertEqual(error.exception.status, "review")

    def test_file_extraction_cleans_up_after_converter_failure(self):
        scratch = None

        def fail(command, *, cwd, **_kwargs):
            nonlocal scratch
            scratch = cwd
            self.assertEqual(command[-2:], ["input.pdf", "output.txt"])
            self.assertEqual((cwd / "input.pdf").read_bytes(), b"%PDF-binary\r\n\xff")
            (cwd / "output.txt").write_bytes(b"partial output")
            raise subprocess.CalledProcessError(99, command, stderr=b"fixture error")

        with (
            patch.object(cambridge, "WINDOWS", True),
            patch.object(cambridge.shutil, "which", return_value="pdftotext"),
            patch.object(cambridge.subprocess, "run", side_effect=fail),
            self.assertLogs(cambridge.LOGGER, level="WARNING") as logs,
            self.assertRaises(subprocess.CalledProcessError),
        ):
            cambridge.extract_text(b"%PDF-binary\r\n\xff")
        self.assertIsNotNone(scratch)
        self.assertFalse(scratch.exists())
        self.assertIn("fixture error", logs.output[0])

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
