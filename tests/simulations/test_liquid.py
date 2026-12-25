"""Gauge pressures, flow balance, storage and pressure losses in liquid networks."""

import json
from math import pi, sqrt

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import generate, load_model, solve


def check_model(tmp_path, data, *, end=0.002, step=0.001, **settings):
    """Compare direct evaluation with the standalone generated simulator."""
    data["settings"].update(end_time=end, time_step=step, **settings)
    model = load_model(tmp_path, data)
    generate(model)
    direct = solve(model, SimulationSettings(**data["settings"]))
    result = run(tmp_path / "project")
    assert_allclose(result.time, direct.time)
    for name, values in direct.variables.items():
        assert_allclose(result.variables[name], values, atol=1e-10, err_msg=name)
    return result.time, result.variables


@pytest.mark.parametrize("volume", ["Chamber1", "Junction1"])
def test_liquid_compression_with_unconnected_source_inlet(tmp_path, volume):
    data = circuit("Qvol1", volume, wires=[("Qvol1.A", volume + ".A")])
    data["blocks"][1]["initial"] = {"pA": 2e5}
    t, v = check_model(tmp_path, data)
    assert_allclose(v["Qvol1_pA"], 2e5 + t * 1.5e9 * 1e-4 / 0.001)
    assert_allclose(v["Qvol1_qA"], -1e-4)
    assert_allclose(v["Qvol1_pB"], 0)
    assert_allclose(v["Qvol1_qB"], 0)
    assert_allclose(v[volume + "_qA"], 1e-4)
    if volume == "Junction1":
        for other in "BC":
            assert_allclose(v["Junction1_q" + other], 0)
            assert_allclose(v["Junction1_p" + other], v["Qvol1_pA"])


def test_branch_and_parallel_chamber_flows(tmp_path):
    data = circuit("Qvol1", "Junction1", "Chamber1", "Qvol2", wires=[
        ("Qvol1.A", "Junction1.B"), ("Junction1.C", "Chamber1.A"), ("Junction1.A", "Qvol2.A")])
    data["blocks"][2]["parameters"]["V"] = .003
    t, v = check_model(tmp_path, data, solver="rk45")
    assert_allclose(v["Chamber1_pA"], t * 1.5e9 * 2e-4 / .004)
    assert_allclose(v["Junction1_qA"], 1e-4)
    assert_allclose(v["Junction1_qB"], 1e-4)
    assert_allclose(v["Junction1_qC"], -1.5e-4)
    assert_allclose(v["Chamber1_qA"], 1.5e-4)


@pytest.mark.parametrize("tank", ["Reservoir1", "CircuitTank1"])
def test_tank_volume_tracks_net_flow(tmp_path, tank):
    data = circuit("Qvol1", tank, "Qvol2", "OpenTank1", wires=[
        ("Qvol1.A", tank + ".A"), ("Qvol2.B", "OpenTank1.A"),
        ("Qvol2.A", tank + (".B" if tank == "CircuitTank1" else ".A"))])
    t, v = check_model(tmp_path, data)
    assert_allclose(v[tank + "_volume"], .1 + t * 2e-4)
    assert_allclose(v["OpenTank1_qA"], -1e-4)
    assert_allclose(v["Qvol2_qA"], -1e-4)
    assert_allclose(v["Qvol2_qB"], 1e-4)


def test_controller_reverses_flow_between_pressure_boundaries(tmp_path):
    data = circuit("Qvol1", "Psrc1", "Tank1", wires=[
        ("Qvol1.A", "Tank1.A"), ("Qvol1.B", "Psrc1.A")])
    data["settings"]["end_time"] = .002
    data["blocks"][0]["controller"] = {"write": ["flowRate"]}
    data["blocks"][1]["controller"] = {"write": ["pressure"]}
    data["controller_code"] = """
        Qvol1_flowRate = 1e-4 - .1*time
        Psrc1_pressure = 1e6 + 1e8*time
    """
    load_model(tmp_path, data)
    v = run(tmp_path / "project").variables
    assert_allclose(v["Qvol1_pB"], [1e6, 1.1e6, 1.2e6])
    assert_allclose(v["Qvol1_qB"], [1e-4, 0, -1e-4])
    assert_allclose(v["Qvol1_qA"], -v["Qvol1_qB"])
    assert_allclose(v["Tank1_qA"], -v["Qvol1_qA"])
    assert_allclose(v["Psrc1_qA"], -v["Qvol1_qB"])


