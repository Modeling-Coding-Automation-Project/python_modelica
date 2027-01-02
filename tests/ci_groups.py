"""Opt-in pytest plugin for the two workers in each Python CI job."""

from collections import defaultdict
import json
from pathlib import Path
import warnings

import pytest


def pytest_addoption(parser):
    parser.addoption("--ci-group", metavar="INDEX/TOTAL",
                     help="Select a 1-based Python CI job, e.g. 1/6")


def assign_files(durations, jobs):
    """Place the longest modules first, keeping shared fixtures on one worker."""
    loads = [[0.0, 0.0] for _ in range(jobs)]
    assignments = {}
    for path in sorted(durations, key=lambda path: (-durations[path], path)):
        job = min(range(jobs), key=lambda i: sum(loads[i]))
        worker = min(range(2), key=loads[job].__getitem__)
        loads[job][worker] += durations[path]
        assignments[path] = (job + 1, worker)
    return assignments


def group_modules(items, seconds, jobs):
    modules = defaultdict(list)
    for item in items:
        modules[item.nodeid.split("::", 1)[0]].append(item)

    # For unrecorded tests, use the measured mean of tests below 0.5 s.
    estimates = {path: sum(seconds.get(item.nodeid, 0.05) for item in tests)
                 for path, tests in modules.items()}
    for path, (job, worker) in assign_files(estimates, jobs).items():
        yield job, worker, modules[path]


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    group = config.getoption("ci_group")
    if group is None:
        return
    try:
        index, jobs = map(int, group.split("/"))
        if not 1 <= index <= jobs:
            raise ValueError
    except ValueError:
        raise pytest.UsageError(
            "--ci-group must be INDEX/TOTAL with 1 <= INDEX <= TOTAL") from None

    timing_file = Path(config.getoption("durations_path"))
    if timing_file.is_file():
        seconds = json.loads(timing_file.read_text(encoding="utf-8"))
    else:
        warnings.warn(f"Missing {timing_file}. Balancing by test count.")
        seconds = {}

    selected, deselected = [], []
    for job, worker, tests in group_modules(items, seconds, jobs):
        if job == index:
            for item in tests:
                item.add_marker(pytest.mark.xdist_group(str(worker)))
            selected.extend(tests)
        else:
            deselected.extend(tests)
    config.hook.pytest_deselected(items=deselected)
    items[:] = selected
