"""Check equations from the generated module, not just the source text."""

from dataclasses import fields, is_dataclass

import pytest
import sympy as sp

from src.python_modelica.blocks.physical import render_physical_module
from tests.support.circuits import circuit
from tests.support.models import generate, load_model


def test_beam_initial_rotations_and_strains_are_tables_outside_scalar_equations(tmp_path):
    data = circuit("FlexibleBeam1")
    rotations = [[0, .5, 0], [.2, 0, -.1]]
    strains = [[.03, 0, -.04], [0, .01, .05]]
    data["blocks"][0]["parameters"].update(
        elements=2, initialRotations=rotations, initialStrains=strains)
    model = load_model(tmp_path, data)
    assert model.parameters.FlexibleBeam1.initialRotations == tuple(
        map(tuple, rotations))
    assert model.parameters.FlexibleBeam1.initialStrains == tuple(
        map(tuple, strains))
    keys = {str(key) for key in model.parameter_values}
    assert "FlexibleBeam1_initialRotations" not in keys
    assert "FlexibleBeam1_initialStrains" not in keys
    assert len(model.generate_multibody()) == 3


def check_reconstruction(model, definitions, solution, *laws):
    """One simultaneous substitution must recover all pin, branch and node equations."""
    currents = {}
    residuals = list(laws)
    for b in model.blocks.values():
        assert b.p.i == b.i
        if hasattr(b, "n"):
            assert b.i == -b.n.i
            residuals.append(b.v - b.p.v + b.n.v)
            pins = (b.p, b.n)
        else:
            residuals.extend([b.v, b.p.v])
            pins = (b.p,)
        for pin in pins:
            currents[pin.node] = currents.get(pin.node, 0) + pin.i
    for expr in residuals + list(currents.values()):
        assert sp.simplify(expr.xreplace(definitions).xreplace(solution)) == 0


def test_series_rc_differential_equation(tmp_path):
    data = circuit("V1", "R1", "C1", "GND1", wires=[
        ("V1.p", "R1.p"), ("R1.n", "C1.p"), ("C1.n", "V1.n"),
        ("V1.n", "GND1.p"),
    ])
    model = load_model(tmp_path, data)
    v, r, c, g = model.blocks.values()
    assert v.n.v == c.n.v == g.p.v == 0
    assert v.p.v == r.p.v and r.n.v == c.p.v
    rate = sp.diff(c.v, model.t)
    dae, definitions = generate(model)
    assert len(dae) == 1
    assert set(definitions) == {v.i, v.v, r.i,
                                r.v, c.i, v.p.v, c.p.v, g.v, g.i}
    solution, = sp.solve(dae, rate, dict=True)
    assert solution == {rate: (v.V - c.v) / (c.C * r.R)}
    check_reconstruction(model, definitions, solution,
                         v.v - v.V, r.v - r.R * r.i, c.i - c.C * rate)
    numeric = [eq.xreplace(model.parameter_values) for eq in dae]
    assert sp.solve(numeric, rate, dict=True) == [{rate: 1200 - 100 * c.v}]


def test_series_diode_rc_reuses_capacitor_current(tmp_path):
    data = circuit("V1", "D1", "R1", "C1", "GND1", wires=[
        ("V1.p", "D1.p"), ("D1.n", "R1.p"),
        ("R1.n", "C1.p"), ("C1.n", "V1.n"), ("V1.n", "GND1.p"),
    ])
    model = load_model(tmp_path, data)
    v, d, r, c, g = model.blocks.values()
    dae, definitions = generate(model)
    assert len(dae) == 2 and len(definitions) == 11
    assert definitions[g.v] == definitions[g.i] == 0
    assert sum(eq.has(sp.Piecewise) for eq in dae) == 1
    assert all(not rhs.has(sp.Piecewise) for rhs in definitions.values())
    rate = sp.diff(c.v, model.t)
    assert definitions[d.i] == definitions[r.i] == definitions[c.i] == c.C * rate
    assert definitions[v.i] == -c.C * rate
    solution, = sp.solve(dae, [rate, v.V], dict=True)
    check_reconstruction(model, definitions, solution,
                         v.v - v.V, r.v - r.R * r.i, c.i - c.C * rate,
                         d.i - d.law()[1])


