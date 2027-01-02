"""Independent reference points and working-fluid selection in Thermal Liquid."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.blocks.thermal_liquid_properties import fluid_options, get_fluid
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit


# CoolProp 8.1.0 at 293.15 K and 101325 Pa. Units are kg/m³, J/(kg K),
# Pa s and W/(m K). The application and this test require no CoolProp install.
@pytest.mark.parametrize("name, fraction, basis, reference", [
    ("Water", None, "mass", (998.20715, 4184.05092, .0010015961, .59801236)),
    ("Seawater", .035, "mass", (1024.92507, 3999.46839, .0010851363, .60162299)),
    ("EthyleneGlycol", .3, "mass", (1038.04551, 3718.25101, .0021664495, .46489722)),
    ("EthyleneGlycol", .3, "volume", (1045.25258, 3645.33671, .0021564351, .45350635)),
    ("PropyleneGlycol", .3, "mass", (1023.78497, 3857.00401, .0029649755, .44442883)),
    ("PropyleneGlycol", .3, "volume",
     (1028.35074, 3847.92019, .0030694186, .44477665)),
    ("Glycerol", .3, "mass", (1072.41315, 3652.95865, .0024607355, .48544851)),
])
def test_water_and_mixture_properties(name, fraction, basis, reference):
    fluid = get_fluid(name, fraction, basis)
    props = fluid.properties(293.15)
    assert_allclose([props[k] for k in ("density", "specific_heat", "viscosity", "conductivity")],
                    reference, rtol=1e-6)
    assert_allclose(props["kinematic_viscosity"],
                    reference[2] / reference[0], rtol=1e-6)
    assert_allclose(fluid.capacity(293.15),
                    reference[0] * reference[1], rtol=1e-6)


@pytest.mark.parametrize("name, density_t, density, viscosity", [
    ("Diesel", 288.15, 832.5, 2.98),
    ("JetA", 293.15, 801.7, 1.31),
    ("SAE5W30", 288.75, 852.7, 63.4),
])
def test_substitute_calibration(name, density_t, density, viscosity):
    fluid = get_fluid(name)
    assert_allclose(fluid.properties(density_t)["density"], density)
    assert_allclose(fluid.properties(313.15)[
                    "kinematic_viscosity"], viscosity * 1e-6)
    if name == "SAE5W30":
        assert_allclose(fluid.properties(373.15)[
                        "kinematic_viscosity"], 10.7e-6)


@pytest.mark.parametrize("name", [d["id"] for d in fluid_options() if d["id"] != "ConstantWater"])
def test_temperature_bounds_and_energy_inversion(name):
    fluid = get_fluid(name)
    t = np.linspace(fluid.minT, fluid.maxT, 257)
    e = fluid.energy(t)
    assert (np.diff(e) > 0).all()
    assert_allclose(fluid.temperature(e), t, rtol=0, atol=1e-10)
    assert_allclose((fluid.energy(t[1:-1] + .0001) - fluid.energy(t[1:-1] - .0001)) / .0002,
                    fluid.capacity(t[1:-1]), rtol=1e-6)
    assert (fluid.viscosity(t) > 0).all()
    for invalid in (t[0] - .001, t[-1] + .001, float("nan")):
        with pytest.raises(ValueError, match=name):
            fluid.viscosity(invalid)


def test_jet_a_uses_the_posf10325_measurements():
    fluid = get_fluid("JetA")
    cold = fluid.properties(233.15)
    assert cold["minT"] == 233.15
    assert_allclose(cold["density"], 843.866667)
    assert_allclose(cold["kinematic_viscosity"], 9.2e-6)
    assert_allclose(fluid.viscosity(233.15), 843.866667 * 9.2e-6)
    fluid.check_state(233.15, 101325)
    values = fluid.properties(293.15)
    assert_allclose(values["specific_heat"], 1990)
    assert_allclose(values["conductivity"], .120192308)
    assert_allclose(values["minPressure"], 435.152966)
    assert_allclose(fluid.properties(253.15)["kinematic_viscosity"], 4.5e-6)
    assert_allclose(fluid.properties(433.15)["specific_heat"], 2540)


def test_concentration_dependent_freezing_and_water_saturation():
    dilute = get_fluid("EthyleneGlycol", .1)
    concentrated = get_fluid("EthyleneGlycol", .3)
    assert_allclose(concentrated.minT, 258.57422, atol=.0001)
    concentrated.check_state(265, 101325)
    with pytest.raises(ValueError, match="EthyleneGlycol"):
        dilute.check_state(265, 101325)
    water = get_fluid("Water")
    water.check_state(383.15, 200000)
    with pytest.raises(ValueError, match="Water"):
        water.check_state(383.15, 101325)
    with pytest.raises(ValueError, match="Seawater"):
        get_fluid("Seawater").check_state(300, 12.1e6)


@pytest.mark.parametrize("name, fraction, basis", [
    ("Unknown", None, "mass"), (["Water"],
                                None, "mass"), ("Water", .1, "mass"),
    ("Seawater", -.01, "mass"), ("Seawater", .121,
                                 "mass"), ("Glycerol", .2, "volume"),
    ("EthyleneGlycol", .61, "mass"), ("EthyleneGlycol", .05, "volume"),
    ("PropyleneGlycol", True, "mass"), ("PropyleneGlycol", float("nan"), "mass"),
    ("PropyleneGlycol", .3, "foo"),
])
def test_invalid_selection(name, fraction, basis):
    with pytest.raises(ValueError):
        SimulationSettings(thermal_liquid_fluid=name, thermal_liquid_concentration=fraction,
                           thermal_liquid_basis=basis)


@pytest.mark.parametrize("direction", ["read", "write"])
def test_controller_cannot_use_manual_pipe_viscosity_for_a_variable_fluid(direction):
    data = circuit("TLPipe1")
    pipe = data["blocks"][0]
    pipe["controller"] = {direction: ["viscosity"]}
    validate_diagram(data)
    data["settings"]["thermal_liquid_fluid"] = "Water"
    with pytest.raises(ValueError, match="TLPipe1"):
        validate_diagram(data)
    pipe["commented"] = True
    validate_diagram(data)


@pytest.mark.parametrize("name, basis, lower, upper", [
    ("Seawater", "mass", 0, .12),
    ("EthyleneGlycol", "mass", 0, .6),
    ("PropyleneGlycol", "mass", 0, .6),
    ("Glycerol", "mass", 0, .6),
    ("EthyleneGlycol", "volume", .1, .6),
    ("PropyleneGlycol", "volume", .1, .6),
])
def test_mixture_endpoints_keep_the_energy_datum(name, basis, lower, upper):
    for x in (lower, upper):
        fluid = get_fluid(name, x, basis)
        assert_allclose(fluid.energy(273.15), 0, atol=1e-7)
        assert fluid.properties(273.15)["internal_energy"] == 0
        assert fluid.properties(fluid.maxT)["conductivity"] > 0
        assert fluid.viscosity(fluid.maxT) < fluid.viscosity(293.15)
