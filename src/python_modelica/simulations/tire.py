"""Road contact of a rolling wheel. The hub frame's local +Y is the axle."""

from dataclasses import dataclass
from math import atan2, hypot, tan, tanh

from ..blocks.tire import SPATIAL, brush, fiala, longitudinal_load, longitudinal_slip, magic_formula, relaxation_rate
from ..i18n import tr
from .contact import contact_shapes
from .road import RoadMesh
from .spatial import _rotation, _skew


@dataclass
class Tire:
    name: str
    kind: str
    parameters: dict
    hub: int
    ground: int | None  # connector A, where the reaction is applied
    surface: int | None  # body frame, possibly reached through a rigid transform
    height: float
    edges: tuple = ()
    radii: tuple[float, float] | None = None
    mesh: RoadMesh | None = None

    # Optional first-order states precede the mechanical speeds.
    slip_state: int | None = None
    angle_state: int | None = None

    def add_states(self, positions):
        if self.parameters.get("relaxationX"):
            self.slip_state = len(positions)
            positions.append(0.)
        if self.parameters.get("relaxationY"):
            self.angle_state = len(positions)
            positions.append(0.)

    def load(self, poses, u, state, rates=None):
        """Resolve the hub twist relative to the road, at the hub origin."""
        hub = poses[self.hub]
        axle = _rotation(hub.quaternion)[:, 1]
        velocity = hub.linear @ u
        if self.surface is None:
            return _tire_load(self, state, rates, hub.position, axle, velocity, hub.omega)
        road = poses[self.surface]
        axes = _rotation(road.quaternion)
        arm = hub.position - road.position
        velocity -= road.linear @ u + _skew(road.omega) @ arm
        position = axes.T @ arm
        edge = None
        if self.mesh is not None:
            position[2], tangent, edge = self.mesh.contact(
                position, axes.T @ axle, self.parameters["radius"])
            axes = axes @ tangent
        force, torque, signals = _tire_load(self, state, rates, position, axes.T @ axle, axes.T @ velocity,
                                            axes.T @ (hub.omega - road.omega), edge)
        return axes @ force, axes @ torque, signals

    def edge_gap(self, x, y):
        """The contact patch must lie inside every edge of the upper face."""
        if self.radii is not None:
            # A cylinder's local frame starts at the bounding box minimum.
            a, b = self.radii
            return (hypot(x / a - 1, y / b - 1) - 1) * min(a, b)
        return max(nx * x + ny * y + d for nx, ny, d in self.edges)


def tire_contacts(parts, degree):
    """Bind each force element to a hub and an optional road, without a joint."""
    wheels = [part for part in parts if part["type"] in SPATIAL]
    if not wheels:
        return []
    shapes = contact_shapes(parts)
    imported = {p["name"]: p["road_surface"]
                for p in parts if "road_surface" in p}
    meshes = {}
    tires = []
    for part in wheels:
        name, p, pins = part["name"], part["parameters"], part["pins"]
        a, b = pins.get("frame_a"), pins["frame_b"]
        if a is None or degree[a] == 1:
            # Old diagrams have a single hub port and a world-height parameter.
            tires.append(
                Tire(name, part["type"], p, b, None, None, p["groundZ"]))
            continue
        if a == b:
            raise ValueError(tr("server.contactFrames", name=name))
        surfaces = shapes.get(a, ())
        if len(surfaces) != 1 or surfaces[0].node == b:
            raise ValueError(tr("server.tireGround", name=name))
        shape = surfaces[0]
        if shape.kind == "plane":
            tires.append(Tire(name, part["type"], p, b, a, shape.node, 0.))
            continue
        if shape.kind == "cylinder":
            x, y, z = shape.half
            tires.append(
                Tire(name, part["type"], p, b, a, shape.node, 2 * z, radii=(x, y)))
            continue
        if shape.kind == "box":
            x, y, height = 2 * shape.half
            edges = ((-1, 0, 0), (1, 0, -x), (0, -1, 0), (0, 1, -y))
        elif shape.kind == "import" and imported.get(shape.body) is not None:
            surface = imported[shape.body]
            if isinstance(surface, dict):
                if shape.body not in meshes:
                    meshes[shape.body] = RoadMesh(surface)
                tires.append(
                    Tire(name, part["type"], p, b, a, shape.node, 0., mesh=meshes[shape.body]))
                continue
            height, edges = surface
        else:
            raise ValueError(tr("server.tireGround", name=name))
        tires.append(Tire(name, part["type"], p, b,
                     a, shape.node, height, tuple(edges)))
    return tires


