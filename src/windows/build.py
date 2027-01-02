"""Build the Windows launcher with just the project and its installation instructions."""

import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PYTHON = "3.13.17"
PYTHON_SHA256 = "dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5"
LLVM_MINGW = "20261215"
LLVM_SHA256 = "3a8a99a53ba23f48e8f9c41214e3170a97aeb1b0b7d9dd2eb4e2c514669a2797"


def library_manifest():
    """Pin the selected headers, generator and licenses to the project's Git links."""
    for name, folders in (
        ("base_utility_cpp", ("base_utility",)),
        ("python_math_to_cpp", ("base_math", "python_math")),
        ("python_numpy_to_cpp", ("base_matrix", "python_numpy")),
    ):
        repo = f"external_libraries/{name}"
        revision = subprocess.check_output(
            ["git", "rev-parse", f"HEAD:{repo}"], cwd=ROOT, text=True).strip()
        # Match GitHub's archive on Windows too. With text=auto, disabling
        # autocrlf alone still leaves git archive using the platform's core.eol.
        data = subprocess.check_output([
            "git", "-c", "core.autocrlf=false", "-c", "core.eol=lf",
            "archive", "--format=zip", revision, "LICENSE.txt", *folders,
        ], cwd=ROOT / repo)
        with ZipFile(io.BytesIO(data)) as archive:
            files = {entry.filename: hashlib.sha256(archive.read(entry)).hexdigest()
                     for entry in archive.infolist() if not entry.is_dir()}
        yield {
            "name": name,
            "url": f"https://codeload.github.com/Modeling-Coding-Automation-Project/{name}/zip/{revision}",
            "file": f"{name}.zip",
            "prefix": f"{name}-{revision}/",
            "files": files,
        }


def wheel_download(pin: str):
    """Look up only the URL of the wheel whose digest is pinned in Git."""
    match = re.fullmatch(
        r"([\w.-]+)==([\w.]+)\s+--hash=sha256:([0-9a-f]{64})", pin)
    if not match:
        raise ValueError(
            f"Expected a pinned, hashed Windows requirement: {pin}")
    name, version, digest = match.groups()
    with urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=60) as response:
        files = json.load(response)["urls"]
    for item in files:
        if item["packagetype"] != "bdist_wheel" or item["digests"]["sha256"] != digest:
            continue
        url, filename = item["url"], item["filename"]
        if not (url.startswith("https://files.pythonhosted.org/") and url.endswith("/" + filename)
                and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.+-]*\.whl", filename)):
            raise ValueError(f"Invalid PyPI wheel URL or filename for {name}")
        return {"name": f"{name} {version}", "url": url, "file": f"wheels/{filename}", "sha256": digest}
    raise ValueError(
        f"No matching PyPI wheel for {name} {version} with SHA-256 {digest}")


def downloads(requirements: str):
    return [
        {
            "name": f"CPython {PYTHON}",
            "url": f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg",
            "file": "python.nupkg",
            "sha256": PYTHON_SHA256,
        },
        *library_manifest(),
        {
            "name": f"LLVM-MinGW {LLVM_MINGW}",
            "url": (f"https://github.com/mstorsjo/llvm-mingw/releases/download/{LLVM_MINGW}/"
                    f"llvm-mingw-{LLVM_MINGW}-ucrt-x86_64.zip"),
            "file": "llvm.zip",
            "prefix": f"llvm-mingw-{LLVM_MINGW}-ucrt-x86_64/",
            "sha256": LLVM_SHA256,
        },
        *(wheel_download(line)
          for line in requirements.splitlines() if line.strip()),
    ]


def application_files():
    # Never pick up a local environment, an old build or extra files in static/build.
    tracked = subprocess.check_output([
        "git", "ls-files", "-z", "--", "LICENSE.txt", "src/python_modelica", ":(glob)src/*.py",
    ], cwd=ROOT)
    for name in tracked.decode("utf-8").split("\0"):
        if not name or name == "src/python_modelica/tsconfig.json":
            continue
        if name.startswith("src/python_modelica/frontend/"):
            name = name.replace("/frontend/", "/static/build/",
                                1).removesuffix(".ts") + ".js"
            if not (ROOT / name).is_file():
                raise FileNotFoundError(
                    "Run tsc --project src/python_modelica before packaging.")
        yield name, ROOT / name


def make_archive(archive: Path) -> str:
    # Stable timestamps keep the runtime cache reusable across identical builds.
    with ZipFile(archive, "w") as payload:
        def add(name, data):
            payload.writestr(ZipInfo(name), data,
                             compress_type=ZIP_DEFLATED, compresslevel=6)

        for name, file in application_files():
            add(name, file.read_bytes())
        # Build in an empty directory so old pages and local files never ship.
        with TemporaryDirectory() as directory:
            site = Path(directory)
            subprocess.run([sys.executable, ROOT / "tools/build_help.py", "--output", site],
                           cwd=ROOT, check=True)
            for file in sorted(site.rglob("*")):
                if file.is_file():
                    add("src/help/" + file.relative_to(site).as_posix(),
                        file.read_bytes())
        add("bootstrap.py", (HERE / "bootstrap.py").read_bytes())
        requirements = (HERE / "requirements.txt").read_text(encoding="ascii")
        add("requirements.txt", requirements)
        add("downloads.json", json.dumps(downloads(requirements), sort_keys=True))
    with archive.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    if sysconfig.get_platform() != "win-amd64" or sys.version.split()[0] != PYTHON:
        raise SystemExit(f"Build with CPython {PYTHON} for Windows x64.")
    compiler = Path(os.environ["WINDIR"]) / \
        "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    output = ROOT / "bin/python_modelica.exe"
    output.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        stage = Path(temporary)
        archive = stage / "application.zip"
        digest = make_archive(archive)
        translations = ROOT / "src/python_modelica/locales/launcher.json"
        subprocess.run([
            compiler, "/nologo", "/codepage:65001", "/target:winexe", "/platform:x64", "/optimize+",
            "/reference:System.Core.dll", "/reference:System.Xml.dll",
            "/reference:System.IO.Compression.dll", "/reference:System.IO.Compression.FileSystem.dll",
            "/reference:System.Runtime.Serialization.dll", f"/resource:{translations},launcher.json",
            "/reference:System.Windows.Forms.dll", f"/resource:{archive.name},{digest}",
            f"/out:{output.name}", HERE / "Launcher.cs",
        ], cwd=stage, check=True)
        (stage / output.name).replace(output)
    print(f"{output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
