"""Check the partition used by both Python workflows."""

from collections import Counter
from types import SimpleNamespace

from tests.ci_groups import assign_files, group_modules


def test_longest_files_are_distributed_across_jobs_and_workers():
    durations = {str(i): i for i in range(1, 25)}
    plan = assign_files(durations, 6)
    assert plan == assign_files(dict(reversed(durations.items())), 6)
    assert {plan[str(i)][0] for i in range(19, 25)} == set(range(1, 7))
    seconds = Counter()
    for path, worker in plan.items():
        seconds[worker] += durations[path]
    assert len(seconds) == 12
    assert set(seconds.values()) == {25}


def test_collection_keeps_modules_intact_and_includes_new_tests():
    times = {"a.py::first": 6, "a.py::second": 6, "b.py::only": 9}
    ids = ["a.py::first", "a.py::second", "b.py::only", "new.py::case[1]"]
    items = [SimpleNamespace(nodeid=nodeid) for nodeid in ids]
    assert list(group_modules(items, times, 2)) == [
        (1, 0, items[:2]), (2, 0, items[2:3]), (2, 1, items[3:]),
    ]
