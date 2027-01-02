"""Rigid-body dynamics on a spanning forest with loop constraints and contacts."""

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from math import copysign

import numpy as np

from ..blocks.gas import FRAME_INPUTS
from ..blocks.tire import SPATIAL as SPATIAL_TIRES
from ..blocks.multibody import POSE, QUATERNION, VARIABLES, Quaternion, quaternion
from ..i18n import tr
from .contact import contact_pairs, evaluate_contacts, pack_contacts, step_limit
from .flexible_beam import expand_beams, initialize_beams
from .joints import ANGULAR, FIELDS, Joint
from .kinematics import _FrameMotions, frame_data, joint_tree
from .multibody_sensor import record_sensors
from .settings import ADAPTIVE_SOLVERS, SimulationSettings
from .simulator import INTEGRATORS, AdaptiveIntegrator
from .spatial import NUMBA_ENABLED, Motion, Relative, _axis_angle, _product, _rotation, _skew, _unit
from .static_friction import NativeFriction, StaticFriction
from .tire import pack_tires, tire_contacts
from .wing import wing_force

_SPEED_FIELDS = ("vx", "vy", "vz", *ANGULAR)


@dataclass
class _WingLoads:
    """Held commands and external wrenches for the current integration interval."""
    world: dict
    inputs: dict


@dataclass
class _MotionSample:
    """Spatial equations and matching outputs for one accepted sample."""
    key: tuple
    poses: dict
    beams: dict = field(default_factory=dict)
    tires: dict = field(default_factory=dict)
    contacts: dict = field(default_factory=dict)
    points: list = field(default_factory=list)
    equations: tuple = ()

    def add_point(self, *point):
        self.points.append(point)


@dataclass
class _Frame:
    node: int
    bodies: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    wings: list = field(default_factory=list)
    tires: list = field(default_factory=list)
    # world position and quaternion
    fixed: tuple[np.ndarray, np.ndarray] | None = None

    def anchor(self):
        # A shared body defines the entire fixed frame. Without one, Fixed
        # supplies a world-aligned attachment for a joint or contact surface.
        if self.bodies:
            body = self.bodies[0]
            initial = body["initial"]
            position = np.array([initial[k] for k in POSE[:3]], dtype=float)
            rotation = np.array(quaternion(initial, body["name"]))
        else:
            position = np.zeros(3)
            rotation = np.array([1., 0., 0., 0.])
        self.fixed = position, rotation

    def load(self, inputs, sources=None):
        """Sources act at the frame origin, not the center of mass."""
        force, torque = np.zeros(3), np.zeros(3)
        for part in (self.sources if sources is None else sources):
            is_force = part["type"] == "WorldForce"
            vector = force if is_force else torque
            for i, key in enumerate("xyz"):
                component = ("f" if is_force else "t") + key
                vector[i] += inputs.get(part["name"] + "_" +
                                        component, part["parameters"][component])
        return force, torque


def _topology(parts, degree):
    frames, joints, anchors = {}, [], set()
    for part in parts:
        kind, pins = part["type"], part["pins"]
        if kind == "ContactForce":
            continue
        node = pins["frame_a" if kind == "Body" else "frame_b"]
        frame = frames.setdefault(node, _Frame(node))
        if kind == "Body":
            frame.bodies.append(part)
        elif kind == "Fixed":
            if node in anchors:
                raise ValueError(
                    tr("server.multibodyParents", name=part["name"]))
            anchors.add(node)
        elif kind == "FixedWingForce":
            frame.wings.append(part)
        elif kind in SPATIAL_TIRES:
            frame.tires.append(part)
        elif kind in FIELDS:
            if kind in FRAME_INPUTS:
                # An open mounting frame must not fix a free body to world.
                frames.setdefault(pins["frame_a"], _Frame(pins["frame_a"]))
            joints.append(Joint(part))
        else:
            frame.sources.append(part)

    # Resolve anchors only after collecting every body, in either block order.
    for node in anchors:
        frames[node].anchor()

    children = {j.b for j in joints}
    parents = {j.a for j in joints}
    has_body = any(f.bodies for f in frames.values())
    for joint in joints:
        a, b = joint.a, joint.b
        if a not in frames:
            # A shared frame_a (including one carrying a contact or force)
            # can be a moving, massless intermediate frame.
            frames[a] = _Frame(a)
            if degree[a] == 1:
                frames[a].anchor()
        # A propeller drive may run unloaded, with only the 1D shaft attached.
        if joint.interface == "PropellerForce" and not joint.diameter:
            continue
        if degree[b] == 1 and joint.ukeys:
            raise ValueError(tr("server.multibodyInertia", name=joint.name))
        if not has_body and b not in parents and joint.ukeys:
            raise ValueError(tr("server.multibodyParents", name=joint.name))
    for node, frame in frames.items():
        if node not in children and node not in parents and frame.fixed is None and not frame.bodies:
            source = (frame.sources or frame.wings or frame.tires)[0]
            raise ValueError(tr("server.multibodySource", name=source["name"]))
    return frames, joints


