"""Exercise project controllers through the generated run.py entry point."""

import os
import runpy

import numpy as np
import pytest
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.pulse import PulsePattern
from tests.support.circuits import circuit, series


def create_project(tmp_path, diagram):
    ProjectStore(tmp_path).create("", "project", diagram)
    folder = tmp_path / "project"
    controller = folder / "controller.py"
    assert controller.is_file()
    return controller, runpy.run_path(str(folder / "run.py"))["run"]


def test_commenting_a_parallel_load_removes_its_current_and_controller_signals(tmp_path):
    diagram = circuit("V1", "GND1", "R1", "R2", wires=[
        ("V1.n", "GND1.p"), ("V1.p", "R1.p"), ("R1.n", "GND1.p"),
        ("V1.p", "R2.p"), ("R2.n", "GND1.p"),
    ])
    diagram["settings"]["end_time"] = .002
    source, _, _, load = diagram["blocks"]
    source["controller"] = {"write": ["V"]}
    load["controller"] = {"read": ["i"], "write": ["R"]}
    store = ProjectStore(tmp_path)
    saved = store.create("", "parallel", diagram)
    folder = tmp_path / "parallel"
    script = folder / "controller.py"
    user_code = "        V1_V = 6"
    script.write_text(script.read_text().replace(
        "        return ", user_code + "\n        return "))
    run = runpy.run_path(str(folder / "run.py"))["run"]
    assert_allclose(run().variables["V1_i"], -.12)

    load["commented"] = True
    saved = store.save("parallel", diagram, saved["revision"])
    assert store.load("parallel")["diagram"] == diagram
    assert "R2_" not in script.read_text()
    assert user_code in script.read_text()
    assert_allclose(run().variables["V1_i"], -.06)
    with np.load(folder / "result.npz", allow_pickle=False) as result:
        assert not any(key.startswith("R2_") for key in result.files)
        assert_allclose(result["V1_V"], 6)

    load["commented"] = False
    store.save("parallel", diagram, saved["revision"])
    restored = run().variables
    assert_allclose(restored["V1_i"], -.12)
    assert_allclose(restored["R2_R"], 100)
    assert_allclose(restored["R2_i"], .06)


def test_body_quaternion_is_a_single_live_read_alongside_scalars(tmp_path):
    diagram = circuit("Body1", "WorldForce1", wires=[
                      ("Body1.frame_a", "WorldForce1.frame_b")])
    diagram["settings"].update(time_step=0.01, end_time=0.03, gravity=0)
    body, force = diagram["blocks"]
    body["initial"] = dict(qw=1, qx=2, qy=3, qz=4, wx=2)
    body["controller"] = {"read": ["m", "q", "wx"]}
    force["controller"] = {"write": ["fx", "fy", "fz"]}
    diagram["controller_code"] = """
        w, x, y, z = Body1_q
        assert (w, x, y, z) == (Body1_q.w, Body1_q.x, Body1_q.y, Body1_q.z)
        WorldForce1_fx = w
        WorldForce1_fy = x + Body1_m
        WorldForce1_fz = y + z + Body1_wx
    """
    script, run = create_project(tmp_path, diagram)
    assert "step(self, time, Body1_m, Body1_q, Body1_wx)" in script.read_text(
        encoding="utf-8")
    result = run().variables
    assert "Body1_q" not in result
    assert np.ptp(result["Body1_qw"]) > 0.001
    assert_allclose(result["WorldForce1_fx"], result["Body1_qw"])
    assert_allclose(result["WorldForce1_fy"],
                    result["Body1_qx"] + body["parameters"]["m"])
    assert_allclose(result["WorldForce1_fz"], result["Body1_qy"] +
                    result["Body1_qz"] + result["Body1_wx"])


