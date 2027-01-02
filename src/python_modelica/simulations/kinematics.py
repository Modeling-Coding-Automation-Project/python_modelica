"""Batched frame traversal for supported joint trees."""

import numpy as np

from .spatial import Motion, _axis_angle, _conjugate, _kernel, _product, _rotation, _skew, _translate, _unit

_TRANSLATION = 0
_ROTATION = 1
_REVOLUTE = 2
_PRISMATIC = 3
_UNIVERSAL = 4
_SPHERICAL = 5
_KINDS = {"FixedTranslation": _TRANSLATION, "FixedRotation": _ROTATION,
          "Revolute": _REVOLUTE, "Prismatic": _PRISMATIC}
_CPP_KINDS = {**_KINDS, "Universal": _UNIVERSAL, "Spherical": _SPHERICAL}


class _FrameMotions(dict):
    """Keep the native rows alongside their per-frame Motion views."""

    def __init__(self, nodes, data, n):
        self.data = data
        jac = data[:, 16:].reshape(len(nodes), 2, 3, n)
        poses = map(Motion, data[:, :3], data[:, 3:7], jac[:, 0], jac[:, 1],
                    data[:, 7:10], data[:, 10:13], data[:, 13:16])
        super().__init__(zip(nodes, poses, strict=True))


def frame_data(poses, nodes, n):
    """Share the tree buffer, or pack frames from the general joint traversal."""
    if isinstance(poses, _FrameMotions):
        return poses.data
    data = np.empty((len(nodes), 16 + 6 * n))
    for node, values in zip(nodes, data, strict=True):
        p = poses[node]
        values[:3], values[3:7], values[7:10] = p.position, p.quaternion, p.omega
        values[10:13], values[13:16] = p.acceleration, p.alpha
        jac = values[16:].reshape(2, 3, n)
        jac[0], jac[1] = p.linear, p.angular
    return data


def joint_tree(frames, roots, order, bases, identity, *, cpp=None, split=0):
    """Pack the fixed topology once and leave base poses and joint states live."""
    kinds = _KINDS if cpp is None else _CPP_KINDS
    if not len(identity) or (not order and cpp is None) or any(j.kind not in kinds for j in order):
        return None

    nodes = [*roots, *(joint.child for joint in order)]
    rows = {node: i for i, node in enumerate(nodes)}
    origins = np.zeros((len(roots), 3))
    initial = np.zeros((len(roots), 4))
    root_rates = np.full(len(roots), -1, dtype=np.int64)
    floating = []
    for i, node in enumerate(roots):
        if node in bases:
            coords, speeds = bases[node]
            root_rates[i] = speeds.start
            floating.append((i, coords, frames[node].bodies[0]["name"]))
        else:
            origins[i], initial[i] = frames[node].fixed

    links = np.empty((len(order), 5), dtype=np.int64)
    offsets = np.empty((len(order), 3))
    rotations = np.zeros((len(order), 4))
    axes = np.zeros((len(order), 6 if any(
        j.kind == "Universal" for j in order) else 3))
    for i, joint in enumerate(order):
        sign = -1 if joint.reverse else 1
        kind = kinds[joint.kind]
        if kind in (_REVOLUTE, _PRISMATIC):
            axes[i, :3] = sign * joint.n
        elif kind == _UNIVERSAL:
            axes[i] = sign * joint.axes.ravel()
        elif kind == _ROTATION:
            rotations[i] = _conjugate(
                joint.fixed) if joint.reverse else joint.fixed
        # A reversed link undoes the rotation before undoing the translation.
        offsets[i] = sign * joint.offset
        # Multi-axis rotations also need the traversal direction at zero offset.
        shift = sign if joint.offset.any() and kind != _PRISMATIC else 0
        if kind in (_UNIVERSAL, _SPHERICAL):
            shift = sign
        links[i] = rows[joint.parent], kind, joint.coordinates.start, joint.speeds.start, shift

    tree = cpp.JointTree(root_rates, links, offsets, rotations,
                         axes, split) if cpp is not None else None

    def motions(y):
        positions, quaternions = origins, initial
        if floating:
            positions, quaternions = origins.copy(), initial.copy()
            for i, coords, name in floating:
                q = y[coords]
                positions[i] = q[:3]
                quaternions[i] = _unit(q[3:], name)
        if tree is not None:
            # Each Motion holds views into this call's own frame buffer.
            data = tree(y, positions, quaternions)
            return _FrameMotions(nodes, data, len(identity))
        poses = _traverse(np.ascontiguousarray(y), positions, quaternions, root_rates,
                          identity, links, offsets, rotations, axes)
        return {node: Motion(*pose) for node, pose in zip(nodes, poses, strict=True)}

    if tree is not None:
        motions.native = tree, origins, initial
    return motions


@_kernel
def _traverse(y, origins, initial, root_rates, identity, links, offsets, rotations, axes):
    # A floating base has seven coordinates but just six speeds.
    n = len(identity)
    u = y[-n:]
    zero = np.zeros((3, n))
    rest = np.zeros(3)
    poses = []
    for i in range(len(origins)):
        k = root_rates[i]
        if k < 0:
            poses.append(
                (origins[i], initial[i], zero, zero, rest, rest, rest))
        else:
            poses.append((origins[i], initial[i], identity[k:k + 3],
                         identity[k + 3:k + 6], u[k + 3:k + 6], rest, rest))
    for i in range(len(links)):
        parent, kind, coord, index, shift = links[i]
        pos, quat, linear, angular, omega, bias, alpha = poses[parent]
        if shift > 0:
            pos, linear, bias = _translate(pos, quat, linear, angular, omega, bias, alpha,
                                           offsets[i], None, None, None)
        if kind == _PRISMATIC:
            offset = offsets[i] + y[coord] * axes[i]
            pos, linear, bias = _translate(pos, quat, linear, angular, omega, bias, alpha,
                                           offset, slice(index, index + 1), axes[i:i + 1], u[index:index + 1])
        elif kind == _REVOLUTE:
            direction = _rotation(quat) @ axes[i]
            angular = angular.copy()
            angular[:, index] += direction
            relative = direction * u[index]
            alpha = alpha + _skew(omega) @ relative
            omega = omega + relative
            quat = _product(quat, _axis_angle(axes[i], y[coord]))
        elif kind == _ROTATION:
            quat = _product(quat, rotations[i])
        if shift < 0:
            pos, linear, bias = _translate(pos, quat, linear, angular, omega, bias, alpha,
                                           offsets[i], None, None, None)
        poses.append((pos, quat, linear, angular, omega, bias, alpha))
    return poses
