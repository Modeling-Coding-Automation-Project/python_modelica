"""Time full Example runs against a second source checkout.

Run from the updated checkout, for example:
    python bin/benchmark_examples.py --before ../before box_drop four_bar > timings.csv

Omit the Example names to measure the whole gallery. Use --cpp-only to compare
the two C++ versions. Each mode starts a fresh interpreter with its own project.
"""

import argparse
import csv
import gc
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]
MODES = ("normal", "numba", "cpp_before", "cpp_after")


def measure(name, mode, folder):
    # Import after selecting the checkout and the process-wide Numba setting.
    sys.path.insert(0, str(Path.cwd()))
    from src.python_modelica.app import _load_example
    from src.python_modelica.projects import ProjectStore
    from src.python_modelica.simulations.runner import _load_simulator, record

    diagram = _load_example(name)
    diagram["settings"]["simulation_mode"] = "cpp" if mode.startswith(
        "cpp") else mode
    ProjectStore(folder.parent).create("", folder.name, diagram)
    warm = _load_simulator(folder)
    for _ in range(min(warm.step_count, 32)):
        if not warm.step():
            break
    del warm
    times = []
    for _ in range(3):
        sim = _load_simulator(folder)
        gc.collect()
        start = perf_counter()
        result = record(sim)
        times.append(perf_counter() - start)
        del result, sim
    (folder / "timings.json").write_text(json.dumps(times), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True,
                        help="baseline source checkout")
    parser.add_argument("--cpp-only", action="store_true",
                        help="skip normal and Numba runs")
    parser.add_argument("examples", nargs="*",
                        help="Example identifiers such as box_drop")
    args = parser.parse_args()
    examples = ROOT / "src/python_modelica/examples"
    names = {p.stem for p in examples.glob(
        "*.json")} | {p.parent.name for p in examples.glob("*/diagram.json")}
    if unknown := set(args.examples) - names:
        parser.error("Unknown Examples: " + ", ".join(sorted(unknown)))
    if not (args.before / "src/python_modelica").is_dir():
        parser.error("--before must point to a Python Modelica checkout")
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", NUMBA_NUM_THREADS="1", OMP_NUM_THREADS="1",
               MKL_NUM_THREADS="1", BLIS_NUM_THREADS="1", PYTHON_MODELICA_PARALLEL="0")
    output = csv.writer(sys.stdout, lineterminator="\n")
    modes = ("cpp_before", "cpp_after") if args.cpp_only else MODES
    output.writerow(["sample", *modes, "cpp_speedup", *
                    (f"{m}_{i}" for m in modes for i in (1, 2, 3))])
    for name in args.examples or sorted(names):
        trials = {}
        for mode in modes:
            print(name, mode, file=sys.stderr, flush=True)
            env["PYTHON_MODELICA_NUMBA"] = "1" if mode == "numba" else "0"
            with TemporaryDirectory() as temp:
                folder = Path(temp).resolve() / name
                subprocess.run([sys.executable, str(Path(__file__).resolve()), "--measure", name, mode, str(folder)],
                               cwd=ROOT if mode == "cpp_after" else args.before, env=env,
                               stdout=sys.stderr, check=True)
                trials[mode] = json.loads(
                    (folder / "timings.json").read_bytes())
        middle = {m: median(trials[m]) for m in modes}
        speedup = middle["cpp_before"] / middle["cpp_after"]
        output.writerow([name, *middle.values(), speedup, *
                        (t for m in modes for t in trials[m])])
        sys.stdout.flush()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--measure"]:
        measure(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
    else:
        main()
