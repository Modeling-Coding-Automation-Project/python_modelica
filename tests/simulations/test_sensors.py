"""Three-terminal through/across measurements in generated and direct models."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica import validate_diagram
from src.python_modelica.app import create_viewer_app
from src.python_modelica.blocks.sensors import SPECS
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.blocks.test_subsystems import port, subsystem
from tests.support.circuits import circuit, series
from tests.support.models import generate, load_model, solve


def simulate(tmp_path, data):
    data["settings"].update(end_time=.005)
    model = load_model(tmp_path, data)
    _, definitions = generate(model)
    for block in data["blocks"]:
        if block["type"] in SPECS:
            probe = model.blocks[block["name"]]
            assert all(getattr(probe, key)
                       in definitions for key in SPECS[block["type"]][2])
    direct = solve(model, SimulationSettings(**data["settings"]))
    result = run(tmp_path / "project")
    for key, values in direct.variables.items():
        assert_allclose(result.variables[key], values, atol=1e-10, err_msg=key)
    return result


@pytest.mark.parametrize("kind", SPECS)
def test_measurements_are_read_only(kind):
    _, prefix, keys = SPECS[kind]
    data = circuit(prefix + "1")
    data["blocks"][0]["controller"] = {"read": list(keys)}
    validate_diagram(data)
    data["blocks"][0]["controller"]["write"] = [next(iter(keys))]
    with pytest.raises(ValueError, match="Write"):
        validate_diagram(data)


def test_passive_branch_cut_and_reverse_power_with_moving_reference(tmp_path):
    plain = circuit("V1", "R1", "R2", "C1", "GND1", wires=[
        ("V1.p", "R1.p"), ("R2.p", "V1.p"), ("R1.n", "C1.p"),
        ("R2.n", "C1.p"), ("V1.n", "C1.n"), ("V1.n", "GND1.p")])
    data = circuit("V1", "R1", "R2", "C1", "GND1", "ES1", "ES2", wires=[
        ("V1.p", "ES1.p"), ("ES1.n", "R1.p"), ("ES1.n", "ES2.n"), ("R2.p", "ES2.p"),
        ("ES1.ref", "C1.p"), ("ES2.ref", "C1.p"), ("R1.n", "C1.p"),
        ("R2.n", "C1.p"), ("V1.n", "C1.n"), ("V1.n", "GND1.p")])
    data["blocks"][5]["controller"] = {"read": ["v", "i", "power"]}
    data["controller_code"] = "assert ES1_power > 0 and abs(ES1_power - ES1_v * ES1_i) < 1e-10"
    baseline = simulate(tmp_path / "base", plain)
    result = simulate(tmp_path, data)
    y = result.variables
    for key, values in baseline.variables.items():
        np.testing.assert_array_equal(y[key], values)
    assert_allclose(y["ES1_v"], 12 - y["C1_v"])
    assert_allclose(y["ES1_i"], y["R1_i"] + y["R2_i"])
    assert_allclose(y["ES1_power"], y["ES1_v"] * y["ES1_i"])
    assert_allclose(y["ES2_power"], -y["R2_v"] * y["R2_i"])
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert_allclose(archive["ES2_power"][0], -1.44)
        assert "R1_power" not in archive


def test_domain_clock_is_unchanged_by_probe(tmp_path):
    plain = series("R1", "C1")
    measured = series("ES1", "R1", "C1")
    for case in (plain, measured):
        case["settings"].update(domain_time_steps={"electrical": .003})
    before = simulate(tmp_path / "base", plain).variables
    after = simulate(tmp_path, measured).variables
    for key, values in before.items():
        np.testing.assert_array_equal(after[key], values)
    assert_allclose(after["ES1_i"], after["R1_i"])


def test_sensor_across_subsystem_ports(tmp_path):
    inside = circuit("ES1", wires=[("high.p", "ES1.p"), ("ES1.n", "low.p")])
    inside["blocks"].extend([port("high"), port("low")])
    inside["blocks"][0]["controller"] = {"read": ["power"]}
    data = circuit("V1", "R1", "GND1", wires=[
        ("V1.p", "Meter.high"), ("Meter.low", "R1.p"), ("R1.n", "V1.n"), ("GND1.p", "V1.n")])
    data["blocks"].append(subsystem("Meter", inside))
    data["controller_code"] = "assert abs(components.Meter.ES1.power - 1.44) < 1e-10"
    assert_allclose(
        simulate(tmp_path, data).variables["Meter.ES1_power"], 1.44)


def test_bypassed_sensor_does_not_invent_a_branch_current(tmp_path):
    data = series("ES1", "R1")
    data["connections"].append({"id": "short", "from": {"block": "V1", "pin": "p"},
                                "to": {"block": "R1", "pin": "p"}})
    model = load_model(tmp_path, data)
    with pytest.raises(ValueError, match="ES1"):
        model.generate()


@pytest.mark.parametrize("steady", [0, 1])
def test_three_phase_sensor_uses_bus_potential_and_line_current(tmp_path, steady):
    data = circuit("Vac3ph1", "DeltaLoad1", "TPS1", "GroundedNeutral1", wires=[
        ("Vac3ph1.abc", "TPS1.p"), ("TPS1.n", "DeltaLoad1.abc"), ("TPS1.ref", "GroundedNeutral1.abc")])
    data["blocks"][0]["parameters"].update(V=400, f=50, steadyState=steady)
    data["blocks"][1]["parameters"].update(R=60)
    data["blocks"][2]["controller"] = {"read": ["activePower"]}
    data["controller_code"] = "assert abs(TPS1_activePower - 8000) < 1e-6"
    y = simulate(tmp_path, data).variables
    for phase in "abc":
        assert_allclose(y["TPS1_v" + phase],
                        y["Vac3ph1_v" + phase], atol=1e-10)
        assert_allclose(y["TPS1_i" + phase],
                        y["DeltaLoad1_i" + phase], atol=1e-10)
    assert_allclose(y["TPS1_activePower"], 8000)
    assert "TPS1_power" not in y
    assert_allclose(y["TPS1_reactivePower"], 0, atol=1e-10)
    assert_allclose(y["TPS1_apparentPower"], 8000)


@pytest.mark.parametrize("steady", [0, 1])
@pytest.mark.parametrize("q, reverse", [(4000, False), (-4000, False), (4000, True)])
def test_three_phase_power_triangle_and_direction(tmp_path, steady, q, reverse):
    source, load = ("n", "p") if reverse else ("p", "n")
    data = circuit("Vac3ph1", "TPS1", "YLoad1", wires=[
        ("Vac3ph1.abc", "TPS1." + source), ("TPS1." + load, "YLoad1.abc")])
    data["settings"].update(time_step=5e-5)
    data["blocks"][0]["parameters"].update(
        V=400, f=50, phase=np.pi / 8, steadyState=steady)
    if steady:
        data["blocks"][1]["parameters"]["movingAverageTime"] = .02
    data["blocks"][2]["parameters"].update(mode=2, V=400, f=50, P=3000, Q=q)
    if not steady and q > 0:
        # Start the parallel inductors in sinusoidal steady state.
        data["blocks"][2]["initial"] = {
            "iL" + phase: -math.sqrt(2 / 3) * q / 400 * math.cos(math.pi / 8 + shift * 2 * math.pi / 3)
            for phase, shift in zip("abc", (0, -1, 1))}
    sign = -1 if reverse else 1
    expected = {"activePower": sign * 3000,
                "reactivePower": sign * q, "apparentPower": 5000}
    data["blocks"][1]["controller"] = {"read": list(expected)}
    data["controller_code"] = "\n".join(
        f"assert abs(TPS1_{key} - ({value})) < 1e-5" for key, value in expected.items())
    y = simulate(tmp_path, data).variables
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        for key, value in expected.items():
            signal = "TPS1_" + key
            assert_allclose(y[signal], value, atol=1e-5, rtol=0)
            assert archive[signal].dtype == np.float64
            assert archive[signal].shape == (() if steady else y[signal].shape)
            assert_allclose(archive[signal], value, atol=1e-5, rtol=0)
    if steady:
        viewer = create_viewer_app(tmp_path, build=False).test_client()
        info = viewer.get("/api/results/data?path=project").json
        signals = {s["key"]: s for s in info["signals"]}
        for key, value in expected.items():
            power = signals["TPS1_" + key]
            assert power["constant"] == pytest.approx(value)
            assert "phasor" not in power
            response = viewer.get("/api/results/series", query_string={
                "path": "project", "revision": info["revision"], "key": power["key"], "offset": 1, "count": 3,
            })
            assert_allclose(np.frombuffer(
                response.data, dtype="<f8"), [value] * 3)


@pytest.mark.parametrize("stride", [1, 2])
def test_three_phase_power_window_uses_sensor_clock_and_partial_ticks(tmp_path, stride):
    data = circuit("Vac3ph1", "TPS1", "TPS2", "YLoad1", wires=[
        ("Vac3ph1.abc", "TPS1.p"), ("TPS1.n", "TPS2.p"), ("TPS2.n", "YLoad1.abc")])
    data["blocks"][2]["parameters"]["movingAverageTime"] = .0025
    data["blocks"][3]["parameters"].update(R=10, L=.03)
    data["settings"].update(time_step=.001, domain_time_steps={
                            "threePhase": .001 * stride})
    y = simulate(tmp_path, data).variables
    for key in ("va", "vb", "vc", "ia", "ib", "ic"):
        np.testing.assert_array_equal(y["TPS1_" + key], y["TPS2_" + key])
    for key in ("activePower", "reactivePower", "apparentPower"):
        raw = y["TPS1_" + key]
        if stride == 1:
            expected = [raw[0], raw[:2].mean(), *(
                (.5 * raw[i - 2] + raw[i - 1] + raw[i]) / 2.5 for i in range(2, 6))]
        else:
            # 2 ms sensor clock. Hold between ticks and finish with a 1 ms step.
            second = (.5 * raw[0] + 2 * raw[2]) / 2.5
            expected = [raw[0], raw[0], second, second, (.5 * raw[2] + 2 * raw[4]) / 2.5,
                        (1.5 * raw[4] + raw[5]) / 2.5]
        assert_allclose(y["TPS2_" + key], expected, atol=1e-10)


def test_power_average_controller_writes_replace_current_sample_and_logging_is_passive(tmp_path):
    data = circuit("Vac3ph1", "TPS1", "YLoad1", wires=[
        ("Vac3ph1.abc", "TPS1.p"), ("TPS1.n", "YLoad1.abc")])
    data["blocks"][0]["parameters"]["V"] = 10
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["blocks"][1]["parameters"]["movingAverageTime"] = .003
    data["blocks"][1]["controller"] = {
        "read": ["activePower", "movingAverageTime"]}
    data["blocks"][2]["parameters"]["R"] = 10
    data["controller_code"] = """
        assert TPS1_movingAverageTime == .003
        tick = round(time / .001)
        assert abs(TPS1_activePower - (10, 40, 220/3, 410/3)[tick]) < 1e-9
        Vac3ph1_V = 20 + 10 * tick
    """
    data["settings"].update(solver="rk45", time_step=.001, end_time=.003)
    load_model(tmp_path, data)
    base = run(tmp_path / "project").variables["TPS1_activePower"]
    assert_allclose(base, [40, 65, 290 / 3, 500 / 3])
    data["settings"]["output_interval"] = .0005
    load_model(tmp_path, data, "dense")
    dense = run(tmp_path / "dense").variables["TPS1_activePower"]
    np.testing.assert_array_equal(dense[::2], base)
    assert_allclose(dense[1::2], [40, (40 + 1.5 * 90) /
                    2.5, (.5 * 40 + 90 + 1.5 * 160) / 3])


def test_thermal_entropy_flow_and_temperature_difference(tmp_path):
    data = circuit("Tsrc1", "Tsrc2", "TS1", "Rth1", "Tref1", wires=[
        ("Tsrc1.n", "Tref1.p"), ("Tsrc2.n", "Tref1.p"), ("Tsrc1.p", "TS1.p"),
        ("TS1.n", "Rth1.p"), ("TS1.ref", "Tsrc2.p"), ("Rth1.n", "Tsrc2.p")])
    data["blocks"][0]["parameters"]["T0"] = 400
    data["blocks"][1]["parameters"]["T0"] = 300
    y = simulate(tmp_path, data).variables
    assert_allclose(y["TS1_T"], 100)
    assert_allclose(y["TS1_temperature"], 400)
    assert_allclose(y["TS1_Q_flow"], 100)
    assert_allclose(y["TS1_entropyFlow"], .25)


@pytest.mark.parametrize("source,probe,load,ref,q,v,f", [
    ("Vel1", "TrS1", "Damp1", "Ref1", "s", "v", "f"),
    ("Omega1", "RS1", "RDamp1", "RRef1", "phi", "w", "tau"),
])
def test_mechanical_power_relative_to_moving_support(tmp_path, source, probe, load, ref, q, v, f):
    support = source[:-1] + "2"
    data = circuit(source, support, probe, load, ref, wires=[
        (source + ".n", ref + ".p"), (support + ".n", ref + ".p"),
        (source + ".p", probe + ".p"), (probe + ".n", load + ".p"),
        (probe + ".ref", support + ".p"), (load + ".n", support + ".p")])
    data["blocks"][0]["parameters"][v + "0"] = 3
    data["blocks"][1]["parameters"][v + "0"] = 1
    result = simulate(tmp_path, data)
    y = result.variables
    assert_allclose(y[probe + "_" + q], 2 * result.time)
    assert_allclose(y[probe + "_" + v], 2)
    assert_allclose(y[probe + "_" + f], 2)
    assert_allclose(y[probe + "_power"], 4)
