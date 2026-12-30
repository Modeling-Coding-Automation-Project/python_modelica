import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory, TemporaryFile
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PYTHON = "3.13.17"
EMBED_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
LLVM_MINGW = "20261215"
LLVM_SHA256 = "3a8a99a53ba23f48e8f9c41214e3170a97aeb1b0b7d9dd2eb4e2c514669a2797"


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
    if not any((packages / "imageio_ffmpeg/binaries").glob("ffmpeg*.exe")):
        raise FileNotFoundError("FFmpeg for video export")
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


def install_compiler(runtime: Path):
    """Ship just the x64 C++ compiler, linker, headers, runtime and notices."""
    package = f"llvm-mingw-{LLVM_MINGW}-ucrt-x86_64"
    url = f"https://github.com/mstorsjo/llvm-mingw/releases/download/{LLVM_MINGW}/{package}.zip"
    with TemporaryFile() as download:
        with urlopen(url, timeout=180) as response:
            shutil.copyfileobj(response, download)
        download.seek(0)
        if hashlib.file_digest(download, "sha256").hexdigest() != LLVM_SHA256:
            raise ValueError(f"SHA-256 mismatch for {url}")
        with ZipFile(download) as archive:
            extract_compiler(archive, package + "/", runtime / "llvm-mingw")


def extract_compiler(archive: ZipFile, prefix: str, target: Path):
    # Use the actual Clang driver as clang++.exe, without the multi-target
    # wrapper, debugger, bundled Python or tools for other architectures.
    files = {
        "LICENSE.TXT", "bin/clang-23.exe", "bin/ld.lld.exe", "bin/libLLVM-23.dll",
        "bin/libclang-cpp.dll", "bin/libc++.dll", "bin/libunwind.dll",
        "lib/clang/23/lib/windows/libclang_rt.builtins-x86_64.a",
    }
    files.update("x86_64-w64-mingw32/lib/" + name for name in (
        "crtbegin.o", "crtend.o", "dllcrt2.o", "libc++.a", "libc++abi.a", "libunwind.a",
        "libmingw32.a", "libmingwex.a", "libmoldname.a", "libmsvcrt.a",
        "libadvapi32.a", "libshell32.a", "libuser32.a", "libkernel32.a",
    ))
    directories = ("include/", "lib/clang/23/include/", "x86_64-w64-mingw32/share/mingw32/")
    for entry in archive.infolist():
        name = entry.filename.removeprefix(prefix)
        if entry.is_dir() or not (name in files or name.startswith(directories)):
            continue
        path = target / ("bin/clang++.exe" if name == "bin/clang-23.exe" else name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(entry) as source, path.open("wb") as output:
            shutil.copyfileobj(source, output)
        files.discard(name)
    if files:
        raise FileNotFoundError(f"Missing LLVM-MinGW files: {sorted(files)}")
    (target / "version.txt").write_text(LLVM_SHA256, encoding="ascii")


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
        install_compiler(runtime)
        install_packages(runtime)
        install_msvc(runtime)
        archive = stage / "runtime.zip"
        digest = make_archive(runtime, archive)
        translations = runtime / "src/python_modelica/locales/launcher.json"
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
