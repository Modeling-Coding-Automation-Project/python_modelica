"""Port routing, pressure thresholds and spool transients under known hydraulic loads."""

from math import pi, sqrt

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def bench(tmp_path, valve, pressures, *, spool=None, end=0, **parameters):
    """Clamp the given ports in MPa and return inward flows in L/s."""
    sources = [f"Psrc{i}" for i in range(len(pressures))]
    wires = [(f"{valve}.{pin}", f"{source}.A")
             for pin, source in zip(pressures, sources, strict=True)]
    data = circuit(valve, *sources, wires=wires)
    data["settings"].update(end_time=end, time_step=0.0005)
    device, *boundaries = data["blocks"]
    device["parameters"].update(parameters)
    if spool is not None:
        device["initial"] = {"spool": spool}
    for block, pressure in zip(boundaries, pressures.values(), strict=True):
        block["parameters"]["pressure"] = pressure * 1e6

    model = load_model(tmp_path, data)
    result = solve(model, SimulationSettings(**data["settings"]))
    values = result.variables
    if end:
        generated = run(tmp_path / "project")
        for key, series in values.items():
            assert_allclose(
                generated.variables[key], series, atol=1e-12, err_msg=key)

    q = {}
    for pin, source in zip(pressures, sources, strict=True):
        assert_allclose(values[f"{valve}_p{pin}"], pressures[pin] * 1e6)
        flow = values[f"{valve}_q{pin}"]
        assert_allclose(flow, -values[f"{source}_qA"], atol=1e-14)
        q[pin] = flow * 1000
    assert_allclose(sum(q.values()), 0, atol=1e-11)
    # No storage or source of hydraulic power inside these valves.
    assert np.all(sum(pressures[pin] * flow for pin,
                  flow in q.items()) >= -1e-11)
    return q, result


@pytest.mark.parametrize("valve,drop,expected", [
    ("Blocked1", 12, 0),
    ("Check1", -0.006, 0),
    ("Check1", 0.006, 1),
    ("Check1", 0.024, 2),
    ("Relief1", 10, 0),
    ("Relief1", 10.25, 0.5 * sqrt(10.25 / 10.5)),
    ("Relief1", 10.5, 1),
    ("AntiCav1", 10.5, 1),
    ("AntiCav1", -0.006, -1),
])
def test_valve_thresholds_and_reverse_flow(tmp_path, valve, drop, expected):
    # Apply backpressure so that opening must depend on the pressure difference.
    q, _ = bench(tmp_path, valve, dict(A=1 + drop, B=1))
    assert_allclose(q["A"], expected, atol=1e-12)


@pytest.mark.parametrize("drop,ratio,scale", [(1, 0, 1), (-1, 0, 0), (-1, .3, -.3), (-1, 1, -1)])
def test_orifice_reverse_ratio_only_limits_backflow(tmp_path, drop, ratio, scale):
    q, _ = bench(tmp_path, "Orifice1", dict(
        A=1 + drop, B=1), reverseRatio=ratio)
    # Default water with 0.5% entrained air at the orifice's mean pressure.
    p = (1 + drop / 2) * 1e6
    rho = (.995 * 998.21 + .005 * 1.225) / \
        (.995 * np.exp(-p / 2.1791e9) + .005 * 101325 / (101325 + p))
    full_flow = 1000 * .62 * pi * .005**2 / 4 * sqrt(2e6 / rho)
    assert_allclose(q["A"], scale * full_flow, atol=1e-12)


@pytest.mark.parametrize("a,b,share", [(2, 1.25, 1), (1.25, 2, 0), (2, 2, 0.5)])
def test_shuttle_selects_higher_pressure_inlet(tmp_path, a, b, share):
    q, _ = bench(tmp_path, "Shuttle1", dict(A=a, B=b, C=1))
    assert_allclose(q["A"], share)
    assert_allclose(q["B"], 1 - share)
    assert_allclose(q["C"], -1)


