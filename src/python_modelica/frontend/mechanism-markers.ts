import { markerColors } from './mechanism-render.js';
import { add, Camera, dot, MarkerPose, Source, Vec } from './mechanism-scene.js';

interface Marker {
  name: string;
  x: number;
  y: number;
  axes: Vec[];
  load?: { type: Source['type']; direction: Vec };
}

// Separate nearly coincident axis tips along their projected directions.
// An axis pointing straight at the camera has no screen direction.
function spaceTips(axes: Vec[]) {
  const length = ([x, y]: Vec) => Math.hypot(x, y);
  const tips = axes.filter(axis => length(axis) >= 4).sort((a, b) => length(a) - length(b));
  for (const [i, tip] of tips.entries()) {
    const r = length(tip);
    const x = tip[0] / r, y = tip[1] / r;
    let distance = Math.max(18, r);
    for (let j = 0; j < i; j++) {
      const [u, v] = tips[j];
      if (Math.hypot(x * distance - u, y * distance - v) < 19) {
        distance = x * u + y * v + Math.sqrt(19 ** 2 - (x * v - y * u) ** 2);
      }
    }
    tip[0] = x * distance;
    tip[1] = y * distance;
  }
}

// Use the same perspective and near plane as the WebGL scene. Scale the frame
// with depth so its axes stay legible at any zoom, even inside opaque links.
function project(camera: Camera, parts: MarkerPose[], width: number, height: number) {
  const [right, up, forward] = camera.basis, eye = camera.eye;
  const fx = width / (2 * camera.tangent * camera.aspect), fy = height / (2 * camera.tangent);
  const view = (p: Vec): Vec => [dot(p, right), dot(p, up), dot(p, forward)];
  const markers: Marker[] = [];
  for (const part of parts) {
    const origin = add(part.position, eye, -1);
    const [u, v, depth] = view(origin);
    if (depth < camera.distance / 5000) continue;
    const x = width / 2 + fx * u / depth, y = height / 2 - fy * v / depth;
    if (x < 0 || x > width || y < 0 || y > height) continue;
    if ('vector' in part) {
      // The world load doesn't rotate with its mounting frame. Project its
      // direction at the attachment point, keeping the glyph legible at any zoom.
      const [a, b, c] = view(part.vector);
      const dx = (a - c * u / depth) * fx / fy, dy = c * v / depth - b;
      const projected = Math.hypot(dx, dy);
      const length = Math.min(part.type === 'WorldForce' ? 65 : 82, width / 4, height / 4);
      const scale = projected > .05 * Math.hypot(a, b, c) ? length / projected : 0;
      const direction: Vec = [dx * scale, dy * scale, c];
      markers.push({ name: part.name, x, y, axes: [], load: { type: part.type, direction } });
      continue;
    }
    const length = Math.min(42, width / 6, height / 6) * depth / fy;
    const axes = part.axes.map<Vec>(axis => {
      const [a, b, c] = view(add(origin, axis, length));
      return [fx * (a / c - u / depth), -fy * (b / c - v / depth), c];
    });
    spaceTips(axes);
    markers.push({ name: part.name, x, y, axes });
  }
  return markers;
}

type Context = CanvasRenderingContext2D;
type Colors = ReturnType<typeof markerColors>;

function arrow(ctx: Context, { x, y, load }: Marker, colors: Colors) {
  if (!load) return;
  const [dx, dy, depth] = load.direction;
  const length = Math.hypot(dx, dy);
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(Math.atan2(dy, dx));
  ctx.lineJoin = ctx.lineCap = 'round';
  ctx.beginPath();
  if (length) {
    ctx.moveTo(0, 0);
    ctx.lineTo(length, 0);
    // One arrowhead for force, two for the torque axis (right-hand rule).
    const count = load.type === 'WorldForce' ? 1 : 2;
    for (let i = 0; i < count; i++) {
      const tip = length - i * 9;
      ctx.moveTo(tip - 9, -6);
      ctx.lineTo(tip, 0);
      ctx.lineTo(tip - 9, 6);
    }
  } else if (depth) {
    // A vector along the line of sight points toward (dot) or away (cross).
    ctx.arc(0, 0, 13, 0, 2 * Math.PI);
    if (depth > 0) {
      ctx.moveTo(-9, -9);
      ctx.lineTo(9, 9);
      ctx.moveTo(-9, 9);
      ctx.lineTo(9, -9);
    }
  }
  ctx.lineWidth = 7;
  ctx.strokeStyle = colors.backdrop;
  ctx.stroke();
  ctx.lineWidth = 3.5;
  ctx.strokeStyle = colors[load.type];
  ctx.stroke();
  ctx.restore();
}

