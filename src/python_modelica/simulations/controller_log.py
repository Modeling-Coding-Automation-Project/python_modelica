"""Numeric observation channels returned by a project's Controller.step."""

import math
from urllib.parse import unquote

import numpy as np

# A colon cannot occur in the path of a physical block.
PREFIX = "controller_log:"


def quantity(key):
    """Return the display name of a controller channel in an NPZ archive."""
    return unquote(key.removeprefix(PREFIX))


def valid_key(key):
    """Keep each channel in a single ZIP member, disjoint from .npy aliases."""
    if not key.startswith(PREFIX) or key.endswith(".npy") or "/" in key or "\\" in key:
        return False
    path = key[len(PREFIX):]
    return (all(path.split(".")) and path.isprintable() and len(key.encode("utf-8")) <= 65531
            and quantity(key).isprintable())


def _key(path):
    # Distinguish a literal dot from a nested dictionary and keep units such
    # as m/s readable in the viewer without creating paths in a ZIP archive.
    parts = [s.replace("%", "%25").replace(".", "%2E").replace("/", "%2F").replace("\\", "%5C")
             for s in path]
    key = PREFIX + ".".join(parts)
    return key[:-3] + "%6Epy" if key.endswith(".npy") else key


def _paths(log):
    # Follow shared sub-dictionaries, but ignore cycles in user data.
    pending = [(log, (), set())]
    while pending:
        group, path, ancestors = pending.pop()
        for name, value in group.items():
            if not isinstance(name, str) or not name or not name.isprintable():
                continue
            child = (*path, name)
            if isinstance(value, dict):
                if value is not group and id(value) not in ancestors:
                    pending.append((value, child, ancestors | {id(group)}))
            else:
                yield child


def _number(value):
    if type(value) not in (int, float) and not (isinstance(value, np.generic) and value.dtype.kind in "iuf"):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError, TypeError):
        return None
    return number if math.isfinite(number) else None


class ControllerLog:
    """Snapshot only complete, finite scalar channels, independently of writes."""

    def __init__(self):
        self._paths = None
        self.values = {}

    def update(self, log):
        # Discover the channel paths once, at time zero. Never invent values
        # for a missing tick or retain a reference to a mutable user dictionary.
        if self._paths is None:
            self._paths = {}
            if log:
                for path in _paths(log):
                    key = _key(path)
                    if valid_key(key):
                        self._paths[key] = path
        if not self._paths:
            return
        invalid = []
        for key, path in self._paths.items():
            value = log
            for part in path:
                if not isinstance(value, dict):
                    value = None
                    break
                value = value.get(part)
            number = _number(value)
            if number is None:
                invalid.append(key)
            else:
                self.values[key] = number
        for key in invalid:
            del self._paths[key]
            self.values.pop(key, None)
