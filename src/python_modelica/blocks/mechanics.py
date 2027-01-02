"""Choose independent 1D motions before rendering the standalone SymPy model."""

from collections import Counter, defaultdict
import math

from . import linear_drives, tire
from .electrical import AC_MOTOR_STATES, DRIVELINE_PINS, FLUID_FLANGES
from .multibody import INTERFACES


def plan_motions(parts):
    """Build a spanning tree from fixed and rigid joints, drives and compliant links.

    Each edge stores (position, speed) of one block, or zero for a rigid
    connection. A second path between two nodes is a measurement of the
    same motion, not an additional pair of independently integrated states.
    """
    parent = {}
    tree = defaultdict(list)
    origin = None

    def root(node):
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def connect(p, n, motion=None):
        a, b = root(p), root(n)
        if a == b:
            return False
        parent[a] = b
        tree[n].append((p, motion, 1))
        tree[p].append((n, motion, -1))
        return True

    edges = []
    terminals = Counter(
        node for part in parts for node in part["pins"].values())
    for part in parts:
        kind, pins = part["type"], part["pins"]
        domain = FLUID_FLANGES.get(kind, part["domain"])
        fields = ("s", "v", "f") if domain == "translational" else (
            "phi", "w", "tau")
        part["position"], part["speed"], part["effort"] = fields
        part["rigid"] = kind in ("Mass", "Inertia")
        if kind in DRIVELINE_PINS:
            # A rigid pressure plate has zero stroke. Its reaction is
            # determined by the connected translational network.
            if kind == "ForceActuatedFrictionClutch":
                connect(pins["P"], origin)
            # Fix an unused housing, thrust bearing or shifter at rest.
            case = {"CycloidalDrive": "R", "HarmonicDrive": "C",
                    "Synchronizer": "S", "GenericEngine": "B", "HelicalGear": "P"}.get(kind)
            if case and terminals[pins[case]] == 1:
                connect(pins[case], origin)
                part["implicit_reference"] = pins[case]
            for pin, node in pins.items():
                # Absolute coordinates for otherwise unreferenced shafts. A
                # gear inertia takes priority just after external Inertia.
                q, v = ("s", "v") if pin == linear_drives.LINEAR_PIN.get(
                    kind) else ("phi", "w")
                coordinate = dict(type=kind, name=part["name"], position=q + pin, speed=v + pin,
                                  initial={q + pin: 0., v + pin: 0.})
                priority = 1.5 if part["parameters"].get("J" + pin) else 5
                if kind in tire.ROTATIONAL and pin == "A" and part["parameters"]["J"]:
                    # External Inertia and prescribed motion take precedence.
                    priority = 1.5
                    coordinate["initial"]["wA"] = part["parameters"]["initialSpeed"]
                if kind == "GenericEngine" and pin == "F" and part["parameters"]["inertiaEnabled"]:
                    # A prescribed shaft speed still takes precedence over the cranking speed.
                    priority = .5
                    coordinate["initial"]["wF"] = part["parameters"]["initialSpeed"] * math.pi / 30
                edges.append((priority, node, origin, coordinate))
            continue
        if kind == "DCMotor" or kind in AC_MOTOR_STATES:
            # An unconnected mount is fixed, including behind a dangling routing port.
            shaft, support = (pins["flange"], pins["support"]) if kind == "DCMotor" else (
                pins["R"], pins["C"])
            if terminals[support] == 1:
                connect(support, origin)
                part["implicit_reference"] = support
            edges.append((1, shaft, support, part))
            continue
        p, n = pins["p"], pins.get("n")
        if kind in FLUID_FLANGES and terminals[n] == 1:
            connect(n, origin)
            part["implicit_reference"] = n
        if kind == "GasNozzle" and terminals[p] == 1:
            # An unused thrust output is supported at rest. With only n
            # connected, p is the fixed support for the opposite reaction.
            if terminals[n] == 1:
                connect(p, n)
                part["idle_shaft"] = True
            else:
                connect(p, origin)
                part["implicit_reference"] = p
        if kind == "PropellerForce":
            if terminals[n] == 1:
                connect(n, origin)
                part["implicit_reference"] = n
            if not part["diameter"] and terminals[p] == 1:
                # No rotor and no driving shaft: there is no independent
                # inertia or external torque to determine a relative motion.
                connect(p, n)
                part["idle_shaft"] = True
        if kind.endswith("Reference"):
            connect(p, origin)
        elif kind.endswith("FreeEnd"):
            root(p)
        else:
            if part["rigid"]:
                connect(p, n)
                n = origin  # A mass accelerates in the inertial frame.
            if kind.endswith("VelocitySource"):
                priority = 0  # Prescribed speeds override initial velocities.
            elif part["rigid"] or kind in INTERFACES or kind == "DoubleActingCylinder":
                priority = 1
            elif kind.endswith("Inerter"):
                priority = 2
            elif kind.endswith("Spring"):
                priority = 3
            else:
                priority = 4
            edges.append((priority, p, n, part))

    selected = []
    for _, p, n, part in sorted(edges, key=lambda edge: edge[0]):
        if connect(p, n, part):
            selected.append(part)

    # Choose one datum on each floating interface network. Its ground supplies
    # the reaction, just as an explicit reference on this node would.
    for part in parts:
        if part["type"] in INTERFACES and connect(part["pins"]["n"], origin):
            part["implicit_reference"] = part["pins"]["n"]

    # Emit each node after its predecessor. A floating assembly without a
    # reference or mass retains a free coordinate for the solver to diagnose.
    motions = []
    seen = set()
    for start in (origin, *parent):
        if start in seen:
            continue
        seen.add(start)
        if start is not origin:
            motions.append((start, None, None, 0))
        todo = [start]
        while todo:
            node = todo.pop()
            for child, motion, sign in tree[node]:
                if child not in seen:
                    seen.add(child)
                    motions.append((child, node, motion, sign))
                    todo.append(child)
    trains = [part for part in parts if part["type"] in DRIVELINE_PINS]
    if trains:
        from .gear_train import plan_gears

        plan_gears(trains, motions, selected)
    return motions
