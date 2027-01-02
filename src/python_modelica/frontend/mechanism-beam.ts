import type { Pose, SectionPose, Vec } from './mechanism-scene.js';

// Unit profile points and outward normals. At a corner the normal belongs
// to the face running from that point to the next one.
const circle = Array.from({ length: 24 }, (_, i) => {
  const angle = 2 * Math.PI * (i - .5) / 24;
  const x = Math.cos(angle), y = Math.sin(angle);
  return [x, y, x, y];
});
const rectangle = [[1, -1, 1, 0], [1, 1, 0, 1], [-1, 1, -1, 0], [-1, -1, 0, -1]];

// Join material rings, not cylinders aligned with the centreline. In a sheared
// beam the section normal need not be tangent. The stripe follows director 1.
export function beamSkin(tip: Omit<Pose, 'center' | 'sections'>, rings: SectionPose[]) {
  const profile = tip.rectangular ? rectangle : circle;
  const sides = profile.length;
  const [width, thickness] = tip.size;
  const vertices = new Float32Array(rings.length * sides * 6 * 9);
  const color = tip.color.map(c => c / 255);
  const stripe = color.map(c => .65 + .35 * c);
  let offset = 0;
  function vertex(point: number[], tint: number[], normal?: number[]) {
    vertices.set(point, offset);
    if (normal) vertices.set(normal, offset + 3);
    vertices.set(tint, offset + 6);
    offset += 9;
  }

  // Express the mesh and picking bounds in frame_b, retaining precision for
  // models far from the world origin. The viewer can reuse its mesh hit test.
  const local = ([x, y, z]: Vec) => tip.axes.map(axis => x * axis[0] + y * axis[1] + z * axis[2]);
  const low = [Infinity, Infinity, Infinity], high = low.map(n => -n);
  let previous: number[][] | undefined;
  for (const section of rings) {
    const [x, y, z] = section.position;
    const center = local([x - tip.position[0], y - tip.position[1], z - tip.position[2]]);
    const [a, b, normal] = section.axes.map(local);
    const ring = profile.map(([u, v, nx, ny]) => {
      const point = center.map((c, k) => c + (width * u * a[k] + thickness * v * b[k]) / 2);
      const radial = a.map((x, k) => x * nx + b[k] * ny);
      for (let k = 0; k < 3; k++) {
        low[k] = Math.min(low[k], point[k]);
        high[k] = Math.max(high[k], point[k]);
      }
      return [...point, ...radial];
    });
    for (let i = 0; i < sides; i++) {
      const j = (i + 1) % sides;
      if (previous) {
        const tint = !tip.rectangular && i === 0 ? stripe : color;
        // Keep sharp corners across the width while interpolating along the beam.
        const from = tip.rectangular ? previous[i].slice(3) : undefined;
        const to = tip.rectangular ? ring[i].slice(3) : undefined;
        vertex(previous[i], tint);
        vertex(previous[j], tint, from);
        vertex(ring[i], tint);
        vertex(ring[i], tint);
        vertex(previous[j], tint, from);
        vertex(ring[j], tint, to);
      }
      if (!previous || section === tip) {
        const outward = previous ? normal : normal.map(v => -v);
        vertex(center, color, outward);
        vertex(ring[previous ? i : j], color, outward);
        vertex(ring[previous ? j : i], color, outward);
      }
    }
    previous = ring;
  }
  const size = high.map((v, k) => Math.max(1e-12, v - low[k])) as Vec;
  const center = tip.position.map((v, i) =>
    tip.axes.reduce((p, axis, k) => p + axis[i] * (low[k] + high[k]) / 2, v)) as Vec;
  return { vertices, size, center };
}
