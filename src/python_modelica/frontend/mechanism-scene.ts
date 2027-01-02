import { normalizeAttitude, type Quaternion } from './attitude-math.js';
import { beamSkin } from './mechanism-beam.js';

// Vectors are in metres in a right-handed world (+X forward, +Y left, +Z up).
export type Vec = [number, number, number];
type Basis = [Vec, Vec, Vec]; // columns
interface Section {
  position: Vec;
  quaternion: Quaternion;
  velocity?: Vec; // world velocity of the frame origin in m/s
}

interface Part extends Section { name: string }
export interface SectionPose extends Section { axes: Basis }

export interface Body extends Part {
  shape: 'box' | 'cylinder' | 'sphere' | 'import' | 'beam';
  sections?: Section[]; // In material order from frame_a up to (but excluding) frame_b.
  rectangular?: boolean; // Beam display section, with width and thickness in size[0:2].
  visible?: boolean;
  size: Vec;
  color: Vec;
  // A mesh retains its file origin. The bounding box may be far from it.
  centerOffset?: Vec;
  mesh?: string;
  vertices?: Float32Array;
}

async function meshRequest(url: string, signal: AbortSignal) {
  const response = await fetch(url, { signal, mode: 'same-origin' });
  if (!response.ok) throw new Error((await response.json()).error);
  return response;
}

// Each vertex contains a local position in metres, a normal and a material RGB.
const triangleBytes = 3 * 9 * Float32Array.BYTES_PER_ELEMENT;

export async function fetchMesh(url: string, signal: AbortSignal) {
  const response = await meshRequest(url, signal);
  const size = response.headers.get('X-Mesh-Bytes');
  if (size === null) {
    // The editor's attitude preview uses the unversioned project endpoint.
    const data = await response.arrayBuffer();
    if (!data.byteLength || data.byteLength % triangleBytes) throw new TypeError();
    return new Float32Array(data);
  }
  const length = Number(size);
  if (!Number.isInteger(length) || length <= 0 || length % triangleBytes ||
      length > 1_000_000 * triangleBytes) throw new TypeError();
  const bytes = new Uint8Array(length);
  let offset = 0;
  // Keep the decoded prefix even when a forwarded connection drops mid-body.
  const reader = response.body?.getReader();
  try {
    while (reader) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes.set(value, offset);
      offset += value.byteLength;
    }
  } catch (error) {
    if (signal.aborted || !(error instanceof TypeError)) throw error;
  }

  if (offset < length) {
    const chunk = 512 * 1024;
    const resume = async () => {
      while (offset < length) {
        const start = offset;
        offset += chunk;
        const part = await meshRequest(url + '&offset=' + start, signal);
        const data = await part.arrayBuffer();
        if (part.headers.get('X-Mesh-Bytes') !== size ||
            data.byteLength !== Math.min(chunk, length - start)) throw new TypeError();
        bytes.set(new Uint8Array(data), start);
      }
    };
    try {
      await Promise.all([resume(), resume(), resume()]);
    } finally {
      // Stop the other workers scheduling requests if the version changed.
      offset = length;
    }
  }
  return new Float32Array(bytes.buffer);
}

export interface Joint extends Part { type: string }
export interface Source extends Part {
  type: 'WorldForce' | 'WorldTorque' | 'FixedWingForce' | 'JetForce' | 'IntakeDrag';
  vector: Vec; // world components at the origin of frame_b
}
export type MarkerPose = (Joint | Source) & { axes: Basis };

export interface LoadVector {
  position: Vec;
  vector: Vec;
  kind: 'force' | 'torque';
  reference: number;
}

export interface VectorTracks {
  reference: Record<LoadVector['kind'], number>;
  interfaces: { name: string; kind: LoadVector['kind']; axis: Vec; values: number[] }[];
  // Sparse rows contain a body-local point, world force and world moment.
  contacts: { body: string; section?: number; center: Vec; samples: Record<number, number[]> }[];
}

