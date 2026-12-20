import type { Quaternion } from './attitude-math.js';

// Vectors are in metres in a right-handed world (+X forward, +Y left, +Z up).
export type Vec = [number, number, number];
type Basis = [Vec, Vec, Vec]; // columns
interface Part {
  name: string;
  position: Vec;
  quaternion: Quaternion;
}

export interface Body extends Part {
  shape: 'box' | 'cylinder' | 'sphere';
  size: Vec;
  color: Vec;
}

export interface Joint extends Part { type: string }
export interface Source extends Part {
  type: 'WorldForce' | 'WorldTorque';
  vector: Vec; // world components, independent of the orientation of frame_b
}
export type MarkerPose = (Joint | Source) & { axes: Basis };

export interface Scene {
  path: string;
  revision: string;
  camera?: CameraView | null;
  bodies: Body[];
  time: number[];
  frames: number[][]; // one flat trajectory per body, with seven scalars per sample
  joints?: Joint[];
  jointFrames?: number[][]; // frame_b poses on the same time grid
  sources?: Source[];
  sourceFrames?: number[][];
  sourceVectors?: number[][]; // XYZ samples for controlled sources, empty for constants
  proxies?: ContactProxy[];
}

// A body index follows the body's actual geometry and pose during playback.
// A bare Fixed defines a world plane with normal axes[2].
export type ContactProxy = { body: number } | { body: null; center: Vec; axes: Basis };

export interface Pose extends Body {
  axes: Basis;
  center: Vec;
}

export function add(a: Vec, b: Vec, scale = 1): Vec {
  return [a[0] + b[0] * scale, a[1] + b[1] * scale, a[2] + b[2] * scale];
}

