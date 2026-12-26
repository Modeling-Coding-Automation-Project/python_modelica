import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PYTHON = "3.13.17"
EMBED_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"


def embed_python(runtime: Path):
    url = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
    with urlopen(url, timeout=90) as response:
        package = response.read()
    if hashlib.sha256(package).hexdigest() != EMBED_SHA256:
        raise ValueError(f"SHA-256 mismatch for {url}")
    with ZipFile(io.BytesIO(package)) as archive:
        archive.extractall(runtime)
    (runtime / "LICENSE.txt").rename(runtime / "LICENSE-CPython.txt")
    (runtime / "python313._pth").write_text("python313.zip\n.\npackages\n", encoding="ascii")


def install_packages(runtime: Path):
    packages = runtime / "packages"
    subprocess.run([
        sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
        "--only-binary=:all:", "--platform", "win_amd64", "--implementation", "cp",
        "--python-version", PYTHON, "--abi", "cp313", "--no-compile",
        "--target", packages, "-r", HERE / "requirements.txt",
    ], check=True)
    for scripts in (packages / "Scripts", packages / "bin"):
        if scripts.is_dir():
            shutil.rmtree(scripts)
    if not any((packages / "PySide6").rglob("QtWebEngineProcess.exe")):
        raise FileNotFoundError("QtWebEngineProcess.exe")
    if not (packages / "plotly/package_data/plotly.min.js").is_file():
        raise FileNotFoundError("plotly.min.js")


def install_msvc(runtime: Path):
    for name in ("msvcp140", "msvcp140_1", "msvcp140_2", "msvcp140_codecvt_ids",
                 "vcruntime140", "vcruntime140_1", "concrt140"):
        filename = name + ".dll"
        shutil.copyfile(runtime / "packages/PySide6" / filename, runtime / filename)


def copy_cpp_support(runtime: Path):
    # The embeddable distribution omits the development files needed by
    # pybind11. The build interpreter has the same version and architecture.
    shutil.copytree(sysconfig.get_path("include"), runtime / "include")
    (runtime / "libs").mkdir()
    shutil.copyfile(Path(sys.base_prefix) / "libs/python313.lib", runtime / "libs/python313.lib")

    for name, folders in (
        ("base_utility_cpp", ("base_utility",)),
        ("python_math_to_cpp", ("base_math", "python_math")),
        ("python_numpy_to_cpp", ("base_matrix", "python_numpy")),
    ):
        source = ROOT / "external_libraries" / name
        target = runtime / "external_libraries" / name
        target.mkdir(parents=True)
        shutil.copyfile(source / "LICENSE.txt", target / "LICENSE.txt")
        for folder in folders:
            # python_numpy also provides numpy_deploy.py for matrix generation.
            shutil.copytree(source / folder, target / folder,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def copy_sources(runtime: Path):
    app = ROOT / "src/python_modelica"
    for source in (app / "frontend").glob("*.ts"):
        if not (app / "static/build" / source.with_suffix(".js").name).is_file():
            raise FileNotFoundError("Run tsc --project src/python_modelica before packaging.")
    target = runtime / "src/python_modelica"
    shutil.copytree(app, target, ignore=shutil.ignore_patterns("frontend", "tsconfig.json", "__pycache__", "*.pyc"))
    for path in (ROOT / "src").glob("*.py"):
        shutil.copyfile(path, runtime / "src" / path.name)
    shutil.copyfile(ROOT / "LICENSE.txt", runtime / "LICENSE.txt")


def make_archive(runtime: Path, archive: Path) -> str:
    with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=6) as payload:
        for file in sorted(runtime.rglob("*")):
            if file.is_file():
                payload.write(file, file.relative_to(runtime).as_posix())
    with archive.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    if sysconfig.get_platform() != "win-amd64" or sys.version.split()[0] != PYTHON:
        raise SystemExit(f"Build with CPython {PYTHON} for Windows x64.")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    output = ROOT / "bin/python_modelica.exe"
    output.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        stage = Path(temporary)
        runtime = stage / "runtime"
        embed_python(runtime)
        copy_sources(runtime)
        copy_cpp_support(runtime)
        install_packages(runtime)
        install_msvc(runtime)
        archive = stage / "runtime.zip"
        digest = make_archive(runtime, archive)
        translations = runtime / "src/python_modelica/locales/launcher.json"
        subprocess.run([
            compiler, "/nologo", "/codepage:65001", "/target:winexe", "/platform:x64", "/optimize+",
            "/reference:System.IO.Compression.dll", "/reference:System.IO.Compression.FileSystem.dll",
            "/reference:System.Runtime.Serialization.dll", f"/resource:{translations},launcher.json",
            "/reference:System.Windows.Forms.dll", f"/resource:{archive.name},{digest}",
            f"/out:{output.name}", HERE / "Launcher.cs",
        ], cwd=stage, check=True)
        (stage / output.name).replace(output)
    print(f"{output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