def pack_tires(tires, frames, rows, split, cpp):
    """Bind all wheels once, sharing one road index across wheels on the same mesh."""
    meshes, wheels = {}, []
    for tire in tires:
        ground = tire.ground
        if ground is not None and frames[ground].fixed is not None:
            ground = None
        nodes = (rows[tire.hub], rows.get(
            tire.surface, -1), rows.get(ground, -1))
        states = tuple(i if i is not None else -
                       1 for i in (tire.slip_state, tire.angle_state))
        mesh = meshes.setdefault(tire.mesh, len(
            meshes)) if tire.mesh is not None else -1
        wheels.append((tire.kind, tire.parameters, nodes, states,
                      tire.height, tire.edges, tire.radii or (0., 0.), mesh))
    return cpp.prepare_tires(len(rows), split, wheels, [(m.vertices, m.faces) for m in meshes])


def _tire_load(tire, state, rates, position, axle, velocity, omega, edge=None):
    """Return the hub wrench in road axes and signals in rolling wheel axes."""
    p = tire.parameters
    ax, ay, az = axle
    horizontal = hypot(ax, ay)
    # Only a horizontal wheel (vertical axle) has no preferred heading.
    cos_yaw, sin_yaw = (ay / horizontal, -ax /
                        horizontal) if horizontal > 1e-12 else (1., 0.)
    camber = atan2(az, horizontal)
    vx, vy, vz = velocity
    wx, wy, wz = omega
    v = cos_yaw * vx + sin_yaw * vy
    w = ax * wx + ay * wy + az * wz
    roll = cos_yaw * wx + sin_yaw * wy

    # The lowest point is in the wheel plane. Its distance below the hub
    # decreases under load, affecting both the rolling speed and torque arm.
    height = position[2] - tire.height
    radius = p["radius"]
    gap = height - radius * horizontal
    loaded = min(radius, max(0., height) /
                 horizontal) if horizontal > 1e-12 else 0.
    depth, offset = loaded * horizontal, loaded * az
    if tire.edges or tire.radii:
        edge = tire.edge_gap(
            position[0] - sin_yaw * offset, position[1] + cos_yaw * offset)
    if edge is not None and (edge > 0 or height < 0):
        gap = hypot(max(edge, 0.), max(gap, -height, 0.))
    gap_rate = vz + radius * az * roll
    fz = max(0., -p["k"] * gap - p["c"] * gap_rate) if gap < 0 else 0.

    # Evaluate slip at the point where lateral force acts, including the
    # yaw velocity at the pneumatic trail. The trail reverses in reverse.
    low = p["vLow"]
    trail = p["trail"] * tanh(v / low)
    side = -sin_yaw * vx + cos_yaw * vy + depth * roll - trail * wz
    alpha = atan2(side, max(abs(v), low))
    if tire.kind == "MagicFormulaTire3D":
        slip, fx, resistance = longitudinal_load(v, w, loaded, fz, p["B"], p["C"], p["D"], p["E"],
                                                 low, p["slipMin"], p["slipMax"], p["rollingResistance"])
        fy = -fz * magic_formula(alpha, p["By"], p["Cy"], p["Dy"], p["Ey"])
        # Share one friction ellipse instead of independently saturating each axis.
        demand = hypot(fx / p["D"], fy / p["Dy"])
        if demand > fz:
            fx *= fz / demand
            fy *= fz / demand
    else:
        speed = loaded * w
        slip = longitudinal_slip(v, speed, low, p["slipMin"], p["slipMax"])
        resistance = p["rollingResistance"] * loaded * fz * tanh(speed / low)
        tangent = side / max(abs(v), low)
        effective = slip
        if tire.slip_state is not None:
            effective = state[tire.slip_state]
            if rates is not None:
                rates[tire.slip_state] = relaxation_rate(
                    effective, slip, v, low, p["relaxationX"], fz)
        if tire.angle_state is not None:
            angle = state[tire.angle_state]
            tangent = tan(angle)
            if rates is not None:
                rates[tire.angle_state] = relaxation_rate(
                    angle, alpha, v, low, p["relaxationY"], fz)
        if tire.kind == "FialaTire3D":
            fx, fy, h = fiala(effective, tangent, fz, p["Cx"], p["Cy"], p["muStatic"], p["muSliding"],
                              -p["camberStiffness"] * camber)
        else:
            scale = fz / p["nominalLoad"] if p["nominalLoad"] else 1.
            fx, fy, h = brush(effective, tangent, fz, p["Cx"] * scale, p["Cy"] * scale,
                              p["muStatic"], p["muSliding"])
        # trail is the small-slip value. The aligning couple vanishes at
        # full sliding, with the ratio (1-h)h³ / (1-h³) normalised at h=1.
        trail *= 3 * h**3 / (1 + h + h * h)

    # Shift the patch forces to the hub and apply rolling resistance along
    # the tilted axle. Projecting this wrench also loads the spin joint.
    mx = offset * fz + depth * fy
    my = -depth * fx - horizontal * resistance
    mz = -offset * fx - trail * fy - az * resistance
    force = (cos_yaw * fx - sin_yaw * fy, sin_yaw * fx + cos_yaw * fy, fz)
    torque = (cos_yaw * mx - sin_yaw * my, sin_yaw * mx + cos_yaw * my, mz)
    return force, torque, (gap, slip, alpha, camber, fx, fy, fz, mx, my, mz, v, w)
