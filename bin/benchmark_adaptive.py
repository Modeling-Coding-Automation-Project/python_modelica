"""Time runner.record in C++ mode and compare every logged sample between two checkouts.

Run this same script from each repository root, using fresh output directories.
    python /path/to/benchmark_adaptive.py /tmp/before
    python /path/to/benchmark_adaptive.py /tmp/after --baseline /tmp/before
"""
import argparse
import gc
import json
import os
from pathlib import Path
from statistics import median
import sys
from time import perf_counter


# Use the examples' original settings except for the overrides below.
CASES = {
    "box_drop": {},
    "four_bar": {},
    "rotary_inverted_pendulum": {},
    "rlc": dict(solver="radau", time_step=.002, max_step=.002, output_interval=.00005),
    "boost": dict(solver="radau"),
    "hydraulic_brake": dict(solver="radau"),
}


def measure(name, folder):
    import numpy as np
    from src.python_modelica.simulations import runner

    warm = runner.record(runner._load_simulator(folder))
    durations = []
    for _ in range(5):
        simulator = runner._load_simulator(folder)
        gc.collect()
        start = perf_counter()
        result = runner.record(simulator)
        durations.append(perf_counter() - start)
    for key, values in result.variables.items():
        if not np.isfinite(values).all() or not np.array_equal(values, warm.variables[key]):
            raise ValueError(f"{name} {key} is non-finite or not repeatable")
    return result, dict(seconds=durations, median=median(durations))


def compare(result, timing, baseline):
    import numpy as np

    before = json.loads(
        (baseline / "timings.json").read_text(encoding="utf-8"))
    timing["speedup"] = before["median"] / timing["median"]
    with np.load(baseline / "result.npz") as ref:
        np.testing.assert_array_equal(result.time, ref["time"])
        if set(result.variables) != set(ref.files) - {"time"}:
            raise ValueError("Different signal names")
        errors = {}
        for key, values in result.variables.items():
            original = ref[key]
            difference = np.abs(values - original)
            errors[key] = dict(peak=float(difference.max()), final=float(difference[-1]),
                               scaled=float(difference.max() / max(1., np.abs(original).max())))
    timing["max_scaled_error"] = max(row["scaled"] for row in errors.values())
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--cases", nargs="+",
                        choices=CASES, default=list(CASES))
    parser.add_argument("--tolerances", type=float,
                        nargs=2, metavar=("RTOL", "ATOL"))
    args = parser.parse_args()
    for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[key] = "1"
    sys.path.insert(0, str(Path.cwd()))
    from src.python_modelica.projects import ProjectStore

    args.output.mkdir(parents=True, exist_ok=True)
    store = ProjectStore(args.output.resolve())
    for name in args.cases:
        directory = args.output / name
        diagram = json.loads(
            (Path("src/python_modelica/examples") / f"{name}.json").read_bytes())
        diagram["settings"].update(CASES[name], simulation_mode="cpp")
        if args.tolerances:
            diagram["settings"].update(
                rtol=args.tolerances[0], atol=args.tolerances[1])
        if args.baseline and json.loads((args.baseline / name / "diagram.json").read_bytes()) != diagram:
            raise ValueError(f"{name} changed between runs")
        store.create("", name, diagram)
        result, timing = measure(name, directory.resolve())
        result.save_npz(directory / "result.npz")
        if args.baseline:
            errors = compare(result, timing, args.baseline / name)
            (directory / "errors.json").write_text(json.dumps(errors,
                                                              indent=2), encoding="utf-8")
        (directory / "timings.json").write_text(json.dumps(timing, indent=2), encoding="utf-8")
        print(name, timing, flush=True)


if __name__ == "__main__":
    main()
