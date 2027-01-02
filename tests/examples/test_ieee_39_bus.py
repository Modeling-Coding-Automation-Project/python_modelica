"""IEEE 39-bus operating point at 60 Hz on a 100 MVA base."""

from collections import defaultdict
import json
from pathlib import Path

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.runner import run


EXAMPLE = Path(__file__).parents[2] / \
    "src/python_modelica/examples/ieee_39_bus.json"
# Expected line-to-line RMS voltages in bus number order, in volts.
VOLTAGES = [
    361332.3, 361794.6, 355363.8, 346238.55, 346700.85, 347504.7, 343833.9, 343499.25,
    354684.15, 350827.05, 349274.55, 153978.44, 349850.7, 348967.5, 350261.25,
    355933.05, 356547.15, 355636.35, 362191.35, 341950.2, 355936.5, 362167.2,
    360442.2, 357844.35, 364847.85, 362946.9, 357996.15, 362284.5, 362222.4,
    23045, 21604, 21628.2, 21938.4, 22270.6, 23084.6, 23397, 22611.6, 22583, 355350,
]


def test_grid_voltage_power_and_kirchhoff_balance(tmp_path):
    diagram = json.loads(EXAMPLE.read_bytes())
    ProjectStore(tmp_path).create("", "grid", diagram)
    result = run(tmp_path / "grid")
    assert result.frequency == 60
    assert_allclose(result.time, np.linspace(0, 0.05, 501))
    # Group by the bus numbers in the block names, independently of the wiring.
    buses = defaultdict(list)
    for block in diagram["blocks"]:
        name = block["name"]
        if name.startswith(("Line", "Tr")):
            buses[int(name[-5:-3])].append((name, ""))
            buses[int(name[-2:])].append((name, "2"))
        else:
            buses[int(name[-2:])].append((name, ""))
    assert set(buses) == set(range(1, 40))
    assert sum(map(len, buses.values())) == 10 + 19 + 2 * (34 + 12)
    power = defaultdict(float)
    for number, ends in buses.items():
        current = 0
        reference = None
        for name, suffix in ends:
            def phases(key):
                return np.array([result.variables[f"{name}_{key}{phase}{suffix}"] for phase in "abc"])

            voltage, amps = phases("v"), phases("i")
            if reference is None:
                reference = voltage
                # Three complete cycles, omitting the duplicate endpoint.
                line = (voltage[0] - voltage[1])[:-1]
                assert_allclose(np.sqrt(np.mean(line**2)),
                                VOLTAGES[number - 1], atol=2)
            assert_allclose(voltage, reference, atol=1e-8)
            current += amps
            power[name] += (voltage * amps).sum(axis=0) / 1e6
        assert_allclose(current, 0, atol=1e-7)
    # Generator records in MW and Mvar. Positive current enters a block,
    # so generation has the opposite sign. Phasors are peak values.
    generators = [
        (250, 146.456), (521.222, 195.458), (650,
                                             206.331), (632, 110.112), (508, 165.859),
        (650, 212.642), (560, 101.306), (540, 0.622), (830, 22.96), (1000, 88.985),
    ]
    for bus, (mw, mvar) in enumerate(generators, 30):
        assert_allclose(-power[f"Gen{bus}"], mw, atol=0.003)
        ph = result.phasors
        generation = - \
            sum(ph[f"Gen{bus}_v{k}"] * ph[f"Gen{bus}_i{k}"].conjugate()
                for k in "abc") / 2e6
        assert_allclose(generation, mw + 1j * mvar, atol=0.003)
    losses = [p for name, p in power.items(
    ) if name.startswith(("Line", "Tr"))]
    assert len(losses) == 46 and np.min(losses) > -1e-7
    assert_allclose(sum(losses), 43.722, atol=0.001)
    assert_allclose(sum(power.values()), 0, atol=1e-7)
