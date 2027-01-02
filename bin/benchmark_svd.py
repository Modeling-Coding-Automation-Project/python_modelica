"""Time the C++ simulator with NumPy and native SVD in alternating order.

Use a fresh output directory. Each of the four Examples runs in ABBA order
by default (two runs per backend). A third method can disable rank reuse.

    python bin/benchmark_svd.py /tmp/closed-loops
    python bin/benchmark_svd.py /tmp/short --examples hybrid_car --runs 3 --fresh --steps 1000

On Linux, prefix with taskset -c N to pin all measurements to the same CPU.
Only runner.record() is timed. Both extensions are built outside the timed interval.
"""

import argparse
from functools import partial
import json
import os
from pathlib import Path
from statistics import median
import sys
from time import perf_counter, process_time
from unittest.mock import patch

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["PYTHON_MODELICA_NUMBA"] = "0"
os.environ["PYTHON_MODELICA_PARALLEL"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from src.python_modelica.app import _load_example
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import cpp, runner
from src.python_modelica.simulations.multibody import POSE, _SPEED_FIELDS

EXAMPLES = ("hybrid_car", "excavator", "centrifugal_governor", "four_bar")


def residuals(system, values):
    """Reconstruct accepted states from the log, outside the timed region."""
    q, u = [], []
    for node in system.state.bases:
        body = system.frames[node].bodies[0]["name"]
        q.extend(body + "_" + k for k in POSE)
        u.extend(body + "_" + k for k in _SPEED_FIELDS)
    for joint in system.order:
        q.extend(joint.name + "_" + k for k in joint.qkeys)
        u.extend(joint.name + "_" + k for k in joint.ukeys)
    gap_max = speed_max = 0.
    for y in np.column_stack([values[k] for k in q + u]):
        speeds = y[system.state.split:]
        gap, jac, _ = system._constraints(system.motions(y), speeds)
        gap_max = max(gap_max, float(abs(gap).max()))
        speed_max = max(speed_max, float(abs(jac @ speeds).max()))
    return dict(rank=int(system.rank), projection_rank=int(system.projection_rank),
                max_abs_gap=gap_max, max_abs_Ju=speed_max)


def compare(system, values, baseline):
    """Check all samples and report separate absolute errors in physical units."""
    with np.load(baseline, allow_pickle=False) as data:
        if set(data) != set(values):
            raise ValueError("Result channel names changed")
        np.testing.assert_array_equal(values["time"], data["time"])
        peaks, final, scaled = {}, {}, {}
        for key, series in values.items():
            reference = data[key]
            if not np.isfinite(reference).all():
                raise ValueError(f"Nonfinite reference in {key}")
            difference = abs(series - reference)
            peaks[key] = float(difference.max())
            final[key] = float(difference[-1])
            scaled[key] = peaks[key] / max(1., float(abs(reference).max()))
        worst = max(scaled, key=scaled.get)
        summary = dict(max_scaled_error=scaled[worst], worst_channel=worst)
        # All body origins in world coordinates, along with the 1D interface
        # reactions. The four-bar has no driven joint.
        groups = {"position_m": [body["name"] + "_" + k for frame in system.frames.values()
                                 for body in frame.bodies for k in "xyz"]}
        for joint in system.order:
            if joint.interface:
                field, unit = ("f", "force_N") if joint.kind == "Prismatic" else (
                    "tau", "torque_Nm")
                groups.setdefault(unit, []).append(joint.name + "_" + field)
        for label, keys in groups.items():
            summary["max_abs_" + label] = max(peaks[k] for k in keys)
            summary["final_abs_" + label] = max(final[k] for k in keys)
        return summary


def measure(output, name, runs, fresh, steps):
    diagram = _load_example(name)
    diagram["settings"]["simulation_mode"] = "cpp"
    ProjectStore(output).create("", name, diagram)
    folder = output / name
    methods = ("numpy", "fresh", "native") if fresh else ("numpy", "native")
    wall = {m: [] for m in methods}
    cpu = {m: [] for m in methods}
    counts = {}
    for i in range(runs):
        # Rotate three methods or alternate two so each gets the first slot.
        offset = i % len(methods)
        order = methods[-offset:] + methods[:-offset]
        for method in order:
            # Rebuild the old projection as well. Full-row-rank loops no
            # longer emit a dense projection kernel in the new extension.
            if method == "numpy":
                with patch.object(cpp, "_constraint_svd", return_value=None):
                    sim = runner._load_simulator(folder)
            else:
                sim = runner._load_simulator(folder)
            system = sim._mechanism
            solvers = {k: v for k, v in (
                ("J", system._svd_j), ("G", system._svd_g)) if v is not None}
            if method != "numpy" and ("J" not in solvers or (system.driven and "G" not in solvers)):
                raise RuntimeError("Missing native SVD")
            if method == "fresh":
                system._svd_j = partial(system._svd_j, reuse=False)
                if system._svd_g is not None:
                    system._svd_g = partial(system._svd_g, reuse=False)
            if steps is not None:
                sim.end_time = min(sim.end_time, steps * sim.time_step)
                sim._set_grid()
            before = {k: counters(v) for k, v in solvers.items()}
            t, c = perf_counter(), process_time()
            result = runner.record(sim)
            wall[method].append(perf_counter() - t)
            cpu[method].append(process_time() - c)
            print(name, method, i + 1, wall[method][-1], flush=True)
            if not all(np.isfinite(x).all() for x in result.variables.values()):
                raise ValueError("Nonfinite simulation output")
            if not i:
                np.savez(folder / f"{method}.npz",
                         time=result.time, **result.variables)
                if method != "numpy":
                    counts[method] = {
                        k: {field: v - before[k][field]
                            for field, v in counters(plan).items()}
                        for k, plan in solvers.items()
                    }
            del result, sim

    med = {key: median(v) for key, v in wall.items()}
    stats = dict(name=name, record_s=wall, cpu_s=cpu, median_s=med, counts=counts,
                 python=sys.version.split()[0], numpy_version=np.__version__)
    for method in methods:
        with np.load(folder / f"{method}.npz", allow_pickle=False) as data:
            values = dict(data)
        stats[method] = residuals(system, values)
        if method != "numpy":
            stats[method].update(compare(system, values, folder / "numpy.npz"))
            stats[method]["saved_percent"] = 100 * \
                (1 - med[method] / med["numpy"])
    stats.update(samples=len(values["time"]), variables=len(values) - 1)
    (folder / "summary.json").write_text(json.dumps(stats, indent=2) + "\n")
    print(json.dumps(stats), flush=True)


def counters(solver):
    return {k: getattr(solver, k) for k in ("calls", "reused", "fallbacks")}


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path)
    parser.add_argument("--examples", nargs="+",
                        choices=EXAMPLES, default=EXAMPLES)
    parser.add_argument("--fresh", action="store_true",
                        help="Also force decomposition at every call")
    parser.add_argument("--steps", type=int,
                        help="Limit the simulation to this many steps")
    parser.add_argument("--runs", type=int, default=2, help="Runs per method")
    args = parser.parse_args()
    if args.runs < 1 or (args.steps is not None and args.steps < 1):
        parser.error("Step and run counts must be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    for name in args.examples:
        measure(args.output.resolve(), name, args.runs, args.fresh, args.steps)


if __name__ == "__main__":
    main()
