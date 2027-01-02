"""Non-loading pressure references and oriented flow across a sensor cut."""

from numpy.testing import assert_allclose

from src.python_modelica.simulations.runner import run
from tests.support.circuits import circuit
from tests.support.models import generate, load_model


def simulate(tmp_path, data, project="project"):
    data["settings"]["end_time"] = .002
    generate(load_model(tmp_path, data, project))
    return run(tmp_path / project).variables


def test_isothermal_sensor_measures_total_branch_flow_without_loading(tmp_path):
    parts = ("Psrc1", "Lam1", "Lam2", "Tank1")
    drains = [("Lam1.B", "Tank1.A"), ("Lam2.B", "Tank1.A")]
    plain = circuit(*parts, wires=[
        ("Psrc1.A", "Lam1.A"), ("Psrc1.A", "Lam2.A"), *drains])
    measured = circuit(*parts, "ILS1", wires=[
        ("Psrc1.A", "ILS1.p"), ("ILS1.n", "Lam1.A"), ("ILS1.n", "Lam2.A"),
        ("ILS1.ref", "Tank1.A"), *drains])
    for data in (plain, measured):
        data["blocks"][3]["parameters"]["pressure"] = 2e5
    baseline = simulate(tmp_path, plain, "plain")
    y = simulate(tmp_path, measured)
    for key, signal in baseline.items():
        assert_allclose(y[key], signal)
    assert_allclose(y["ILS1_dp"], 8e5)
    assert_allclose(y["ILS1_qFlow"], y["Lam1_qA"] + y["Lam2_qA"])
    assert_allclose(y["ILS1_power"], 8e5 * y["Tank1_qA"])


def test_thermal_liquid_sensor_reads_mixed_stream_and_separate_reference(tmp_path):
    data = circuit("TLRes1", "TLFlow1", "TLRes2", "TLR1", "TLTank1", "TLRes3",
                   "TLRes4", "TLS1", wires=[
                       ("TLRes1.A", "TLFlow1.A"), ("TLRes2.A", "TLR1.A"),
                       ("TLFlow1.B", "TLS1.p"), ("TLR1.B", "TLS1.p"),
                       ("TLS1.n", "TLTank1.A"), ("TLTank1.B", "TLRes3.A"),
                       ("TLS1.ref", "TLRes4.A")])
    hot, source, cold, _, _, drain, datum, _ = data["blocks"]
    hot["parameters"]["temperature"] = 340
    source["parameters"]["flowRate"] = .0003
    cold["parameters"]["temperature"] = 300
    drain["parameters"]["pressure"] = 0
    datum["parameters"].update(pressure=-10000, temperature=295)
    y = simulate(tmp_path, data)
    assert_allclose(y["TLS1_dp"], 10000)
    assert_allclose(y["TLS1_qFlow"], .0004)
    assert_allclose(y["TLS1_dT"], 330 - 295)
    assert_allclose(y["TLS1_H"], y["TLTank1_HA"])
    assert_allclose(y["TLS1_power"], 4)
    assert_allclose(y["TLRes4_qA"], 0)


def test_two_phase_sensor_enthalpy_at_flow_reversal_and_standstill(tmp_path):
    data = circuit("TPRes1", "TPValve1", "TPRes2", "TPFS1", wires=[
        ("TPRes1.A", "TPFS1.p"), ("TPFS1.n", "TPValve1.A"),
        ("TPValve1.B", "TPRes2.A"), ("TPFS1.ref", "TPRes2.A")])
    left, valve, right, sensor = data["blocks"]
    left["controller"] = {"write": ["pressure"]}
    right["parameters"]["specificEnthalpy"] = 2700000
    valve["controller"] = {"write": ["opening"]}
    sensor["controller"] = {"read": ["dp", "du", "m", "H", "dT", "x", "h"]}
    data["controller_code"] = """
        TPRes1_pressure = 201325 if time < .002 else 91325
        TPValve1_opening = 0 if TPFS1_m > 0 and TPFS1_h > 80000 else 1
    """
    y = simulate(tmp_path, data)
    assert_allclose(y["TPFS1_dp"], [1e5, 1e5, -1e4])
    assert_allclose(y["TPFS1_m"], [.01, 0, -.001])
    assert_allclose(y["TPFS1_H"], [836, 0, -2700])
    assert_allclose(y["TPFS1_h"], [83600, 0, 2700000])
    assert_allclose(y["TPFS1_du"], y["TPValve1_uA"] - y["TPValve1_uB"])
    assert_allclose(y["TPFS1_dT"], y["TPValve1_TA"] - y["TPValve1_TB"])
    assert_allclose(y["TPFS1_x"], y["TPValve1_xA"])
