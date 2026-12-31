"""Recover frame loads for ideal multibody sensors without adding constraints."""

from dataclasses import replace
from math import copysign

import numpy as np

from ..blocks.sensors import SPECS
from .contact import evaluate_contacts
from .spatial import Relative, _body_frame, _rotation
from .wing import wing_force


_FIELDS = tuple(SPECS["MultiBodySensor"][2])


def _shift(wrench, offset):
    """Change the origin of a world-resolved wrench. Offset points to the old one."""
    force, torque = wrench
    return np.array([force, torque + np.cross(offset, force)])


def _cut_loads(system, poses, u, reactions, add):
    # Undo the solver's row projection. Redundant constraints use the
    # minimum-norm reactions in the same basis as the dynamics solve.
    multipliers = system.sensor_basis.T @ reactions
    for joint in system.cuts:
        a, b = poses[joint.a], poses[joint.b]
        relative = Relative.between(a, b, u)
        # Virtual work against six independent relative velocities gives
        # the reaction on B, expressed in A, even for a closed mechanism.
        local = replace(relative, linear=np.eye(6)[:3], angular=np.eye(6)[3:])
        _, jac, _ = local.coordinates(np.zeros(6))
        count = len(joint.constraint)
        wrench = (joint.constraint @ jac).T @ multipliers[:count]
        multipliers = multipliers[count:]
        if joint.has_spring_damper:
            _, mapping = joint.cut_motion(local, 0.)
            wrench += mapping.T @ joint.effort(joint.previous, joint.velocity)
        world = wrench.reshape(2, 3) @ _rotation(a.quaternion).T
        add(joint.name, "frame_b", -world)
        add(joint.name, "frame_a", _shift(world, b.position - a.position))


def _port_loads(system, poses, u, simulator):
    """Newton-Euler balance at each frame, positive into the attached part."""
    inputs = system.last_inputs if simulator is None else {k: getattr(simulator, k) for k in simulator._loads}
    coupling = simulator._coupling if simulator is not None else None
    if coupling is not None:
        # Preserve the actual actuator reaction, including delayed drives.
        acceleration, reactions = coupling.acceleration, coupling.reactions
    else:
        loads = system.loads(inputs)
        solution = system._solve(*system.dynamics(system.state.y, loads), reactions=True)
        acceleration, reactions = solution[:system.n], solution[system.n:]

    ports = {}
    balance = {node: np.zeros((2, 3)) for node in poses}

    def add(name, pin, wrench):
        node = system.sensor_pins[name][pin]
        balance[node] += wrench
        ports[name, pin] = ports.get((name, pin), 0.) + wrench

    for node, frame in system.frames.items():
        pose = poses[node]
        if frame.bodies:
            jac, bias, omega, gravity = _body_frame(
                pose.quaternion, pose.linear, pose.angular, pose.omega,
                pose.acceleration, pose.alpha, system.gravity)
            for body in frame.bodies:
                name = body["name"]
                inertia, force = system.sensor_coefficients[name]
                local = inertia @ (jac @ acceleration + bias) - force(*omega, *gravity)
                add(name, "frame_a", local.reshape(2, 3) @ _rotation(pose.quaternion).T)
        for wing in frame.wings:
            angle = inputs.get(wing["name"] + "_incidence")
            force = wing_force(wing["parameters"], pose, u, angle)[4:]
            add(wing["name"], "frame_b", -np.array([force, np.zeros(3)]))
        for source in frame.sources:
            add(source["name"], "frame_b", -np.asarray(frame.load(inputs, [source])))

    for beam in system.beams:
        forces, torques, _, _ = beam.evaluate(poses, u)
        for i, pin in ((0, "frame_a"), (-1, "frame_b")):
            # Include the endpoint's lumped inertia in the beam port balance.
            load = -np.array([forces[i], torques[i]])
            add(beam.name, pin, load)
            ports[beam.name, pin] += ports[beam.names[i], "frame_a"]

    for tire in system.tires:
        force, torque, _ = tire.load(poses, u)
        wrench = np.array([force, torque])
        add(tire.name, "frame_b", -wrench)
        if tire.ground is not None:
            arm = poses[tire.hub].position - poses[tire.ground].position
            add(tire.name, "frame_a", _shift(wrench, arm))

    # The gas momentum enters once at B. The rigid mount transmits the
    # remaining load across A after accounting for the attached inertia.
    for name, force in system.gas_forces.items():
        add(name, "frame_b", -np.array([force, np.zeros(3)]))

    def contact(name, point, force, a, b):
        # ContactForce may reference a shape through a fixed transform.
        # Transport each force to the connector before summing moments.
        for pin, load, shape in (("frame_a", -force, a), ("frame_b", force, b)):
            origin = poses[system.sensor_pins[name][pin]].position
            add(name, pin, np.array([load, np.cross(point - origin, load)]))
            if shape.beam_port:
                # The connector identifies the beam, but the force acts at the
                # actual section. Do not conduct a tip load rigidly to the base.
                beam, end = shape.beam_port
                nodes = system.sensor_pins[beam]
                if nodes[end] != shape.node:
                    arm = point - poses[nodes[end]].position
                    add(beam, end, -np.array([load, np.cross(arm, load)]))
                    other = "frame_b" if end == "frame_a" else "frame_a"
                    if nodes[other] == shape.node:
                        arm = point - poses[shape.node].position
                        add(beam, other, np.array([load, np.cross(arm, load)]))

    evaluate_contacts(system.contacts, poses, u, None, cpp=system.cpp, on_pair=contact)
    if system.cuts:
        _cut_loads(system, poses, u, reactions, add)

    # The unbalanced load of each child subtree must enter through its
    # parent joint. Traverse backwards so all branches are accounted for.
    for joint in reversed(system.order):
        parent, child = ("frame_b", "frame_a") if joint.reverse else ("frame_a", "frame_b")
        transmitted = balance[joint.child].copy()
        add(joint.name, child, -transmitted)
        origin = poses[joint.parent].position
        support = _shift(transmitted, poses[joint.child].position - origin)
        if joint.interface == "PropellerForce":
            axis = _rotation(poses[joint.a].quaternion) @ joint.n
            speed = u[joint.speeds.start]
            thrust, drag = joint.propeller_load(speed)
            air = np.array([axis * thrust, -axis * copysign(drag, speed)])
            support -= _shift(air, poses[joint.b].position - origin)
        add(joint.name, parent, support)

    for name, node in system.sensor_anchors.items():
        ports[name, "frame_b"] = -balance[node]
    return ports


def record_sensors(system, poses, u, simulator, record, names_only):
    """Position is differential. Power uses the absolute twist at the cut."""
    ports = {} if names_only else _port_loads(system, poses, u, simulator)
    for sensor in system.sensors:
        name = sensor["name"]
        pose = poses.get(sensor["node"])
        if names_only or pose is None:
            record(name, _FIELDS, np.zeros(len(_FIELDS)))
            continue
        ref = poses.get(sensor["ref"])
        delta = pose.position if ref is None else pose.position - ref.position
        velocity = pose.linear @ u
        force, torque = sum((ports.get(tuple(pin), 0.) for pin in sensor["downstream"]), np.zeros((2, 3)))
        power = force @ velocity + torque @ pose.omega
        record(name, _FIELDS, (*force, *torque, *velocity, *pose.omega, *delta, np.linalg.norm(delta), power))