def _forest(frames, joints):
    """Keep rigid transforms in the tree when possible. All anchors share world."""
    links = defaultdict(list)
    roots, cuts = [], []
    parents = {node: node for node in frames}

    def find(node):
        while parents[node] != node:
            parents[node] = parents[parents[node]]
            node = parents[node]
        return node

    for node, frame in frames.items():
        if frame.fixed is not None:
            roots.append(node)
            parents[node] = roots[0]
    # Prefer driven axes to passive joints when choosing the coordinates of a loop.
    for joint in sorted(joints, key=lambda j: (not j.interface, len(j.ukeys))):
        a, b = find(joint.a), find(joint.b)
        if a == b:
            cuts.append(joint)
            continue
        parents[b] = a
        links[joint.a].append(joint)
        links[joint.b].append(joint)

    # Free mechanisms retain the authored initial pose of the original base.
    # Floating loops may have no directed root, so choose a body in that case.
    children = {j.b for j in joints}
    groups = {find(node) for node in roots}
    for node in sorted(frames, key=lambda n: n in children):
        if frames[node].bodies and find(node) not in groups:
            roots.append(node)
            groups.add(find(node))
    if any(find(node) not in groups for node in frames):
        raise ValueError(tr("server.multibodyLoop"))

    order, seen = [], set(roots)
    queue = deque(roots)
    while queue:
        node = queue.popleft()
        for joint in links[node]:
            child = joint.a if node == joint.b else joint.b
            if child in seen:
                continue
            joint.reverse = node == joint.b
            joint.parent, joint.child = node, child
            order.append(joint)
            queue.append(child)
            seen.add(child)
    return roots, order, cuts


class _State:
    """Track coordinate and speed slices, including 4-to-3 quaternion mappings."""

    def __init__(self, frames, roots, order, tires):
        positions, speeds = [], []
        self.quaternions = []
        self.scalars = []
        self.bases = {}

        def append(name, initial, keys, rates):
            j, k = len(positions), len(speeds)
            positions.extend(initial[key] for key in keys)
            speeds.extend(initial[key] for key in rates)
            n = len(rates)
            if keys[-4:] == QUATERNION:
                n -= 3
                self.quaternions.append(
                    (slice(j + n, j + n + 4), slice(k + n, k + n + 3), name))
            if n:
                self.scalars.append((slice(j, j + n), slice(k, k + n)))
            return slice(j, len(positions)), slice(k, len(speeds))

        for node in roots:
            if frames[node].fixed is None:
                body = frames[node].bodies[0]
                self.bases[node] = append(
                    body["name"], body["initial"], POSE, _SPEED_FIELDS)
        for joint in order:
            joint.coordinates, joint.speeds = append(
                joint.name, joint.initial, joint.qkeys, joint.ukeys)
        for tire in tires:
            tire.add_states(positions)
        self.split = len(positions)
        self.y = np.array(positions + speeds, dtype=float)
        self.normalize(self.y)

    def normalize(self, y):
        for q, _, name in self.quaternions:
            y[q] = _unit(y[q], name)

    def derivative(self, y, u):
        result = np.empty_like(y)
        for q, v in self.scalars:
            result[q] = u[v]
        for q, v, _ in self.quaternions:
            result[q] = 0.5 * _product((0, *u[v]), y[q])
        return result

    def displace(self, y, delta):
        for q, v in self.scalars:
            y[q] += delta[v]
        for q, v, _ in self.quaternions:
            angle = np.linalg.norm(delta[v])
            if angle:
                y[q] = _product(_axis_angle(delta[v] / angle, angle), y[q])
        self.normalize(y)