def test_precharged_accumulator_gas_compliance(tmp_path):
    data = circuit("Qvol1", "Acc1", wires=[("Qvol1.A", "Acc1.A")])
    data["blocks"][1]["initial"] = {"pA": 2e6}
    data["blocks"][1]["parameters"]["exponent"] = 1.4
    t, v = check_model(tmp_path, data)
    # Integrate the pressure compliance analytically using absolute pressure.
    p = v["Acc1_pA"]
    gas = .001 * (1101325 / (p + 101325)) ** (1 / 1.4)
    assert_allclose(gas[0] - gas + .001 / 1.5e9 * (p-p[0]), t*1e-4, atol=1e-15)


@pytest.mark.parametrize("element,flow", [
    ("Lam1", pi*.01**4/(128*.04)),
    ("Wall1", pi*.01**4/(128*.04)),
    ("PipeNV1", pi*.01**4/(128*.04)),
    ("Orifice1", .62*pi*.005**2/4*sqrt(2/850)),
    ("Loss1", pi*.01**2/4*sqrt(2/850)),
    ("Expansion1", pi*.01**2/4*sqrt(2/850)/.75),
])
def test_restriction_characteristics(tmp_path, element, flow):
    data = circuit("Psrc1", element, "Tank1", wires=[("Psrc1.A", element + ".A"), (element + ".B", "Tank1.A")])
    laminar = element in ("Lam1", "Wall1", "PipeNV1")
    pressure = 100 if laminar else 1e6
    data["blocks"][0]["parameters"]["pressure"] = pressure
    _, v = check_model(tmp_path, data)
    assert_allclose(v[element + "_qA"], flow * (pressure if laminar else sqrt(pressure)))
    assert_allclose(v[element + "_qB"], -v["Tank1_qA"])
    assert_allclose(v["Tank1_qA"], -v["Psrc1_qA"])


def test_controller_meters_parallel_restrictions_in_reverse(tmp_path):
    data = circuit("Lam1", "Orifice1", "Psrc1", "Tank1", wires=[
        ("Lam1.A", "Tank1.A"), ("Lam1.B", "Psrc1.A"),
        ("Orifice1.A", "Tank1.A"), ("Orifice1.B", "Psrc1.A")])
    data["settings"]["end_time"] = .003
    data["blocks"][0]["controller"] = {"write": ["opening"]}
    data["blocks"][1]["controller"] = {"write": ["opening", "reverseRatio"]}
    data["blocks"][2]["parameters"]["pressure"] = 1e4
    data["controller_code"] = """
        tick = round(time * 1000)
        Lam1_opening = Orifice1_opening = [1, .5, .5, 0][tick]
        Orifice1_reverseRatio = [0, .25, 1, 1][tick]
    """
    load_model(tmp_path, data)
    v = run(tmp_path / "project").variables
    assert_allclose(v["Lam1_qA"], -pi*.01**4*1e4/(128*.04) * np.array([1, .5, .5, 0]))
    assert_allclose(v["Orifice1_qA"], -.62*pi*.005**2/4*sqrt(2e4/850) * np.array([0, .125, .5, 0]))
    assert_allclose(v["Tank1_qA"], -v["Lam1_qA"] - v["Orifice1_qA"])