export interface Scene {
  path: string;
  revision: string;
  stale?: boolean;
  camera?: CameraView | null;
  bodies: Body[];
  time: number[];
  frames: number[][]; // one flat trajectory per body, with seven scalars per sample
  sectionFrames?: number[][]; // concatenated across flexible bodies in scene order
  joints?: Joint[];
  jointFrames?: number[][]; // frame_b poses on the same time grid
  sources?: Source[];
  sourceFrames?: number[][];
  sourceVectors?: number[][]; // XYZ samples of varying loads, empty for constants
  vectors?: VectorTracks;
  velocities?: number[][]; // XYZ samples for bodies, joints, then sources
  proxies?: ContactProxy[];
}

// A body index follows the body's actual geometry and pose during playback.
// A bare Fixed defines a world plane with normal axes[2].
export type BodyProxy = { body: number; points?: Vec[]; contactShape?: 1 | 2; radius?: number };
export type ContactProxy = BodyProxy | { body: null; center: Vec; axes: Basis };

export interface Pose extends Body {
  axes: Basis;
  center: Vec;
  sections?: SectionPose[];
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

function samplePoses<T extends Section>(parts: T[], frames: number[][], sample: ReturnType<typeof interval>,
                                    velocities?: number[][], offset = 0) {
  const { low, high, weight } = sample;
  const vector = (values: number[], stride: number) => [0, 1, 2].map(j => {
    const from = values[stride * low + j];
    return from + (values[stride * high + j] - from) * weight;
  }) as Vec;
  return parts.map((part, index) => {
    let { position, quaternion, velocity } = part;
    if (high >= 0) {
      const series = frames[index];
      const a = 7 * low, b = 7 * high;
      position = vector(series, 7);
      quaternion = interpolate(series.slice(a + 3, a + 7), series.slice(b + 3, b + 7), weight);
      const speeds = velocities?.[offset + index];
      if (speeds?.length) velocity = vector(speeds, 3);
    }
    const norm = Math.hypot(...quaternion);
    quaternion = quaternion.map(value => value / norm) as Quaternion;
    return { ...part, position, quaternion, velocity, axes: rotation(quaternion) };
  });
}

export function markerPoses(scene: Scene, seconds: number): MarkerPose[] {
  const sample = interval(scene.time, seconds);
  const offset = scene.bodies.length;
  const joints = samplePoses(scene.joints ?? [], scene.jointFrames ?? [], sample, scene.velocities, offset);
  const sources = samplePoses(scene.sources ?? [], scene.sourceFrames ?? [], sample, scene.velocities,
                             offset + joints.length);
  // Hold each sampled force or torque until the next sample, including commands.
  sources.forEach((source, i) => {
    const values = scene.sourceVectors?.[i];
    const start = 3 * sample.low;
    if (values?.length) source.vector = values.slice(start, start + 3) as Vec;
  });
  return [...joints, ...sources];
}

// Straight triangles connecting two nearly opposite material rings would
// pinch a highly twisted beam. Subdivide only the skin, at most 15° per strip.
function skinRings(nodes: SectionPose[]) {
  const rings = [nodes[0]];
  for (let i = 1; i < nodes.length; i++) {
    const a = nodes[i - 1], b = nodes[i];
    const cos = a.quaternion.reduce((sum, v, k) => sum + v * b.quaternion[k], 0);
    const count = Math.ceil(Math.acos(Math.min(1, Math.abs(cos))) * 24 / Math.PI);
    for (let j = 1; j < count; j++) {
      const quaternion = interpolate(a.quaternion, b.quaternion, j / count);
      const position = add(a.position, add(b.position, a.position, -1), j / count);
      rings.push({ position, quaternion, axes: rotation(quaternion) });
    }
    rings.push(b);
  }
  return rings;
}

export function poses({ bodies, time, frames, velocities, sectionFrames }: Scene, seconds: number): Pose[] {
  const sample = interval(time, seconds);
  let first = 0;
  return samplePoses(bodies, frames, sample, velocities).map(({ sections, ...body }) => {
    if (sections) {
      const tracks = sectionFrames?.slice(first, first + sections.length) ?? [];
      first += sections.length;
      const nodes = samplePoses(sections, tracks, sample);
      return { ...body, sections: nodes, ...beamSkin(body, skinRings([...nodes, body])) };
    }
    const center = body.axes.reduce((point, axis, i) =>
      add(point, axis, body.centerOffset?.[i] ?? body.size[i] / 2), body.position);
    return { ...body, center };
  });
}

function transform(part: SectionPose, local: Vec, origin: Vec) {
  return part.axes.reduce((point, axis, i) => add(point, axis, local[i]), origin);
}

export function loadVectors(scene: Scene, seconds: number, bodies: Pose[], frames: MarkerPose[],
                            checked: Set<string>, force: boolean, torque: boolean): LoadVector[] {
  const loads: LoadVector[] = [];
  if (!scene.vectors || (!force && !torque)) return loads;
  const { interfaces, contacts, reference } = scene.vectors;
  const index = interval(scene.time, seconds).low;
  const append = (kind: LoadVector['kind'], position: Vec, vector: Vec) => {
    if ((kind === 'force' ? force : torque) && vector.some(value => value !== 0)) {
      loads.push({ kind, position, vector, reference: reference[kind] });
    }
  };
  for (const part of frames) {
    if ('vector' in part && checked.has(part.name)) {
      append(part.type === 'WorldTorque' ? 'torque' : 'force', part.position, part.vector);
    }
  }
  const joints = new Map(frames.map(part => [part.name, part]));
  for (const { name, kind, axis, values } of interfaces) {
    const part = joints.get(name);
    if (!part || !checked.has(name)) continue;
    const direction = transform(part, axis, [0, 0, 0]);
    append(kind, part.position, add([0, 0, 0], direction, values[index]));
  }
  const solids = new Map(bodies.map(body => [body.name, body]));
  for (const { body, section, center, samples } of contacts) {
    const solid = solids.get(body), row = samples[index];
    if (!solid || !row || !checked.has(body)) continue;
    const part = section === undefined ? solid : solid.sections?.[section] ?? solid;
    append('force', transform(part, row.slice(0, 3) as Vec, part.position), row.slice(3, 6) as Vec);
    append('torque', transform(part, center, part.position), row.slice(6, 9) as Vec);
  }
  return loads;
}

// After the box test, intersect both sides of each triangle in file coordinates.
// This leaves gaps (e.g. between rotor blades) available for picking other parts.
function meshHit(vertices: Float32Array, origin: number[], direction: number[]) {
  let nearest = Infinity;
  const [dx, dy, dz] = direction;
  for (let i = 0; i < vertices.length; i += 27) {
    const x = vertices[i], y = vertices[i+1], z = vertices[i+2];
    const ax = vertices[i+9]-x, ay = vertices[i+10]-y, az = vertices[i+11]-z;
    const bx = vertices[i+18]-x, by = vertices[i+19]-y, bz = vertices[i+20]-z;
    const px = dy*bz - dz*by, py = dz*bx - dx*bz, pz = dx*by - dy*bx;
    const det = ax*px + ay*py + az*pz;
    if (!det) continue;
    const tx = origin[0]-x, ty = origin[1]-y, tz = origin[2]-z;
    const u = (tx*px + ty*py + tz*pz) / det;
    if (u < 0 || u > 1) continue;
    const qx = ty*az - tz*ay, qy = tz*ax - tx*az, qz = tx*ay - ty*ax;
    const v = (dx*qx + dy*qy + dz*qz) / det;
    if (v < 0 || u + v > 1) continue;
    const distance = (bx*qx + by*qy + bz*qz) / det;
    if (distance >= 0 && distance < nearest) nearest = distance;
  }
  return nearest;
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
  if (far < near) return Infinity;
  if (body.vertices) {
    const from = add(eye, body.position, -1);
    return meshHit(body.vertices, body.axes.map(axis => dot(axis, from)), body.axes.map(axis => dot(axis, ray)));
  }
  return near;
}

// Keep axis-aligned views exact even when the camera is very far from the target.
const cosine = (angle: number) => Math.abs(angle) === Math.PI / 2 ? 0 : Math.cos(angle);

export interface CameraView {
  target: Vec;
  distance: number;
  yaw: number;
  pitch: number;
  followPosition?: { name: string; offset: Vec };
  followRotation?: { name: string; anchor: Vec; quaternion: Quaternion };
  navball?: boolean;
}

function reorient(v: Vec, from: Basis, to: Basis) {
  return to.reduce<Vec>((out, axis, i) => add(out, axis, dot(from[i], v)), [0, 0, 0]);
}

// With only rotation enabled the pivot itself can move. Integrate one
// reference point about the part's centre at each recorded interval, not
// each display frame. Seeking, playback and video then use the same orbit.
function rotationPath(scene: Scene, part: Pose | MarkerPose) {
  const { time } = scene;
  const samples = 'shape' in part ? scene.frames[scene.bodies.findIndex(b => b.name === part.name)]
    : 'vector' in part ? scene.sourceFrames![scene.sources!.findIndex(s => s.name === part.name)]
    : scene.jointFrames![scene.joints!.findIndex(j => j.name === part.name)];
  // Flexible beams report the orientation of their end frame.
  const offset = 'shape' in part && !part.sections ? part.centerOffset ?? part.size.map(v => v / 2) : undefined;
  function point({ position, axes }: SectionPose) {
    return offset ? axes.reduce((p, axis, i) => add(p, axis, offset[i]), position) : position;
  }
  function sample(i: number) {
    const start = 7 * i;
    const position = samples.slice(start, start + 3) as Vec;
    const quaternion = normalizeAttitude(samples.slice(start + 3, start + 7) as Quaternion);
    return { position, quaternion, axes: rotation(quaternion) };
  }
  function advance(reference: Vec, from: SectionPose, to: SectionPose) {
    if (from.quaternion.every((v, i) => v === to.quaternion[i])) return reference;
    const a = point(from), b = point(to);
    const pivot = add(a, add(b, a, -1), .5);
    return add(pivot, reorient(add(reference, pivot, -1), from.axes, to.axes));
  }
  // Keep just three numbers per sample of the one selected track.
  let index = 0, last = sample(0), reference = point(last);
  const references = new Float64Array(3 * time.length);
  references.set(reference);
  return {
    time,
    at(seconds: number, pose: SectionPose) {
      const { low, weight } = interval(time, seconds);
      while (index < low) {
        const next = sample(++index);
        reference = advance(reference, last, next);
        references.set(reference, 3 * index);
        last = next;
      }
      const start = low === index ? reference : Array.from(references.subarray(3 * low, 3 * low + 3)) as Vec;
      return weight ? advance(start, low === index ? last : sample(low), pose) : start;
    },
  };
}

export class Camera {
  target: Vec = [0, 0, 0];
  distance = 5;
  yaw = 0.96;
  pitch = -0.45;
  following?: {
    name: string; anchor: Vec; position: boolean; quaternion?: Quaternion;
    path?: ReturnType<typeof rotationPath>;
  };
  navball?: boolean;
  aspect = 1;
  readonly tangent = Math.tan(Math.PI / 8); // 45° vertical field of view

