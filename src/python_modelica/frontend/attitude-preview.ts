import type { Quaternion } from './attitude-math.js';
import { add, Camera, dot, Pose, rotation, Vec } from './mechanism-scene.js';
import { compass, markerColors, renderer } from './mechanism-render.js';
import { onThemeChange } from './theme.js';

type Context = CanvasRenderingContext2D;
const origin: Vec = [0, 0, 0];
const scaled = (v: Vec, length: number) => add(origin, v, length);

// Orthographic projection keeps lengths comparable between the two poses.
// The first two components are canvas coordinates and the third is depth.
function drawShape(ctx: Context, shape: number, axes: Vec[], size: number[], color: number[], ghost: boolean) {
  const [x, y, z] = axes.map((axis, i) => scaled(axis, size[i]));
  const tint = (light: number) => 'rgb(' + color.map(c => Math.round((c + 24) * light - 12)).join(' ') + ')';
  const shade = (normal: Vec) => tint(.8 + .3 * dot(normal, [.45, -.72, -.51]));
  const surface = (fill?: string | CanvasGradient) => {
    ctx.closePath();
    const paint = ghost ? 'rgba(130,154,182,.23)' : fill;
    if (paint) {
      ctx.fillStyle = paint;
      ctx.fill();
    }
    ctx.stroke();
  };
  ctx.save();
  ctx.strokeStyle = ghost ? '#829ab6' : tint(.45);
  ctx.lineJoin = 'round';
  ctx.lineWidth = 1.4;
  if (ghost) ctx.setLineDash([5, 4]);

  if (shape === 0) {
    // Only the nearer of each pair of parallel faces is visible.
    const sides = [x, y, z];
    sides.forEach((side, i) => {
      const start = side[2] < 0 ? side : origin;
      const a = add(start, sides[(i + 1) % 3]), b = add(start, sides[(i + 2) % 3]);
      const c = add(a, sides[(i + 2) % 3]);
      ctx.beginPath();
      for (const [u, v] of [start, a, c, b]) ctx.lineTo(u, v);
      surface(shade(scaled(axes[i], side[2] < 0 ? 1 : -1)));
    });
  } else if (shape === 1) {
    // The outline follows a half-ellipse on each end, joined at the two
    // tangents parallel to the projected cylinder axis.
    const base = scaled(add(x, y), .5), top = add(base, z);
    const radial = (t: number) => add(scaled(x, .5 * Math.cos(t)), y, .5 * Math.sin(t));
    const normal: Vec = [-z[1], z[0], 0];
    const angle = Math.atan2(dot(normal, y), dot(normal, x));
    const arc = (center: Vec, start: number, count: number) => {
      for (let i = 0; i <= count; ++i) {
        const [u, v] = add(center, radial(start + i * Math.PI / 64));
        ctx.lineTo(u, v);
      }
    };
    const first = dot(radial(angle + Math.PI / 2), [z[0], z[1], 0]) > 0;
    ctx.beginPath();
    arc(first ? top : base, angle, 64);
    arc(first ? base : top, angle + Math.PI, 64);
    const [dx, dy] = scaled(normal, dot(normal, radial(angle)) / (dot(normal, normal) || 1));
    const paint = ctx.createLinearGradient(base[0] - dx, base[1] - dy, base[0] + dx, base[1] + dy);
    paint.addColorStop(0, tint(.55));
    paint.addColorStop(.62, tint(1.03));
    paint.addColorStop(1, tint(.68));
    surface(paint);
    ctx.beginPath();
    arc(z[2] < 0 ? top : base, 0, 128);
    if (ghost) ctx.stroke();
    else surface(shade(scaled(axes[2], z[2] < 0 ? 1 : -1)));
  } else {
    // Principal axes of the projected ellipsoid from its 2x2 covariance.
    const center = scaled(add(add(x, y), z), .5);
    const u: Vec = [x[0], y[0], z[0]], v: Vec = [x[1], y[1], z[1]];
    const angle = .5 * Math.atan2(2 * dot(u, v), dot(u, u) - dot(v, v));
    const c = Math.cos(angle), s = Math.sin(angle);
    const a = .5 * Math.hypot(...add(scaled(u, c), v, s));
    const b = .5 * Math.hypot(...add(scaled(v, c), u, -s));
    ctx.translate(center[0], center[1]);
    ctx.beginPath();
    ctx.ellipse(0, 0, a, b, angle, 0, 2 * Math.PI);
    if (!ghost) {
      ctx.save();
      ctx.rotate(angle);
      ctx.scale(a, b);
      const paint = ctx.createRadialGradient(.25*c - .4*s, -.25*s - .4*c, 0, 0, 0, 1);
      paint.addColorStop(0, tint(1.2));
      paint.addColorStop(.45, tint(.94));
      paint.addColorStop(1, tint(.55));
      ctx.fillStyle = paint;
      ctx.fill();
      ctx.restore();
    }
    surface();
  }
  ctx.restore();
}