def test_controller_can_swap_open_and_closed_paths_in_one_tick(tmp_path):
    data = circuit("Qvol1", "Lam1", "Lam2", "Tank1", wires=[
        ("Qvol1.A", "Lam1.A"), ("Lam1.B", "Tank1.A"),
        ("Qvol1.A", "Lam2.A"), ("Lam2.B", "Tank1.A")])
    data["settings"]["end_time"] = .001
    for block in data["blocks"][1:3]:
        block["controller"] = {"write": ["opening"]}
    data["blocks"][2]["parameters"]["opening"] = 0
    data["controller_code"] = "Lam1_opening, Lam2_opening = (1, 0) if time == 0 else (0, 1)"
    load_model(tmp_path, data)
    v = run(tmp_path / "project").variables
    assert_allclose(v["Lam1_qA"], [1e-4, 0])
    assert_allclose(v["Lam2_qA"], [0, 1e-4])
    assert_allclose(v["Qvol1_pA"], 1e-4 * 128*.04/(pi*.01**4))


def supplied_restrictions(names):
    wires = [("Qvol1.A", names[0] + ".A"), (names[-1] + ".B", "Tank1.A")]
    wires.extend((left + ".B", right + ".A") for left, right in zip(names, names[1:]))
    return circuit("Qvol1", *names, "Tank1", wires=wires)


@pytest.mark.parametrize("names", [("Lam1",), ("Lam1", "Lam2"), ("Orifice1",)])
def test_supply_and_restriction_can_open_and_close_together(tmp_path, names):
    data = supplied_restrictions(names)
    data["settings"]["end_time"] = .002
    for block, key in [(data["blocks"][0], "flowRate"), (data["blocks"][-2], "opening")]:
        block["parameters"][key] = 0
        block["controller"] = {"write": [key]}
    data["controller_code"] = f"""
        {names[-1]}_opening = 1 if 0 < time < .002 else 0
        Qvol1_flowRate = 1e-4 * {names[-1]}_opening
    """
    load_model(tmp_path, data)
    v = run(tmp_path / "project").variables
    if names[0] == "Lam1":
        assert_allclose(v["Qvol1_pA"][1], len(names) * 1e-4 * 128*.04/(pi*.01**4))
    for name in names:
        assert_allclose(v[name + "_qA"], [0, 1e-4, 0], atol=1e-15)


@pytest.mark.parametrize("count", [1, 2, 3])
def test_pressure_between_series_orifices(tmp_path, count):
    names = [f"Orifice{i}" for i in range(count)]
    wires = [("Qvol1.A", "Orifice0.A"), (names[-1]+".B", "Tank1.A")]
    wires.extend((left+".B", right+".A") for left, right in zip(names, names[1:]))
    data = circuit("Qvol1", *names, "Tank1", wires=wires)
    _, v = check_model(tmp_path, data)
    drop = 850/2 * (1e-4 / (.62*pi*.005**2/4))**2
    for index, name in enumerate(names):
        assert_allclose(v[name+"_pA"], drop*(count-index))
        assert_allclose(v[name+"_qB"], -1e-4)


def test_pipe_storage_and_equal_series_flows(tmp_path):
    data = circuit("Psrc1", "Pipe1", "Tank1", wires=[("Psrc1.A", "Pipe1.A"), ("Pipe1.B", "Tank1.A")])
    data["blocks"][1]["initial"] = {"pMid": 5e5}
    _, v = check_model(tmp_path, data, step=1e-6, end=5e-6)
    assert_allclose(v["Pipe1_pMid"], 5e5)
    assert_allclose(v["Pipe1_qA"], -v["Pipe1_qB"])
    # In the turbulent regime Haaland's friction factor determines the loss.
    velocity = v["Pipe1_qA"]/(pi*.01**2/4)
    re = 850*velocity*.01/.04
    assert np.all(re > 4000)
    factor = (-1.8*np.log10((.0025/3.7)**1.11 + 6.9/re))**-2
    assert_allclose(factor*100*850*velocity**2/2, 1e6)


def test_duplicate_pressure_boundaries_rejected(tmp_path):
    data = circuit("Psrc1", "Tank1", wires=[("Psrc1.A", "Tank1.A")])
    with pytest.raises(ValueError, match="圧力源|pressure sources"):
        load_model(tmp_path, data).generate()


