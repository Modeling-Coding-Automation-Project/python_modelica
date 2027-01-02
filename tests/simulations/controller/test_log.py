"""Controller observations share the physical output grid, including substeps."""

import numpy as np
import pytest
from numpy.testing import assert_allclose, assert_array_equal

from src.python_modelica.simulations import controller_log, runner
from tests.simulations.controller.test_run import create_project
from tests.support.circuits import circuit, series


def logged(data):
    return {name: value for name, value in data.items() if name.startswith(controller_log.PREFIX)}


@pytest.mark.parametrize("mode", ["normal", "numba", "cpp"])
def test_generated_controller_records_numeric_leaves_alongside_writes(tmp_path, mode):
    data = series("R1")
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["blocks"][-1]["controller"] = {"read": ["i"], "write": ["R"]}
    data["settings"].update(time_step=.01, end_time=.055,
                            controller_time_step=.02, simulation_mode=mode)
    data["controller_code"] = """
        import numpy as np
        assert controller == {"log": {}, "simulation": {"end_flag": False}}
        self.tick = getattr(self, "tick", 0) + 1
        controller["log"]["tick"] = self.tick
        controller["log"]["time"] = time
        controller["log"]["V1_V"] = np.int32(-self.tick)
        controller["log"]["feedback"] = {"電流": np.float32(R1_i), "index": np.uint64(self.tick)}
        V1_V = 2 * self.tick
        R1_R = 10
    """
    _, run = create_project(tmp_path, data)
    result = run()
    t = result.time
    assert_allclose(t, [0, .01, .02, .03, .04, .05, .055])
    tick = np.array([1, 1, 2, 2, 3, 3, 3])
    assert_array_equal(result.variables["V1_V"], 2 * tick)
    assert_allclose(result.variables["R1_i"], .2 * tick)
    observed = logged(result.variables)
    assert set(observed) == {"controller_log:" + k for k in ("tick",
                                                             "time", "V1_V", "feedback.電流", "feedback.index")}
    assert_array_equal(observed["controller_log:tick"], tick)
    assert_array_equal(observed["controller_log:V1_V"], -tick)
    assert_array_equal(observed["controller_log:feedback.index"], tick)
    assert_allclose(observed["controller_log:time"], (tick - 1) * .02)
    # The controller reads the previous command's response before changing it.
    assert_allclose(observed["controller_log:feedback.電流"],
                    [.12, .12, .2, .2, .4, .4, .4])
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert set(archive.files) == {"time", *result.variables}
        for key, values in observed.items():
            assert archive[key].shape == t.shape and archive[key].dtype == np.float64
            assert_array_equal(archive[key], values)


@pytest.mark.parametrize("interval", [.003, .01 / 3, .02, .13])
def test_dense_and_sparse_output_hold_last_command(tmp_path, interval):
    data = series("L1")
    data["settings"].update(time_step=.01, end_time=.056, controller_time_step=.02,
                            solver="rk45", output_interval=interval)
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["controller_code"] = """
        self.tick = getattr(self, "tick", 0) + 1
        self.memory = getattr(self, "memory", {})
        self.memory["command"] = V1_V = self.tick
        controller["log"]["loop"] = self.memory
    """
    _, run = create_project(tmp_path, data)
    result = run()
    expected = np.floor(result.time / .02 + 1e-12) + 1
    assert_array_equal(
        result.variables["controller_log:loop.command"], expected)
    assert_array_equal(result.variables["V1_V"], expected)


def test_skip_invalid_channels_individually_even_on_unsampled_ticks(tmp_path):
    data = series("R1")
    data["settings"].update(time_step=.01, end_time=.04,
                            solver="rk45", output_interval=.02)
    data["blocks"][-1]["controller"] = {"read": ["v"]}
    data["controller_code"] = """
        import numpy as np
        controller["log"].update({
            "valid": R1_v, "changing": np.int8(1) if not time else 2.5,
            "bool": True, "bool_": np.bool_(False), "object": object(),
            "text": "123", "list": [1], "vector": np.array([42]), "zero_dim": np.array(42),
            "complex": complex(1), "numpy_complex": np.complex64(1),
            "nan": np.nan, "inf": -np.inf, "overflow": 10**1000, "timedelta": np.timedelta64(1, 's'),
            "sometimes": None if time == .01 else 2, "nested": {"good": np.float16(4), "bad": None},
            "": 1, 5: 2, "bad\\nkey": 3,
        })
        if time != .01:
            controller["log"]["missing"] = 1
        if time:
            controller["log"]["late"] = 1
        controller["log"]["self"] = controller["log"]
    """
    _, run = create_project(tmp_path, data)
    result = run()
    channels = logged(result.variables)
    assert list(channels) == ["controller_log:valid",
                              "controller_log:changing", "controller_log:nested.good"]
    assert_allclose(channels["controller_log:changing"], [1, 2.5, 2.5])
    assert_allclose(channels["controller_log:nested.good"], 4)
    assert_array_equal(
        channels["controller_log:valid"], result.variables["R1_v"])
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert set(archive.files) == {"time", *result.variables}