  get basis(): Basis {
    const c = cosine(this.yaw), s = Math.abs(this.yaw) === Math.PI ? 0 : Math.sin(this.yaw);
    const p = cosine(this.pitch), q = Math.sin(this.pitch);
    return [[s, -c, 0], [-c*q, -s*q, p], [c*p, s*p, q]]; // right, up, forward
  }

  get eye() { return add(this.target, this.basis[2], -this.distance); }
  set eye(position: Vec) { this.target = add(position, this.basis[2], this.distance); }

  get view(): CameraView {
    const { target, distance, yaw, pitch, following } = this;
    // Include all navigation since the last playback sample, even while paused.
    const followPosition = following?.position ? {
      name: following.name, offset: add(this.eye, following.anchor, -1),
    } : undefined;
    const followRotation = following?.quaternion && {
      name: following.name, anchor: following.anchor, quaternion: following.quaternion,
    };
    return { target, distance, yaw, pitch, followPosition, followRotation, navball: this.navball };
  }

  restore(scene: Scene) {
    // Keep the current viewport aspect ratio, even on a different display.
    const { followPosition, followRotation, navball, ...view } = scene.camera ?? new Camera().view;
    Object.assign(this, view);
    this.navball = navball;
    // Recover the anchor at save time so the first sample follows it back to t=0.
    const follow = followPosition ?? followRotation;
    this.following = follow && {
      name: follow.name, position: Boolean(followPosition),
      anchor: 'offset' in follow ? add(this.eye, follow.offset, -1) : follow.anchor,
      quaternion: followRotation && normalizeAttitude(followRotation.quaternion),
    };
    if (!scene.camera) this.fit(scene);
  }