export function localAxes(ctx: Context, axes: Vec[], length: number) {
  const colors = markerColors();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  for (const i of [0, 1, 2].sort((a, b) => axes[b][2] - axes[a][2])) {
    const [x, y] = axes[i];
    const distance = length * Math.hypot(x, y);
    if (distance < 7) continue;
    ctx.save();
    ctx.rotate(Math.atan2(y, x));
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(distance, 0);
    ctx.lineTo(distance - 6, -3);
    ctx.moveTo(distance, 0);
    ctx.lineTo(distance - 6, 3);
    ctx.lineWidth = 5;
    ctx.strokeStyle = colors.backdrop;
    ctx.stroke();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = colors.axes[i];
    ctx.stroke();
    ctx.restore();
  }
  ctx.beginPath();
  ctx.arc(0, 0, 3, 0, 2 * Math.PI);
  ctx.fillStyle = colors.ink;
  ctx.fill();
}

export function attitudePreview(canvas: HTMLCanvasElement, parameters: Record<string, number>) {
  const ctx = canvas.getContext('2d')!;
  let camera = new Camera();
  const color: Vec = [parameters.red, parameters.green, parameters.blue];
  const lengths = [parameters.lengthX, parameters.lengthY, parameters.lengthZ];
  const size = lengths.map(value => value / Math.max(...lengths));
  const identity: Quaternion = [1, 0, 0, 0];
  const reference = rotation(identity);
  let orientation = identity;
  let imported: ReturnType<typeof meshPreview> | undefined;

  // Draw each pose with the mechanism viewer's renderer, then composite the
  // translucent original and the opaque rotated solid in the same camera.
  function meshPreview(size: Vec, centerOffset: Vec, vertices: Float32Array) {
    const buffer = document.createElement('canvas');
    const render = renderer(buffer);
    if (!render) return;
    const selection = { checked: new Set(['body']), active: '' };
    function pose(quaternion: Quaternion): Pose {
      const axes = rotation(quaternion);
      const center = axes.reduce((p, axis, i) => add(p, axis, centerOffset[i]), origin);
      return { name: 'body', shape: 'import', color, size, position: origin, quaternion, axes, center, vertices };
    }
    const base = pose(identity);
    return {
      draw(w: number, h: number, ratio: number) {
        const body = pose(orientation);
        if (buffer.width !== canvas.width) buffer.width = canvas.width;
        const height = Math.round(h * ratio);
        if (buffer.height !== height) buffer.height = height;
        const target = scaled(add(base.center, body.center), .5);
        const radius = Math.hypot(...size) / 2 + Math.hypot(...add(target, base.center, -1));
        camera.aspect = w / h;
        camera.focus(target, Math.max(radius, Math.hypot(...target)));
        ctx.save();
        for (const part of [base, body]) {
          render!(camera, [part], selection, false);
          ctx.globalAlpha = part === base ? .25 : 1;
          ctx.drawImage(buffer, 0, 0, w, h);
        }
        const [right, up, forward] = camera.basis;
        const delta = scaled(camera.eye, -1);
        const scale = h / (2 * camera.tangent * dot(delta, forward));
        ctx.translate(w/2 + scale*dot(delta, right), h/2 - scale*dot(delta, up));
        localAxes(ctx, body.axes.map(axis => [dot(axis, right), -dot(axis, up), dot(axis, forward)]), Math.min(48, h*.16));
        ctx.restore();
      },
      destroy() { buffer.getContext('webgl2')?.getExtension('WEBGL_lose_context')?.loseContext(); },
    };
  }

  function draw() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const ratio = Math.min(2, devicePixelRatio);
    const width = Math.round(w * ratio), height = Math.round(h * ratio);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, h);
    if (parameters.shape === 3) imported?.draw(w, Math.max(1, h - 40), ratio);
    else drawPrimitive(w, h);
    const compassSize = Math.min(82, w / 4, h / 3);
    ctx.translate(w - compassSize - 8, h - compassSize - 8);
    ctx.scale(compassSize / 208, compassSize / 208);
    compass(ctx, camera);
  }

  function drawPrimitive(w: number, h: number) {
    const [right, up, forward] = camera.basis;
    const project = (axis: Vec): Vec => [dot(right, axis), -dot(up, axis), dot(forward, axis)];
    const before = reference.map(project), after = rotation(orientation).map(project);
    // Both bounding boxes share a frame origin. Include the colored axes
    // even when one side of the body is very thin.
    const bounds = [0, 1].map(k => {
      const limits = [before, after].flatMap(axes => {
        const sides = axes.map((v, i) => v[k] * size[i]);
        return [Math.min, Math.max].map(fn => sides.reduce((sum, side) => sum + fn(0, side), 0));
      });
      limits.push(...after.map(axis => .3 * axis[k]));
      return [Math.min(...limits), Math.max(...limits)];
    });
    const [[left, rightEdge], [top, bottom]] = bounds;
    const compassSize = Math.min(82, w / 4, h / 3);
    // Leave room for the world compass and the drag hint below the body.
    const room = w - compassSize - 12, heightLimit = Math.max(1, h - 40);
    const scale = Math.min((room - .05*w) / (rightEdge - left), .94*heightLimit / (bottom - top));
    const start = Math.min((w - (left + rightEdge) * scale) / 2, room - rightEdge * scale);
    ctx.save();
    ctx.translate(start, (heightLimit + 14 - (top + bottom) * scale) / 2);
    const pixels = size.map(length => length * scale);
    drawShape(ctx, parameters.shape, before, pixels, color, true);
    drawShape(ctx, parameters.shape, after, pixels, color, false);
    localAxes(ctx, after, Math.min(.3*scale, .16*h, 48));
    ctx.restore();
  }

  const resize = new ResizeObserver(draw);
  resize.observe(canvas);
  const stopTheme = onThemeChange(draw);
  let x = 0, y = 0;
  canvas.onpointerdown = event => {
    if (!event.isPrimary || event.button !== 0) return;
    canvas.setPointerCapture(event.pointerId);
    x = event.clientX;
    y = event.clientY;
  };
  canvas.onpointermove = event => {
    if (!event.isPrimary || !canvas.hasPointerCapture(event.pointerId)) return;
    camera.turn(event.clientX - x, event.clientY - y, true);
    x = event.clientX;
    y = event.clientY;
    draw();
  };
  return {
    update(q: Quaternion) { orientation = q; draw(); },
    setMesh(bounds: { size: Vec; centerOffset: Vec }, vertices: Float32Array) {
      imported = meshPreview(bounds.size, bounds.centerOffset, vertices);
      draw();
      return !!imported;
    },
    resetView() { camera = new Camera(); draw(); },
    destroy() {
      resize.disconnect();
      stopTheme();
      imported?.destroy();
      canvas.onpointerdown = canvas.onpointermove = null;
    },
  };
}
