"""Resolve an official series PDF and verify an exact raw component row."""

import json
import re
import subprocess
from dataclasses import dataclass
from html.parser import HTMLParser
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
    # Cambridge separates raw component rows from the weighted option table.
    title = re.compile(
        # Some official PDFs extract “for” as “f or” in this heading.
        rf"grade thresholds taken f\s?or syllabus\s+{identity.syllabus}\s*"
        rf"\([^)]+\)\s+in the\s+{identity.series}\s+examination\b",
        re.IGNORECASE,
    )
    if not title.search(re.sub(r"\s+", " ", text)):
        raise LookupIssue(
            "review", "The PDF’s syllabus and examination series could not be verified."
        )

    rows = []
    for number, page in enumerate(text.split("\f"), 1):
        raw_section = re.split(
            r"overall thresholds|mark after\s+weighting|combination of\s+components",
            page,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0]
        header = re.search(
            r"\bA[ \t]+B[ \t]+C[ \t]+D[ \t]+E[ \t]*$", raw_section, re.MULTILINE
        )
        if not header or not re.search(
            r"minimum raw mark required for grade",
            raw_section[: header.end()],
            re.IGNORECASE,
        ):
            continue
        data = raw_section[header.end() :]
        # The maximum heading may be stacked across three lines.
        maximum_heading = r"maximum\s+raw\s+mark(?:[^\S\n]+.*)?\s+available"
        if not re.search(
            maximum_heading,
            raw_section[: header.end()] + data.split("Component", 1)[0],
            re.IGNORECASE,
        ):
            continue
        started = False
        for line in data.splitlines():
            match = re.fullmatch(
                r"\s*Component[ \t]+([0-9]{2})[ \t]+(.*)", line, re.IGNORECASE
            )
            if match:
                started = True
                if match[1] == identity.code:
                    rows.append((number, match[2].split()))
            elif line.strip() and started:
                break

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
        extracted = subprocess.run(
            ["pdftotext", "-layout", "-enc", "UTF-8", "-", "-"],
            input=pdf,
            capture_output=True,
            check=True,
            timeout=8,
        ).stdout.decode("utf-8")
        maximum, bounds, page = parse_component(extracted, identity)
    except LookupIssue as err:
        raise LookupIssue(err.status, str(err), source) from err
    except (FileNotFoundError, subprocess.SubprocessError, UnicodeError) as err:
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
