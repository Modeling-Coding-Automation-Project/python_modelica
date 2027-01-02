"""Recover contact application points and moments from saved mechanism data."""

from collections import Counter
from dataclasses import dataclass
from functools import cache, cached_property
from typing import NamedTuple

import numpy as np

from .blocks.multibody import POSE
from .simulations.contact import _point_force, contact_pairs, contact_shapes
from .simulations.contact_geometry import contact_points
from .simulations.spatial import _rotation, _skew
from .simulations.tire import tire_contacts


class _Pose(NamedTuple):
    position: np.ndarray
    quaternion: np.ndarray


@dataclass
class _Track:
    name: str | None
    node: int
    position: np.ndarray
    quaternion: np.ndarray
    center: np.ndarray | None

    @cached_property
    def rotation(self):
        from scipy.spatial.transform import Rotation

        return Rotation.from_quat(self.quaternion, scalar_first=True)

    def load(self, point, force, origin, moment):
        """Keep origins body-local during playback, loads in world coordinates."""
        arm = origin - self.position - self.rotation.apply(self.center)
        torque = moment + np.cross(arm, force)
        # A central force or a symmetric patch can leave round-off after
        # cancellation. It must not become a visible logarithmic arrow.
        reach = np.linalg.norm(arm, axis=1) + \
            np.linalg.norm(point - origin, axis=1)
        scale = np.linalg.norm(moment, axis=1) + reach * \
            np.linalg.norm(force, axis=1)
        torque[np.linalg.norm(torque, axis=1) <= 1e-12 * scale] = 0.
        local = self.rotation.apply(point - self.position, inverse=True)
        return self.name, local, force, self.center, torque


def _patch(contact, pair, a, b, active, recorded, velocity):
    """Rebuild the pressure center and retain twisting friction at a patch."""
    first, second, sign = pair
    va, vb = velocity(a.name, len(recorded)), velocity(b.name, len(recorded))
    # Faster domains may record the very same multibody state many times.
    # Only repeat a contact search when a pose, velocity or load changes.
    held = np.ones(len(recorded) - 1, dtype=bool)
    for values in (a.position, a.quaternion, va, b.position, b.quaternion, vb, recorded):
        held &= np.all(values[1:] == values[:-1], axis=1)
    point, force, moment = (np.zeros_like(recorded) for _ in range(3))
    for i in active:
        if i and held[i - 1]:
            point[i], force[i], moment[i] = point[i -
                                                  1], force[i - 1], moment[i - 1]
            continue
        pa = _Pose(a.position[i], a.quaternion[i])
        pb = _Pose(b.position[i], b.quaternion[i])
        normal_load = 0.
        for p, normal, gap in contact_points(first, pa, second, pb, contact.name, forces_only=True):
            if gap >= 0:
                continue
            # At a common point the relative speed includes both bodies' spin.
            arm = _skew(p - pa.position)
            relative = va[i, :3] - vb[i, :3] - \
                arm @ va[i, 3:] + _skew(p - pb.position) @ vb[i, 3:]
            load, _, f, _ = _point_force(contact, normal, gap, relative)
            normal_load += load
            point[i] += load * p
            force[i] += f
            moment[i] += arm @ f
        if normal_load:
            point[i] /= normal_load
            # A block with multiple pairs only logs their combined load on A.
            # With a single pair the log is authoritative, even for older
            # results without angular velocities.
            if len(contact.pairs) == 1:
                moment[i] += _skew(point[i] -
                                   pa.position) @ (sign * recorded[i] - force[i])
                force[i] = sign * recorded[i]
    if np.any(force) or np.any(moment):
        yield a.load(point, force, a.position, moment)
        if b.name is not None:
            yield b.load(point, -force, a.position, -moment)