def test_flow_balance_feeds_pilot_before_integrating_spool(tmp_path):
    # Two equal metering edges divide 8 MPa equally. The pilot sees 4 MPa.
    data = circuit("Psrc1", "Orifice1", "Orifice2", "CBV1", "Tank1", wires=[
        ("Psrc1.A", "Orifice1.A"), ("Orifice1.B", "Orifice2.A"),
        ("Orifice2.B", "Tank1.A"), ("Orifice2.A", "CBV1.LS"),
        ("Psrc1.A", "CBV1.A"), ("Tank1.A", "CBV1.B")])
    data["blocks"][0]["parameters"]["pressure"] = 8e6
    t, v = check_model(tmp_path, data)
    assert_allclose(v["CBV1_pLS"], 4e6)
    assert_allclose(v["CBV1_spool"], 1 - np.exp(-t/.01), atol=2e-7)


def test_nonflowing_unused_pilot_port_has_a_pressure_datum(tmp_path):
    data = circuit("Psrc1", "CBV1", "Tank1", wires=[("Psrc1.A", "CBV1.A"), ("CBV1.B", "Tank1.A")])
    _, v = check_model(tmp_path, data)
    assert_allclose(v["CBV1_qLS"], 0)
    assert_allclose(v["CBV1_pLS"], 0)


def test_reverse_flow_through_orifice_and_pipe(tmp_path):
    data = circuit("Qvol1", "PipeNV1", "Orifice1", "Tank1", wires=[
        ("Qvol1.A", "PipeNV1.B"), ("PipeNV1.A", "Orifice1.B"), ("Orifice1.A", "Tank1.A")])
    data["blocks"][2]["parameters"].update(opening=.5, reverseRatio=.25)
    _, v = check_model(tmp_path, data)
    assert_allclose(v["Orifice1_qA"], -1e-4, atol=1e-12)
    assert_allclose(v["PipeNV1_pA"], 850/2 * (1e-4 / (.62*pi*.005**2/4*.5*.25))**2)
    assert np.all(v["PipeNV1_pB"] > v["PipeNV1_pA"])


@pytest.mark.parametrize("names", [("Lam1",), ("Lam1", "Lam2"), ("Orifice1",)])
@pytest.mark.parametrize("close_during_run", [False, True])
def test_no_flow_path_for_volume_source(tmp_path, names, close_during_run):
    data = supplied_restrictions(names)
    if close_during_run:
        data["blocks"][-2]["controller"] = {"write": ["opening"]}
        data["controller_code"] = f"{names[-1]}_opening = 1 if time == 0 else 0"
    else:
        data["blocks"][-2]["parameters"]["opening"] = 0
    load_model(tmp_path, data)
    with pytest.raises(ValueError, match="流量収支|balance the liquid"):
        run(tmp_path / "project")


@pytest.mark.parametrize("solver", ["rk4", "rk45"])
def test_shared_liquid_bulk_follows_storage_pressure(tmp_path, solver):
    data = circuit("Qvol1", "Chamber1", wires=[("Qvol1.A", "Chamber1.A")])
    config = dict(fluid="Custom", bulk_modulus=1.2e9, bulk_model="linear", bulk_gain=6, air_fraction=0)
    t, v = check_model(tmp_path, data, isothermal_liquid=config, solver=solver)
    # dP/dt = (K0 + gain*P)*Q/V, independent of the block's manual modulus.
    assert_allclose(v["Chamber1_pA"], 1.2e9/6 * np.expm1(6 * 1e-4/.001 * t), atol=1e-9)


def test_air_changes_initial_pressure_rate(tmp_path):
    data = circuit("Qvol1", "Junction1", wires=[("Qvol1.A", "Junction1.C")])
    _, v = check_model(tmp_path, data, isothermal_liquid={"fluid": "Water"}, solver="euler", end=.001)
    effective = 1 / (.995/2.1791e9 + .005/101325)
    assert_allclose(v["Junction1_pA"], [0, .001 * effective * 1e-4/.001])


