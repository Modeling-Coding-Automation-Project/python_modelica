import { dot, Pose, MarkerPose, Vec } from './mechanism-scene.js';
import { $ } from './ui.js';

type Basis = Pose['axes'];
const rad = Math.PI / 180;
const radius = 78;
const epsilon = 1e-8;
const panel = $('#navball');
const attitude = $<HTMLCanvasElement>('#nav-attitude').getContext('2d')!;
const direction = $<HTMLCanvasElement>('#nav-direction').getContext('2d')!;

// The velocity defines a forward axis, but no roll. Keep its horizon level.
function levelBasis(v: Vec, speed: number): Basis {
  const [x, y, z] = v.map(value => value / speed);
  const horizontal = Math.hypot(x, y);
  const c = horizontal > epsilon ? x / horizontal : 1;
  const s = horizontal > epsilon ? y / horizontal : 0;
  return [[x, y, z], [-s, c, 0], [-z*c, -z*s, horizontal]];
}

function point(lon: number, lat: number): Vec {
  const h = Math.cos(lat * rad);
  return [h * Math.cos(lon * rad), h * Math.sin(lon * rad), Math.sin(lat * rad)];
}

// Sample the world grid once. Project it through the actual quaternion basis,
// including when the forward axis passes through a pole.
const meridians = Array.from({ length: 12 }, (_, i) =>
  Array.from({ length: 61 }, (_, j) => point(i * 30, j * 3 - 90)));
const parallels = [-75, -60, -45, -30, -15, 15, 30, 45, 60, 75].map(lat =>
  Array.from({ length: 121 }, (_, j) => point(j * 3, lat)));

function grid(ctx: CanvasRenderingContext2D, [forward, left, up]: Basis) {
  const x = (v: Vec) => -radius * dot(v, left);
  const y = (v: Vec) => -radius * dot(v, up);
  function lines(curves: Vec[][]) {
    ctx.beginPath();
    for (const curve of curves) {
      let visible = false;
      for (const v of curve) {
        if (dot(v, forward) < 0) { visible = false; continue; }
        if (visible) ctx.lineTo(x(v), y(v));
        else ctx.moveTo(x(v), y(v));
        visible = true;
      }
    }
    ctx.stroke();
  }
  ctx.lineWidth = 1;
  ctx.strokeStyle = '#d2f1ff73';
  lines(meridians);
  ctx.strokeStyle = '#ebfaffc4';
  ctx.setLineDash([6, 4]);
  lines(parallels);
  ctx.setLineDash([]);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = 'bold 11px sans-serif';
  ctx.fillStyle = '#fff';
  ctx.strokeStyle = '#103764aa';
  ctx.lineWidth = 3;
  ctx.lineJoin = 'round';
  // Near the poles space the azimuth labels further apart.
  const high = Math.abs(forward[2]) > 0.72;
  const lat = high ? Math.sign(forward[2]) * 50 : -10;
  for (let lon = 0; lon < 360; lon += high ? 60 : 30) {
    const v = point(lon, lat);
    if (dot(v, forward) < 0.52 || (Math.abs(x(v)) < 28 && Math.abs(y(v)) < 11)) continue;
    ctx.strokeText(String(lon), x(v), y(v));
    ctx.fillText(String(lon), x(v), y(v));
  }
}

function horizon(ctx: CanvasRenderingContext2D, [forward, left, up]: Basis) {
  // The equator projects to a half ellipse. Its signed depth is sin(elevation).
  ctx.save();
  ctx.rotate(-Math.atan2(left[2], up[2]));
  const depth = forward[2] * radius;
  const boundary = new Path2D();
  if (Math.abs(depth) > epsilon) {
    boundary.ellipse(0, 0, radius, Math.abs(depth), 0, 0, Math.sign(depth) * Math.PI, depth < 0);
  } else {
    boundary.moveTo(radius, 0);
    boundary.lineTo(-radius, 0);
  }
  const sky = new Path2D(boundary);
  sky.arc(0, 0, radius, Math.PI, 2 * Math.PI);
  const blue = ctx.createLinearGradient(0, -radius, 0, radius);
  blue.addColorStop(0, '#105fbd');
  blue.addColorStop(1, '#51c3ec');
  ctx.fillStyle = blue;
  ctx.fill(sky);
  ctx.strokeStyle = 'white';
  ctx.lineWidth = 2.5;
  ctx.stroke(boundary);
  ctx.restore();
}