class MultibodySystem:
    """All connected bodies and contact pairs share the same integration stages."""

    cpp = None
    _tire_batch = None
    _fixed_step = _fixed_integrator = None
    _svd_j = _svd_g = _raw_basis = None

    def __init__(self, parts, gravity, coefficients=None, *, preview=False):
        self.gravity = np.array([0., 0., -gravity])
        # Sensor ports have already been contracted. They must not affect
        # which frames are free, anchored, or used as coordinates of a loop.
        self.sensors = [
            part for part in parts if part["type"] == "MultiBodySensor"]
        if self.sensors:
            parts = [part for part in parts if part["type"]
                     != "MultiBodySensor"]
        degree = Counter(
            node for part in parts for node in part["pins"].values())
        rigid, self.beams = expand_beams(parts)
        self.frames, joints = _topology(rigid, degree)
        self.wings = [part for part in parts if part["type"]
                      == "FixedWingForce"]
        self.tires = [] if preview else tire_contacts(parts, degree)
        self.gas_mounts = [
            part for part in parts if part["type"] in FRAME_INPUTS]
        self.jet_axes = {p["name"]: _unit(np.array([p["parameters"]["n" + k] for k in "xyz"]), p["name"])
                         for p in self.gas_mounts if p["type"] == "JetForce"}
        self.intake_winds = {p["name"]: np.array([p["parameters"]["wind" + k] for k in "XYZ"])
                             for p in self.gas_mounts if p["type"] == "IntakeDrag"}
        self.gas_inputs = np.zeros(len(self.gas_mounts))
        self.gas_forces = {p["name"]: np.zeros(3) for p in self.gas_mounts}
        self.last_inputs = {}
        # Preview needs the frame poses even while a contact pin is unwired.
        self.contacts = [] if preview else contact_pairs(
            parts, beams=self.beams)
        self.static_friction = any(
            contact.stick_speed for contact in self.contacts)
        self.friction_step = SimulationSettings.time_step
        self.roots, self.order, self.cuts = _forest(self.frames, joints)
        self.loaded_joints = [
            joint for joint in self.order if joint.has_spring_damper]
        self.propellers = [
            joint for joint in self.order if joint.interface == "PropellerForce"]
        self.state = _State(self.frames, self.roots, self.order, self.tires)
        self.n = len(self.state.y) - self.state.split
        self.identity = np.eye(self.n)
        self._tree_motions = (joint_tree(self.frames, self.roots, self.order, self.state.bases, self.identity)
                              if NUMBA_ENABLED else None)
        self.zero = np.zeros((3, self.n))
        if coefficients is None:
            from .spatial_symbolic import numerical
            coefficients = numerical(rigid)
        if self.beams:
            initialize_beams(self)
        if self.sensors:
            self.sensor_coefficients = coefficients
            self.sensor_pins = {part["name"]: part["pins"] for part in rigid}
            self.sensor_pins.update((p["name"], p["pins"])
                                    for p in parts if p["type"] == "FlexibleBeam")
            self.sensor_anchors = {part["name"]: part["pins"]["frame_b"]
                                   for part in parts if part["type"] == "Fixed"}
        # A rigid transform inherits its parent's mobility. World-fixed frames
        # have zero velocity Jacobians but still supply poses for contacts and output.
        moving = set(self.state.bases)
        for joint in self.order:
            if joint.ukeys or joint.parent in moving:
                moving.add(joint.child)
        self.inertias = {node: [coefficients[b["name"]] for b in frame.bodies]
                         for node, frame in self.frames.items() if frame.bodies and node in moving}
        for joint in self.cuts:
            joint.constraint, joint.target = coefficients[joint.name]
            joint.previous = np.array([joint.initial[key]
                                      for key in joint.qkeys])
        if self.cuts:
            self.loop_names = ", ".join(j.name for j in self.cuts)
            self.driven = [j.speeds.start for j in self.order if j.interface]
            self.rank = None
            self._project(self.state.y)
            self._observe_cuts(self.state.y, 0.)
        # Keep the initial state for divergence diagnostics. Evaluating it
        # here would build a Python BVH before the native module is bound.
        if self.contacts:
            self._contact_start = self.state.y.copy()

    @property
    def contact_surfaces(self):
        return {shape.surface for contact in self.contacts for a, b, _ in contact.pairs
                for shape in (a, b) if shape.surface is not None}

    def bind_cpp(self, module):
        """Prepare each mechanism once, after assembly and native library loading."""
        for surface in self.contact_surfaces:
            surface.bind(module)
        # JointTree emits its rows in traversal order, including massless frames
        # and fixed hubs that can still report a tire load.
        nodes = [*self.roots, *(joint.child for joint in self.order)]
        self._frame_rows = rows = {node: i for i, node in enumerate(nodes)}
        if self.tires:
            self._tire_batch = pack_tires(
                self.tires, self.frames, rows, self.state.split, module)
        if not self.n:
            return  # Static frames still report gaps and contact loads.
        self.cpp = module
        self._tree_motions = joint_tree(self.frames, self.roots, self.order, self.state.bases,
                                        self.identity, cpp=module, split=self.state.split)
        for beam in self.beams:
            beam.bind_cpp(module, rows)
        bodies = []
        for node, coefficients in self.inertias.items():
            for body, (inertia, _) in zip(self.frames[node].bodies, coefficients, strict=True):
                p = body["parameters"]
                center = tuple(p["r_CM_" + axis] for axis in "xyz")
                tensor = tuple(p["I_" + key]
                               for key in ("11", "22", "33", "21", "31", "32"))
                bodies.append((rows[node], inertia, center, tensor))
        springs = [(j.coordinates.start, j.speeds.start, j.kind == "Spherical", j.stiffness, j.damping)
                   for j in self.loaded_joints]
        propellers = [(rows[j.a], rows[j.b], j.speeds.start, j.n, j.thrust_gain, j.drag_gain)
                      for j in self.propellers]
        module.assembly = module.prepare_assembly(
            self.n, self.state.split, len(nodes), bodies, springs, propellers)
        if self.cuts:
            cuts = []
            self._svd_j = getattr(module, "svd_j", None)
            self._svd_g = getattr(module, "svd_g", None)
            if self._svd_j is not None and self.rank == sum(len(j.constraint) for j in self.cuts):
                self._raw_basis = np.eye(self.rank)
            self._cut_loads = []
            for i, joint in enumerate(self.cuts):
                dampers = []
                if joint.has_spring_damper:
                    # Springs need the accepted winding, and a universal joint's
                    # axes depend on its pose. Keep their existing recovery law.
                    if joint.stiffness.any() or joint.kind == "Universal":
                        self._cut_loads.append(i)
                    else:
                        zero = (0., 0., 0.)
                        rotations = np.eye(
                            3) if joint.kind == "Spherical" else joint.axes
                        axes = [(axis, zero) for axis in joint.slides] + \
                            [(zero, axis) for axis in rotations]
                        dampers = [(*pair, d) for pair, d in zip(axes,
                                                                 joint.damping, strict=True) if d]
                cuts.append((rows[joint.a], rows[joint.b],
                            joint.constraint, joint.target, dampers))
            module.constraints = module.prepare_constraints(
                self.n, len(nodes), cuts)
        if self.contacts:
            module.contact_batch = pack_contacts(self.contacts, module)

    def bind_fixed(self, coupling):
        """Bind a workspace to this simulator, never to the shared binary."""
        from .interfaces import SampledMotion

        sampled = isinstance(coupling, SampledMotion)
        direct = coupling is not None and not sampled
        if coupling is None or coupling.separate:
            self._fixed_integrator = self.cpp.FixedIntegrator(
                len(self.state.y))
        if (self._tree_motions is None or (self.gas_mounts and not direct)
                or (self.contacts and self.cpp.contact_batch is None)
                or (self.tires and self._tire_batch is None)
                or (sampled and (not coupling.separate or self.cuts))):
            return
        rows = self._frame_rows
        self._load_nodes = tuple(
            node for node, frame in self.frames.items() if frame.sources)
        self._wrenches = np.empty((len(self._load_nodes), 6))
        size = self.n + (len(coupling.rows) if sampled else 0) + \
            (self.rank if self.cuts else 0)
        factory = (self.cpp.fixed_coupled if direct and coupling.names
                   else getattr(self.cpp, f"fixed_motion_{size}"))
        tree, positions, rotations = self._tree_motions.native
        plan = self.cpp.MotionStep(tree, self.cpp.assembly, factory(), positions, rotations, self.gravity,
                                   [rows[node] for node in self._load_nodes], coupling.u if direct else [])
        nodes, _, contacts = self.cpp.contact_batch if self.contacts else (
            (), (), None)
        plan.bind([beam._native for beam in self.beams],
                  self._tire_batch, contacts, [rows[node] for node in nodes])
        self._incidence = np.empty(len(self.wings))
        if self.wings or self.gas_mounts:
            coefficients = ("rho", "S", "CL0", "CLalpha", "CLmax", "CD0", "k")
            wings = []
            for part in self.wings:
                p = part["parameters"]
                wings.append((rows[part["pins"]["frame_b"]], [p["wind" + k] for k in "XYZ"],
                              [p[k] for k in coefficients]))
            directions = self.jet_axes | self.intake_winds
            gas = [(rows[p["pins"]["frame_b"]], p["type"] == "IntakeDrag", directions[p["name"]])
                   for p in self.gas_mounts]
            plan.air(wings, gas)
        self._fixed_step = plan
        if sampled:
            coupling.bind_cpp(self.cpp)
        if direct or self.cuts:
            self._dy = np.empty_like(self.state.y)
            self._transfer = np.empty(len(coupling.names) if direct else 0)
            self._empty_table = np.empty((0, 3))

    def _set_loads(self, loads):
        if self._load_nodes or self.wings:
            if self.wings:
                for i, wing in enumerate(self.wings):
                    self._incidence[i] = loads.inputs.get(
                        wing["name"] + "_incidence", wing["parameters"]["incidence"])
                loads = loads.world
            for row, node in zip(self._wrenches, self._load_nodes, strict=True):
                row[:3], row[3:] = loads[node]
            self._fixed_step.set_loads(self._wrenches, self._incidence)

    def _loop_rows(self, data, u, rhs, dt):
        if self._cut_loads:
            poses = _FrameMotions(self._frame_rows, data, self.n)
            _, jac, bias = self._constraints(poses, u, rhs=rhs[:self.n], dt=dt)
        else:
            _, jac, bias = self.cpp.constraints(data, u, rhs[:self.n])
        return self._project_rows(self._independent(jac), jac, bias)

    def _fixed_rates(self, y, dt, table):
        try:
            return self._fixed_step.rates(y, dt, self.friction_step, table, self.gas_inputs,
                                          self._dy, self._transfer, self._loop_rows if self.cuts else None)
        except np.linalg.LinAlgError as exc:
            if len(table):
                raise
            raise ValueError(tr("server.multibodySingular")) from exc

    def motions(self, y):
        if self._tree_motions is not None:
            return self._tree_motions(y)
        u = y[self.state.split:]
        poses = {}
        for node in self.roots:
            if node in self.state.bases:
                coords, speeds = self.state.bases[node]
                q = y[coords]
                quat = _unit(q[3:], self.frames[node].bodies[0]["name"])
                basis = self.identity[speeds]
                root = Motion(q[:3], quat, basis[:3], basis[3:],
                              u[speeds][3:], np.zeros(3), np.zeros(3))
            else:
                position, rotation = self.frames[node].fixed
                root = Motion(position, rotation, self.zero,
                              self.zero, np.zeros(3), np.zeros(3), np.zeros(3))
            poses[node] = root
        for joint in self.order:
            poses[joint.child] = joint.follow(poses[joint.parent], y, u)
        return poses

    def _mass(self, poses, loads=None, y=None):
        if self.cpp is not None:
            rows = self._frame_rows
            applied = [(rows[node], *pair)
                       for node, pair in loads.items()] if loads else ()
            return self.cpp.assembly(frame_data(poses, rows, self.n), self.gravity, applied, y)
        mass, rhs = np.zeros((self.n, self.n)), np.zeros(self.n)
        for node, bodies in self.inertias.items():
            poses[node].add_inertia(mass, rhs, bodies, self.gravity)
        if y is None:  # Velocity projection needs only the body contributions.
            return mass, rhs
        u = y[self.state.split:]
        for node, (force, torque) in loads.items():
            motion = poses[node]
            rhs += motion.linear.T @ force + motion.angular.T @ torque
        for joint in self.loaded_joints:
            rhs[joint.speeds] += joint.effort(
                y[joint.coordinates], u[joint.speeds])
        for joint in self.propellers:
            # Apply the external wrench at the moving hub. Its spatial Jacobian
            # includes the arm moment and reflects drag back to the motor shaft.
            hub = poses[joint.b]
            axis = _rotation(poses[joint.a].quaternion) @ joint.n
            speed = u[joint.speeds.start]
            thrust, drag = joint.propeller_load(speed)
            rhs += (hub.linear.T @ axis) * thrust - \
                (hub.angular.T @ axis) * copysign(drag, speed)
        return mass, rhs

    def _constraints(self, poses, u, *, rhs=None, dt=0.):
        if self.cpp is not None:
            result = self.cpp.constraints(frame_data(
                poses, self._frame_rows, self.n), u, rhs)
            if rhs is not None:
                for i in self._cut_loads:
                    joint = self.cuts[i]
                    relative = Relative.between(
                        poses[joint.a], poses[joint.b], u)
                    self._add_cut_load(joint, relative, u, dt, rhs)
            return result
        # Radau can pass a strided column. Share one contiguous vector across
        # all cut joints and reuse the same compiled matrix products.
        if NUMBA_ENABLED:
            u = np.ascontiguousarray(u)
        residuals, matrices, biases = [], [], []
        for joint in self.cuts:
            relative = Relative.between(poses[joint.a], poses[joint.b], u)
            if rhs is not None and joint.has_spring_damper:
                self._add_cut_load(joint, relative, u, dt, rhs)
            values, jac, bias = relative.coordinates(u)
            residuals.append(joint.constraint @ values - joint.target)
            matrices.append(joint.constraint @ jac)
            biases.append(joint.constraint @ bias)
        return np.concatenate(residuals), np.vstack(matrices), np.concatenate(biases)

    @staticmethod
    def _add_cut_load(joint, relative, u, dt, rhs):
        # Virtual work maps a cut joint's effort back to the tree.
        q, mapping = joint.cut_motion(relative, dt)
        rhs += mapping.T @ joint.effort(q, mapping @ u)

    def _independent(self, jac, *, assembled=False):
        # A planar 4R loop in space has three redundant reactions. Work in
        # the independent row space and verify ALL position residuals separately.
        if self._svd_j is not None:
            basis = self._svd_j(jac, assembled)
            if basis is not None:
                return self._raw_basis if basis is True else basis
        left, singular, _ = np.linalg.svd(jac, full_matrices=False)
        rank = np.count_nonzero(
            singular > 1e-10 * max(1., singular.max(initial=0)))
        if self.rank is not None:
            if rank < self.rank or (assembled and rank != self.rank):
                raise ValueError(
                    tr("server.loopSingular", names=self.loop_names))
            # A trial stage may lie slightly off the constraint manifold.
            rank = self.rank
        return left[:, :rank].T

    def _check_initial_rank(self, y, jac, basis):
        """At a regular pose all tangent velocities admit a compatible acceleration.

        At a dead center (e.g. a straight four-bar) extra instantaneous motions
        can pass the velocity test while violating a dependent acceleration row.
        """
        rank = len(basis)
        if rank >= min(jac.shape):
            return
        tangent = np.linalg.svd(jac, full_matrices=True)[2][rank:]
        trial = y.copy()
        for velocity in tangent:
            trial[self.state.split:] = velocity
            _, _, bias = self._constraints(self.motions(trial), velocity)
            residual = bias - basis.T @ (basis @ bias)
            if np.linalg.norm(residual) > 1e-8 * (1 + np.linalg.norm(bias)):
                raise ValueError(
                    tr("server.loopSingular", names=self.loop_names))

    def _assemble_step(self, y, jac, gap, delta):
        """Damp the initial Newton update or bend an initially straight chain."""
        error = np.linalg.norm(gap)

        def improves(step):
            if self.driven:
                step = step.copy()
                step[self.driven] = 0.
            trial = y.copy()
            self.state.displace(trial, step)
            residual, _, _ = self._constraints(
                self.motions(trial), trial[self.state.split:])
            if np.linalg.norm(residual) < error:
                y[:] = trial
                return True
            return False

        # Limit a Newton update near a singular Jacobian so that a joint
        # does not jump through multiple turns during assembly.
        delta /= max(1., np.linalg.norm(delta))
        for _ in range(8):
            if np.linalg.norm(delta) < 1e-14:
                break
            if improves(delta):
                return True
            delta *= .5
        # The closure gap of a straight open chain can be orthogonal to all
        # first-order displacements. Try one joint at a time, then a bend
        # involving several axes while preserving first-order closure.
        for direction in self.identity:
            if improves(.25 * direction) or improves(-.25 * direction):
                return True
        rank = len(self._independent(jac))
        for direction in np.linalg.svd(jac, full_matrices=True)[2][rank:]:
            if improves(.25 * direction) or improves(-.25 * direction):
                return True
        return False

    def _project(self, y):
        """Assemble the initial configuration and remove drift at accepted states."""
        u = y[self.state.split:]
        for _ in range(24):
            poses = self.motions(y)
            gap, jac, _ = self._constraints(poses, u)
            if np.max(np.abs(gap)) < 1e-11:
                basis = self._independent(jac, assembled=True)
                for joint in self.cuts:
                    if joint.kind in ("Revolute", "Planar", "Cylindrical"):
                        a, b = (_rotation(poses[k].quaternion)
                                @ joint.n for k in (joint.a, joint.b))
                        if a @ b < 0:
                            raise ValueError(
                                tr("server.loopAssembly", names=self.loop_names))
                if self.rank is None:
                    self._check_initial_rank(y, jac, basis)
                    self.rank = len(basis)
                    # The diagonal of the orthogonal projector gives each
                    # disconnected component's rank without another SVD.
                    if self.driven and self.rank < len(jac):
                        self.initial_row_weights = np.einsum(
                            "ij,ij->j", basis, basis)
                if len(basis):
                    mass, _ = self._mass(poses)
                    rows, target = self._project_rows(basis, jac, jac @ u)
                    if self.driven:
                        # Project passive velocities only. The scalar network
                        # owns the driven velocity even at a command change.
                        rows = np.vstack((rows, self.identity[self.driven]))
                        target = np.concatenate(
                            (target, np.zeros(len(self.driven))))
                        independent = self._svd_g(
                            rows) if self._svd_g is not None else None
                        if independent is None:
                            left, singular, _ = np.linalg.svd(
                                rows, full_matrices=False)
                            independent = left[:, singular > 1e-10].T
                        if independent is not True:
                            rows, target = independent @ rows, independent @ target
                    self.projection_rank = len(rows)
                    u[:] += self._solve(mass, np.zeros_like(u), rows, target)
                    if self.driven and np.linalg.norm(jac @ u) > 1e-9 * (1 + np.linalg.norm(u)):
                        raise ValueError(
                            tr("server.loopAssembly", names=self.loop_names))
                return
            # The 1D positions must also survive the closure correction.
            jac[:, self.driven] = 0.
            delta = np.linalg.lstsq(jac, -gap, rcond=1e-10)[0]
            if self.rank is None:
                if not self._assemble_step(y, jac, gap, delta):
                    break
            else:
                self.state.displace(y, delta)
        raise ValueError(tr("server.loopAssembly", names=self.loop_names))

    def _project_rows(self, basis, jac, bias):
        if basis is self._raw_basis:
            return jac, -bias
        if self.cpp is not None and len(basis) and hasattr(self.cpp, "project"):
            rows, projected = self.cpp.project(basis, jac, bias)
            return rows, -projected
        return basis @ jac, -basis @ bias

    def _solve(self, mass, rhs, jac=None, target=None, sticking=None, *, reactions=False):
        if jac is not None and len(jac):
            mass = np.block(
                [[mass, -jac.T], [jac, np.zeros((len(jac), len(jac)))]])
            rhs = np.concatenate((rhs, target))
        try:
            solve = getattr(
                self.cpp, f"motion_{len(mass)}", np.linalg.solve) if self.cpp else np.linalg.solve
            solution = sticking.solve(
                mass, rhs, solve) if sticking is not None else solve(mass, rhs)
            return solution if reactions else solution[:self.n]
        except np.linalg.LinAlgError as exc:
            raise ValueError(tr("server.multibodySingular")) from exc

    def loads(self, inputs):
        world = {node: f.load(inputs)
                 for node, f in self.frames.items() if f.sources}
        # Unlike prescribed world forces, air loads depend on each RK stage.
        return _WingLoads(world, inputs) if self.wings else world

    def sample_dynamics(self, inputs, dt, previous=None):
        """Share the accepted spatial state with the recorder and controller.

        A controller write can change the interface effort without changing any
        spatial loads. The coupled solve still runs with the new effort. Keep
        the snapshot local to the tick, separate from all integration stages.
        """
        y = self.state.y
        key = (y.tobytes(), inputs.copy(), self.gas_inputs.tobytes(), dt)
        # Static contact reactions also depend on the applied 1D efforts.
        if previous is not None and previous.key == key and not self.static_friction:
            return previous
        sample = _MotionSample(key, self.motions(y))
        sample.equations = self.dynamics(y, self.loads(inputs), dt, sample)
        return sample

    def _tire_loads(self, poses, y, rhs=None, rates=None, output=None):
        if self._tire_batch is not None:
            data = frame_data(poses, self._frame_rows, self.n)
            values = self._tire_batch(data, y, rates, rhs, output is not None)
            if output is not None:
                for tire, row in zip(self.tires, values, strict=True):
                    output[tire.name] = row[:3], row[3:6], row[6:]
            return
        u = y[self.state.split:]
        for tire in self.tires:
            result = tire.load(poses, u, y, rates)
            if output is not None:
                output[tire.name] = result
            if rhs is None:
                continue
            pose = poses[tire.hub]
            force, torque, _ = result
            rhs += pose.linear.T @ force + pose.angular.T @ torque
            if tire.ground is not None and self.frames[tire.ground].fixed is None:
                road = poses[tire.ground]
                moment = torque + _skew(pose.position - road.position) @ force
                rhs -= road.linear.T @ force + road.angular.T @ moment

    def dynamics(self, y, loads, dt=0., sample=None, *, rates=None):
        """Assemble M a = rhs and any independent loop acceleration constraints."""
        poses = self.motions(y) if sample is None else sample.poses
        u = y[self.state.split:]
        commands = None
        if isinstance(loads, _WingLoads):
            loads, commands = loads.world, loads.inputs
        mass, rhs = self._mass(poses, loads, y)
        for beam in self.beams:
            result = beam.evaluate(poses, u, rhs)
            if sample is not None:
                sample.beams[beam] = result
        if self.tires:
            self._tire_loads(poses, y, rhs, rates,
                             sample.tires if sample is not None else None)
        for wing in self.wings:
            pose = poses[wing["pins"]["frame_b"]]
            angle = commands.get(
                wing["name"] + "_incidence") if commands else None
            force = wing_force(wing["parameters"], pose, u, angle)[4:]
            # The point's velocity Jacobian includes the moment arm about the CG.
            rhs += pose.linear.T @ force
        if self.gas_mounts:
            # Use this stage's through-flow and point velocity, including
            # rotation about the body origin. Only captured air adds drag.
            forces = {}
            for part, value in zip(self.gas_mounts, self.gas_inputs, strict=True):
                name = part["name"]
                pose = poses[part["pins"]["frame_b"]]
                if part["type"] == "IntakeDrag":
                    force = -max(0., value) * (pose.linear @
                                               u - self.intake_winds[name])
                else:
                    force = value * (_rotation(pose.quaternion)
                                     @ self.jet_axes[name])
                rhs += pose.linear.T @ force
                forces[name] = force
            self.gas_forces = forces
        output = sample.contacts if sample is not None else None
        on_pair = sample.add_point if sample is not None and self.sensors else None
        sticking = None
        if self.static_friction and self.n:
            sticking = (NativeFriction(self, output, on_pair) if self.cpp is not None
                        else StaticFriction(self.friction_step, output, on_pair))
        evaluate_contacts(self.contacts, poses, u, rhs, output,
                          cpp=self.cpp, on_pair=on_pair, sticking=sticking)
        rows = target = None
        if self.cuts:
            _, jac, bias = self._constraints(poses, u, rhs=rhs, dt=dt)
            basis = self._independent(jac)
            if self.sensors:
                self.sensor_basis = basis
            rows, target = self._project_rows(basis, jac, bias)
        # Defer sticking until the interface solver has added reflected inertia,
        # prescribed speeds and drive forces to the same equations.
        if sticking is not None and sticking.active:
            return mass, rhs, rows, target, sticking
        return mass, rhs, rows, target

    def rates(self, y, loads, dt=0.):
        result = self.state.derivative(y, y[self.state.split:])
        result[self.state.split:] = self._solve(
            *self.dynamics(y, loads, dt, rates=result))
        return result

    def _observe_cuts(self, y, dt):
        # Advance the angle branch only when accepting a state. Plot sampling
        # must not change the number of turns of a cut revolute joint.
        poses = self.motions(y)
        u = y[self.state.split:]
        for joint in self.cuts:
            relative = Relative.between(poses[joint.a], poses[joint.b], u)
            joint.previous, mapping = joint.cut_motion(relative, dt)
            joint.velocity = mapping @ u

    def observations(self, simulator=None, *, names_only=False, sample=None):
        """Live block signals. Each orientation is a single immutable snapshot."""
        y = self.state.y
        u = y[self.state.split:]
        if (self.sensors or self.static_friction) and not names_only and sample is None:
            # Standalone sensors and sticking points need the actual frame loads.
            inputs = self.last_inputs if simulator is None else {
                k: getattr(simulator, k) for k in simulator._loads}
            sample = self.sample_dynamics(inputs, 0.)
            if not self.sensors and len(sample.equations) == 5:
                self._solve(*sample.equations)
        poses = self.motions(y) if sample is None else sample.poses
        output = {}

        def record(name, keys, values):
            if keys == QUATERNION:
                output[name + "_q"] = Quaternion(*map(float, values))
            else:
                for key, value in zip(keys, values, strict=True):
                    output[name + "_" + key] = float(value)

        for node, frame in self.frames.items():
            pose = poses[node]
            for body in frame.bodies:
                name = body["name"]
                if body.get("section"):
                    record(name, POSE, (*pose.position, *pose.quaternion))
                else:
                    record(name, POSE[:3], pose.position)
                    record(name, QUATERNION, pose.quaternion)
                record(name, _SPEED_FIELDS, (*(pose.linear @ u), *pose.omega))
        for beam in self.beams:
            beam.observe(poses, u, record, names_only,
                         evaluated=None if sample is None else sample.beams[beam])
        for joint in self.order:
            if joint.interface:
                # The coupled 1D equations already record motion and effort.
                continue
            record(joint.name, joint.qkeys, y[joint.coordinates])
            record(joint.name, joint.ukeys, u[joint.speeds])
        for joint in self.cuts:
            record(joint.name, joint.qkeys, joint.previous)
            record(joint.name, joint.ukeys, joint.velocity)
        for joint in self.propellers:
            thrust, drag = joint.propeller_load(u[joint.speeds.start])
            record(joint.name, ("D", "T", "Q"), (joint.diameter, thrust, drag))
        for part in self.gas_mounts:
            name = part["name"]
            force = self.gas_forces[name]
            record(name, ("fx", "fy", "fz"), force)
            if part["type"] == "IntakeDrag":
                pose = poses[part["pins"]["frame_b"]]
                speed = np.linalg.norm(
                    pose.linear @ u - self.intake_winds[name])
                axial = -_rotation(pose.quaternion)[:, 0] @ force
                record(name, ("speed", "drag", "axialDrag"),
                       (speed, np.linalg.norm(force), axial))
        if names_only:
            # The native road index is bound after output names are registered.
            for tire in self.tires:
                keys = VARIABLES[tire.kind]
                record(tire.name, keys, (0.,) * len(keys))
        elif self.tires:
            values = sample.tires if sample is not None else {}
            if sample is None:
                self._tire_loads(poses, y, output=values)
            for tire in self.tires:
                record(tire.name, VARIABLES[tire.kind], values[tire.name][2])
        for wing in self.wings:
            name = wing["name"]
            pose = poses[wing["pins"]["frame_b"]]
            key = name + "_incidence"
            angle = self.last_inputs.get(
                key) if simulator is None else getattr(simulator, key)
            record(name, VARIABLES["FixedWingForce"], wing_force(
                wing["parameters"], pose, u, angle))
        if self.sensors:
            record_sensors(self, poses, u, simulator, record, sample)
        if names_only:
            for contact in self.contacts:
                record(
                    contact.name, VARIABLES["ContactForce"], (0.,) * len(VARIABLES["ContactForce"]))
        elif sample is not None:
            output.update(sample.contacts)
        else:
            evaluate_contacts(self.contacts, poses, u,
                              None, output, cpp=self.cpp)
        return output

    def sample(self, *, names_only=False):
        """Project observations onto the scalar columns used by result.npz."""
        columns = {}
        for key, value in self.observations(names_only=names_only).items():
            if isinstance(value, Quaternion):
                for axis, scalar in zip(Quaternion._fields, value):
                    columns[key + axis] = scalar
            else:
                columns[key] = value
        return columns

    def step(self, h, method, inputs, *, boundary=None):
        """Hold controller loads while updating reaction and contact forces at every stage."""
        if self.sensors or self.wings or self.static_friction:
            # Also used by standalone sample() calls.
            self.last_inputs = inputs.copy()
        if self.static_friction and h > 0:
            self.friction_step = h
        if not self.n:
            return
        try:
            self._advance(h, method, inputs, boundary)
        except FloatingPointError as error:
            # Initial overlap can be intentional (e.g. a preloaded spring).
            # Report it as diagnostic context only if integration breaks down.
            if not self.contacts:
                raise
            initial = {}
            y = self._contact_start
            evaluate_contacts(self.contacts, self.motions(
                y), y[self.state.split:], None, initial, cpp=self.cpp)
            name = min((c.name for c in self.contacts),
                       key=lambda key: initial[key + "_gap"])
            gap = initial[name + "_gap"]
            if gap >= 0:
                raise
            force = initial[name + "_fn"]
            message = tr("server.contactDiverged", name=name,
                         gap=f"{gap:.6g}", force=f"{force:.6g}")
            raise FloatingPointError(message) from error

    def _advance(self, h, method, inputs, boundary=None):
        if isinstance(method, str) and method in ADAPTIVE_SOLVERS:
            method = AdaptiveIntegrator(ADAPTIVE_SOLVERS[method], h,
                                        SimulationSettings.rtol, SimulationSettings.atol)
        loads = self.loads(inputs)
        integrate = method if callable(method) else INTEGRATORS[method]
        rates = self.rates if boundary is None else boundary.rates
        y = self.state.y
        if not callable(method) and self._fixed_integrator is not None:
            rk4 = method == "rk4"
            plan = self._fixed_step
            native = getattr(boundary, "native", None)
            if plan is not None and (boundary is None or native is not None) and h > 0:
                self._set_loads(loads)
                try:
                    if not self.cuts and plan.step(rk4, h, y, native):
                        return
                except np.linalg.LinAlgError as exc:
                    raise ValueError(tr("server.multibodySingular")) from exc
                if self.cuts:
                    def rates(stage, applied, dt):
                        if self._fixed_rates(stage, dt, self._empty_table):
                            return self._dy
                        return self.rates(stage, applied, dt)

            def integrate(rate, start, stage, stop):
                return self._fixed_integrator.integrate(rk4, rate, start, stage, stop)
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            t = 0.
            while t < h:
                end = h
                if self.contacts and callable(method):
                    limit = step_limit(self.contacts, self.motions(
                        y), y[self.state.split:], h - t)
                    end = min(t + limit, h)
                    if not end > t:
                        raise ValueError(tr("server.nonfiniteResult"))
                y = integrate(lambda dt, stage: rates(
                    stage, loads, dt), t, y, end)
                if not np.isfinite(y).all():
                    raise ValueError(tr("server.nonfiniteResult"))
                if boundary is not None:
                    boundary.prescribe(y, end)
                self.state.normalize(y)
                if self.cuts:
                    self._project(y)
                t = end
        if self.cuts:
            self._observe_cuts(y, h)
        self.state.y = y
