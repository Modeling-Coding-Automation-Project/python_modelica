"""Use the public API on saved projects without an editor or HTTP server."""

from contextlib import redirect_stdout
from importlib.util import cache_from_source
from io import StringIO
from pathlib import Path

import numpy as np
import pytest

from src.python_modelica import ProjectStore, SimulationError, compile_project, run_simulation
from src.python_modelica.i18n import use_language
from src.python_modelica.simulations.progress import PROGRESS_ENV, RESULT_ENV
from tests.support.circuits import series


def test_compile_and_run_saved_project(tmp_path, monkeypatch, capsys):
    diagram = series("R1")
    diagram["blocks"][0]["controller"] = {"write": ["V"]}
    diagram["settings"].update(end_time=0.002, time_step=0.001)
    saved = ProjectStore(tmp_path).create("", "接地 回路", diagram)
    folder = tmp_path / saved["path"]
    monkeypatch.chdir(tmp_path)

    # Compile regenerates the scripts and preserves user code, without running it.
    (folder / "run.py").write_text("raise SystemExit('old runner')")
    (folder / "diagram_to_sympy_physical.py").unlink()
    controller = folder / "controller.py"
    with controller.open("a", encoding="utf-8") as stream:
        stream.write("\nfrom pathlib import Path\nPath('started').touch()\n")
    result = folder / "result.npz"
    result.write_bytes(b"previous")
    compiled = compile_project(saved["path"])
    assert compiled["compiled"] and compiled["elapsedSeconds"] > 0
    assert result.read_bytes() == b"previous"
    assert not (folder / "started").exists()
    assert Path(cache_from_source(str(controller))).is_file()
    log = capsys.readouterr().out
    assert "コンパイル中" in log and "コンパイルが完了しました" in log

    report = run_simulation(folder)
    assert report["result"] == result.name and report["elapsedSeconds"] > 0
    assert (folder / "started").exists()
    with np.load(result) as data:
        np.testing.assert_allclose(data["R1_v"], 12)
    log = capsys.readouterr().out
    assert "実行中" in log and "準備中" in log and "結果を保存中" in log
    assert "実行完了" in log and "前回処理時間" in log and "result.npz" in log


def test_controller_stop_is_a_successful_run_and_keeps_the_configured_end_time(tmp_path):
    diagram = series("R1")
    diagram["blocks"][-1]["controller"] = {"read": ["i"]}
    diagram["settings"].update(
        end_time=.01, time_step=.001, controller_time_step=.002)
    store = ProjectStore(tmp_path)
    store.create("", "stop", diagram)
    folder = tmp_path / "stop"
    script = folder / "controller.py"
    original = script.read_text(encoding="utf-8")
    script.write_text(original.replace("        return controller", """
        controller["log"]["current"] = R1_i
        controller["simulation"]["end_flag"] = time >= .003
        return controller"""), encoding="utf-8")
    compile_project(folder)
    report = run_simulation(folder)
    assert "warning" not in report
    with np.load(folder / report["result"]) as archive:
        np.testing.assert_allclose(archive["time"], np.arange(5) * .001)
        np.testing.assert_allclose(
            archive["controller_log:current"], [.12] * 5)
    assert store.load("stop")["diagram"]["settings"]["end_time"] == .01


def test_run_prints_live_progress_and_warning(tmp_path):
    ProjectStore(tmp_path).create("", "demo", series("R1"))
    folder = tmp_path / "demo"
    # The child cannot finish until the caller has printed and flushed a sample.
    (folder / "run.py").write_text(f"""
import os, time
from pathlib import Path

progress = Path(os.environ[{PROGRESS_ENV!r}])
progress.write_text('{{"completed": 1, "total": 3}}')
deadline = time.monotonic() + 10
while '33.3%' not in Path('output.txt').read_text(encoding='utf-8'):
    if time.monotonic() > deadline:
        raise SystemExit("No progress received")
    time.sleep(0.05)
progress.write_text('{{"completed": 3, "total": 3, "warning": "test warning"}}')
Path(os.environ[{RESULT_ENV!r}]).write_bytes(b"new")
""")
    terminal = folder / "output.txt"
    with use_language("en"), terminal.open("w", encoding="utf-8") as stream, redirect_stdout(stream):
        report = run_simulation(folder)
    log = terminal.read_text(encoding="utf-8")
    assert b"\r" not in terminal.read_bytes().replace(b"\r\n", b"\n")
    assert "[#" in log and "-]" in log
    assert log.index("Running") < log.index("33.3%") < log.index(
        "Saving results") < log.index("Run complete")
    assert report["warning"] == "test warning" and report["warning"] in log
    assert (folder / "result.npz").read_bytes() == b"new"


@pytest.mark.parametrize("fail", [False, True])
def test_terminal_progress_reuses_one_line_and_finishes_it(tmp_path, monkeypatch, fail):
    ProjectStore(tmp_path).create("", "demo", series("R1"))
    monkeypatch.setenv("COLUMNS", "30")
    terminal = StringIO()
    terminal.isatty = lambda: True

    def run(self, path, revision, *, on_progress):
        on_progress({"completed": 1, "total": 4})
        on_progress({"completed": 2, "total": 4})
        if fail:
            raise SimulationError("stopped")
        on_progress({"completed": 4, "total": 4})
        return {"result": "result.npz", "elapsedSeconds": 1.0}

    monkeypatch.setattr(ProjectStore, "run", run)
    with redirect_stdout(terminal):
        if fail:
            with pytest.raises(SimulationError, match="stopped"):
                run_simulation(tmp_path / "demo")
        else:
            run_simulation(tmp_path / "demo")
    log = terminal.getvalue()
    assert "[#####---------------]    25%\r[##########----------]    50%" in log
    if fail:
        assert log.endswith("50%\n")
    else:
        assert "\r[####################]   100% 結果を保存中\n実行完了" in log


def test_run_failure_keeps_previous_result(tmp_path, capsys):
    ProjectStore(tmp_path).create("", "demo", series("R1"))
    folder = tmp_path / "demo"
    (folder / "result.npz").write_bytes(b"previous")
    (folder / "run.py").write_text("raise SystemExit('runner error')")
    with pytest.raises(SimulationError, match="runner error"):
        run_simulation(folder)
    assert "実行完了" not in capsys.readouterr().out
    assert (folder / "result.npz").read_bytes() == b"previous"
    assert not list(folder.glob(".pm-run-*"))


@pytest.mark.parametrize("operation", [compile_project, run_simulation])
def test_missing_project_is_not_created(operation, tmp_path):
    with pytest.raises(FileNotFoundError):
        operation(tmp_path / "missing" / "demo")
    assert not (tmp_path / "missing").exists()