def test_rlc_diode_reduction_and_continuation(tmp_path):
    model = load_model(tmp_path, circuit("V1", "R1", "L1", "C1", "D1", "GND1", wires=[
        ("V1.p", "R1.p"), ("R1.n", "L1.p"), ("L1.n", "C1.p"),
        ("C1.n", "D1.p"), ("D1.n", "V1.n"), ("V1.n", "GND1.p"),
    ]))
    v, r, l, c, d = (model.blocks[name]
                     for name in ("V1", "R1", "L1", "C1", "D1"))
    dae, definitions = generate(model)
    assert len(dae) == 3 and len(definitions) == 13
    ground = model.blocks["GND1"]
    assert definitions[ground.v] == definitions[ground.i] == 0
    assert not {l.i, c.v, d.v}.intersection(definitions)
    dl, dc = sp.diff(l.i, model.t), sp.diff(c.v, model.t)
    solution, = sp.solve(dae, [l.i, dc, dl], dict=True)
    assert sp.simplify((c.C * dc - l.i).xreplace(solution)) == 0
    loop = l.L * dl + r.R * l.i + c.v + d.v - v.V
    assert sp.simplify(loop.xreplace(solution)) == 0
    check_reconstruction(model, definitions, solution,
                         v.v - v.V, r.v - r.R * r.i, c.i - c.C * dc,
                         l.v - l.L * dl, d.i - l.i)

    # Check both branches and the matching value/slope at the limit.
    current = solution[l.i].xreplace(model.parameter_values)
    assert current.has(sp.Piecewise)
    for z in (0, 14, 15, 16):
        voltage = sp.Rational(z, 25)
        exponential = sp.exp(z) if z <= 15 else sp.exp(15) * (1 + z - 15)
        expected = (exponential - 1) / 10**6 + voltage / 10**8
        assert sp.simplify(current.subs(d.v, voltage) - expected) == 0
    slope = sp.diff(current, d.v)
    assert slope.subs(d.v, sp.Rational(3, 5)) == slope.subs(d.v, 1)


def test_parallel_junction_with_redundant_wires(tmp_path):
    wires = [("V1.p", "R1.p"), ("R2.p", "R1.p"), ("R2.p", "V1.p"),
             ("R1.n", "V1.n"), ("R2.n", "R1.n"), ("V1.n", "GND1.p")]
    data = circuit("V1", "R1", "R2", "GND1", wires=wires)
    data["blocks"][2]["parameters"] = {"R": 200}
    model = load_model(tmp_path, data)
    v, r1, r2 = (model.blocks[name] for name in ("V1", "R1", "R2"))
    assert all(is_dataclass(b) and type(b).__name__ ==
               name for name, b in model.blocks.items())
    assert r1.R != r2.R and r1.i != r2.i and r1.v != r2.v
    assert r1.p.v == r2.p.v == v.p.v
    dae, definitions = generate(model)
    unknowns = {v.i, v.v, r1.i, r1.v, r2.i, r2.v, v.p.v}
    remaining = unknowns.difference(definitions)
    assert len(dae) == len(remaining)
    numeric = [eq.xreplace(model.parameter_values) for eq in dae]
    solution, = sp.solve(numeric, list(remaining), dict=True)
    solution.update({var: rhs.xreplace(model.parameter_values).xreplace(solution)
                     for var, rhs in definitions.items()})
    assert solution[r1.i] == sp.Rational(12, 100)
    assert solution[r2.i] == sp.Rational(12, 200)
    assert solution[v.i] == -sp.Rational(18, 100)

    for wire in data["connections"]:
        wire["from"], wire["to"] = wire["to"], wire["from"]
    data["connections"].reverse()
    data["blocks"][0]["rotation"] = 90
    assert render_physical_module(data) == (
        tmp_path / "project/diagram_to_sympy_physical.py").read_text()


def test_parallel_capacitors_share_one_state(tmp_path):
    data = circuit("C1", "C2", "GND1", wires=[
        ("C1.p", "C2.p"), ("C1.n", "C2.n"), ("C1.n", "GND1.p"),
    ])
    model = load_model(tmp_path, data)
    a, b = model.blocks["C1"], model.blocks["C2"]
    dae, definitions = generate(model)
    kept, = {a.v, b.v}.difference(definitions)
    assert a.v.xreplace(definitions) == b.v.xreplace(definitions) == kept
    equation, = dae
    expected = (a.C + b.C) * sp.diff(kept, model.t)
    assert sp.simplify(equation.lhs - equation.rhs) in (expected, -expected)


