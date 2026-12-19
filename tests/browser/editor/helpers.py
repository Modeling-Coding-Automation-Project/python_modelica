"""Utilities for preparing diagrams and checking generated projects."""

import json
import subprocess
import sys

from tests.browser.helpers import expect
from tests.support.circuits import circuit

MODULE = "diagram_to_sympy_physical.py"


def load_rc(page):
    # Tests for editing and running custom circuits start without a controller.
    data = circuit("V1", "R1", "C1", "GND1", wires=[
        ("V1.p", "R1.p"), ("R1.n", "C1.p"), ("C1.n", "V1.n"), ("V1.n", "GND1.p"),
    ])
    positions = [(-180, 0, 270), (0, 140, 0), (180, 0, 270), (-180, -200, 0)]
    for block, (x, y, rotation) in zip(data["blocks"], positions):
        block.update(x=x, y=y, rotation=rotation)
    page.set_input_files("#import-input", {
        "name": "rc.json", "mimeType": "application/json", "buffer": json.dumps(data).encode(),
    })
    expect(page.locator("#canvas .block")).to_have_count(4)


def generated_parameters(module):
    # Run the project's standalone script outside the Flask process.
    check = """
import json, runpy, sys
model = runpy.run_path(sys.argv[1])["DiagramToSympyPhysical"]()
dae, auxiliary = model.generate()
assert dae and auxiliary
print(json.dumps([str(value) for value in model.parameter_values.values()]))
"""
    output = subprocess.check_output(
        [sys.executable, "-I", "-B", "-c", check, module], timeout=20)
    return set(json.loads(output))


def switch_language(page, code):
    page.click("#lang-toggle")
    option = page.locator(f"#lang-menu [data-lang={code}]")
    option.click()
    expect(page.locator("html")).to_have_attribute("lang", code)
    expect(option).to_have_attribute("aria-checked", "true")
    expect(page.locator("#lang-menu")).to_be_hidden()


def open_diagram(page, data, positions):
    for block, (x, y) in zip(data["blocks"], positions, strict=True):
        block.update(x=x, y=y)
    page.set_input_files("#import-input", {
        "name": "branch.json", "mimeType": "application/json", "buffer": json.dumps(data).encode(),
    })
    expect(page.locator("#drawing .block")).to_have_count(len(positions))


def screen(page, x, y):
    return page.locator("#drawing").evaluate("""(drawing, [x, y]) => {
        const point = new DOMPoint(x, -y).matrixTransform(drawing.getScreenCTM());
        return [point.x, point.y];
    }""", [x, y])
