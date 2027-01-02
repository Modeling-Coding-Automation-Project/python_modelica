"""Build and load a project's generated pybind11 extension."""

from functools import cache
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from types import ModuleType

from ..codegen import EMBEDDED
from ..i18n import tr


_SIMULATIONS = Path(__file__).resolve().parent
EXTERNAL_LIBRARIES = _SIMULATIONS.parents[2] / "external_libraries"
# Check the actual build inputs. The Windows distribution ships these files
# without Git metadata, and an uninitialized checkout can have empty folders.
NUMPY_DEPLOY = Path("python_numpy_to_cpp/python_numpy/numpy_deploy.py")
_REQUIRED_FILES = (
    Path("base_utility_cpp/base_utility/base_utility.hpp"),
    Path("python_math_to_cpp/base_math/base_math.hpp"),
    Path("python_math_to_cpp/python_math/python_math.hpp"),
    Path("python_numpy_to_cpp/base_matrix/base_matrix.hpp"),
    Path("python_numpy_to_cpp/python_numpy/python_numpy_linalg_lu.hpp"),
    Path("python_numpy_to_cpp/python_numpy/python_numpy_singular_value_decomposition.hpp"),
    NUMPY_DEPLOY,
)
_TOOLCHAIN = _SIMULATIONS.parents[2] / \
    "llvm-mingw" if EMBEDDED and os.name == "nt" else None
# The portable application uses its own Clang and LLD. Link libc++ and
# libunwind statically so loading a cached .pyd never needs the tools on PATH.
_WINDOWS_FLAGS = (
    "--no-default-config", "--target=x86_64-w64-mingw32", "-stdlib=libc++",
    "-rtlib=compiler-rt", "-unwindlib=libunwind", "-fuse-ld=lld", "-shared", "-static",
    "-std=c++17", "-O3", "-DNDEBUG", "-fno-fast-math", "-ffp-contract=off",
    "-ftemplate-depth=4096", "-fbracket-depth=4096", "-s",
)
_INCLUDES = (
    _SIMULATIONS,
    *dict.fromkeys(EXTERNAL_LIBRARIES /
                   file.parent for file in _REQUIRED_FILES if file.suffix == ".hpp"),
)


def library_warning() -> str | None:
    """Recheck on selection and before code generation, even in a running editor."""
    missing = dict.fromkeys(file.parts[0] for file in _REQUIRED_FILES
                            if not (EXTERNAL_LIBRARIES / file).is_file())
    if not missing:
        return None
    return tr("server.cppBundledLibraries" if EMBEDDED else "server.cppSubmodules",
              names="\n".join(missing))


def _cmake(sources: dict[str, str]) -> str:
    # Name each translation unit explicitly. Old generated files and user files
    # left in the project must not become part of a different model.
    units = "\n".join(f'    "{name}"' for name in sorted(
        sources) if name.endswith(".cpp"))
    includes = "\n".join(
        f"    [=[{directory.as_posix()}]=]" for directory in _INCLUDES)
    return f"""cmake_minimum_required(VERSION 3.18)
project(modelica LANGUAGES CXX)
find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
find_package(pybind11 CONFIG REQUIRED)

set(PM_MODULE_NAME simulator CACHE STRING "Python extension name")
pybind11_add_module(simulator MODULE NO_EXTRAS
{units}
)
target_compile_features(simulator PRIVATE cxx_std_17)
target_compile_definitions(simulator PRIVATE PM_MODULE_NAME=${{PM_MODULE_NAME}})
target_include_directories(simulator PRIVATE
    "${{CMAKE_CURRENT_SOURCE_DIR}}"
{includes}
)
set_target_properties(simulator PROPERTIES
    OUTPUT_NAME "${{PM_MODULE_NAME}}"
    LIBRARY_OUTPUT_DIRECTORY_RELEASE "${{CMAKE_CURRENT_BINARY_DIR}}"
    CXX_VISIBILITY_PRESET hidden
)
if(MSVC)
    target_compile_options(simulator PRIVATE /O2 /fp:precise /utf-8 /bigobj)
elseif(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(simulator PRIVATE -O3 -fno-fast-math -ffp-contract=off -ftemplate-depth=4096)
    if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
        target_compile_options(simulator PRIVATE -fbracket-depth=4096)
    endif()
endif()
"""


def _module_name(sources: dict[str, str], pybind11) -> str:
    """Include the generated build rules, numerical headers and Python ABI."""
    if _TOOLCHAIN is not None:
        version = _TOOLCHAIN / "version.txt"
        if not version.is_file():
            raise ValueError(tr("server.cppMissing", dependency=version))
        flags = {
            "llvm-mingw": version.read_text(encoding="ascii"), "options": _WINDOWS_FLAGS}
    else:
        flags = {key: os.environ.get(key) for key in (
            "CXX", "CXXFLAGS", "LDFLAGS", "CL", "_CL_", "CMAKE_GENERATOR",
            "CMAKE_GENERATOR_PLATFORM", "CMAKE_GENERATOR_TOOLSET", "CMAKE_TOOLCHAIN_FILE",
        )}
    signature = (sys.version, sysconfig.get_platform(), sysconfig.get_config_var("EXT_SUFFIX"),
                 pybind11.__version__, flags, sources)
    digest = sha256(json.dumps(signature, sort_keys=True).encode())
    for directory in (*_INCLUDES, Path(pybind11.get_include())):
        for path in sorted(directory.rglob("*")):
            if path.suffix in (".h", ".hpp", ".inl", ".tpp"):
                digest.update(path.relative_to(
                    directory).as_posix().encode() + b"\0")
                digest.update(sha256(path.read_bytes()).digest())
    return "_pm_" + digest.hexdigest()[:32]


