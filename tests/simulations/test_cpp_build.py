"""Check the native build and reuse of a generated pybind11 extension."""

from pathlib import Path
import shutil
from unittest.mock import patch

import pytest

from src.python_modelica.simulations import cpp, cpp_build

pybind11 = pytest.importorskip("pybind11")


def test_missing_cpp_libraries_report_only_incomplete_submodules(tmp_path, monkeypatch):
    monkeypatch.setattr(cpp_build, "EMBEDDED", False)
    monkeypatch.setattr(cpp_build, "EXTERNAL_LIBRARIES", tmp_path)
    for file in cpp_build._REQUIRED_FILES:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).touch()
    assert cpp_build.library_warning() is None
    (tmp_path / cpp_build.NUMPY_DEPLOY).unlink()
    (tmp_path / "python_math_to_cpp/base_math/base_math.hpp").unlink()
    (tmp_path / "python_math_to_cpp/python_math/python_math.hpp").unlink()
    with pytest.raises(ValueError, match="git submodule update --init") as error:
        cpp._deploy()
    message = str(error.value)
    assert "base_utility_cpp" not in message
    assert message.count("python_math_to_cpp") == message.count(
        "python_numpy_to_cpp") == 1
    monkeypatch.setattr(cpp_build, "EMBEDDED", True)
    bundled = cpp_build.library_warning()
    assert "Windows" in bundled and "git submodule" not in bundled


@pytest.mark.skipif(not shutil.which("cmake"), reason="CMake is optional")
def test_compile_and_reload_from_unrelated_directory(tmp_path, monkeypatch):
    project = tmp_path / "回路 A;1"
    generated = project / "gen_code"
    generated.mkdir(parents=True)
    other = generated / "leftover.cpp"
    other.write_text("#error not part of the current model")
    monkeypatch.chdir(tmp_path.parent)
    sources = {
        "main.cpp": """
#include <pybind11/pybind11.h>
extern int read_coefficient();
PYBIND11_MODULE(PM_MODULE_NAME, m) {
    m.def("read", &read_coefficient);
}
""",
        "model/kernel.cpp": """
#include "parameters/values.hpp"
int read_coefficient() { return coefficient; }
""",
        "parameters/values.hpp": "constexpr int coefficient = 3;",
    }
    first = cpp_build.build_module(project, sources)
    assert first.read() == 3
    assert Path(first.__file__).parent == project / "build"
    files = [generated / filename for filename in (*sources, "CMakeLists.txt")]
    times = {path: path.stat().st_mtime_ns for path in files}
    moved = tmp_path / "別のプロジェクト"
    shutil.copytree(project, moved)
    with patch("subprocess.run", side_effect=AssertionError("unexpected rebuild")):
        assert cpp_build.build_module(
            project, dict(reversed(sources.items()))) is first
        assert times == {path: path.stat().st_mtime_ns for path in files}
        copied = cpp_build.build_module(moved, sources)
        assert copied.read() == 3
        assert Path(copied.__file__).parent == moved / "build"

    sources["parameters/values.hpp"] = "constexpr int coefficient = 7;"
    second = cpp_build.build_module(project, sources)
    assert second.read() == 7 and first.read() == 3
    assert second.__file__ != first.__file__
    assert other.read_text() == "#error not part of the current model"


def test_signature_tracks_dependency_headers_and_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(cpp_build, "_TOOLCHAIN", None)
    monkeypatch.setattr(cpp_build, "_INCLUDES", (tmp_path,))
    header = tmp_path / "matrix.hpp"
    header.write_text("#define SIZE 4")
    first = cpp_build._module_name({}, pybind11)
    header.write_text("#define SIZE 8")
    second = cpp_build._module_name({}, pybind11)
    assert first != second
    monkeypatch.setenv("CXXFLAGS", "-DSOME_FLAG")
    assert second != cpp_build._module_name({}, pybind11)


def test_packaged_build_tracks_its_own_compiler_and_options(tmp_path, monkeypatch):
    monkeypatch.setattr(cpp_build, "_TOOLCHAIN", tmp_path)
    version = tmp_path / "version.txt"
    version.write_text("first")
    first = cpp_build._module_name({}, pybind11)
    # The embedded compiler does not use a developer's local CMake settings.
    monkeypatch.setenv("CMAKE_GENERATOR", "Ninja")
    assert cpp_build._module_name({}, pybind11) == first
    version.write_text("second")
    second = cpp_build._module_name({}, pybind11)
    assert second != first
    monkeypatch.setattr(cpp_build, "_WINDOWS_FLAGS", ("-O2",))
    assert cpp_build._module_name({}, pybind11) != second


def test_sources_must_remain_below_gen_code(tmp_path):
    with pytest.raises(ValueError):
        cpp_build.build_module(tmp_path, {"main.cpp": "", "../other.hpp": ""})
    assert not (tmp_path / "other.hpp").exists()