def test_run_reloads_shared_liquid_from_diagram(tmp_path):
    data = circuit("Qvol1", "Chamber1", wires=[("Qvol1.A", "Chamber1.A")])
    data["settings"].update(end_time=.001, time_step=.001)
    load_model(tmp_path, data)
    project = tmp_path / "project"
    diagram = project / "diagram.json"
    data["settings"]["isothermal_liquid"] = dict(fluid="Water", air_fraction=0)
    diagram.write_text(json.dumps(data), encoding="utf-8")
    assert_allclose(run(project).variables["Chamber1_pA"], [0, 217910])
    del data["settings"]["isothermal_liquid"]
    diagram.write_text(json.dumps(data), encoding="utf-8")
    assert_allclose(run(project).variables["Chamber1_pA"], [0, 150000])


@pytest.mark.parametrize("part", ["Lam1", "Wall1", "PipeNV1"])
def test_shared_liquid_viscosity_at_mean_pressure(tmp_path, part):
    data = circuit("Psrc1", part, "Tank1", wires=[("Psrc1.A", part + ".A"), (part + ".B", "Tank1.A")])
    data["blocks"][0]["parameters"]["pressure"] = 2e6 + 50
    data["blocks"][2]["parameters"]["pressure"] = 2e6 - 50
    config = dict(fluid="HydraulicOil", temperature=313.15, air_fraction=0)
    _, v = check_model(tmp_path, data, isothermal_liquid=config)
    mu = 844.067234 * np.exp(2e6/1.367206776e9) * 41.342847e-6
    assert_allclose(v[part+"_qA"], pi*.01**4*100/(128*mu))


def test_shared_liquid_density_inside_junction_solve(tmp_path):
    data = supplied_restrictions(["Orifice1", "Orifice2", "Orifice3"])
    data["blocks"][0]["parameters"]["flowRate"] = .001
    config = dict(fluid="Water", air_fraction=0)
    _, v = check_model(tmp_path, data, isothermal_liquid=config)
    for index in range(1, 4):
        name = f"Orifice{index}"
        left, right = v[name+"_pA"], v[name+"_pB"]
        rho = 998.21 * np.exp((left + right)/(2*2.1791e9))
        assert_allclose(left-right, rho/2 * (.001/(.62*pi*.005**2/4))**2)
        assert_allclose(v[name+"_qA"], .001)


def test_shared_liquid_pressure_limit_checks_final_port_not_solver_trials(tmp_path):
    data = circuit("Psrc1", "Tank1", "Lam1", wires=[("Psrc1.A", "Lam1.A"), ("Tank1.A", "Lam1.B")])
    data["settings"].update(isothermal_liquid=dict(fluid="Water", atmospheric_pressure=98000), end_time=0)
    data["blocks"][0]["parameters"]["pressure"] = -98001
    model = load_model(tmp_path, data)
    with pytest.raises(ValueError, match="等温液体|isothermal liquid"):
        solve(model, SimulationSettings(**data["settings"]))
    with pytest.raises(ValueError, match="等温液体|isothermal liquid"):
        run(tmp_path / "project")


def test_isothermal_and_thermal_liquids_are_independent(tmp_path):
    data = circuit("Qvol1", "Lam1", "Tank1", "TLRes1", "TLValve1", "TLRes2", wires=[
        ("Qvol1.A", "Lam1.A"), ("Lam1.B", "Tank1.A"),
        ("TLRes1.A", "TLValve1.A"), ("TLValve1.B", "TLRes2.A")])
    data["blocks"][-1]["parameters"]["pressure"] = 0
    _, v = check_model(tmp_path, data, isothermal_liquid={"fluid": "Seawater"},
                       thermal_liquid_fluid="Water", simulation_mode="numba")
    assert_allclose(v["Lam1_qA"], 1e-4)
    assert_allclose(v["TLValve1_qA"], 1e-4)


@pytest.mark.parametrize("part", ["Lam1", "Orifice1"])
def test_shared_liquid_closed_restriction_has_no_pressure_solution(tmp_path, part):
    data = supplied_restrictions([part])
    data["settings"].update(end_time=0, isothermal_liquid={"fluid": "Water", "air_fraction": 0})
    data["blocks"][1]["parameters"]["opening"] = 0
    load_model(tmp_path, data)
    with pytest.raises(ValueError, match="流量収支|balance the liquid"):
        run(tmp_path / "project")
