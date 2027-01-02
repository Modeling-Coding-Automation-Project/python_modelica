"""Body orientation and composition of rotations about world axes."""

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation


def test_attitude_modes_match_absolute_and_world_axis_rotations(page):
    result = page.evaluate("""async () => {
        const {rotateAttitude} = await import('/static/build/attitude-math.js');
        let current = [1, 0, 1, 0];  // 90 degrees about Y
        return [
            ['euler', [23, -41, 79]],
            ['axis', [2, -3, 6, -75]],
            ['quaternion', [0, 4, 3, 0]],
        ].map(([mode, inputs]) => {
            const absolute = rotateAttitude([1, 0, 0, 0], mode, inputs);
            current = rotateAttitude(current, mode, inputs);
            return [absolute, current];
        });
    }""")
    # Each column of the rotation matrix is a transformed basis vector.
    r, p, y = np.deg2rad([23, -41, 79])
    cr, cp, cy = np.cos([r, p, y])
    sr, sp, sy = np.sin([r, p, y])
    euler = np.array([
        [cy * cp, sy * cp, -sp],
        [cy * sp * sr - sy * cr, sy * sp * sr + cy * cr, cp * sr],
        [cy * sp * cr + sy * sr, sy * sp * cr - cy * sr, cp * cr],
    ]).T
    axis = Rotation.from_rotvec(
        np.deg2rad(-75) * np.array([2, -3, 6]) / 7).as_matrix()
    quaternion = Rotation.from_quat([.8, .6, 0, 0]).as_matrix()
    current = Rotation.from_euler("Y", 90, degrees=True).as_matrix()
    for values, delta in zip(result, [euler, axis, quaternion], strict=True):
        current = delta @ current  # Apply each rotation in world coordinates.
        assert_allclose(np.linalg.norm(values, axis=1), 1, atol=1e-14, rtol=0)
        matrices = Rotation.from_quat(np.roll(values, -1, axis=1)).as_matrix()
        assert_allclose(matrices, [delta, current], atol=1e-14, rtol=0)


def test_attitude_rejects_undefined_rotations_and_scales_nonzero_inputs(page):
    invalid, tiny, large = page.evaluate("""async () => {
        const {rotateAttitude, normalizeAttitude} = await import('/static/build/attitude-math.js');
        const origin = [1, 0, 0, 0];
        const invalid = [
            ['euler', [0, NaN, 0]],
            ['axis', [0, 0, 0, 90]],
            ['quaternion', [0, 0, 0, 0]],
        ].map(([mode, values]) => {
            try { rotateAttitude(origin, mode, values); }
            catch (error) { return error instanceof RangeError; }
            return false;
        });
        return [invalid, rotateAttitude(origin, 'axis', [0, 0, 1e-300, 90]),
                normalizeAttitude([1e308, 1e308, -1e308, 1e308])];
    }""")
    assert all(invalid)
    assert_allclose(tiny, [2**-.5, 0, 0, 2**-.5])
    assert_allclose(large, [.5, .5, -.5, .5])
