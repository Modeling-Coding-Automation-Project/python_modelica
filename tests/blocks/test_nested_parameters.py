"""Check hierarchical Python attributes and their qualified SymPy names."""

from dataclasses import fields

from tests.support.circuits import circuit
from tests.support.models import load_model


def group(key, name, *children):
    diagram = {"version": 1, "blocks": list(children), "connections": []}
    return dict(id=key, type="Subsystem", name=name, parameters={}, diagram=diagram,
                x=0, y=0, rotation=0)


def resistor(key, name="R1"):
    part, = circuit("R1")["blocks"]
    return {**part, "id": key, "name": name}


def test_parameters_and_symbols_follow_the_same_nested_structure(tmp_path):
    data = circuit("R1")
    data["blocks"].extend([
        group("a", "A", resistor("a1"), group("ac", "Cell", resistor("ac1"))),
        group("b", "B", group("bc", "Cell", resistor("bc1"))),
    ])
    model = load_model(tmp_path, data)
    params, components = model.parameters, model.components
    assert list(model.blocks) == ["R1", "A.R1", "A.Cell.R1", "B.Cell.R1"]
    assert model.blocks["A.Cell.R1"] is components.A.Cell.R1
    assert model.blocks["B.Cell.R1"] is components.B.Cell.R1
    assert [block.i.func.__name__ for block in model.blocks.values()] == [
        "R1_i", "A.R1_i", "A.Cell.R1_i", "B.Cell.R1_i",
    ]
    params.A.R1.R = 10
    params.A.Cell.R1.R = 20
    params.B.Cell.R1.R = 30
    assert model.parameter_values == {
        components.R1.R: 100, components.A.R1.R: 10,
        components.A.Cell.R1.R: 20, components.B.Cell.R1.R: 30,
    }
    assert type(model)().parameters.A.Cell.R1.R == 100


def test_qualified_paths_do_not_collide_with_class_or_field_names(tmp_path):
    data = circuit()
    data["blocks"].extend([
        resistor("root", "A_B_C"),
        group("a", "A", resistor("bc", "B_C")),
        group("ab", "A_B", resistor("c", "C")),
        group("safe", "_Block_def", resistor("regular", "_Block___dict__")),
        group("unsafe", "def", resistor("private", "__dict__"),
              resistor("keyword", "_field")),
        group("empty", "Empty"),
    ])
    model = load_model(tmp_path, data, "A_B_C")
    assert not fields(model.components.Empty) and not fields(
        model.parameters.Empty)
    assert set(model.blocks) == {
        "A_B_C", "A.B_C", "A_B.C", "_Block_def._Block___dict__", "def.__dict__", "def._field",
    }
    assert len({type(b) for b in model.blocks.values()}) == len(model.blocks)
    assert model.components.A_B.C is model.blocks["A_B.C"]
    assert model.components.A.B_C is model.blocks["A.B_C"]
    assert len(model.parameter_values) == len(model.blocks)
