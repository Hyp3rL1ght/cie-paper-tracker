"""Resolve an official series PDF and verify an exact raw component row."""

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from . import journal, store

HOST = "www.cambridgeinternational.org"
ORIGIN = "https://" + HOST
INDEX = (
    ORIGIN
    + "/programmes-and-qualifications/cambridge-advanced/cambridge-international-as-and-a-levels/grade-threshold-tables/"
)
MONTHS = {"Feb/Mar": "March", "May/Jun": "June", "Oct/Nov": "November"}
PDF_LIMIT = 8 * 1024 * 1024
WINDOWS = sys.platform == "win32"
LOGGER = logging.getLogger(__name__)


COMPONENT_IDENTITY = re.compile(
    r"^[ \t]*(?:grade\s+thresholds\s+taken\s+f\s*or|component\s+grade\s+thresholds\s+for)"
    r"\s+syllabus\s+([0-9]{4})\s*\([^)]+\)\s+in\s+the\s+"
    r"((?:March|June|November)\s+[0-9]{4})\s+(?:examination|exam\s+series)\b",
    re.IGNORECASE | re.MULTILINE,
)
GRADE_COLUMNS = r"A[ \t]+B[ \t]+C[ \t]+D[ \t]+E"
# Match the raw column labels together. Poppler places the last line of the
# maximum-mark label below the grade letters in both published templates.
RAW_COMPONENT_HEADER = re.compile(
    r"^[ \t]*minimum\s+raw\s+mark\s+required\s+for\s+grade:?"
    r"\s+maximum\s+raw"
    rf"(?:\s+mark\s+{GRADE_COLUMNS}\s+available"
    rf"|\s+mark(?:\s+available)?\s+{GRADE_COLUMNS}"
    rf"|\s+component\s+{GRADE_COLUMNS}\s+mark)[ \t]*\r?$",
    re.IGNORECASE | re.MULTILINE,
)
COMPONENT_ROW = re.compile(
    r"[ \t]*Component[ \t]+([0-9]{2})(?=[ \t]|$)[ \t]*(.*)", re.IGNORECASE
)


@dataclass(frozen=True)
class PaperIdentity:
    syllabus: str
    year: int
    session: str
    component: str
    variant: str

    @property
    def code(self):
        return self.component + self.variant

    @property
    def series(self):
        return f"{MONTHS[self.session]} {self.year}"

    @property
    def index_url(self):
        return INDEX + self.series.lower().replace(" ", "-") + "/"


class LookupIssue(ValueError):
    def __init__(self, status, message, source=None):
        super().__init__(message)
        self.status = status
        self.source = source


def official(url):
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.netloc.lower() == HOST


