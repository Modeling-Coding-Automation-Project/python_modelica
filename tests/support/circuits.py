"""Build test diagrams with the component catalog and known circuit values."""

from copy import deepcopy

from src.python_modelica.blocks.electrical import CATALOG
from src.python_modelica.simulations.settings import DEFAULT_SETTINGS


def circuit(*names, wires=()):
    types = {
        b["prefix"]: dict(type=b["type"], x=0, y=0, rotation=0,
                          parameters={p["name"]: p["default"] for p in b["parameters"]})
        for b in CATALOG
    }
    # Test values used by the analytical solutions.
    for name, value in {"V": 12, "R": 100, "L": 0.01, "C": 0.0001}.items():
        types[name]["parameters"][name] = value

    def block(name):
        part = deepcopy(types[name.rstrip("0123456789")])
        return dict(part, name=name, id=name)

    def pin(label):
        name, side = label.split(".")
        return {"block": name, "pin": side}

    return {
        "version": 1,
        "settings": DEFAULT_SETTINGS.copy(),
        "blocks": [block(name) for name in names],
        "connections": [
            {"id": f"wire{j}", "from": pin(a), "to": pin(b)}
            for j, (a, b) in enumerate(wires)
        ],
    }


def series(*loads, source="V1"):
    wires = [(source + ".n", "GND1.p"), (source + ".p", loads[0] + ".p")]
    wires.extend((a + ".n", b + ".p") for a, b in zip(loads, loads[1:]))
    wires.append((loads[-1] + ".n", source + ".n"))
    return circuit(source, "GND1", *loads, wires=wires)