def _write_sources(directory: Path, sources: dict[str, str]) -> None:
    for name, source in sources.items():
        path = directory / name
        if path.resolve() != path or (path.exists() and not path.is_file()):
            raise ValueError(tr("server.targetNotFile", name=name))
        data = source.encode()
        if not path.is_file() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=path.parent) as temporary:
                pending = Path(temporary) / path.name
                pending.write_bytes(data)
                pending.replace(path)


def _commands(sources: dict[str, str], name: str, target: Path, pybind11):
    lib = Path(sys.base_prefix) / "libs" / \
        f"python{sys.version_info.major}{sys.version_info.minor}.lib"
    if _TOOLCHAIN is not None:
        compiler = _TOOLCHAIN / "bin/clang++.exe"
        for dependency in (compiler, _TOOLCHAIN / "bin/ld.lld.exe", lib):
            if not dependency.is_file():
                raise ValueError(
                    tr("server.cppMissing", dependency=dependency))
        includes = ("gen_code", *_INCLUDES, pybind11.get_include(),
                    sysconfig.get_path("include"))
        units = [
            f"gen_code/{file}" for file in sorted(sources) if file.endswith(".cpp")]
        return ([
            compiler, *_WINDOWS_FLAGS, f"-DPM_MODULE_NAME={name}",
            *(f"-I{directory}" for directory in includes), *
            units, lib, "-o", f"build/{target.name}",
        ],)

    cmake = shutil.which("cmake")
    if not cmake:
        raise ValueError(tr("server.cppMissing", dependency="CMake >= 3.18"))
    python = [f"-DPython_EXECUTABLE={Path(sys.executable).as_posix()}"]
    if os.name == "nt" and lib.is_file():
        python.extend([f"-DPython_LIBRARY={lib.as_posix()}",
                       f"-DPython_INCLUDE_DIR={Path(sysconfig.get_path('include')).as_posix()}"])
    return (
        [cmake, "-S", "gen_code", "-B", "build", "-DCMAKE_BUILD_TYPE=Release",
         *python, f"-Dpybind11_DIR={Path(pybind11.get_cmake_dir()).as_posix()}",
         f"-DPM_MODULE_NAME={name}"],
        [cmake, "--build", "build", "--config", "Release", "--parallel", "2"],
    )


def _compile(sources: dict[str, str], name: str, target: Path, pybind11) -> None:
    # A private snapshot isolates concurrent builds and avoids CMake interpreting
    # special characters in project paths. Only publish a complete extension.
    with TemporaryDirectory() as temporary:
        stage = Path(temporary).resolve()
        _write_sources(stage / "gen_code", sources)
        (stage / "build").mkdir()
        for command in _commands(sources, name, target, pybind11):
            result = subprocess.run(command, cwd=stage, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if result.returncode:
                raise ValueError(tr("server.cppBuildFailed",
                                 error=result.stdout.strip()))
        with TemporaryDirectory(dir=target.parent) as pending:
            binary = Path(pending) / target.name
            shutil.copyfile(stage / "build" / target.name, binary)
            if not target.exists():
                binary.replace(target)


@cache
def _load(name: str, path: Path) -> ModuleType:
    # pybind11 caches by the fully qualified import name. Isolate projects with
    # identical source while keeping the compiled file usable after a move.
    scope = sha256(os.fsencode(path.parent)).hexdigest()[:16]
    spec = spec_from_file_location(f"_project_{scope}.{name}", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_module(project: Path, sources: dict[str, str]) -> ModuleType:
    """Compile the supplied gen_code sources once per model and load by path."""
    try:
        import pybind11
    except ImportError as error:
        raise ValueError(
            tr("server.cppMissing", dependency="pybind11")) from error
    for directory in _INCLUDES:
        if not directory.is_dir():
            raise ValueError(tr("server.cppMissing", dependency=directory))
    if "main.cpp" not in sources:
        raise ValueError("main.cpp")
    for filename in sources:
        if not re.fullmatch(r"(?:[\w -]+/)*[\w .-]+\.(?:cpp|hpp|h|inl|tpp)", filename):
            raise ValueError(tr("server.targetNotFile", name=filename))
    project = project.resolve()
    sources = {**sources, "CMakeLists.txt": _cmake(sources)}
    _write_sources(project / "gen_code", sources)
    name = _module_name(sources, pybind11)
    target = project / "build" / \
        (name + sysconfig.get_config_var("EXT_SUFFIX"))
    if target.resolve() != target or (target.exists() and not target.is_file()):
        raise ValueError(tr("server.targetNotFile", name=target.name))
    if not target.is_file():
        target.parent.mkdir(exist_ok=True)
        _compile(sources, name, target, pybind11)
    return _load(name, target)