class OfficialRedirects(HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not official(newurl):
            raise LookupIssue(
                "unavailable", "Cambridge redirected outside its official host."
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, limit):
    if not official(url):
        raise LookupIssue(
            "unavailable", "The document URL is outside Cambridge’s official host."
        )
    request = Request(url, headers={"User-Agent": "CIE-Paper-Tracker/1.0"})
    with build_opener(OfficialRedirects()).open(request, timeout=6) as response:
        content = response.read(limit + 1)
    if len(content) > limit:
        raise LookupIssue(
            "unavailable", "The Cambridge download exceeded the size limit."
        )
    return content


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and (href := dict(attrs).get("href")):
            self.hrefs.append(href)


def find_pdf(html, identity):
    links = Links()
    links.feed(html)
    series_slug = identity.series.lower().replace(" ", "-")
    filename = re.compile(
        rf"^/images/[^/]*-{identity.syllabus}-{series_slug}-grade-threshold-table\.pdf$",
        re.IGNORECASE,
    )
    urls = set()
    for href in links.hrefs:
        url = urljoin(identity.index_url, href)
        parsed = urlsplit(url)
        if official(url) and filename.fullmatch(parsed.path):
            urls.add(ORIGIN + parsed.path)
    if len(urls) != 1:
        raise LookupIssue(
            "review" if urls else "unavailable",
            "The series lists multiple matching PDFs."
            if urls
            else "Cambridge’s series index has no matching syllabus PDF.",
            identity.index_url,
        )
    return urls.pop()


def parse_component(text, identity):
    pages = text.split("\f")
    identities = {
        (match[1], " ".join(match[2].lower().split()))
        for page in pages
        for match in COMPONENT_IDENTITY.finditer(page)
    }
    if identities != {(identity.syllabus, identity.series.lower())}:
        raise LookupIssue(
            "review", "The PDF’s syllabus and examination series could not be verified."
        )

    rows = []
    for number, page in enumerate(pages, 1):
        for header in RAW_COMPONENT_HEADER.finditer(page):
            # Only the contiguous block under the raw header is a component
            # table. Weighted options can appear anywhere else in the PDF.
            for line in page[header.end() :].splitlines():
                if not line.strip():
                    continue
                match = COMPONENT_ROW.fullmatch(line)
                if not match:
                    break
                if match[1] == identity.code:
                    rows.append((number, match[2].split()))

    if not rows:
        raise LookupIssue(
            "review",
            f"No unambiguous raw row for Component {identity.code} could be read.",
        )
    if len(rows) != 1:
        raise LookupIssue(
            "review", "The PDF contains multiple matching component rows."
        )
    page, cells = rows[0]
    if len(cells) != 6 or not re.fullmatch(r"[0-9]{1,5}", cells[0]):
        raise LookupIssue("review", "The component row has an unsupported layout.")
    maximum = int(cells[0])
    bounds = {}
    for grade, value in zip("ABCDE", cells[1:], strict=True):
        if value in {"-", "–", "—"}:
            continue
        if not re.fullmatch(r"[0-9]{1,5}", value):
            raise LookupIssue(
                "review", "The component row contains an unreadable boundary."
            )
        bounds[grade] = int(value)
    if (
        not maximum
        or not bounds
        or max(bounds.values()) > maximum
        or list(bounds.values()) != sorted(bounds.values(), reverse=True)
    ):
        raise LookupIssue(
            "review", "The component row has inconsistent raw mark boundaries."
        )
    return maximum, bounds, page


def extract_text(pdf):
    bundled = os.environ.get("TRACKER_BUNDLED_PDFTOTEXT")
    tool = bundled if bundled is not None else shutil.which("pdftotext")
    if tool is None:
        raise FileNotFoundError("pdftotext was not found on PATH")
    command = [str(Path(tool).resolve()), "-layout", "-enc", "UTF-8"]
    options = {"capture_output": True, "timeout": 8}
    try:
        if WINDOWS:
            # Some Windows builds reject PDF stdin. Use closed regular files
            # and pass ASCII filenames relative to the private working directory.
            with tempfile.TemporaryDirectory(prefix="cie-threshold-") as directory:
                scratch = Path(directory)
                (scratch / "input.pdf").write_bytes(pdf)
                if bundled is not None:
                    # Xpdf otherwise reads configuration from the current user's profile.
                    (scratch / "xpdfrc").touch()
                    command.extend(("-cfg", "xpdfrc"))
                subprocess.run(
                    [*command, "input.pdf", "output.txt"],
                    cwd=scratch,
                    check=True,
                    stdin=subprocess.DEVNULL,
                    **options,
                )
                return (scratch / "output.txt").read_text(encoding="utf-8")
        return subprocess.run(
            [*command, "-", "-"], input=pdf, check=True, **options
        ).stdout.decode("utf-8")
    except subprocess.CalledProcessError as err:
        LOGGER.warning(
            "PDF extraction via %r exited with status %d, stderr: %r",
            command[0],
            err.returncode,
            (err.stderr or b"")[:512].decode("utf-8", errors="backslashreplace"),
        )
        raise


def retrieve(identity):
    if not (
        re.fullmatch(r"[0-9]{4}", identity.syllabus)
        and re.fullmatch(r"[0-9]", identity.component)
        and re.fullmatch(r"[0-9]", identity.variant)
    ):
        raise LookupIssue(
            "unavailable",
            "Automatic lookup needs a four-digit syllabus and one digit each for component and variant.",
        )
    source = find_pdf(
        download(identity.index_url, 2 * 1024 * 1024).decode("utf-8", errors="replace"),
        identity,
    )
    try:
        pdf = download(source, PDF_LIMIT)
        if not pdf.startswith(b"%PDF-"):
            raise LookupIssue("review", "Cambridge did not return a readable PDF.")
        maximum, bounds, page = parse_component(extract_text(pdf), identity)
    except LookupIssue as err:
        raise LookupIssue(err.status, str(err), source) from err
    except (OSError, subprocess.SubprocessError, UnicodeError) as err:
        raise LookupIssue(
            "review",
            "PDF extraction failed. Open the official PDF to verify the component manually.",
            source,
        ) from err
    return {
        "source": source,
        "provenance": f"Cambridge official PDF · page {page} · Component {identity.code}",
        "verified": True,
        "bounds": bounds,
        "maximum": maximum,
    }


def paper_identity(db, paper):
    row = db.execute(
        """select json_extract(s.doc,'$.code'), json_extract(p.doc,'$.year'),
                  json_extract(p.doc,'$.session'), json_extract(c.doc,'$.name'),
                  json_extract(c.doc,'$.variant')
           from papers p join components c on c.id=p.parent
           join subjects s on s.id=c.parent where p.id=?""",
        (paper,),
    ).fetchone()
    return PaperIdentity(*row) if row else None


def saved_threshold(db, paper):
    row = db.execute("select doc from thresholds where parent=?", (paper,)).fetchone()
    if row:
        threshold = json.loads(row[0])
        return {
            "status": "cached" if threshold["verified"] else "existing",
            "threshold": threshold,
        }
    return None


def fetch(paper):
    with store.database() as db:
        workspace = journal.scope(db)
        identity = paper_identity(db, paper)
        if identity is None:
            return {"status": "missing"}
        if saved := saved_threshold(db, paper):
            return saved

    try:
        record = retrieve(identity)
    except LookupIssue as err:
        return {"status": err.status, "message": str(err), "source": err.source}
    except HTTPError as err:
        if err.code in (404, 410):
            return {
                "status": "unavailable",
                "message": "Cambridge has no published document at this series location.",
                "source": identity.index_url,
            }
        return {
            "status": "network",
            "message": f"Cambridge returned HTTP {err.code}. Try again later.",
        }
    except (URLError, TimeoutError, OSError):
        return {
            "status": "network",
            "message": "Cambridge could not be reached. Try again when online.",
        }

    # Downloads never hold the SQLite write lock. Recheck the paper and manual
    # data before committing, including when another request fetched it first.
    with store.database() as db:
        if journal.scope(db) != workspace or paper_identity(db, paper) != identity:
            return {
                "status": "changed",
                "message": "The paper changed during retrieval. Reopen it to try again.",
            }
        if saved := saved_threshold(db, paper):
            return saved
        threshold = store.save(
            db, "thresholds", {**record, "id": str(uuid4()), "paper": paper}
        )
        return {"status": "fetched", "threshold": threshold}
