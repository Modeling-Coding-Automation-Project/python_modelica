"""A controller can finish a run on an accepted control tick."""

import numpy as np
import pytest
from numpy.testing import assert_allclose, assert_array_equal

from src.python_modelica.simulations import runner
from src.python_modelica.simulations.progress import RunProgress
from tests.simulations.controller.test_run import create_project
from tests.support.circuits import series


@pytest.mark.parametrize("mode, solver, interval", [
    ("normal", "euler", .01), ("numba", "rk4", .01), ("cpp", "rk4", .01),
    ("normal", "rk45", .003), ("cpp", "radau", .03), ("normal", "radau", .2),
])
def test_stop_saves_final_tick_with_writes_and_logs(tmp_path, mode, solver, interval):
    data = series("L1")
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["settings"].update(simulation_mode=mode, solver=solver, time_step=.01, controller_time_step=.02,
                            end_time=.095, output_interval=interval)
    data["controller_code"] = """
        import numpy as np
        assert time <= .04
        self.count = getattr(self, "count", 0) + 1
        V1_V = self.count
        controller["log"]["loop"] = {"count": self.count, "t": time}
        controller["simulation"]["end_flag"] = np.bool_(self.count == 3)
    """
    script, _ = create_project(tmp_path, data)
    progress = RunProgress(tmp_path / "progress.json")
    result = runner.run(script.parent, progress=progress)
    assert progress.read() == {"completed": 4, "total": 4}
    expected = np.r_[np.arange(0, .04, interval), .04]
    assert_allclose(result.time, expected)
    tick = np.floor(expected / .02 + 1e-12)
    assert_allclose(result.variables["controller_log:loop.t"], tick * .02)
    assert_array_equal(result.variables["controller_log:loop.count"], tick + 1)
    assert_array_equal(result.variables["V1_V"], tick + 1)
    assert_allclose(result.variables["L1_v"], tick + 1)
    # The last command is visible at .04, but no further integration uses it.
    assert result.variables["L1_i"][-1] == pytest.approx(.06 /
                                                         data["blocks"][-1]["parameters"]["L"])
    with np.load(script.with_name("result.npz")) as archive:
        assert_array_equal(archive["time"], result.time)
        for name, values in result.variables.items():
            assert values.shape == expected.shape
            assert_array_equal(archive[name], values)


@pytest.mark.parametrize("stop", [0, .02])
def test_read_only_stop_includes_time_zero_and_does_not_step_again(tmp_path, stop):
    data = series("R1")
    data["blocks"][-1]["controller"] = {"read": ["i"]}
    data["settings"].update(time_step=.01, end_time=1,
                            controller_time_step=.02)
    data["controller_code"] = f"""
        controller["log"]["current"] = R1_i
        controller["simulation"]["end_flag"] = time >= {stop}
    """
    script, _ = create_project(tmp_path, data)
    sim = runner._load_simulator(script.parent)
    result = runner.record(sim)
    assert sim.time == stop
    assert not sim.step()
    assert sim.time == stop
    assert_allclose(result.time, np.arange(1 + round(stop / .01)) * .01)
    assert_allclose(result.variables["controller_log:current"], .12)
    assert list(k for k in result.variables if k.startswith(
        "controller_log:")) == ["controller_log:current"]


def test_legacy_log_dictionary_still_returns_channels(tmp_path):
    data = series("R1")
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["settings"].update(time_step=.01, end_time=.02)
    script, run = create_project(tmp_path, data)
    script.write_text("""class Controller:
    def step(self, time):
        return {"time": time, "simulation": {"input": 3}}, 5
""", encoding="utf-8")
    result = run()
    assert_array_equal(result.variables["controller_log:time"], result.time)
    assert_allclose(result.variables["controller_log:simulation.input"], 3)
    assert_allclose(result.variables["R1_i"], .05)


@pytest.mark.parametrize("invalid, message", [
    ('controller["simulation"]["end_flag"] = "False"', "end_flag"),
    ('controller["simulation"] = None', "simulation"),
    ('controller["log"] = []', "log"),
])
def test_bad_control_settings_do_not_replace_results(tmp_path, invalid, message):
    data = series("R1")
    data["blocks"][-1]["controller"] = {"read": ["i"]}
    data["settings"].update(end_time=.002)
    script, run = create_project(tmp_path, data)
    run()
    archive = script.with_name("result.npz")
    previous = archive.read_bytes()
    source = script.read_text(encoding="utf-8")
    script.write_text(source.replace("        return ",
                      f"        {invalid}\n        return "), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        run()
    assert archive.read_bytes() == previous