def test_parallel_sources_leave_current_split_undetermined(tmp_path):
    data = circuit("V1", "V2", "GND1", wires=[
        ("V1.p", "V2.p"), ("V1.n", "V2.n"), ("V1.n", "GND1.p"),
    ])
    model = load_model(tmp_path, data)
    a, b = model.blocks["V1"], model.blocks["V2"]
    dae, definitions = generate(model)
    assert not {a.i, b.i}.intersection(definitions)
    solution, = sp.solve(dae, [a.V, a.i], dict=True)
    assert solution == {a.V: b.V, a.i: -b.i}


def test_floating_loop_keeps_the_free_voltage_offset_in_the_dae(tmp_path):
    data = circuit("V1", "R1", wires=[("V1.p", "R1.p"), ("R1.n", "V1.n")])
    model = load_model(tmp_path, data)
    source, load = model.blocks.values()
    dae, definitions = generate(model)
    p, n = source.p.v, source.n.v
    assert p != 0 and n != 0
    assert all(any(eq.has(pin) for eq in dae) for pin in (p, n))
    currents = {source.i, load.i}.difference(definitions)
    solution, = sp.solve(dae, [p, n, *currents], dict=True)
    # The voltage drop and load current are fixed, but either potential can shift.
    assert len({p, n}.difference(solution)) == 1
    assert (p - n).xreplace(solution) == source.V
    assert load.i.xreplace(definitions).xreplace(solution) == source.V / load.R
    check_reconstruction(model, definitions, solution,
                         source.v - source.V, load.v - load.R * load.i)


def test_ground_fixes_the_potential_only_in_its_own_island(tmp_path):
    data = circuit("V1", "GND1", "V2", "GND2", wires=[("V1.p", "GND1.p")])
    model = load_model(tmp_path, data)
    source, ground, floating, isolated = model.blocks.values()
    dae, definitions = generate(model)
    assert not hasattr(ground, "n")
    assert ground.p.v == source.p.v == 0
    assert definitions[source.n.v] == -source.V
    p, n = floating.p.v, floating.n.v
    assert p != 0 and n != 0
    solution, = sp.solve(dae, [p, n], dict=True)
    assert len(solution) == 1 and (p - n).xreplace(solution) == floating.V
    for g in (ground, isolated):
        assert definitions[g.v] == definitions[g.i] == 0
    assert {f.name for f in fields(model.parameters.GND1)} == {"i", "v"}


def test_distinct_ground_nodes_close_the_return_path(tmp_path):
    data = circuit("V1", "R1", "GND1", "GND2", wires=[
        ("V1.p", "R1.p"), ("V1.n", "GND1.p"), ("GND2.p", "R1.n"),
    ])
    model = load_model(tmp_path, data)
    v, r, g1, g2 = model.blocks.values()
    assert g1.p.v == g2.p.v == v.n.v == r.n.v == 0
    assert g1.p.node != g2.p.node
    dae, definitions = generate(model)
    remaining = {v.i, r.i}.difference(definitions)
    solution, = sp.solve(dae, list(remaining), dict=True)
    assert definitions[g1.i].xreplace(solution) == -v.V / r.R
    assert definitions[g2.i].xreplace(solution) == v.V / r.R
    check_reconstruction(model, definitions, solution,
                         v.v - v.V, r.v - r.R * r.i)


def test_grounds_on_same_node_do_not_assign_an_arbitrary_current_split(tmp_path):
    data = circuit("GND1", "GND2", wires=[("GND1.p", "GND2.p")])
    model = load_model(tmp_path, data)
    a, b = model.blocks.values()
    dae, definitions = generate(model)
    assert definitions == {a.v: 0, b.v: 0}
    assert sp.solve(dae, [a.i, b.i], dict=True) == [{a.i: -b.i}]


def test_open_pins_zero_parameters_and_disconnected_circuits(tmp_path):
    data = circuit("C1", "R1", "L1", "GND1", "GND2", "GND3", wires=[
        ("C1.n", "GND1.p"), ("R1.n", "GND2.p"), ("L1.n", "GND3.p"),
    ])
    for block in data["blocks"][:3]:
        block["parameters"][block["name"][0]] = 0
    model = load_model(tmp_path, data)
    dae, definitions = generate(model)
    numeric = [expr.xreplace(model.parameter_values)
               for expr in [*dae, *definitions.values()]]
    assert all(not expr.has(sp.zoo, sp.nan) for expr in numeric)
    ports = [model.blocks[name] for name in ("C1", "R1", "L1")]
    assert len({block.p.v for block in ports}) == 3
    for b in ports:
        assert b.n.v == 0
        assert b.i.xreplace(definitions).xreplace(model.parameter_values) == 0