def test_special_names_and_shared_dictionary_roundtrip(tmp_path):
    data = series("R1")
    data["settings"].update(end_time=0)
    data["blocks"][-1]["controller"] = {"read": ["i"]}
    data["controller_code"] = """
        shared = {"gain": 5, "npy": 6}
        controller["log"].update({"a": shared, "b": shared, "a.gain": 7,
                               "速度 [m/s]": 8, "rate%2F": 9, "a\\\\b": 10, "a.npy": 11})
    """
    _, run = create_project(tmp_path, data)
    values = logged(run().variables)
    assert len(values) == 9
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        for key, v in values.items():
            assert controller_log.valid_key(key)
            assert_array_equal(archive[key], v)
        names = {int(v[0]): controller_log.quantity(k)
                 for k, v in values.items()}
        assert names[8] == "速度 [m/s]" and names[9] == "rate%2F" and names[10] == "a\\b"
        assert_array_equal(archive["controller_log:a.gain"], [5])


@pytest.mark.parametrize("stop", [False, True])
def test_read_only_phasor_measurements_keep_peaks_and_sample_numeric_logs(tmp_path, stop):
    data = circuit("Vac3ph1", "YLoad1", wires=[("Vac3ph1.abc", "YLoad1.abc")])
    data["blocks"][0]["parameters"].update(V=400, f=50, phase=0, steadyState=1)
    data["blocks"][1]["parameters"].update(R=10, L=0, C=0)
    data["blocks"][1]["controller"] = {"read": ["va"]}
    data["settings"].update(solver="rk45", time_step=.001, controller_time_step=.002,
                            end_time=.0055, output_interval=.0005)
    data["controller_code"] = 'controller["log"].update({"t": time, "complex": YLoad1_va, "peak": abs(YLoad1_va)})'
    if stop:
        data["controller_code"] += '\ncontroller["simulation"]["end_flag"] = time >= .004'
    _, run = create_project(tmp_path, data)
    result = run()
    assert result.time[-1] == (.004 if stop else .0055)
    tick = np.floor(result.time / .002 + 1e-12) * .002
    assert_allclose(result.variables["controller_log:t"], tick)
    assert "controller_log:complex" not in result.variables
    assert_allclose(result.variables["controller_log:peak"], abs(
        result.phasors["YLoad1_va"]))
    assert_allclose(result.variables["YLoad1_va"], 400 * np.sqrt(
        2 / 3) * np.sin(100 * np.pi * result.time), atol=1e-10)
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert archive["frequency"] == 50 and archive["YLoad1_va"].shape == ()
        assert_allclose(archive["controller_log:t"], tick)


def test_old_handwritten_controller_and_updated_controller_use_same_simulator(tmp_path):
    data = series("R1")
    data["settings"].update(end_time=.002)
    data["blocks"][0]["controller"] = {"write": ["V"]}
    script, run = create_project(tmp_path, data)
    generated = script.read_text(encoding="utf-8")
    script.write_text(
        "class Controller:\n    def step(self, time):\n        return 3\n", encoding="utf-8")
    assert_allclose(run().variables["V1_v"], 3)
    simulator = script.with_name("sympy_physical_simulator.py")
    timestamp = simulator.stat().st_mtime_ns
    script.write_text(generated.replace("        return ", "        controller['log']['t'] = time\n        return "),
                      encoding="utf-8")
    result = runner.run(script.parent)
    assert_array_equal(result.variables["controller_log:t"], result.time)
    assert simulator.stat().st_mtime_ns == timestamp


def test_early_stop_records_the_final_control_tick_and_trims_channels(tmp_path):
    data = series("I1", source="Cell1")
    data["blocks"][0].update(initial={"soc": .2}, controller={"read": ["soc"]})
    data["blocks"][0]["parameters"].update(capacity=.01, socMin=.11)
    data["blocks"][-1]["parameters"]["I"] = 3.6
    data["settings"].update(solver="rk45", time_step=.25,
                            end_time=2, output_interval=.4)
    data["controller_code"] = 'controller["log"]["charge"] = Cell1_soc'
    _, run = create_project(tmp_path, data)
    result = run()
    assert_allclose(result.time, [0, .4, .8, 1])
    assert_allclose(
        result.variables["controller_log:charge"], [.2, .175, .125, .1])