@pytest.mark.parametrize("ls,opening", [(0.5, 1), (1.5, 0.5), (2.5, 0)])
def test_post_compensator_senses_downstream_pressure_margin(tmp_path, ls, opening):
    q, _ = bench(tmp_path, "PostPC1", dict(A=3, B=2, LS=ls))
    assert_allclose(q["A"], opening)
    assert_allclose(q["LS"], 0)


@pytest.mark.parametrize("ls,opening", [(1, 0), (3, 0.5), (4, 1)])
def test_counterbalance_pilot_opens_against_spring_with_lag(tmp_path, ls, opening):
    # 4.25 MPa at the load plus three times pilot pressure reaches half opening at LS = 3 MPa.
    q, result = bench(tmp_path, "CBV1", dict(A=5.25, B=1, LS=ls), end=0.03)
    expected = opening * (1 - np.exp(-result.time / 0.01))
    assert_allclose(result.variables["CBV1_spool"], expected, atol=1e-7)
    assert_allclose(q["A"], sqrt(4.25) * expected, atol=2e-7)
    assert_allclose(q["LS"], 0)


@pytest.mark.parametrize("valve,neutral,full", [
    ("V4_3CC1", (0, 0, 0, 0), (1, -1, 1, -1)),
    ("V4_3CCRegenerative1", (0, 0, 0, 0), (3, -1, -2, 0)),
    ("V4_3OC1", (3, 1, -1, -3), (1, -1, 1, -1)),
    ("V4_3Float1", (0, 2, 1, -3), (1, -1, 1, -1)),
    ("V4_3OCFloat1", (sqrt(5), sqrt(3), -sqrt(3), -sqrt(5)), (1, -1, 1, -1)),
    ("V4_3OCTandem1", (sqrt(5), 0, 0, -sqrt(5)), (1, -1, 1, -1)),
])
def test_four_way_center_and_positive_spool_paths(tmp_path, valve, neutral, full):
    # At the nominal 1 L/s per sqrt(MPa), P→A and B→T pass 1 L/s each.
    q, result = bench(tmp_path, valve, dict(
        P=5, A=4, B=1, T=0), control=1, end=0.03)
    spool = 1 - np.exp(-result.time / 0.01)
    assert_allclose(result.variables[f"{valve}_spool"], spool, atol=1e-7)
    for pin, start, stop in zip("PABT", neutral, full, strict=True):
        assert_allclose(q[pin], start + (stop - start)
                        * spool, atol=3e-7, err_msg=pin)


def test_negative_spool_exchanges_work_ports(tmp_path):
    q, _ = bench(tmp_path, "V4_3CC1", dict(P=5, A=4, B=1, T=0), spool=-1)
    assert_allclose([q[p][0] for p in "PABT"], [2, 2, -2, -2])


def test_controller_changes_spool_time_constant_while_valve_opens(tmp_path):
    data = circuit("V4_3CC1", "Psrc1", "Tank1", wires=[
        ("V4_3CC1.P", "Psrc1.A"), ("V4_3CC1.A", "Tank1.A"),
        ("V4_3CC1.B", "Tank1.A"), ("V4_3CC1.T", "Tank1.A")])
    data["settings"].update(time_step=.0005, end_time=.02)
    valve = data["blocks"][0]
    valve["parameters"]["control"] = 1
    valve["controller"] = {"write": ["timeConstant"]}
    data["controller_code"] = "V4_3CC1_timeConstant = .01 if time < .01 else .02"
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    t = result.time
    spool = 1 - np.exp(-np.minimum(t, .01) / .01 -
                       np.maximum(t - .01, 0) / .02)
    assert_allclose(result.variables["V4_3CC1_spool"], spool, atol=1e-7)
    assert_allclose(result.variables["V4_3CC1_qP"], .001 * spool, atol=1e-10)


def test_load_sensing_spool_limits_supply_and_drains_other_port(tmp_path):
    q, _ = bench(tmp_path, "V4_3CCLS1", dict(
        P=5, A=4, B=1, T=0, LS=4), spool=1, p_margin=2e6)
    assert_allclose([q[p][0] for p in ("P", "A", "B", "T", "LS")], [
                    0.5, -0.5, 1, -1, 0])


