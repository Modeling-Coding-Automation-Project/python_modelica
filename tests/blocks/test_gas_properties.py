"""Temperature-dependent ideal gas, mixture settings and nozzle balance checks."""

import math

from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.gas_properties import defaults, get_fluid
from src.python_modelica.simulations.settings import SimulationSettings, domain_strides


def test_defaults_and_independent_settings():
    first = SimulationSettings(domain_time_steps={"gas": .002})
    assert domain_strides(first) == {"gas": 2}
    first.gas["components"][0]["cp"][0][1] = 555
    assert SimulationSettings().gas == defaults()
    gas = get_fluid(defaults())
    # The default mass fractions are 75% N2, 15% O2 and 10% CO2.
    assert_allclose(gas.R, 280.47181936)
    assert_allclose([gas.cp(t) for t in (300, 900, 1200)], [
                    1002.098, 1140.648, 1198.256], rtol=1e-6)
    assert_allclose(gas.h(1200) - gas.h(600), 682380.72, rtol=.001)
    assert_allclose(gas.h(293.15), 0, atol=1e-8)


def test_component_knots_and_active_range():
    gas = get_fluid({"components": [
        dict(name="a", fraction=.25, R=300, cp=[
             [200, 900], [400, 1100], [800, 1500]]),
        dict(name="b", fraction=.75, R=200, cp=[
             [300, 1200], [500, 1400], [600, 1200]]),
        dict(name="c", fraction=0, R=100, cp=[[800, 900], [1000, 910]]),
    ]})
    assert gas.reference_temperature == gas.min_temperature == 300
    assert gas.max_temperature == 600
    props = gas.preview(450, 150000)
    assert_allclose(props["cp_table"], [[300, 1150], [
                    400, 1250], [500, 1350], [600, 1225]])
    assert_allclose(props["cp"], 1300)
    assert props["R"] == 225
    assert_allclose(props["cv"], 1075)
    assert_allclose(props["gamma"], 1300 / 1075)
    assert_allclose(props["density"], 150000 / (225 * 450))
    assert_allclose(props["h"], 150 * (1150 + 1300) / 2)
    assert_allclose(props["u"], props["h"] - 225 * 450)
    assert_allclose(gas.entropy(450), 850 * math.log(450 / 300) + 150)
    assert_allclose(gas.temperature(gas.h(550)), 550)
    assert_allclose(gas.temperature_u(gas.u(550)), 550)


@pytest.mark.parametrize("t", [200, 201, 273.15, 300, 900, 1499.3, 1997, 3000])
def test_energy_and_isentropic_inverses(t):
    gas = get_fluid(defaults())
    assert_allclose(gas.temperature(gas.h(t)), t, atol=1e-9, rtol=0)
    assert_allclose(gas.temperature_u(gas.u(t)), t, atol=1e-9, rtol=0)
    ratio = math.exp((gas.entropy(t) - gas.entropy(850)) / gas.R)
    assert_allclose(gas.isentropic(850, ratio), t, atol=1e-9, rtol=0)


@pytest.mark.parametrize("ratio", [.01, .5, .75, .999])
def test_constant_cp_nozzle_matches_closed_form(ratio):
    config = defaults()
    cp, r = 1004.5, 287.
    for c in config["components"]:
        c.update(R=r, cp=[[200, cp], [2000, cp]])
    gas = get_fluid(config)
    g, p0, t0 = 1.4, 300000, 750
    pe = p0 * max(ratio, (2 / (g + 1))**(g / (g - 1)))
    te = t0 * (pe / p0)**((g - 1) / g)
    speed = math.sqrt(2 * cp * (t0 - te))
    assert_allclose(gas.nozzle(p0, t0, ratio * p0),
                    (pe * speed / (r * te), speed, pe, te), rtol=1e-10)


def test_variable_cp_nozzle_sonic_and_subsonic_balances():
    gas = get_fluid(defaults())
    p, t = 500000., 1795.
    sonic = gas.nozzle(p, t, 1.)
    assert_allclose(sonic, gas.nozzle(p, t, 200000.))
    assert_allclose(sonic[1]**2, gas.gamma(sonic[3])
                    * gas.R * sonic[3], rtol=1e-11)
    subsonic = gas.nozzle(p, t, 400000.)
    assert subsonic[2] == 400000.
    assert subsonic[0] < sonic[0]
    for mass_flux, speed, pe, te in (sonic, subsonic):
        assert_allclose(mass_flux, pe * speed / (gas.R * te))
        assert_allclose(gas.h(t), gas.h(te) + speed * speed / 2)
        assert_allclose(gas.entropy(te) - gas.entropy(t),
                        gas.R * math.log(pe / p))
    assert gas.nozzle(p, t, p + 1) == (0, 0, p + 1, t)
    # A subsonic expansion can stay in the valid range even when the
    # corresponding choked state would be colder than the table minimum.
    assert 200 < gas.nozzle(p, 210, 490000)[3] < 210
    with pytest.raises(ValueError):
        gas.nozzle(p, 210, 100000)


@pytest.mark.parametrize("change", [
    {"name": "  "}, {"R": 0}, {"R": 2000}, {"fraction": .65}, {
        "fraction": -1}, {"fraction": False},
    {"cp": []}, {"cp": [[300, 1000]]}, {"cp": [[300, 1000], [300, 1001]]},
    {"cp": [[0, 1000], [900, 1000]]}, {"cp": [[300, None], [900, 1000]]},
    {"cp": [[4000, 1000], [5000, 1200]]}, {
        "cp": [[300, 1000], [900, math.nan]]}, {"invalid": 0},
    {"cp": [[300, 1000], [900, 10**308]]},
])
def test_invalid_gas_settings(change):
    config = defaults()
    config["components"][0].update(change)
    with pytest.raises(ValueError):
        SimulationSettings(gas=config)


@pytest.mark.parametrize("count", [0, 1, 2, 4])
def test_exactly_three_components(count):
    with pytest.raises(ValueError):
        get_fluid({"components": [defaults()["components"][0]] * count})


def test_no_out_of_range_extrapolation():
    gas = get_fluid(defaults())
    for t in (199, 3001, math.nan):
        with pytest.raises(ValueError):
            gas.cp(t)
    with pytest.raises(ValueError):
        gas.temperature(gas.h(3000) + 1)
    with pytest.raises(ValueError):
        gas.temperature_u(gas.u(200) - 1)
    with pytest.raises(ValueError):
        gas.isentropic(2800, 20)
    with pytest.raises(ValueError):
        gas.nozzle(101325, 300, 0)
