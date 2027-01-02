"""Analytical checks for the line ports and the three-phase network blocks."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.app import create_viewer_app
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def simulate(tmp_path, data):
    model = load_model(tmp_path, data)
    direct = solve(model, SimulationSettings(**data["settings"]))
    generated = run(tmp_path / "project")
    assert_allclose(generated.time, direct.time)
    if any(block["parameters"].get("steadyState") for block in data["blocks"]):
        assert generated.frequency == direct.frequency
        assert generated.phasors.keys() == direct.phasors.keys() == direct.variables.keys()
        for key, value in direct.phasors.items():
            assert_allclose(
                generated.phasors[key], value, atol=1e-10, err_msg=key)
    for key, values in direct.variables.items():
        assert_allclose(
            generated.variables[key], values, atol=1e-10, err_msg=key)
    return generated


def phases(y, prefix):
    return np.array([y[prefix + phase] for phase in "abc"])


def angles(time, f=50, phase=np.pi / 8):
    return 2 * np.pi * f * time + phase + np.array([[0], [-2], [2]]) * np.pi / 3


def line_drive(receiver):
    return circuit("Vac3ph1", "TL3ph1", receiver, wires=[
        ("Vac3ph1.abc", "TL3ph1.abc"), ("TL3ph1.out", receiver + ".abc"),
    ])


def test_shared_shaft_keeps_distinct_electrical_references(tmp_path):
    data = circuit("Vac3ph1", "Vac3ph2", "PMSM1", "PMSM2", "RRef1", wires=[
        ("Vac3ph1.abc", "PMSM1.abc"), ("Vac3ph2.abc", "PMSM2.abc"),
        ("PMSM1.R", "RRef1.p"), ("PMSM2.R", "RRef1.p"),
    ])
    parts = load_model(tmp_path, data).components
    assert parts.Vac3ph1.n.node != parts.Vac3ph2.n.node
    assert parts.Vac3ph1.n.v == parts.Vac3ph2.n.v == 0


@pytest.mark.parametrize("load", ["YLoad1", "DeltaLoad1"])
def test_line_rms_and_load_connection(tmp_path, load):
    data = circuit("Vac3ph1", load, wires=[("Vac3ph1.abc", load + ".abc")])
    data["blocks"][0]["parameters"].update(V=400, f=50, phase=np.pi / 8)
    data["blocks"][1]["parameters"].update(mode=0, R=20, L=0, C=0)
    data["settings"].update(end_time=0.02, time_step=0.0002)
    result = simulate(tmp_path, data)
    y = result.variables
    source = phases(y, "Vac3ph1_v")
    assert_allclose(source, 400 * np.sqrt(2 / 3) *
                    np.sin(angles(result.time)), atol=1e-10)
    line = source - np.roll(source, -1, axis=0)
    assert_allclose(np.sqrt(np.mean(line[:, :-1] ** 2, axis=1)), 400)
    # The delta branch voltages are AB, BC and CA. Incoming currents
    # are the differences between adjacent branch currents.
    voltage = line if load == "DeltaLoad1" else source
    current = voltage / 20
    if load == "DeltaLoad1":
        for branch, expected in zip(("iab", "ibc", "ica"), current, strict=True):
            assert_allclose(y[load + "_" + branch], expected, atol=1e-10)
        current -= np.roll(current, 1, axis=0)
    assert_allclose(phases(y, load + "_v"), voltage, atol=1e-10)
    assert_allclose(phases(y, load + "_i"), current, atol=1e-10)
    assert_allclose(phases(y, "Vac3ph1_i"), -current, atol=1e-10)


@pytest.mark.parametrize("grounded", [True, False])
def test_wye_neutral_potential_with_unbalanced_input(tmp_path, grounded):
    wires = [("PhaseSplitter1.abc", "YLoad1.abc"), ("V1.p", "PhaseSplitter1.a"),
             ("V1.n", "GND1.p"), ("PhaseSplitter1.b", "GND1.p"), ("PhaseSplitter1.c", "GND1.p")]
    if grounded:
        wires.append(("YLoad1.n", "GND1.p"))
    data = circuit("YLoad1", "PhaseSplitter1", "V1", "GND1", wires=wires)
    data["blocks"][0]["parameters"].update(mode=0, R=4, L=0, C=0)
    data["settings"]["end_time"] = 0
    y = simulate(tmp_path, data).variables
    expected = np.array([12, 0, 0]) if grounded else np.array([8, -4, -4])
    assert_allclose(phases(y, "YLoad1_v")[:, 0], expected)
    assert_allclose(phases(y, "YLoad1_i")[:, 0], expected / 4)


def test_wye_inductive_load_with_open_neutral(tmp_path):
    data = circuit("Vac3ph1", "YLoad1", wires=[("Vac3ph1.abc", "YLoad1.abc")])
    data["blocks"][0]["parameters"].update(V=100, f=50, phase=np.pi / 8)
    data["blocks"][1]["parameters"].update(mode=0, R=0, L=0.01)
    data["settings"].update(time_step=5e-5, end_time=0.02)
    result = simulate(tmp_path, data)
    theta = angles(result.time)
    expected = 100 * \
        np.sqrt(2 / 3) * (np.cos(theta[:, :1]) -
                          np.cos(theta)) / (2 * np.pi * 50 * 0.01)
    currents = phases(result.variables, "YLoad1_i")
    assert_allclose(currents, expected, atol=1e-8)
    assert_allclose(currents.sum(axis=0), 0, atol=1e-10)


def test_series_rlc_step_from_charged_capacitor(tmp_path):
    data = circuit("RLC1", "PhaseSplitter1", "V1", "GND1", "GroundedNeutral1", wires=[
        ("RLC1.abc", "PhaseSplitter1.abc"), ("RLC1.out", "GroundedNeutral1.abc"),
        ("V1.p", "PhaseSplitter1.a"), ("V1.n", "GND1.p"),
        ("PhaseSplitter1.b", "GND1.p"), ("PhaseSplitter1.c", "GND1.p"),
    ])
    rlc = data["blocks"][0]
    rlc["parameters"].update(mode=0, R=2, L=0.01, C=1e-4)
    rlc["initial"] = {"vCa": 3}
    data["settings"].update(time_step=1e-5, end_time=0.01)
    result = simulate(tmp_path, data)
    t, y = result.time, result.variables
    # Damped series resonance driven by a step of 12 V minus the initial 3 V.
    w = np.sqrt(1 / (0.01 * 1e-4) - 100**2)
    expected = 9 / (0.01 * w) * np.exp(-100 * t) * np.sin(w * t)
    assert_allclose(y["RLC1_ia"], expected, atol=1e-9)
    assert_allclose(y["V1_i"], -expected, atol=1e-9)
    assert_allclose(phases(y, "RLC1_i")[1:], 0, atol=1e-12)


def test_parallel_rlc_sums_resistor_inductor_and_capacitor_currents(tmp_path):
    data = circuit("Vac3ph1", "RLC1", "GroundedNeutral1", "GND1", wires=[
        ("Vac3ph1.abc", "RLC1.abc"), ("RLC1.out",
                                      "GroundedNeutral1.abc"), ("Vac3ph1.n", "GND1.p"),
    ])
    data["blocks"][0]["parameters"].update(V=100, f=50, phase=np.pi / 8)
    data["blocks"][1]["parameters"].update(mode=1, R=20, L=0.01, C=1e-4)
    data["settings"].update(time_step=5e-5, end_time=0.02)
    result = simulate(tmp_path, data)
    theta = angles(result.time)
    w = 2 * np.pi * 50
    expected = 100 * np.sqrt(2 / 3) * (np.sin(theta) / 20 + w * 1e-4 * np.cos(theta)
                                       + (np.cos(theta[:, :1]) - np.cos(theta)) / (w * 0.01))
    assert_allclose(phases(result.variables, "RLC1_i"), expected, atol=1e-8)


@pytest.mark.parametrize("model", [0, 1])
def test_transmission_line_dc_limit_and_return_currents(tmp_path, model):
    data = circuit("TL1", "V1", "R1", "GND1", wires=[
        ("V1.p", "TL1.p1"), ("V1.n", "TL1.n1"), ("TL1.n1", "GND1.p"),
        ("TL1.p2", "R1.p"), ("TL1.n2", "R1.n"),
    ])
    data["blocks"][0]["parameters"].update(
        model=model, sections=1, length=2, R=2, L=0.001, C=5e-5, G=0.01)
    data["blocks"][2]["parameters"]["R"] = 10
    data["settings"].update(time_step=2e-5, end_time=0.03)
    y = simulate(tmp_path, data).variables
    # The pi section splits the leakage equally between both ends.
    # The L section puts it all at the load.
    g1 = 0.01 if model == 0 else 0
    g2 = 0.02 - g1
    v2 = 12 / (1 + 4 * (0.1 + g2))
    assert_allclose(y["TL1_v1"], 12)
    assert_allclose(y["TL1_v2"][0], 0, atol=1e-12)
    assert_allclose(y["TL1_v2"][-1], v2)
    assert_allclose(y["TL1_i1"][-1], 12 * g1 + v2 * (0.1 + g2))
    assert_allclose(y["TL1_iLine_0"], y["TL1_i1"] - 12 * g1, atol=1e-10)
    assert_allclose(y["TL1_i1"], -y["V1_i"], atol=1e-10)
    assert_allclose(y["TL1_i2"], -y["R1_i"], atol=1e-10)


def test_transient_line_logs_each_section_with_its_own_units(tmp_path):
    data = line_drive("YLoad1")
    data["blocks"][1]["parameters"].update(sections=2, L=0)
    data["settings"].update(time_step=.001, end_time=.01)
    y = simulate(tmp_path, data).variables
    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    recorded = {s["key"]: s["unit"] for s in info["signals"]
                if s["block"] == "TL3ph1" and s.get("internal")}
    assert len(recorded) == 9
    for phase in "abc":
        current = y["YLoad1_i" + phase]
        for j in (0, 1):
            key = f"TL3ph1_iLine{phase}_{j}"
            assert recorded[key] == "A"
            assert_allclose(y[key], current, atol=1e-10)
        key = f"TL3ph1_vLine{phase}_1"
        assert recorded[key] == "V"
        assert_allclose(y[key], y["YLoad1_v" + phase] +
                        2.5 * current, atol=1e-10)


@pytest.mark.parametrize("tap", [1, 2])
def test_three_phase_line_startup_with_floating_wye(tmp_path, tap):
    data = line_drive("YLoad1")
    data["blocks"][1]["parameters"]["tap"] = tap
    data["settings"]["end_time"] = 0.02
    result = simulate(tmp_path, data)
    # The default 50 km contributes 5 Ω and 50 mH. The homogeneous term
    # cancels the steady current at t=0. Allow for RK4 at the default 1 ms.
    angle = angles(result.time, f=60, phase=0)
    source = 400 * np.sqrt(2 / 3) * np.exp(1j * angle)
    steady = (source / (tap * (15 + 2j * np.pi * 60 * 0.05))).imag
    expected = steady - steady[:, :1] * np.exp(-15 * result.time / 0.05)
    current = phases(result.variables, "YLoad1_i")
    assert_allclose(current, expected, atol=0.002)
    assert_allclose(phases(result.variables, "TL3ph1_i"),
                    current / tap, atol=1e-10)


def test_three_phase_pi_line_charging_without_external_ground(tmp_path):
    data = line_drive("DeltaLoad1")
    data["blocks"][1]["parameters"].update(length=1000, C=1e-11)
    data["settings"].update(time_step=1e-8, end_time=1e-5)
    y = simulate(tmp_path, data).variables
    # The imposed sending-end voltages have no common mode. At t=0 only
    # the sending-end half of each shunt capacitance draws current.
    assert_allclose(phases(y, "TL3ph1_v"), phases(y, "Vac3ph1_v"), atol=1e-10)
    peak = 400 * np.sqrt(2 / 3)
    expected = peak * 2 * np.pi * 60 * 5e-9 * np.array([1, -0.5, -0.5])
    assert_allclose(phases(y, "TL3ph1_i")[:, 0], expected, atol=1e-10)
    assert_allclose(phases(y, "DeltaLoad1_i")[:, 0], 0, atol=1e-10)


@pytest.mark.parametrize("load, q", [("YLoad1", -500), ("DeltaLoad1", 500)])
def test_two_pi_sections_with_tap_and_rated_load(tmp_path, load, q):
    data = line_drive(load)
    data["blocks"][0]["parameters"].update(
        V=400, f=50, phase=np.pi / 8, steadyState=1)
    data["blocks"][1]["parameters"].update(
        model=0, sections=2, length=10, R=0.1, L=5e-4, C=5e-7, G=1e-4, tap=2)
    data["blocks"][2]["parameters"].update(mode=2, V=200, f=50, P=1000, Q=q)
    data["settings"].update(time_step=0.0002, end_time=0.02)
    result = simulate(tmp_path, data)
    # Cascade ABCD matrices to solve a single phase independently.
    jw = 2j * np.pi * 50
    z = 5 * (0.1 + jw * 5e-4)
    shunt = 5 * (1e-4 + jw * 5e-7) / 2
    half = np.array([[1, 0], [shunt, 1]])
    section = half @ [[1, z], [0, 1]] @ half
    admittance = (1000 - 1j * q) / 200**2
    v, i = section @ section @ [1, admittance]
    source = 400 * np.sqrt(2 / 3) * np.exp(1j * angles(result.time))
    receiver = source / (2 * v)
    # The phasors retain the peak and the phase at t=0, including the
    # 30-degree shift from phase to line voltage in the delta branches.
    ph = result.phasors
    assert result.frequency == 50
    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    assert {s["key"] for s in info["signals"]} == set(ph)
    assert "TL3ph1_iLinea_0" not in ph and "DeltaLoad1_iab" not in ph
    assert_allclose(phases(ph, "Vac3ph1_v"), source[:, 0])
    assert_allclose(phases(ph, "TL3ph1_i"), i * receiver[:, 0] / 2)
    for j, phase in enumerate("abc"):
        assert_allclose(ph[f"TL3ph1_v{phase}2"], receiver[j, 0])
        assert_allclose(ph[f"TL3ph1_i{phase}2"], -receiver[j, 0] * admittance)
    drop = receiver[:, 0]
    if load == "DeltaLoad1":
        drop = drop - np.roll(drop, -1)
    assert_allclose(phases(ph, load + "_v"), drop)
    assert_allclose(phases(ph, load + "_i"), receiver[:, 0] * admittance)
    y = result.variables
    assert_allclose(phases(y, "TL3ph1_v"), source.imag, atol=1e-9)
    assert_allclose(phases(y, "TL3ph1_i"), (i * receiver / 2).imag, atol=1e-9)
    for j, phase in enumerate("abc"):
        assert_allclose(y[f"TL3ph1_v{phase}2"], receiver[j].imag, atol=1e-9)
        assert_allclose(y[f"TL3ph1_i{phase}2"], -
                        y[f"{load}_i{phase}"], atol=1e-9)
    assert_allclose(phases(y, load + "_i"),
                    (receiver * admittance).imag, atol=1e-9)


@pytest.mark.parametrize("other", [{"steadyState": 0}, {"f": 50}])
def test_phasor_grid_requires_one_frequency_and_mode(tmp_path, other):
    data = line_drive("Vac3ph2")
    for source in data["blocks"][::2]:
        source["parameters"].update(steadyState=1, f=60)
    data["blocks"][2]["parameters"].update(other)
    with pytest.raises(ValueError, match="フェーザ解析"):
        load_model(tmp_path, data).generate()


def test_controller_updates_three_phase_source_and_viewer_lists_phases(tmp_path):
    data = circuit("Vac3ph1", "YLoad1", wires=[("Vac3ph1.abc", "YLoad1.abc")])
    data["blocks"][0]["parameters"].update(V=100, f=50, phase=np.pi / 8)
    data["blocks"][0]["controller"] = {"read": ["V"], "write": ["V"]}
    data["blocks"][1]["parameters"].update(mode=0, R=10, L=0, C=0)
    data["blocks"][1]["controller"] = {"read": ["ia", "va"]}
    data["controller_code"] = """
        assert abs(YLoad1_va - 10 * YLoad1_ia) < 1e-9
        Vac3ph1_V += 10
    """
    data["settings"].update(time_step=0.001, end_time=0.003)
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    assert_allclose(result.variables["Vac3ph1_V"], [110, 120, 130, 140])
    expected = result.variables["Vac3ph1_V"] * \
        np.sqrt(2 / 3) * np.sin(angles(result.time))
    assert_allclose(phases(result.variables, "YLoad1_v"), expected, atol=1e-10)
    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    assert "frequency" not in info
    assert all("phasor" not in s for s in info["signals"])
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert "frequency" not in archive
        assert archive["YLoad1_va"].dtype == np.float64
        assert_allclose(archive["YLoad1_va"], expected[0])
    signals = [(s["key"], s["unit"]) for s in info["signals"]]
    assert len(signals) == len(set(signals))
    for phase in "abc":
        assert ("YLoad1_i" + phase, "A") in signals
        assert ("Vac3ph1_v" + phase, "V") in signals
    assert ("Vac3ph1_V", "V") in signals


@pytest.mark.parametrize("end, grid", [(0, [0]), (0.1 + 0.2, [0, 0.1, 0.2, 0.3])])
def test_phasors_are_independent_of_waveform_sampling(tmp_path, end, grid):
    data = circuit("Vac3ph1", "YLoad1", wires=[("Vac3ph1.abc", "YLoad1.abc")])
    data["blocks"][0]["parameters"].update(V=400, f=50, phase=0, steadyState=1)
    data["blocks"][1]["parameters"].update(R=10, L=0, C=0)
    data["settings"].update(solver="rk45", time_step=0.001,
                            end_time=end, output_interval=0.1)
    result = simulate(tmp_path, data)
    # Every observation coincides with a zero crossing of the phase A voltage.
    assert_allclose(result.time, grid)
    assert_allclose(result.variables["YLoad1_va"], 0, atol=1e-10)
    assert_allclose(result.phasors["YLoad1_va"], 400 * np.sqrt(2 / 3))
    assert_allclose(result.phasors["YLoad1_ia"], 40 * np.sqrt(2 / 3))


def test_phasor_controller_archive_and_viewer(tmp_path, capsys):
    data = circuit("Vac3ph1", "YLoad1", wires=[("Vac3ph1.abc", "YLoad1.abc")])
    data["blocks"][0]["parameters"].update(
        V=400, f=50, phase=np.pi / 8, steadyState=1)
    data["blocks"][1]["parameters"].update(mode=2, V=400, f=50, P=3000, Q=4000)
    data["blocks"][1]["controller"] = {"read": ["va", "ia"]}
    data["controller_code"] = """
        assert isinstance(YLoad1_va, complex) and isinstance(YLoad1_ia, complex)
        print("power", 1.5 * YLoad1_va * YLoad1_ia.conjugate())
    """
    # Less than one cycle is sufficient for exact peak and phase data.
    data["settings"].update(time_step=0.001, end_time=0.007)
    result = simulate(tmp_path, data)
    lines = capsys.readouterr().out.splitlines()
    readings = [complex(line.removeprefix("power "))
                for line in lines if line.startswith("power ")]
    assert_allclose(readings, np.full(len(result.time), 3000 + 4000j))
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert_allclose(archive["time"], result.time)
        assert archive["frequency"].shape == () and archive["frequency"] == 50
        for key, value in result.phasors.items():
            assert archive[key].shape == (
            ) and archive[key].dtype == np.complex128
            assert_allclose(archive[key], value)

    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    assert info["frequency"] == 50
    ph = {s["key"]: s["phasor"] for s in info["signals"]}
    peak = 400 * np.sqrt(2 / 3)
    assert ph["YLoad1_va"] == pytest.approx(
        dict(amplitude=peak, phase=np.pi / 8, rms=400 / np.sqrt(3)))
    assert ph["YLoad1_ia"]["phase"] == pytest.approx(
        np.pi / 8 - np.arctan2(4, 3))
    assert ph["YLoad1_vCa"] == dict(amplitude=0, phase=0, rms=0)
    response = viewer.get("/api/results/series", query_string={
        "path": "project", "revision": info["revision"], "key": "YLoad1_va", "offset": 2, "count": 4,
    })
    assert response.status_code == 200
    assert_allclose(np.frombuffer(response.data, dtype="<f8"),
                    peak * np.sin(angles(result.time)[0, 2:6]))


@pytest.mark.parametrize("key, invalid", [
    ("frequency", 0), ("frequency", -
                       50), ("frequency", np.inf), ("frequency", [50]),
    ("Vac3ph1_va", 12.0), ("Vac3ph1_va", [
        12 + 0j]), ("YLoad1_ia", complex(1, np.nan)),
])
def test_viewer_rejects_invalid_phasor_archive(tmp_path, key, invalid):
    data = circuit("Vac3ph1", "YLoad1", wires=[("Vac3ph1.abc", "YLoad1.abc")])
    data["blocks"][0]["parameters"]["steadyState"] = 1
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    fields = dict(time=result.time,
                  frequency=result.frequency, **result.phasors)
    fields[key] = invalid
    np.savez(tmp_path / "project/result.npz", **fields)
    viewer = create_viewer_app(tmp_path, build=False).test_client()
    response = viewer.get("/api/results/data?path=project")
    assert response.status_code == 400 and response.json["error"]


def test_phasor_three_phase_rlc_with_grounded_return(tmp_path):
    data = circuit("Vac3ph1", "RLC1", "GroundedNeutral1", "GND1", wires=[
        ("Vac3ph1.abc", "RLC1.abc"), ("RLC1.out",
                                      "GroundedNeutral1.abc"), ("Vac3ph1.n", "GND1.p"),
    ])
    data["blocks"][0]["parameters"].update(
        V=400, f=50, phase=np.pi / 8, steadyState=1)
    data["blocks"][1]["parameters"].update(R=10, L=0.02, C=1e-4)
    data["settings"].update(end_time=0.02, time_step=0.0002)
    result = simulate(tmp_path, data)
    jw = 2j * np.pi * 50
    v = 400 * np.sqrt(2 / 3) * np.exp(1j * angles(result.time))
    i = v / (10 + jw * 0.02 + 1 / (jw * 1e-4))
    assert_allclose(phases(result.phasors, "RLC1_iL"), i[:, 0])
    assert_allclose(phases(result.phasors, "RLC1_vC"), i[:, 0] / (jw * 1e-4))
    assert result.phasors["GND1_i"] == 0j
    assert_allclose(phases(result.variables, "RLC1_i"), i.imag, atol=1e-10)
    assert_allclose(phases(result.variables, "RLC1_vC"),
                    (i / (jw * 1e-4)).imag, atol=1e-10)
    assert_allclose(result.variables["GND1_i"], 0)