function reticle(ctx: CanvasRenderingContext2D, velocity: boolean) {
  ctx.beginPath();
  if (velocity) {
    ctx.arc(0, 0, 7, 0, 2 * Math.PI);
    ctx.moveTo(0, -7); ctx.lineTo(0, -17);
    ctx.moveTo(-21, 0); ctx.lineTo(-7, 0);
    ctx.moveTo(7, 0); ctx.lineTo(21, 0);
  } else {
    ctx.moveTo(-25, 0); ctx.lineTo(-11, 0); ctx.lineTo(-6, 5);
    ctx.moveTo(25, 0); ctx.lineTo(11, 0); ctx.lineTo(6, 5);
    ctx.moveTo(-1, 0); ctx.lineTo(1, 0);
  }
  ctx.lineCap = 'round';
  ctx.lineWidth = 6;
  ctx.strokeStyle = '#071427bb';
  ctx.stroke();
  ctx.lineWidth = 3.5;
  ctx.strokeStyle = velocity ? '#52ffce' : '#ffbd42';
  ctx.stroke();
}

function sphere(ctx: CanvasRenderingContext2D, axes?: Basis) {
  ctx.save();
  ctx.setTransform(2, 0, 0, 2, 180, 180);
  ctx.clearRect(-90, -90, 180, 180);
  ctx.fillStyle = '#1b2c45';
  ctx.beginPath();
  ctx.arc(0, 0, 89, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  for (let i = 0; i < 36; i++) {
    const x = Math.cos(i * 10 * rad), y = Math.sin(i * 10 * rad);
    const length = i % 3 ? 3 : 6;
    ctx.moveTo(86*x, 86*y); ctx.lineTo((86-length)*x, (86-length)*y);
  }
  ctx.lineWidth = 1.6;
  ctx.strokeStyle = '#c8d8ef';
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(0, 0, radius, 0, Math.PI * 2);
  ctx.clip();
  if (axes) {
    ctx.fillStyle = '#12324c';
    ctx.fill();
    horizon(ctx, axes);
    grid(ctx, axes);
    const shade = ctx.createRadialGradient(-12, -18, 4, 0, 0, radius);
    shade.addColorStop(0, '#d6faff22');
    shade.addColorStop(0.7, '#11254400');
    shade.addColorStop(1, '#04142b77');
    ctx.fillStyle = shade;
    ctx.fillRect(-radius, -radius, 2*radius, 2*radius);
    reticle(ctx, ctx === direction);
  } else {
    // A stationary part has no direction. Do not imply a +X heading.
    ctx.fillStyle = '#344963';
    ctx.fill();
    ctx.fillStyle = '#c8d8ef';
    ctx.fillRect(-12, -2, 24, 4);
  }
  ctx.restore();
}

function speedText(value?: number) {
  if (value === undefined) return '—';
  const magnitude = Math.abs(value);
  if (magnitude <= epsilon) return '0.00';
  return magnitude < 0.005 || magnitude >= 1e5 ? value.toExponential(1) : value.toFixed(2);
}

function angle(id: string, radians?: number, wrap = false) {
  if (radians === undefined) {
    $(id).textContent = '—';
    return;
  }
  // Round before wrapping so a heading just below zero reads 0.0°, never 360.0°.
  const degrees = Math.round(radians / rad * 10) / 10;
  $(id).textContent = (wrap && degrees < 0 ? degrees + 360 : degrees).toFixed(1) + '°';
}

function bearing(dial: string, axes?: Basis) {
  const [x, y, z] = axes?.[0] ?? [0, 0, 0];
  const horizontal = Math.hypot(x, y);
  angle('#nav-' + dial + '-azimuth', horizontal > epsilon ? Math.atan2(y, x) : undefined, true);
  angle('#nav-' + dial + '-elevation', axes && Math.atan2(z, horizontal));
}

let previous: Pose | MarkerPose | undefined;
export function drawNavball(part?: Pose | MarkerPose) {
  if (part === previous) return;
  previous = part;
  panel.hidden = !part;
  if (!part) return;
  const velocity = part.velocity;
  const speed = velocity ? Math.hypot(...velocity) : 0;
  const axes = velocity && speed > epsilon ? levelBasis(velocity, speed) : undefined;
  $('#nav-part').textContent = part.name;
  $('#nav-speed').textContent = speedText(velocity && speed);
  ['x', 'y', 'z'].forEach((axis, i) => { $('#nav-v' + axis).textContent = speedText(velocity?.[i]); });
  const [forward, left, up] = part.axes;
  bearing('attitude', part.axes);
  bearing('direction', axes);
  angle('#nav-attitude-roll', Math.hypot(left[2], up[2]) > epsilon ? Math.atan2(left[2], up[2]) : undefined);
  angle('#nav-direction-separation', axes && Math.acos(Math.max(-1, Math.min(1, dot(forward, axes[0])))));
  sphere(attitude, part.axes);
  sphere(direction, axes);
}
