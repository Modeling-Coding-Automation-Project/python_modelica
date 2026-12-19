// Scalar first, matching Sheet1 in appendix/3次元の回転.xlsm and the Body frame.
export const quaternionKeys = ['qw', 'qx', 'qy', 'qz'] as const;
export type Quaternion = [number, number, number, number];
export type RotationMode = 'euler' | 'axis' | 'quaternion';

function unit(values: number[]) {
  // Scale first so very large or very small nonzero vectors keep their direction.
  const scale = Math.max(...values.map(Math.abs));
  if (!Number.isFinite(scale) || !scale) throw new RangeError();
  const scaled = values.map(value => value / scale);
  const length = Math.hypot(...scaled);
  return scaled.map(value => value / length);
}

export function normalizeAttitude(q: Quaternion): Quaternion {
  return unit(q) as Quaternion;
}

// Hamilton product: the corresponding rotation matrices multiply in this order.
function product([w, x, y, z]: Quaternion, [a, b, c, d]: Quaternion): Quaternion {
  return [
    w*a - x*b - y*c - z*d,
    w*b + x*a + y*d - z*c,
    w*c - x*d + y*a + z*b,
    w*d + x*c - y*b + z*a,
  ];
}

function halfAngle(degrees: number) {
  return (degrees % 720) * (Math.PI / 360);
}

function inputRotation(mode: RotationMode, values: number[]): Quaternion {
  if (values.length !== (mode === 'euler' ? 3 : 4) || !values.every(Number.isFinite)) throw new RangeError();
  if (mode === 'quaternion') return normalizeAttitude(values as Quaternion);
  if (mode === 'axis') {
    // rot_axis_angle: q = [cos(theta/2), sin(theta/2) * unit(axis)].
    const [x, y, z] = unit(values.slice(0, 3));
    const angle = halfAngle(values[3]), s = Math.sin(angle);
    return [Math.cos(angle), s*x, s*y, s*z];
  }
  // rot_Euler stores the columns of Rz(yaw) Ry(pitch) Rx(roll).
  const [roll, pitch, yaw] = values.map(halfAngle);
  const rz: Quaternion = [Math.cos(yaw), 0, 0, Math.sin(yaw)];
  const ry: Quaternion = [Math.cos(pitch), 0, Math.sin(pitch), 0];
  const rx: Quaternion = [Math.cos(roll), Math.sin(roll), 0, 0];
  return product(product(rz, ry), rx);
}

export function rotateAttitude(base: Quaternion, mode: RotationMode, values: number[]): Quaternion {
  // The *_int macros use mul_mat(input, current): rotate about world axes.
  const input = inputRotation(mode, values);
  return normalizeAttitude(product(input, normalizeAttitude(base)));
}