@pytest.mark.parametrize("source, amplitude", [("Vac1", "V"), ("Iac1", "I")])
def test_controller_reads_and_updates_all_sine_parameters(tmp_path, source, amplitude):
    diagram = series("R1", source=source)
    diagram["settings"] = {"time_step": 0.025,
                           "end_time": 0.05, "solver": "rk4"}
    parameters = [amplitude, "f", "phase"]
    diagram["blocks"][0]["controller"] = {
        "read": parameters, "write": parameters}
    script, run = create_project(tmp_path, diagram)
    # Keep the generated signature and return, editing only the control logic.
    update = (f"        {source}_{amplitude} += 1\n"
              f"        {source}_f += 2\n"
              f"        {source}_phase += 0.2\n")
    script.write_text(script.read_text(encoding="utf-8").replace(
        "        return ", update + "        return "), encoding="utf-8")
    result = run()
    ticks = np.arange(1, 4)
    assert_allclose(result.variables[f"{source}_{amplitude}"], 1 + ticks)
    assert_allclose(result.variables[f"{source}_f"], 1 + 2 * ticks)
    assert_allclose(result.variables[f"{source}_phase"], 0.2 * ticks)
    expected = (1 + ticks) * np.sin(2 * np.pi *
                                    (1 + 2 * ticks) * result.time + 0.2 * ticks)
    assert_allclose(
        result.variables[f"{source}_{amplitude.lower()}"], expected)


def test_dc_current_controller_can_write_branch_current(tmp_path):
    diagram = series("R1", source="I1")
    diagram["settings"] = {"time_step": 0.01,
                           "end_time": 0.02, "solver": "euler"}
    diagram["blocks"][0]["controller"] = {"read": ["i", "I"], "write": ["i"]}
    script, run = create_project(tmp_path, diagram)
    script.write_text("""
class Controller:
    def step(self, time, I1_i, I1_I):
        assert I1_i == I1_I
        return I1_i + 1
""", encoding="utf-8")
    result = run()
    assert_allclose(result.variables["I1_i"], [2, 3, 4])
    assert_allclose(result.variables["I1_I"], [2, 3, 4])


def test_switch_accepts_boolean_commands_and_rejects_intermediate_states(tmp_path):
    diagram = series("R1", "SW1")
    diagram["settings"] = {"time_step": 0.01,
                           "end_time": 0.02, "solver": "euler"}
    switch = diagram["blocks"][-1]
    switch["parameters"].update(Ron=0, Goff=0)
    switch["controller"] = {"read": ["control"], "write": ["control"]}
    script, run = create_project(tmp_path, diagram)
    source = """
class Controller:
    def step(self, time, SW1_control):
        return not SW1_control
"""
    script.write_text(source, encoding="utf-8")
    assert_allclose(run().variables["SW1_i"], [0.12, 0, 0.12], atol=1e-14)
    script.write_text(source.replace(
        "not SW1_control", "0.5"), encoding="utf-8")
    with pytest.raises(ValueError, match="SW1.*control"):
        run()


@pytest.mark.parametrize("end_time, last_voltage, last_source", [
    (0.0035, 2.799, 8.1),  # A shortened final step is not a controller tick.
    (0.004, 3.078, 6.922),
])
def test_rc_feedback_samples_before_writing_and_holds_between_ticks(
        tmp_path, end_time, last_voltage, last_source):
    diagram = series("R1", "C1")
    diagram["settings"] = {"time_step": 0.001, "controller_time_step": 0.002,
                           "end_time": end_time, "solver": "euler"}
    source, _, resistor, capacitor = diagram["blocks"]
    source["controller"] = {"read": ["V"], "write": ["v"]}
    resistor["controller"] = {"read": ["i", "R", "v"], "write": []}
    capacitor["controller"] = {"read": ["v"], "write": []}
    script, run = create_project(tmp_path, diagram)
    script.write_text("""
from math import isclose

class Controller:
    def step(self, time, V1_V, R1_i, R1_R, R1_v, C1_v, /):
        assert R1_R == 100
        assert isclose(R1_i * R1_R, R1_v)
        assert isclose(V1_V, R1_v + C1_v)
        return 10 - C1_v
""", encoding="utf-8")

    # A full Euler step closes 10% of the gap to the held source voltage.
    result = run()
    assert_allclose(result.time, [0, 0.001, 0.002, 0.003, end_time])
    supply = np.array([10, 10, 8.1, 8.1, last_source])
    capacitor_voltage = np.array([0, 1, 1.9, 2.52, last_voltage])
    assert_allclose(result.variables["V1_v"], supply)
    assert_allclose(result.variables["V1_V"], supply)
    assert "R1_R" not in result.variables  # Read only.
    assert "C1_C" not in result.variables  # No controller I/O.
    assert_allclose(result.variables["C1_v"], capacitor_voltage)
    assert_allclose(result.variables["R1_i"],
                    (supply - capacitor_voltage) / 100)
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert set(archive.files) == {"time", *result.variables}
        assert_allclose(archive["V1_V"], supply)
        assert_allclose(archive["V1_v"], supply)
        assert_allclose(archive["C1_v"], capacitor_voltage)