  track(scene: Scene, seconds: number, part: Pose | MarkerPose, move: boolean) {
    const previous = this.following!;
    const { position, quaternion } = previous;
    let anchor = 'center' in part ? part.center : part.position;
    if (!position) {
      if (scene.time.length) {
        if (previous.path?.time !== scene.time) previous.path = rotationPath(scene, part);
        anchor = previous.path.at(seconds, part);
      } else {
        previous.path = undefined;
        if ('sections' in part && part.sections) anchor = part.position;
      }
    }
    if (move && quaternion && quaternion.some((value, i) => value !== part.quaternion[i])) {
      // R(now) R(previous)^T integrates the part's angular motion even on a
      // backward seek. Apply it to the current view, including manual edits.
      const from = rotation(quaternion);
      const rotate = (v: Vec) => reorient(v, from, part.axes);
      this.target = add(anchor, rotate(add(this.target, previous.anchor, -1)));
      // A rotated target and forward vector also rotate the eye about the
      // pivot. Rebuild the screen axes from world +Z, never from part roll.
      const [x, y, z] = rotate(this.basis[2]);
      const horizontal = Math.hypot(x, y);
      if (horizontal > 1e-12) this.yaw = Math.atan2(y, x);
      this.pitch = Math.atan2(z, horizontal);
    } else if (move) {
      this.target = add(this.target, add(anchor, previous.anchor, -1));
    }
    previous.anchor = anchor;
    if (quaternion) previous.quaternion = part.quaternion;
  }

