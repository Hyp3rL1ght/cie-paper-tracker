"""Report the native PDF tool and whether it supports pipe and file input."""

import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path


def probe():
    tool = shutil.which("pdftotext")
    if tool is None:
        raise SystemExit("pdftotext was not found on PATH")
    executable = Path(tool).resolve()
    print(f"pdftotext executable={str(executable)!r}", flush=True)
    with executable.open("rb") as stream:
        print(f"sha256={hashlib.file_digest(stream, 'sha256').hexdigest()}", flush=True)
    fixture = Path(__file__).with_name("fixtures") / "cambridge/march-2026-9702.pdf"
    raw = fixture.read_bytes()
    with tempfile.TemporaryDirectory(prefix="cie-pdf-probe-") as directory:
        (Path(directory) / "input.pdf").write_bytes(raw)
        for label, args, data in (
            ("version", ["-v"], None),
            ("binary pipes", ["-layout", "-enc", "UTF-8", "-", "-"], raw),
            (
                "regular files",
                ["-layout", "-enc", "UTF-8", "input.pdf", "output.txt"],
                None,
            ),
        ):
            result = subprocess.run(
                [str(executable), *args],
                input=data,
                capture_output=True,
                cwd=directory,
                check=False,
                timeout=8,
            )
            print(
                f"{label}: exit={result.returncode} stdout_bytes={len(result.stdout)} "
                f"stderr={result.stderr[:1024]!r}",
                flush=True,
            )


if __name__ == "__main__":
    probe()