def test_pwm_carrier_runs_between_control_ticks_and_stops_on_scalar_write(tmp_path):
    diagram = series("R1")
    diagram["settings"].update(
        time_step=10e-6, controller_time_step=100e-6, end_time=295e-6)
    diagram["blocks"][0]["controller"] = {"write": ["V"]}
    diagram["blocks"][-1]["controller"] = {"write": ["R"]}
    diagram["controller_code"] = """
from src.python_modelica.simulations.pulse import PulsePattern
self.calls = getattr(self, "calls", 0) + 1
R1_R = self.calls
V1_V = PulsePattern(5000, 12, ((0.1, 0.3), (0.65, 0.8))) if self.calls <= 2 else 7
""".strip()
    _, run = create_project(tmp_path, diagram)
    result = run().variables
    # Reissuing the command at 100 µs must not reset the 200 µs carrier.
    voltage = np.zeros(31)
    voltage[2:6] = voltage[13:16] = 12
    voltage[20:] = 7
    calls = np.repeat([1, 2, 3], [10, 10, 11])
    assert_allclose(result["R1_R"], calls)
    assert_allclose(result["V1_V"], voltage)
    assert_allclose(result["R1_i"], voltage / calls)


@pytest.mark.parametrize("frequency, high, window", [
    (0, 1, (0, 1)), (1, np.inf, (0, 1)), (1, 1, (-0.1, 0.4)),
    (1, 1, (0.7, 0.2)), (1, 1, (0.3, 1.1)),
])
def test_invalid_pulse_pattern(frequency, high, window):
    with pytest.raises(ValueError, match="PulsePattern"):
        PulsePattern(frequency, high, (window,))


def test_tuple_writes_at_default_period_and_controller_reload(tmp_path):
    diagram = series("R1")
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.002, "solver": "rk4"}
    source, _, resistor = diagram["blocks"]
    source["controller"] = {"read": [], "write": ["V"]}
    resistor["controller"] = {"read": [], "write": ["R"]}
    script, run = create_project(tmp_path, diagram)
    original = script.stat()
    for increment in (1, 2):
        # Even a same-size edit within one clock tick must be picked up.
        script.write_text(f"""
class Controller:
    count = 0

    def step(self, time, /):
        self.count += {increment}
        return self.count, 100 + 1000 * time
""", encoding="utf-8")
        os.utime(script, ns=(original.st_atime_ns, original.st_mtime_ns))
        values = run().variables
        voltage = increment * np.array([1, 2, 3])
        assert_allclose(values["V1_v"], voltage)
        assert_allclose(values["V1_V"], voltage)
        assert_allclose(values["R1_R"], [100, 101, 102])
        assert_allclose(values["R1_i"], voltage / [100, 101, 102])


def test_zero_duration_records_even_an_unchanged_write_once(tmp_path):
    diagram = series("R1")
    diagram["settings"]["end_time"] = 0
    diagram["blocks"][-1]["controller"] = {"write": ["R"]}
    script, run = create_project(tmp_path, diagram)
    result = run()
    assert result.variables["R1_R"].tolist() == [100.0]
    simulator = runpy.run_path(str(script.with_name("sympy_physical_simulator.py")))[
        "SympyPhysicalSimulator"]()
    assert simulator.variable_names.count("R1_R") == 1


