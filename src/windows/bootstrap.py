"""Install the Windows dependencies verified and staged by the launcher."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile


def install_compiler(runtime: Path):
    packages = json.loads(
        (runtime / "downloads.json").read_text(encoding="utf-8"))
    compiler = next(item for item in packages if item["file"] == "llvm.zip")
    target = runtime / "llvm-mingw"
    with ZipFile(runtime.parent / compiler["file"]) as archive:
        extract_compiler(archive, compiler["prefix"], target)
    (target / "version.txt").write_text(compiler["sha256"], encoding="ascii")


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
    directories = ("include/", "lib/clang/23/include/",
                   "x86_64-w64-mingw32/share/mingw32/")
    for entry in archive.infolist():
        if not entry.filename.startswith(prefix):
            continue
        name = entry.filename[len(prefix):]
        if entry.is_dir() or not (name in files or name.startswith(directories)):
            continue
        path = target / ("bin/clang++.exe" if name ==
                         "bin/clang-23.exe" else name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(entry) as source, path.open("wb") as output:
            shutil.copyfileobj(source, output)
        files.discard(name)
    if files:
        raise FileNotFoundError(f"Missing LLVM-MinGW files: {sorted(files)}")


def install_packages(runtime: Path):
    packages = runtime / "packages"
    subprocess.run([
        sys.executable, "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated", "install",
        "--disable-pip-version-check", "--no-input", "--no-cache-dir", "--no-index",
        "--find-links", runtime.parent / "wheels", "--only-binary=:all:", "--require-hashes",
        "--no-compile", "--target", packages, "-r", runtime / "requirements.txt",
    ], env={**os.environ, "PIP_CONFIG_FILE": os.devnull}, check=True)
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
    # Python already supplies and loads vcruntime140 and vcruntime140_1.
    # Make the other C++ runtime DLLs available before PySide6 is imported.
    for name in ("msvcp140", "msvcp140_1", "msvcp140_2", "msvcp140_codecvt_ids", "concrt140"):
        filename = name + ".dll"
        shutil.copyfile(runtime / "packages/PySide6" /
                        filename, runtime / filename)


def main():
    runtime = Path(__file__).resolve().parent
    install_compiler(runtime)
    install_packages(runtime)
    install_msvc(runtime)
    # Leave pip and the user's site-packages off the application's search path.
    (runtime / "python313._pth").write_text("Lib\nDLLs\n.\npackages\n", encoding="ascii")


if __name__ == "__main__":
    main()