def _wheel(tire, wheel, road, poses, signals):
    """Transform rolling-frame signals to world axes and locate the loaded patch."""
    hub = wheel.position
    axle = wheel.rotation.apply([0., 1., 0.])
    if wheel.node != tire.hub:
        # A rigid transform can place the wheel mesh away from the hub.
        base, mount = poses[wheel.node], poses[tire.hub]
        inverse = _rotation(base.quaternion).T
        hub = hub + \
            wheel.rotation.apply(inverse @ (mount.position - base.position))
        axle = wheel.rotation.apply(
            inverse @ _rotation(mount.quaternion)[:, 1])
    radius = tire.parameters["radius"]
    if road is None:
        axes = np.broadcast_to(np.eye(3), (len(hub), 3, 3))
    else:
        axes = road.rotation.as_matrix()
        if tire.mesh is not None:
            for i in np.flatnonzero(signals[:, 3]):
                local = axes[i].T
                _, tangent, _ = tire.mesh.contact(
                    local @ (hub[i] - road.position[i]), local @ axle[i], radius)
                axes[i] = axes[i] @ tangent

    normal = axes[:, :, 2]
    forward = np.cross(axle, normal)
    horizontal = np.linalg.norm(forward, axis=1, keepdims=True)
    upright = horizontal > 1e-12
    forward = np.divide(forward, horizontal,
                        out=axes[:, :, 0].copy(), where=upright)
    side = np.cross(normal, forward)
    rolling = np.stack((forward, side, normal), axis=2)
    force = np.einsum("ijk,ik->ij", rolling, signals[:, 1:4])
    moment = np.einsum("ijk,ik->ij", rolling, signals[:, 4:7])
    # Match the solver's compressed radius and lateral camber offset.
    height = signals[:, :1] + radius * horizontal
    loaded = np.divide(height, horizontal, out=np.zeros_like(
        height), where=upright).clip(0., radius)
    tilt = np.sum(axle * normal, axis=1, keepdims=True)
    point = hub + loaded * (tilt * side - horizontal * normal)
    yield wheel.load(point, force, hub, moment)
    if road is not None and road.name is not None:
        yield road.load(point, -force, hub, -moment)


def contact_vectors(spatial, poses, columns, *, beams=()):
    """Yield owner, local point, world force, local center of mass and world torque."""
    bodies = {p["name"]: p["parameters"]
              for p in spatial if p["type"] == "Body"}
    bodies.update((b["name"], b["parameters"])
                  for beam in beams for b in beam.bodies)

    @cache
    def track(name, node, count):
        if name is None:  # A fixed plane without a Body has no recorded pose.
            pose = poses[node]
            values = np.broadcast_to(
                [*pose.position, *pose.quaternion], (count, 7))
            center = None
        else:
            values = columns(name, POSE)
            center = np.array([bodies[name]["r_CM_" + axis] for axis in "xyz"])
        return _Track(name, node, values[:, :3], values[:, 3:], center)

    @cache
    def velocity(name, count):
        if name is not None:
            values = columns(name, ("vx", "vy", "vz", "wx",
                             "wy", "wz"), optional=True)
            if values is not None:
                return values
        return np.zeros((count, 6))

    for contact in contact_pairs(spatial, beams=beams):
        recorded = columns(contact.name, ("fx", "fy", "fz"), optional=True)
        if recorded is None:
            continue
        normal = columns(contact.name, ("fn",), optional=True)
        active = np.flatnonzero(
            normal[:, 0] if normal is not None else np.any(recorded, axis=1))
        if not len(active):
            continue
        for pair in contact.pairs:
            a, b = (track(s.body, s.node, len(recorded)) for s in pair[:2])
            yield from _patch(contact, pair, a, b, active, recorded, velocity)

    degree = Counter(node for p in spatial for node in p["pins"].values())
    tires = tire_contacts(spatial, degree)
    if not tires:
        return
    shapes = contact_shapes(spatial)
    for tire in tires:
        signals = columns(tire.name, ("gap", "fx", "fy", "fz",
                          "mx", "my", "mz"), optional=True)
        if signals is None or not np.any(signals[:, 1:]):
            continue
        # A shared hub (tire, rim, brake disc) carries just one load.
        wheel = next((s for s in shapes.get(tire.hub, ())
                     if s.body is not None), None)
        if wheel is None:
            continue
        road = None
        if tire.surface is not None:
            road = track(shapes[tire.surface][0].body,
                         tire.surface, len(signals))
        yield from _wheel(tire, track(wheel.body, wheel.node, len(signals)), road, poses, signals)