export function dot(a: Vec, b: Vec) {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

export function rotation([w, x, y, z]: Quaternion): Basis {
  return [
    [1 - 2*(y*y + z*z), 2*(x*y + w*z), 2*(x*z - w*y)],
    [2*(x*y - w*z), 1 - 2*(x*x + z*z), 2*(y*z + w*x)],
    [2*(x*z + w*y), 2*(y*z - w*x), 1 - 2*(x*x + y*y)],
  ];
}

// Spherical interpolation along the shortest arc. q and -q encode the same rotation.
function interpolate(a: number[], b: number[], weight: number): Quaternion {
  const cos = a.reduce((sum, value, i) => sum + value * b[i], 0);
  const angle = Math.acos(Math.min(1, Math.abs(cos)));
  const scale = (fraction: number) => angle < 1e-6 ? fraction : Math.sin(angle * fraction) / Math.sin(angle);
  const from = scale(1 - weight), to = scale(weight) * (cos < 0 ? -1 : 1);
  return a.map((value, i) => value * from + b[i] * to) as Quaternion;
}

function interval(time: number[], seconds: number) {
  let low = 0, high = time.length - 1;
  while (low + 1 < high) {
    const mid = Math.floor((low + high) / 2);
    if (time[mid] <= seconds) low = mid;
    else high = mid;
  }
  if (seconds >= time[high]) low = high;
  const weight = high > low ? (seconds - time[low]) / (time[high] - time[low]) : 0;
  return { low, high, weight };
}

function samplePoses<T extends Part>(parts: T[], frames: number[][], sample: ReturnType<typeof interval>) {
  const { low, high, weight } = sample;
  return parts.map((part, index) => {
    let { position, quaternion } = part;
    if (high >= 0) {
      const series = frames[index];
      const a = 7 * low, b = 7 * high;
      position = [0, 1, 2].map(j => series[a+j] + (series[b+j] - series[a+j]) * weight) as Vec;
      quaternion = interpolate(series.slice(a + 3, a + 7), series.slice(b + 3, b + 7), weight);
    }
    const norm = Math.hypot(...quaternion);
    quaternion = quaternion.map(value => value / norm) as Quaternion;
    return { ...part, position, quaternion, axes: rotation(quaternion) };
  });
}

export function markerPoses(scene: Scene, seconds: number): MarkerPose[] {
  const sample = interval(scene.time, seconds);
  const joints = samplePoses(scene.joints ?? [], scene.jointFrames ?? [], sample);
  const sources = samplePoses(scene.sources ?? [], scene.sourceFrames ?? [], sample);
  // The controller holds each command until the next sample, even during motion.
  sources.forEach((source, i) => {
    const values = scene.sourceVectors?.[i];
    const start = 3 * sample.low;
    if (values?.length) source.vector = values.slice(start, start + 3) as Vec;
  });
  return [...joints, ...sources];
}

export function poses({ bodies, time, frames }: Scene, seconds: number): Pose[] {
  return samplePoses(bodies, frames, interval(time, seconds)).map(body => {
    // Frame origin is the lower corner of the local bounding box, not the centre of mass.
    const center = body.axes.reduce((point, axis, i) => add(point, axis, body.size[i] / 2), body.position);
    return { ...body, center };
  });
}

// Intersection in a centred unit shape. Keep the world ray parameter so hits
// can be ordered even when bodies have different dimensions.
function hit(body: Pose, eye: Vec, ray: Vec) {
  const relative = add(eye, body.center, -1);
  const origin = body.axes.map((axis, i) => dot(axis, relative) / body.size[i]);
  const dir = body.axes.map((axis, i) => dot(axis, ray) / body.size[i]);
  let near = 0, far = Infinity;
  // In diameter-normalized coordinates, the radius is 0.5 in XY or XYZ.
  const radialAxes = body.shape === 'sphere' ? 3 : body.shape === 'cylinder' ? 2 : 0;
  if (radialAxes) {
    let a = 0, b = 0, c = -0.25;
    for (let i = 0; i < radialAxes; i++) {
      a += dir[i] * dir[i];
      b += origin[i] * dir[i];
      c += origin[i] * origin[i];
    }
    const delta = b*b - a*c;
    if (delta < 0 || (!a && c > 0)) return Infinity;
    if (a) {
      near = Math.max(near, (-b - Math.sqrt(delta)) / a);
      far = (-b + Math.sqrt(delta)) / a;
    }
  }
  for (let i = radialAxes; i < 3; i++) {
    if (!dir[i]) {
      if (Math.abs(origin[i]) > 0.5) return Infinity;
      continue;
    }
    const first = (-0.5 - origin[i]) / dir[i], last = (0.5 - origin[i]) / dir[i];
    near = Math.max(near, Math.min(first, last));
    far = Math.min(far, Math.max(first, last));
  }
  return far >= near ? near : Infinity;
}

// Keep axis-aligned views exact even when the camera is very far from the target.
const cosine = (angle: number) => Math.abs(angle) === Math.PI / 2 ? 0 : Math.cos(angle);

export interface CameraView {
  target: Vec;
  distance: number;
  yaw: number;
  pitch: number;
}

export class Camera {
  target: Vec = [0, 0, 0];
  distance = 5;
  yaw = 0.96;
  pitch = -0.45;
  aspect = 1;
  readonly tangent = Math.tan(Math.PI / 8); // 45° vertical field of view

  get basis(): Basis {
    const c = cosine(this.yaw), s = Math.abs(this.yaw) === Math.PI ? 0 : Math.sin(this.yaw);
    const p = cosine(this.pitch), q = Math.sin(this.pitch);
    return [[s, -c, 0], [-c*q, -s*q, p], [c*p, s*p, q]]; // right, up, forward
  }

  get eye() { return add(this.target, this.basis[2], -this.distance); }

  get view(): CameraView {
    const { target, distance, yaw, pitch } = this;
    return { target, distance, yaw, pitch };
  }

  restore(scene: Scene) {
    // Keep the current viewport aspect ratio, even on a different display.
    Object.assign(this, scene.camera ?? new Camera().view);
    if (!scene.camera) this.fit(scene);
  }

  lookAlong(axis: 'X' | 'Y' | 'Z', sign: 1 | -1 = 1) {
    const eye = this.eye;
    // At the pole keep the horizontal heading so the screen doesn't roll.
    if (axis === 'X') this.yaw = sign === 1 ? 0 : Math.PI;
    if (axis === 'Y') this.yaw = sign * Math.PI / 2;
    this.pitch = axis === 'Z' ? sign * Math.PI / 2 : 0;
    this.target = add(eye, this.basis[2], this.distance);
  }

  fly(forward: number, right: number, up: number, distance: number) {
    const [side, , view] = this.basis;
    // W/S follow the view pitch, while Q/E always move along world Z.
    const move = add(add([0, 0, up], view, forward), side, right);
    this.target = add(this.target, move, distance / Math.max(1, Math.hypot(...move)));
  }

  turn(dx: number, dy: number, orbit: boolean) {
    const eye = this.eye;
    this.yaw -= dx * 0.005;
    const limit = Math.PI / 2;
    this.pitch = Math.max(-limit, Math.min(limit, this.pitch - dy * 0.005));
    if (!orbit) this.target = add(eye, this.basis[2], this.distance);
  }

  pick(bodies: Pose[], x: number, y: number) {
    const [right, up, forward] = this.basis;
    const ray = add(add(forward, right, x * this.aspect * this.tangent), up, y * this.tangent);
    const eye = this.eye;
    let best = Infinity, name = '';
    for (const body of bodies) {
      const distance = hit(body, eye, ray);
      if (distance < best) {
        name = body.name;
        best = distance;
      }
    }
    return name;
  }

  focus(target: Vec, radius: number) {
    this.target = target;
    const halfAngle = Math.atan(this.tangent * Math.min(1, this.aspect));
    this.distance = Math.max(1e-6, radius * 1.25 / Math.sin(halfAngle));
  }

  fit(scene: Scene) {
    if (!scene.bodies.length) return this.focus([0, 0, 0], 1.5);
    const low = [Infinity, Infinity, Infinity], high = low.map(n => -n);
    const basis = this.basis;
    // Accumulate camera-space bounds of the transformed shapes over the whole
    // trajectory. A joint can rotate a long body without moving its origin.
    scene.bodies.forEach((body, index) => {
      const track = scene.frames[index] ?? [...body.position, ...body.quaternion];
      for (let start = 0; start < track.length; start += 7) {
        const origin: Vec = [track[start], track[start+1], track[start+2]];
        const axes = rotation(track.slice(start+3, start+7) as Quaternion);
        for (let j = 0; j < 3; j++) {
          let center = dot(origin, basis[j]), extent = 0;
          for (let k = 0; k < 3; k++) {
            const radius = dot(axes[k], basis[j]) * body.size[k] / 2;
            center += radius;
            extent += body.shape === 'sphere' ? radius * radius : Math.abs(radius);
          }
          // The projected radius of an ellipsoid is the norm of the projected semiaxes.
          if (body.shape === 'sphere') extent = Math.sqrt(extent);
          low[j] = Math.min(low[j], center - extent);
          high[j] = Math.max(high[j], center + extent);
        }
      }
    });
    // A fixed transform can place a joint or load well outside its linked body.
    const includeOrigin = (track: number[]) => {
      for (let start = 0; start < track.length; start += 7) {
        const origin: Vec = [track[start], track[start+1], track[start+2]];
        for (let j = 0; j < 3; j++) {
          const value = dot(origin, basis[j]);
          low[j] = Math.min(low[j], value);
          high[j] = Math.max(high[j], value);
        }
      }
    };
    scene.joints?.forEach((j, i) => includeOrigin(scene.jointFrames?.[i] ?? j.position));
    scene.sources?.forEach((s, i) => includeOrigin(scene.sourceFrames?.[i] ?? s.position));
    this.target = basis.reduce<Vec>((point, axis, i) => add(point, axis, (low[i] + high[i]) / 2), [0, 0, 0]);
    const [width, height, depth] = high.map((n, i) => n - low[i]);
    this.distance = depth / 2 + Math.max(width / this.aspect, height) * 0.65 / this.tangent;
  }
}
