"""Exercise the extracted release in a directory with no build tools on PATH."""

from pathlib import Path
import shutil
import sys

import numpy as np

from src.python_modelica.app import _load_example
from src.python_modelica.codegen import EMBEDDED
from src.python_modelica.projects import ProjectStore


def simulate(store, name, revision, signal):
    store.run(name, revision)
    folder = store.root / name
    extension, = (folder / "build").glob("*.pyd")
    with np.load(folder / "result.npz") as result:
        values = result[signal]
        assert np.isfinite(values).all() and np.ptp(values) > 0, name
    return extension, values


def main():
    assert EMBEDDED
    for tool in ("cmake", "cl", "clang++", "g++"):
        assert shutil.which(tool) is None, f"Unexpected system tool: {tool}"

    store = ProjectStore(Path(sys.argv[1]))
    runs = []
    for name, end, signal in (
        ("double_pendulum", 0.01, "Revolute1_phi"),
        ("box_drop", 0.9, "ContactForce1_fn"),
        ("three_phase_matrix_converter", 0.001, "Lu_i"),
        ("three_phase_inverter", 0.001, "Lu_i"),
    ):
        print(f"Compiling {name}", flush=True)
        diagram = _load_example(name)
        diagram["settings"].update(simulation_mode="cpp", end_time=end)
        revision = store.create("", name, diagram)["revision"]
        extension, values = simulate(store, name, revision, signal)
        runs.append((name, revision, signal, extension, values))

    # Each run starts a fresh interpreter. Make recompilation impossible.
    tools = Path(sys.executable).parent / "llvm-mingw/bin"
    hidden = tools.rename(tools.with_name("bin-disabled"))
    try:
        for name, revision, signal, extension, expected in runs:
            print(f"Reusing {extension.name} for {name}", flush=True)
            cached, values = simulate(store, name, revision, signal)
            assert cached == extension
            np.testing.assert_array_equal(values, expected)
    finally:
        hidden.rename(tools)


if __name__ == "__main__":
    main()
