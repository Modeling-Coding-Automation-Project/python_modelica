import { localAxes } from './attitude-preview.js';
import { compass, markerColors } from './mechanism-render.js';
import { add, Camera, dot, rotation, Vec } from './mechanism-scene.js';
import type { Block } from './model.js';
import { onThemeChange } from './theme.js';

const zero: Vec = [0, 0, 0];

// Accumulate local rotations from frame A. Use the same midpoint director as
// the solver, before any adjustment for externally prescribed end frames.
function sections(rotations: number[][], strains: number[][], length: number) {
  let position = zero, axes = rotation([1, 0, 0, 0]);
  const nodes = [{ position, axes }];
  const h = length / rotations.length;
  for (const [i, [x, y, z]] of rotations.entries()) {
    const angle = Math.hypot(x, y, z);
    const k = angle ? Math.sin(angle / 4) / angle : 0;
    const half = rotation([Math.cos(angle / 4), x*k, y*k, z*k]);
    const advance = (): typeof axes => half.map(([a, b, c]) =>
      add(add(add(zero, axes[0], a), axes[1], b), axes[2], c)) as typeof axes;
    axes = advance();
    const [sx, sy, axial] = strains[i] ?? zero;
    position = add(add(add(position, axes[0], h*sx), axes[1], h*sy), axes[2], h*(1+axial));
    axes = advance();
    nodes.push({ position, axes });
  }
  return nodes;
}

