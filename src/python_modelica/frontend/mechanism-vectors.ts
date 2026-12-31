import { markerColors } from './mechanism-render.js';
import { add, Camera, dot, LoadVector } from './mechanism-scene.js';

type Context = CanvasRenderingContext2D;

function stroke(ctx: Context, color: string, backdrop: string) {
  ctx.strokeStyle = backdrop;
  ctx.lineWidth = 6;
  ctx.stroke();
  ctx.strokeStyle = color;
  ctx.lineWidth = 3;
  ctx.stroke();
}

function head(ctx: Context, x: number, y: number, angle: number, size: number, backdrop: string) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.beginPath();
  ctx.moveTo(-size, -size * .55);
  ctx.lineTo(0, 0);
  ctx.lineTo(-size, size * .55);
  ctx.strokeStyle = backdrop;
  ctx.lineWidth = 3;
  ctx.stroke();
  ctx.fill();
  ctx.restore();
}

export interface Arrow {
  kind: LoadVector['kind'];
  x: number;
  y: number;
  angle: number;
  length: number;
  radius: number; // zero for straight arrows
  cosine: number;
}

export function projectVectors(camera: Camera, vectors: LoadVector[], width: number, height: number) {
  const arrows: Arrow[] = [];
  const [right, up, forward] = camera.basis, eye = camera.eye;
  const fx = width / (2 * camera.tangent * camera.aspect), fy = height / (2 * camera.tangent);
  for (const { position, vector, kind, reference } of vectors) {
    const magnitude = Math.hypot(...vector);
    if (!magnitude || !Number.isFinite(magnitude) || !(reference > 0)) continue;
    const origin = add(position, eye, -1);
    const depth = dot(origin, forward);
    if (depth < camera.distance / 5000) continue;
    const u = dot(origin, right) / depth, v = dot(origin, up) / depth;
    const x = width / 2 + fx * u, y = height / 2 - fy * v;
    if (x < 0 || x > width || y < 0 || y > height) continue;

    // Differentiate the perspective projection at the point of application.
    // Only the direction depends on the camera. Length is in CSS pixels.
    const z = dot(vector, forward);
    const dx = (dot(vector, right) - z * u) * fx / fy, dy = z * v - dot(vector, up);
    const length = Math.min(width * .4, height * .4, 16 + 24 * Math.log1p(4 * (magnitude / reference)));
    const radius = kind === 'torque' ? 10 + .33 * length : Math.hypot(dx, dy) < .05 * magnitude ? 4 + .22 * length : 0;
    const cosine = dot(vector, origin) / (magnitude * Math.hypot(...origin));
    arrows.push({ kind, x, y, angle: Math.atan2(dy, dx), length, radius, cosine });
  }
  return arrows;
}

export function drawVectors(ctx: Context, arrows: Arrow[]) {
  const colors = markerColors();
  for (const { kind, x, y, angle, length, radius, cosine } of arrows) {
    const color = kind === 'force' ? colors.WorldForce : colors.WorldTorque;
    const endOn = kind === 'force' && radius > 0;
    ctx.save();
    ctx.translate(x, y);
    ctx.lineCap = ctx.lineJoin = 'round';
    ctx.fillStyle = color;
    ctx.beginPath();
    if (kind === 'torque') {
      // Project a circle normal to the torque axis, retaining a narrow loop
      // edge-on. Exactly side-on, tilt both signs towards the same viewpoint.
      const minor = radius * Math.max(.45, Math.abs(cosine));
      ctx.rotate(angle);
      const dx = Math.cos(angle), dy = Math.sin(angle);
      const winding = Math.abs(cosine) > 1e-10 ? cosine : Math.abs(dx) > Math.abs(dy) ? dx : dy;
      if (winding < 0) ctx.scale(-1, 1);
      const end = 2 * Math.PI - .48;
      ctx.ellipse(0, 0, minor, radius, 0, .8, end);
      stroke(ctx, color, colors.backdrop);
      const a = minor * Math.cos(end), b = radius * Math.sin(end);
      head(ctx, a, b, Math.atan2(radius * Math.cos(end), -minor * Math.sin(end)),
           Math.min(10, radius * .5), colors.backdrop);
    } else if (endOn) {
      // Force along the line of sight: dot towards the eye, cross away.
      ctx.arc(0, 0, radius, 0, 2 * Math.PI);
      if (cosine > 0) {
        const half = radius * .65;
        ctx.moveTo(-half, -half);
        ctx.lineTo(half, half);
        ctx.moveTo(-half, half);
        ctx.lineTo(half, -half);
      }
      stroke(ctx, color, colors.backdrop);
    } else {
      ctx.rotate(angle);
      ctx.moveTo(0, 0);
      ctx.lineTo(length - 4, 0);
      stroke(ctx, color, colors.backdrop);
      head(ctx, length, 0, 0, 11, colors.backdrop);
    }
    if (!endOn || cosine < 0) {
      ctx.beginPath();
      ctx.arc(0, 0, 3.5, 0, 2 * Math.PI);
      ctx.strokeStyle = colors.backdrop;
      ctx.lineWidth = 3;
      ctx.stroke();
      ctx.fill();
    }
    ctx.restore();
  }
}