function frame(ctx: Context, { x, y, axes, load }: Marker, active: boolean, colors: Colors) {
  ctx.save();
  ctx.translate(x, y);
  ctx.font = 'bold 10px sans-serif';
  const visible = Array.from(axes.keys()).filter(i => Math.hypot(axes[i][0], axes[i][1]) >= 4)
    .sort((a, b) => axes[b][2] - axes[a][2]);
  for (const i of visible) {
    const [dx, dy] = axes[i];
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(dx, dy);
    ctx.strokeStyle = colors.backdrop;
    ctx.lineWidth = 5;
    ctx.stroke();
    ctx.strokeStyle = colors.axes[i];
    ctx.lineWidth = 2.5;
    ctx.stroke();
  }
  // Projected axes may cross one another's tips. Keep every letter above the lines.
  for (const i of visible) {
    const [dx, dy] = axes[i];
    ctx.beginPath();
    ctx.arc(dx, dy, 8, 0, 2 * Math.PI);
    ctx.strokeStyle = colors.backdrop;
    ctx.stroke();
    ctx.fillStyle = colors.axes[i];
    ctx.fill();
    ctx.fillStyle = colors.backdrop;
    ctx.fillText('XYZ'[i], dx, dy + .5);
  }
  ctx.beginPath();
  ctx.arc(0, 0, active ? 5.5 : 4, 0, 2 * Math.PI);
  ctx.fillStyle = load ? colors[load.type] : active ? colors.accent : colors.ink;
  ctx.fill();
  ctx.strokeStyle = colors.backdrop;
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.restore();
}

interface Box { x: number; y: number; w: number; h: number }

// Prefer the same corner throughout playback, moving a tag only when it
// would cover another tag, obscure a frame or extend past the viewport.
function label(ctx: Context, marker: Marker, active: boolean, boxes: Box[], width: number, height: number,
               colors: Colors) {
  const { x, y, name, load } = marker;
  const color = load ? colors[load.type] : colors.accent;
  const text = name.length > 26 ? '…' + name.slice(-25) : name;
  const w = Math.min(width - 12, ctx.measureText(text).width + 18), h = 24;
  const corners = [[1, -1], [-1, -1], [1, 1], [-1, 1], [0, -1], [0, 1]];
  const candidates = corners.map(([dx, dy]) => ({
    x: Math.max(6, Math.min(width - w - 6, x + dx * (54 + w / 2) - w / 2)),
    y: Math.max(6, Math.min(height - h - 6, y + dy * (dx ? 40 : 54 + h / 2) - h / 2)), w, h,
  }));
  const box = candidates.find(b => boxes.every(a =>
    a.x + a.w + 4 < b.x || b.x + w + 4 < a.x || a.y + a.h + 4 < b.y || b.y + h + 4 < a.y
  )) ?? candidates[0];
  boxes.push(box);
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(Math.max(box.x, Math.min(box.x + w, x)), box.y + h / 2);
  ctx.lineWidth = 3;
  ctx.strokeStyle = colors.backdrop;
  ctx.stroke();
  ctx.lineWidth = 1.25;
  ctx.strokeStyle = active || load ? color : '#6b81a4';
  ctx.stroke();
  ctx.beginPath();
  ctx.roundRect(box.x, box.y, w, h, 6);
  ctx.fillStyle = active ? color : colors.backdrop;
  ctx.fill();
  ctx.strokeStyle = active ? colors.backdrop : load ? color : '#93a9c6';
  ctx.stroke();
  ctx.fillStyle = active ? colors.backdrop : load ? color : colors.ink;
  ctx.fillText(text, box.x + w / 2, box.y + h / 2, w - 12);
}

export function drawMarkers(canvas: HTMLCanvasElement, camera: Camera, parts: MarkerPose[], active: string,
                            compass: HTMLCanvasElement, highlight: boolean) {
  const ctx = canvas.getContext('2d')!;
  ctx.resetTransform();
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (!parts.length) return;
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (width < 36 || height < 36) return;
  ctx.scale(canvas.width / width, canvas.height / height);
  ctx.font = '600 12px system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  const colors = markerColors();
  const markers = project(camera, parts, width, height);
  markers.sort((a, b) => Number(b.name === active) - Number(a.name === active));
  const boxes = markers.map(({ x, y }) => ({ x: x - 49, y: y - 49, w: 98, h: 98 }));
  for (const { x, y, load } of markers) {
    if (!load) continue;
    const [dx, dy] = load.direction;
    boxes.push({ x: x + dx - 10, y: y + dy - 10, w: 20, h: 20 });
  }
  boxes.push({ x: compass.offsetLeft, y: compass.offsetTop, w: compass.offsetWidth, h: compass.offsetHeight });
  for (const marker of markers) label(ctx, marker, marker.name === active, boxes, width, height, colors);
  for (const marker of markers) arrow(ctx, marker, colors);
  for (const marker of markers.reverse()) frame(ctx, marker, marker.name === active, colors);
  // Joints and loads have a marker origin instead of a solid silhouette.
  const current = highlight && markers.find(marker => marker.name === active);
  if (current) {
    ctx.beginPath();
    ctx.arc(current.x, current.y, 10, 0, 2 * Math.PI);
    ctx.strokeStyle = colors.backdrop;
    ctx.lineWidth = 5;
    ctx.stroke();
    ctx.strokeStyle = '#00d1ff';
    ctx.lineWidth = 3;
    ctx.stroke();
  }
}
