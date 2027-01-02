"""Assemble a hash-locked, unpacked Windows x64 qualification payload."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from urllib.request import urlopen
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
INPUTS = json.loads((HERE / "inputs.json").read_text(encoding="utf-8"))


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def download(pin, cache):
    url = pin["url"]
    name = PurePosixPath(urlsplit(url).path).name
    cached = cache / name
    if not cached.exists():
        with tempfile.TemporaryDirectory(dir=cache) as scratch:
            part = Path(scratch) / name
            with urlopen(url, timeout=60) as response, part.open("wb") as file:
                if urlsplit(response.url).scheme != "https":
                    raise ValueError(f"Non-HTTPS download for {name}")
                shutil.copyfileobj(response, file)
            if digest(part) != pin["sha256"]:
                raise ValueError(f"Download checksum mismatch for {name}")
            part.replace(cached)
    if digest(cached) != pin["sha256"]:
        raise ValueError(
            f"Cached checksum mismatch for {cached}. Remove it before retrying."
        )
    return cached


def extract(archive, destination, *, flat_wheel=False):
    with ZipFile(archive) as source:
        for entry in source.infolist():
            name = PurePosixPath(entry.filename)
            if (
                name.is_absolute()
                or ".." in name.parts
                or "\\" in entry.filename
                or ":" in entry.filename
                or (flat_wheel and name.parts[0].endswith(".data"))
            ):
                raise ValueError(
                    f"Unsupported archive member {entry.filename} in {archive.name}"
                )
            if not entry.is_dir():
                target = destination.joinpath(*name.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.open(entry) as content, target.open("xb") as file:
                    shutil.copyfileobj(content, file)


def frontend(destination):
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not node or not npm:
        raise RuntimeError(
            "Install the pinned Node.js release with npm before building."
        )
    version = subprocess.check_output([node, "--version"], text=True).strip()
    if version != f"v{INPUTS['node']}":
        raise RuntimeError(
            f"Use Node.js {INPUTS['node']} for assembly, found {version}."
        )
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    for name, package in lock["packages"].items():
        if package.get("inBundle"):
            # npm verifies these files as part of the parent package tarball.
            package = lock["packages"][name.rsplit("/node_modules/", 1)[0]]
        if name and (
            urlsplit(package.get("resolved", "")).scheme != "https"
            or not package.get("integrity")
        ):
            raise ValueError(f"npm lock lacks HTTPS and integrity metadata for {name}")

    subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=ROOT, check=True)
    subprocess.run(
        [npm, "run", "build", "--", "--mode", "windows-runtime"],
        cwd=ROOT,
        env={**os.environ, "CIE_WINDOWS_BUILD_DIR": str(destination)},
        check=True,
    )
    if not (destination / "index.html").is_file():
        raise RuntimeError("The frontend did not produce index.html.")


def assemble(payload, cache, revision):
    requirements = dict(
        line.split("==", 1)
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    if requirements != {name: pin["version"] for name, pin in INPUTS["wheels"].items()}:
        raise ValueError("Update the Windows wheel lock to match requirements.txt.")

    runtime = payload / "runtime"
    app = payload / "app"
    notices = payload / "notices"
    xpdf_notices = notices / "xpdf"
    tools = payload / "tools"
    for folder in (runtime, app / "backend", xpdf_notices, tools):
        folder.mkdir(parents=True)
    extract(download(INPUTS["python"], cache), runtime)
    (runtime / "python314._pth").write_bytes(b"python314.zip\n.\npackages\n../app\n")
    for pin in INPUTS["wheels"].values():
        extract(download(pin, cache), runtime / "packages", flat_wheel=True)

    with ZipFile(download(INPUTS["xpdf"], cache)) as archive:
        prefix = f"xpdf-tools-win-{INPUTS['xpdf']['version']}/"
        (tools / "pdftotext.exe").write_bytes(
            archive.read(prefix + "bin64/pdftotext.exe")
        )
        for member in archive.namelist():
            if member.startswith(prefix + "doc/") and not member.endswith("/"):
                (xpdf_notices / PurePosixPath(member).name).write_bytes(
                    archive.read(member)
                )
        for name in ("README", "COPYING", "COPYING3", "ANNOUNCE", "INSTALL", "CHANGES"):
            (xpdf_notices / name).write_bytes(archive.read(prefix + name))
    shutil.copyfile(
        download(INPUTS["xpdf_source"], cache),
        xpdf_notices / f"xpdf-{INPUTS['xpdf_source']['version']}.tar.gz",
    )
    shutil.copyfile(HERE / "REDISTRIBUTION.md", notices / "REDISTRIBUTION.md")

    for path in sorted((ROOT / "backend").glob("*.py")):
        shutil.copyfile(path, app / "backend" / path.name)
    shutil.copyfile(
        ROOT / "backend" / "syllabus_catalogue.json",
        app / "backend" / "syllabus_catalogue.json",
    )
    for name in (
        "desktop.py",
        "desktop_background.py",
        "desktop_console.py",
        "desktop_update.py",
        "requirements.txt",
    ):
        shutil.copyfile(ROOT / name, app / name)
    shutil.copyfile(HERE / "windows_runtime.py", app / "windows_runtime.py")
    for name in ("Launch Tracker.cmd", "Stop Tracker.cmd"):
        # Batch files use the same line endings regardless of checkout settings.
        (payload / name).write_bytes(
            (HERE / name)
            .read_text(encoding="ascii")
            .replace("\n", "\r\n")
            .encode("ascii")
        )
    frontend(app / "dist")
    (app / "dist" / ".vite" / "license.md").replace(notices / "frontend.md")
    (app / "dist" / ".vite").rmdir()
    # Vite reports its JS module graph. Add the CSS framework's license and
    # notices from dependencies already embedded in pdfmake's browser build.
    modules = ROOT / "node_modules"
    supplements = notices / "frontend-supplements"
    for package in (
        "tailwindcss",
        "@mathjax/src",
        "@noble/hashes",
        "@pdfmake/svg-to-pdfkit",
        "base64-js",
        "fflate",
        "fontkit",
        "linebreak",
        "pdfkit",
        "png-js",
        "restructure",
        "sax",
        "unicode-properties",
        "unicode-trie",
    ):
        destination = supplements / package
        destination.mkdir(parents=True)
        for path in sorted((modules / package).iterdir()):
            if path.is_file() and path.name.lower().startswith(
                ("license", "licence", "notice", "copying")
            ):
                shutil.copyfile(path, destination / path.name)

    files = {
        path.relative_to(payload).as_posix(): {
            "sha256": digest(path),
            "bytes": path.stat().st_size,
        }
        for path in sorted(payload.rglob("*"))
        if path.is_file()
    }
    manifest = {
        "target": "windows-x64",
        "revision": revision,
        "inputs": INPUTS,
        "npm_lock_sha256": digest(ROOT / "package-lock.json"),
        "payload_bytes_without_manifest": sum(
            details["bytes"] for details in files.values()
        ),
        "files": files,
    }
    (payload / "build-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, required=True, help="New payload directory"
    )
    parser.add_argument(
        "--cache", type=Path, default=ROOT / ".cache" / "windows-runtime"
    )
    parser.add_argument("--revision", required=True, help="Source commit SHA")
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{40}", args.revision):
        parser.error("--revision must be a full commit SHA")
    output = args.output.absolute()
    if output.exists() or output.is_symlink():
        parser.error("Choose a new output directory.")
    output.parent.mkdir(parents=True, exist_ok=True)
    args.cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        dir=output.parent, prefix=".cie-build-"
    ) as scratch:
        payload = Path(scratch) / "payload"
        assemble(payload, args.cache.resolve(), args.revision)
        payload.rename(output)
    print(f"Built Windows x64 payload at {output}")


if __name__ == "__main__":
    main()