@pytest.mark.parametrize("spool,sensed", [(-1, 1), (0, 0.5), (1, 4)])
def test_unloaded_sensing_port_tracks_selected_work_port_or_tank(tmp_path, spool, sensed):
    _, result = bench(tmp_path, "V4_3CCLS1", dict(
        P=5, A=4, B=1, T=0.5), spool=spool)
    assert_allclose(result.variables["V4_3CCLS1_qLS"], 0, atol=1e-14)
    assert_allclose(result.variables["V4_3CCLS1_pLS"], sensed * 1e6)


def test_centered_load_sensing_valve_protects_both_work_ports(tmp_path):
    q, _ = bench(tmp_path, "V4_3CCLS1", dict(P=5, A=-0.006, B=10.5, T=0, LS=0))
    assert_allclose(q["A"], -sqrt(0.006))
    assert_allclose(q["B"], sqrt(10.5))
    assert_allclose(q["P"], 0)


@pytest.mark.parametrize("valve,ports,neutral,full", [
    ("V6_3OC1", {}, (0, 0, sqrt(5), -sqrt(5), 0, 0), (2, 2, 0, 0, -2, -2)),
    ("V6_3CCLS1", {"LS": 4}, (0, 0, sqrt(5), 0, 0, -
     sqrt(5) - 2), (sqrt(5), -1, 1, -sqrt(5), 1, -1)),
])
def test_six_way_bypass_and_work_paths(tmp_path, valve, ports, neutral, full):
    pins = dict(P1=5, A=4, P2=5, T1=0, B=1, T2=0)
    q, result = bench(tmp_path, valve, pins | ports, control=1, end=0.03)
    spool = result.variables[f"{valve}_spool"]
    for pin, start, stop in zip(pins, neutral, full, strict=True):
        assert_allclose(q[pin], start + (stop - start)
                        * spool, atol=1e-12, err_msg=pin)


@pytest.mark.parametrize("valve,parallel,series", [
    ("SV6_3OCParallel1", True, False),
    ("SV6_3OCSeries1", False, True),
    ("SV6_3OCTandem1", False, False),
])
def test_sectional_galleries_and_exhaust_destination(tmp_path, valve, parallel, series):
    # A parallel section feeds P1out from P1in. Others connect it to P2out.
    pressures = dict(P1in=5, P1out=1, P2in=5, P2out=0,
                     T2in=0, T2out=0, A=4, B=1)
    q, result = bench(tmp_path, valve, pressures, control=1, end=0.03)
    spool = result.variables[f"{valve}_spool"]
    expected_sign = -1 if parallel else 1
    assert_allclose(np.sign(q["P1out"]), expected_sign)
    assert_allclose(q["P2in"], sqrt(5) * (1 - spool))
    assert_allclose(q["A"], 2 * spool)
    assert_allclose(q["B"], -2 * spool)
    assert_allclose(q["T2in"], 0 if series else -q["A"])
    # Only a series section sends the A-port exhaust to the next section.
    bypass = q["P2in"] if parallel else q["P2in"] + q["P1out"]
    assert_allclose(q["P2out"] + bypass, -q["A"] if series else 0, atol=1e-12)


def test_closed_center_section_forwards_load_signal_and_limits_supply(tmp_path):
    pressures = dict(P1in=5, P1out=5, T2in=0, T2out=0, A=4, B=1,
                     LSin=5, LSout=4, LSin1=4.5, LSout1=4.5)
    q, _ = bench(tmp_path, "SV6_3CCParallel1", pressures, spool=1)
    assert_allclose(q["LSin"], 1)
    assert_allclose(q["LSout"], -1)
    assert_allclose(q["P1in"], 0.5)
    assert_allclose(q["A"], -0.5)
    assert_allclose(q["B"], 1)
    assert_allclose(q["T2in"], -1)