def test_short_preserves_contradiction_and_empty_diagram(tmp_path):
    data = circuit("V1", "GND1", wires=[("V1.p", "V1.n"), ("V1.n", "GND1.p")])
    model = load_model(tmp_path / "short", data)
    dae, _ = generate(model)
    source = model.blocks["V1"]
    equation, = [eq for eq in dae if eq.has(source.V)]
    assert sp.Eq(source.i, source.i, evaluate=False) in dae
    residual = equation.lhs - equation.rhs
    assert abs(residual.xreplace(model.parameter_values)) == 12
    assert load_model(tmp_path / "empty", circuit()).generate() == ([], [])


def test_mutable_parameters_and_initial_values(tmp_path):
    parts = ["R1", "C1", "D1", "L1", "V1"]
    diagram = circuit(
        *parts, "GND1", wires=[(name + ".n", "GND1.p") for name in parts])
    diagram["blocks"][0]["initial"] = {"i": -0.125, "v": 3}
    model = load_model(tmp_path, diagram, "電源回路")
    params = model.parameters
    assert type(params).__name__ == "電源回路_parameters"
    assert (params.R1.i, params.R1.v) == (-0.125, 3.0)
    assert params.C1.i == params.C1.v == 0.0
    expected = {}
    for block in diagram["blocks"]:
        name = block["name"]
        values = getattr(params, name)
        assert type(values).__name__ == name + "_parameters"
        assert {f.name for f in fields(values)} == {
            "i", "v", *block["parameters"]}
        for key, value in block["parameters"].items():
            assert getattr(values, key) == value
            expected[getattr(model.blocks[name], key)
                     ] = sp.Rational(str(value))
    assert model.parameter_values == expected

    other = type(model)()
    params.R1.i = 2.5
    params.R1.R = 0.1
    assert model.parameter_values[model.blocks["R1"].R] == sp.Rational(1, 10)
    assert other.parameters.R1.i == -0.125
    assert other.parameter_values == expected


@pytest.mark.parametrize("folder", ["R1", "class", "123 回路-1", "__example", "x'; raise Exception() #"])
def test_project_parameter_class_is_a_safe_identifier(tmp_path, folder):
    data = circuit("R1", "GND1", wires=[("R1.n", "GND1.p")])
    model = load_model(tmp_path, data, folder)
    cls = type(model.parameters)
    assert cls.__name__.isidentifier() and cls.__name__.endswith("_parameters")
    assert cls is not type(model.parameters.R1)
    assert model.parameters.R1.R == 100


def test_python_name_collisions_and_non_code_ids(tmp_path):
    names = ["def", "DiagramToSympyPhysical", "self", "sp",
             "t", "__name__", "_Block_sp", "dataclass", "list",
             "field", "_field", "__", "__dict__", "__debug__", "_Block_",
             "project", "R1_parameters", "R1", "_Block_def"]
    parts = [f"R{j}" for j in range(len(names))]
    data = circuit(
        *parts, "GND1", wires=[(name + ".n", "GND1.p") for name in parts])
    for b, name, wire in zip(data["blocks"], names, data["connections"]):
        b["name"] = name
        b["id"] += "'; raise RuntimeError(); #"
        wire["from"]["block"] = b["id"]
    model = load_model(tmp_path, data)
    assert set(model.blocks) == {*names, "GND1"}
    assert len(set(type(b)
               for b in model.blocks.values())) == len(model.blocks)
    entries = [f for f in fields(model.parameters)
               if f.metadata["type"] == "Resistor"]
    assert {entry.metadata["block"] for entry in entries} == set(names)
    assert len({entry.default_factory for entry in entries}) == len(names)
    for index, entry in enumerate(entries):
        getattr(model.parameters, entry.name).R = index
    substitutions = model.parameter_values
    for index, entry in enumerate(entries):
        block = model.blocks[entry.metadata["block"]]
        assert substitutions[block.R] == index
    dae, definitions = generate(model)
    assert not dae and len(definitions) == 3 * len(names) + 2
    data["blocks"][0]["name"] = "r; print('bad')"
    with pytest.raises(ValueError):
        render_physical_module(data)