  lookAlong(axis: 'X' | 'Y' | 'Z', sign: 1 | -1 = 1) {
    const eye = this.eye;
    // At the pole keep the horizontal heading so the screen doesn't roll.
    if (axis === 'X') this.yaw = sign === 1 ? 0 : Math.PI;
    if (axis === 'Y') this.yaw = sign * Math.PI / 2;
    this.pitch = axis === 'Z' ? sign * Math.PI / 2 : 0;
    this.eye = eye;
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
    if (!orbit) this.eye = eye;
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
    const includeOrigin = (track: number[], radius = 0) => {
      for (let start = 0; start < track.length; start += 7) {
        const origin: Vec = [track[start], track[start+1], track[start+2]];
        for (let j = 0; j < 3; j++) {
          const value = dot(origin, basis[j]);
          low[j] = Math.min(low[j], value - radius);
          high[j] = Math.max(high[j], value + radius);
        }
      }
    };
    // Accumulate camera-space bounds of the transformed shapes over the whole
    // trajectory. A joint can rotate a long body without moving its origin.
    let sectionIndex = 0;
    scene.bodies.forEach((body, index) => {
      const track = scene.frames[index] ?? [...body.position, ...body.quaternion];
      if (body.sections) {
        // Every interpolated section lies inside the endpoint bounds plus its radius.
        const radius = (body.rectangular ? Math.hypot(body.size[0], body.size[1]) : body.size[0]) / 2;
        includeOrigin(track, radius);
        for (const section of body.sections) {
          includeOrigin(scene.sectionFrames?.[sectionIndex] ?? section.position, radius);
          sectionIndex++;
        }
        return;
      }
      for (let start = 0; start < track.length; start += 7) {
        const origin: Vec = [track[start], track[start+1], track[start+2]];
        const axes = rotation(track.slice(start+3, start+7) as Quaternion);
        for (let j = 0; j < 3; j++) {
          let center = dot(origin, basis[j]), extent = 0;
          for (let k = 0; k < 3; k++) {
            const projection = dot(axes[k], basis[j]);
            const radius = projection * body.size[k] / 2;
            center += projection * (body.centerOffset?.[k] ?? body.size[k] / 2);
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
    scene.joints?.forEach((j, i) => includeOrigin(scene.jointFrames?.[i] ?? j.position));
    scene.sources?.forEach((s, i) => includeOrigin(scene.sourceFrames?.[i] ?? s.position));
    this.target = basis.reduce<Vec>((point, axis, i) => add(point, axis, (low[i] + high[i]) / 2), [0, 0, 0]);
    const [width, height, depth] = high.map((n, i) => n - low[i]);
    this.distance = depth / 2 + Math.max(width / this.aspect, height) * 0.65 / this.tangent;
  }
}