export function beamShapePreview(canvas: HTMLCanvasElement, block: Block, select?: (index: number) => void) {
  const ctx = canvas.getContext('2d')!;
  const { red, green, blue, length, radius } = block.parameters;
  const paint = [Number(red), Number(green), Number(blue)];
  let camera = new Camera(), nodes: ReturnType<typeof sections> = [], selected = -1;
  let points: Vec[] = [], width = 0;

  function segment(i: number) {
    const [x, y] = points[i], [u, v] = points[i + 1];
    const color = i === selected ? [245, 158, 11] : paint;
    const tint = (light: number) => 'rgb(' + color.map(c => (c + 24)*light - 12).join(' ') + ')';
    const d = Math.hypot(u - x, v - y) || 1;
    const dx = (y - v) * width / (2*d), dy = (u - x) * width / (2*d);
    const fill = ctx.createLinearGradient(x - dx, y - dy, x + dx, y + dy);
    fill.addColorStop(0, tint(.65));
    fill.addColorStop(.6, tint(1.15));
    fill.addColorStop(1, tint(.74));
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(u, v);
    ctx.lineWidth = width + 2;
    ctx.strokeStyle = tint(.52);
    ctx.stroke();
    ctx.lineWidth = width;
    ctx.strokeStyle = fill;
    ctx.stroke();
  }

  function draw() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h || nodes.length < 2) return;
    const ratio = Math.min(2, devicePixelRatio);
    if (canvas.width !== Math.round(w*ratio)) canvas.width = Math.round(w*ratio);
    if (canvas.height !== Math.round(h*ratio)) canvas.height = Math.round(h*ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const [right, up, forward] = camera.basis;
    const project = (v: Vec): Vec => [dot(right, v), -dot(up, v), dot(forward, v)];
    const view = nodes.map(node => project(node.position));
    const bounds = [0, 1, 2].map(k => {
      const values = view.map(p => p[k]);
      return [Math.min(...values), Math.max(...values)];
    });
    const [[x0, x1], [y0, y1], [z0, z1]] = bounds;
    const size = Math.min(78, w/4, h/4);
    // Reserve space for the end labels, local triad and bottom compass.
    // Limit magnification when looking straight down a segment.
    const height = Math.max(1, h - size - 46);
    const scale = Math.min(Math.max(1, w - 90) / (x1 - x0), height / (y1 - y0), 2*height / (z1 - z0));
    points = view.map(([x, y, z]) => [
      w/2 + scale*(x - (x0 + x1)/2), 38 + height/2 + scale*(y - (y0 + y1)/2), z,
    ]);
    width = Math.max(6, Math.min(18, 2 * Number(radius) * scale, Number(length)*scale/(nodes.length - 1)));
    ctx.lineCap = 'round';
    const order = points.slice(1).map(([, , z], i) => ({ i, depth: z + points[i][2] }));
    for (const { i } of order.sort((a, b) => b.depth - a.depth)) {
      if (i !== selected) segment(i);
    }
    if (selected >= 0) segment(selected);

    const colors = markerColors();
    const end = points.length - 1;
    for (const [i, [x, y]] of points.entries()) {
      ctx.beginPath();
      ctx.arc(x, y, i === 0 || i === end ? 4 : 2.4, 0, 2*Math.PI);
      ctx.fillStyle = colors.backdrop;
      ctx.fill();
      ctx.lineWidth = 1.3;
      ctx.strokeStyle = colors.ink;
      ctx.stroke();
    }
    const at = selected < 0 ? end : selected + 1;
    const axes = nodes[at].axes.map(project);
    ctx.save();
    ctx.translate(points[at][0], points[at][1]);
    localAxes(ctx, axes, 32);
    ctx.restore();
    ctx.font = 'bold 12px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (const i of [0, end]) {
      const [x, y] = points[i];
      // Move the label off the cable or local arrows on a turned end.
      const side = i === 0 ? -23 : 23;
      const choices = [[side, 0], [side, -23], [side, 23], [0, -23], [0, 23], [-side, 0]];
      const [dx, dy] = choices.find(([u, v]) => pick(x+u, y+v) < 0 &&
        axes.every(([a, b]) => Math.hypot(x+u-points[at][0]-26*a, y+v-points[at][1]-26*b) > 14)
      ) ?? choices[0];
      ctx.beginPath();
      ctx.arc(x+dx, y+dy, 10, 0, 2*Math.PI);
      ctx.fillStyle = colors.ink;
      ctx.fill();
      ctx.fillStyle = colors.backdrop;
      ctx.fillText(i === 0 ? 'A' : 'B', x + dx, y + dy + .5);
    }
    ctx.translate(w - size - 7, h - size - 7);
    ctx.scale(size / 208, size / 208);
    compass(ctx, camera);
  }

  function pick(x: number, y: number) {
    let nearest = -1, distance = width/2 + 6;
    for (let i = 0; i < points.length - 1; ++i) {
      const [u, v] = points[i], dx = points[i+1][0] - u, dy = points[i+1][1] - v;
      const t = Math.max(0, Math.min(1, ((x-u)*dx + (y-v)*dy) / (dx*dx + dy*dy || 1)));
      const d = Math.hypot(x-u-t*dx, y-v-t*dy);
      if (d < distance) { nearest = i; distance = d; }
    }
    return nearest;
  }

  const resize = new ResizeObserver(draw);
  resize.observe(canvas);
  const stopTheme = onThemeChange(draw);
  let x = 0, y = 0, dragged = false;
  canvas.onpointerdown = event => {
    if (!event.isPrimary || event.button !== 0) return;
    canvas.setPointerCapture(event.pointerId);
    x = event.clientX;
    y = event.clientY;
    dragged = false;
  };
  canvas.onpointermove = event => {
    if (!event.isPrimary || !canvas.hasPointerCapture(event.pointerId)) return;
    if (!dragged && Math.hypot(event.clientX - x, event.clientY - y) < 3) return;
    dragged = true;
    camera.turn(event.clientX - x, event.clientY - y, true);
    x = event.clientX;
    y = event.clientY;
    draw();
  };
  canvas.onpointerup = event => {
    if (dragged || !event.isPrimary || !canvas.hasPointerCapture(event.pointerId)) return;
    const i = pick(event.offsetX, event.offsetY);
    if (i >= 0) select?.(i);
  };

  return {
    update(rotations: number[][], strains: number[][], index: number) {
      nodes = sections(rotations, strains, Number(length));
      selected = index;
      draw();
    },
    resetView() { camera = new Camera(); draw(); },
    destroy() {
      resize.disconnect();
      stopTheme();
      canvas.onpointerdown = canvas.onpointermove = canvas.onpointerup = null;
    },
  };
}