def test_writing_zero_cannot_hide_indeterminate_current(tmp_path):
    diagram = circuit("GND1", "R1", wires=[
                      ("R1.p", "GND1.p"), ("R1.n", "GND1.p")])
    diagram["blocks"][1]["controller"] = {"write": ["R"]}
    script, run = create_project(tmp_path, diagram)
    script.write_text(
        "class Controller:\n    def step(self, time):\n        return 0\n")
    with pytest.raises(ValueError, match="R1.R.*一意"):
        run()


@pytest.mark.parametrize("closed, key", [(False, "Goff"), (True, "Ron")])
def test_switch_command_cannot_leave_free_voltage_or_current(tmp_path, closed, key):
    wires = [("SW1.p", "GND1.p")]
    if closed:
        wires.append(("SW1.n", "GND1.p"))
    diagram = circuit("SW1", "GND1", wires=wires)
    switch = diagram["blocks"][0]
    switch["parameters"].update(control=int(not closed), Ron=0, Goff=0)
    switch["controller"] = {"write": ["control", key]}
    script, run = create_project(tmp_path, diagram)
    script.write_text(f"""
class Controller:
    def step(self, time):
        return {closed}, 1e-5 if time == 0 else 0
""")
    with pytest.raises(ValueError, match=f"SW1.{key}.*一意"):
        run()


def test_writing_zero_is_valid_in_series_with_another_resistor(tmp_path):
    diagram = series("R1", "R2")
    diagram["settings"] = {"time_step": 0.1, "end_time": 0.1, "solver": "rk4"}
    diagram["blocks"][2]["controller"] = {"read": ["R"], "write": ["R"]}
    script, run = create_project(tmp_path, diagram)
    script.write_text(
        "class Controller:\n    def step(self, time, R1_R):\n        return R1_R if time == 0 else 0\n")
    assert_allclose(run().variables["R1_i"], [0.06, 0.12])


def test_read_only_controller_is_dormant_when_disabled(tmp_path):
    diagram = series("R1")
    diagram["settings"] = {"time_step": 0.01,
                           "end_time": 0.01, "solver": "rk4"}
    diagram["blocks"][-1]["controller"] = {"read": ["v", "i"], "write": []}
    script, run = create_project(tmp_path, diagram)
    script.write_text("""
from pathlib import Path

class Controller:
    def step(self, time, R1_v, R1_i, /):
        with Path(__file__).with_name("observed.txt").open("a") as observations:
            print(time, R1_v, R1_i, file=observations)
""", encoding="utf-8")
    run()
    observed = script.with_name("observed.txt")
    assert_allclose(np.loadtxt(observed), [[0, 12, 0.12], [0.01, 12, 0.12]])

    store = ProjectStore(tmp_path)
    saved = store.load("project")
    del saved["diagram"]["blocks"][-1]["controller"]
    store.save(**saved)
    assert script.is_file()
    script.write_text(
        "raise AssertionError('disabled controller loaded')\n", encoding="utf-8")
    assert_allclose(run().variables["R1_i"], [0.12, 0.12])


@pytest.mark.parametrize("bad_result", [None, "None", "(1, 2)", "float('nan')"],
                         ids=["missing-file", "missing-value", "wrong-count", "nonfinite"])
def test_controller_failure_preserves_previous_archive(tmp_path, bad_result):
    diagram = series("R1")
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.001, "solver": "rk4"}
    diagram["blocks"][0]["controller"] = {"read": [], "write": ["V"]}
    script, run = create_project(tmp_path, diagram)
    code = "class Controller:\n    def step(self, time):\n        return 6\n"
    script.write_text(code, encoding="utf-8")
    assert_allclose(run().variables["V1_v"], [6, 6])
    archive = script.with_name("result.npz")
    previous = archive.read_bytes()
    if bad_result is None:
        script.unlink()
    else:
        script.write_text(code.replace("return 6", f"return 7 if time == 0 else {bad_result}"),
                          encoding="utf-8")
    with pytest.raises((ValueError, FileNotFoundError)):
        run()
    assert archive.read_bytes() == previous
