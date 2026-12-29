import type { ParameterArray } from './model.js';
import { escape } from './ui.js';

export function vector(values: number[]) {
  return '[' + values.map(n => Number.isSafeInteger(n) ? n.toFixed(1) : String(n)).join(', ') + ']';
}

export function format(values: ParameterArray) {
  return isVector(values) ? vector(values) : '[' + values.map(vector).join(',\n ') + ']';
}

// Normalize Python decimal literals (.5, +1., 1.e-3) and trailing commas.
// JSON handles nesting and separators without evaluating user expressions.
export function parse(value: string): unknown {
  const decimal = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i;
  const json = value.replace(/[^\s,\[\]]+/g, token => decimal.test(token) ? String(Number(token)) : token)
    .replace(/,\s*\]/g, ']');
  try { return JSON.parse(json); } catch { return null; }
}

export function isVector(value: unknown): value is number[] {
  return Array.isArray(value) && value.every(Number.isFinite);
}

export function isAxis(value: unknown): value is number[] {
  return isVector(value) && value.length >= 2 && value.every((n, i) => !i || n > value[i - 1]);
}

// Shape-preserving cubic Hermite slopes. A change of direction creates a
// horizontal tangent, so the curve stays between adjacent table values.
export function pchipSlopes(axis: number[], row: number[]) {
  const h = axis.slice(1).map((v, i) => v - axis[i]);
  const slope = h.map((width, i) => (row[i + 1] - row[i]) / width);
  function endpoint(i: number, j: number) {
    const m = slope[i] + h[i] * (slope[i] - slope[j]) / (h[i] + h[j]);
    if (Math.sign(m) !== Math.sign(slope[i])) return 0;
    return Math.abs(m) > 3 * Math.abs(slope[i]) ? 3 * slope[i] : m;
  }
  return axis.map((_, i) => {
    if (!i) return endpoint(0, 1);
    if (i === h.length) return endpoint(i - 1, i - 2);
    const before = slope[i - 1], after = slope[i];
    if (!before || !after || Math.sign(before) !== Math.sign(after)) return 0;
    const a = 2 * h[i] + h[i - 1], b = h[i] + 2 * h[i - 1];
    return (a + b) / (a / before + b / after);
  });
}

export function interpolate(axis: number[], row: number[], at: number, slopes?: number[]) {
  if (at <= axis[0]) return row[0];
  if (at >= axis.at(-1)!) return row.at(-1)!;
  const i = axis.findIndex(v => v >= at);
  const weight = (at - axis[i - 1]) / (axis[i] - axis[i - 1]);
  if (slopes) {
    const u = 1 - weight, width = axis[i] - axis[i - 1];
    return u * u * ((1 + 2 * weight) * row[i - 1] + weight * width * slopes[i - 1])
      + weight * weight * ((1 + 2 * u) * row[i] - u * width * slopes[i]);
  }
  return (1 - weight) * row[i - 1] + weight * row[i];
}

export function curveColor(index: number) {
  const colors = ['var(--accent)', 'var(--liquid)', 'light-dark(#db6414, #ffa854)',
    'var(--thermal-liquid)', 'var(--two-phase-fluid)'];
  return colors[index] ?? `light-dark(hsl(${index * 137} 62% 42%), hsl(${index * 137} 78% 70%))`;
}

// Choose rounded grid values at a spacing that leaves room for numeric labels.
function ticks(min: number, max: number, count: number) {
  const step = (max - min) / count;
  const power = 10 ** Math.floor(Math.log10(step));
  const size = power * ([1, 2, 2.5, 5, 10].find(n => n * power >= step) ?? 10);
  const first = Math.ceil(min / size);
  const result = [];
  for (let i = 0; i <= count; i++) {
    const value = (first + i) * size;
    if (value > max) break;
    const label = String(+value.toPrecision(8));
    result.push({ value, label: label.length > 7 ? value.toExponential(1) : label });
  }
  return result;
}

/** Draw validated lookup knots. A wider x range shows the constant extension at either end. */
export function plotLookup(chart: SVGSVGElement, axis: number[], rows: number[][],
                           xLabel: string, labels: string[], unit: string,
                           [left, right]: [number, number] = [axis[0], axis.at(-1)!],
                           style: 'linear' | 'smooth' | 'sampled' = 'linear') {
  let min = Infinity, max = -Infinity;
  for (const row of rows) for (const value of row) {
    min = Math.min(min, value);
    max = Math.max(max, value);
  }
  const padding = (max - min || Math.abs(max) || 1) * .06;
  min -= padding;
  max += padding;
  const width = 380, height = 230;
  const x = (v: number) => (v - left) / (right - left) * width;
  const y = (v: number) => height * (1 - (v - min) / (max - min));
  const grid = [];
  for (const { value, label } of ticks(left, right, 5)) {
    grid.push(`<path d="M${x(value)} 0v${height}"/><text x="${x(value)}" y="${height + 19}" text-anchor="middle">${label}</text>`);
  }
  for (const { value, label } of ticks(min, max, 6)) {
    grid.push(`<path d="M0 ${y(value)}h${width}"/><text x="-8" y="${y(value) + 4}" text-anchor="end">${label}</text>`);
  }
  const tangents = style === 'smooth' ? rows.map(row => pchipSlopes(axis, row)) : [];
  const lines = rows.map((row, i) => {
    const slopes = tangents[i];
    const points = row.map((v, j) => `${x(axis[j])},${y(v)}`);
    // Cubic Bézier control points encode the same tangents as the probe.
    const line = slopes ? `<path d="M${points[0]} ${points.slice(1).map((point, j) => {
      const step = (axis[j + 1] - axis[j]) / 3;
      return `C${x(axis[j] + step)},${y(row[j] + step * slopes[j])} `
        + `${x(axis[j + 1] - step)},${y(row[j + 1] - step * slopes[j + 1])} ${point}`;
    }).join(' ')}" fill="none"/>`
      : `<polyline points="0,${y(row[0])} ${points.join(' ')} ${width},${y(row.at(-1)!)}" fill="none" stroke-linejoin="round"/>`;
    const dots = style === 'sampled' ? '' : row.map((v, j) => `<circle cx="${x(axis[j])}" cy="${y(v)}" r="3">
      <title>${escape(labels[i])} · ${escape(xLabel)} ${axis[j]} · ${v} ${escape(unit)}</title></circle>`).join('');
    return `<g stroke="${curveColor(i)}" stroke-width="2" fill="var(--surface)">${line}${dots}</g>`;
  });

  chart.setAttribute('viewBox', '0 0 466 290');
  chart.innerHTML = `<g transform="translate(58 10)">
    <rect width="${width}" height="${height}" fill="var(--surface)" stroke="var(--edge)"/>
    <g class="lookup-grid">${grid.join('')}<text x="${width/2}" y="${height + 40}" text-anchor="middle">${escape(xLabel)}</text></g>
    ${lines.join('')}<g class="lookup-marker" pointer-events="none"></g></g>`;
  const marker = chart.querySelector('.lookup-marker')!;
  function mark(at?: number, value?: number) {
    marker.innerHTML = at === undefined || value === undefined ? '' :
      `<path d="M${x(at)} 0v${height}" stroke="var(--ink)" stroke-dasharray="4 3"/>
       <circle cx="${x(at)}" cy="${y(value)}" r="5" fill="var(--ink)" stroke="var(--surface)" stroke-width="2"/>`;
  }
  function pick(listener: (at: number) => void) {
    const area = chart.querySelector('rect')!;
    function move(event: PointerEvent) {
      if (!area.isConnected) return;  // The input can invalidate the graph while the editor remains open.
      const rect = area.getBoundingClientRect();
      const position = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
      listener(left + position * (right - left));
    }
    chart.onpointerdown = e => {
      if (e.button !== 0) return;
      chart.setPointerCapture(e.pointerId);
      move(e);
    };
    chart.onpointermove = e => { if (chart.hasPointerCapture(e.pointerId)) move(e); };
  }
  const valueAt = (at: number, i = 0) => interpolate(axis, rows[i], at, tangents[i]);
  return { mark, pick, valueAt };
}

// Draw the interpolated surface once, then probe the same function at full
// precision. Rasterizing the colors keeps the SVG small even for dense maps.
export function plotHeatMap(chart: SVGSVGElement, xAxis: number[], yAxis: number[],
                            xLabel: string, yLabel: string, unit: string,
                            columnAt: (x: number) => (y: number) => number,
                            report: (x: number, y: number, value: number) => void) {
  const width = 300, height = 208;
  const x0 = xAxis[0], y0 = yAxis[0], dx = xAxis.at(-1)! - x0, dy = yAxis.at(-1)! - y0;
  const x = (n: number) => width * (n - x0) / dx, y = (n: number) => height * (1 - (n - y0) / dy);
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext('2d')!, image = context.createImageData(width, height);
  const samples = new Float64Array(width * height);
  let min = Infinity, max = -Infinity;
  for (let i = 0; i < width; i++) {
    const column = columnAt(x0 + dx * i / (width - 1));
    for (let j = 0; j < height; j++) {
      const value = column(y0 + dy * (1 - j / (height - 1)));
      samples[j * width + i] = value;
      min = Math.min(min, value);
      max = Math.max(max, value);
    }
  }
  const colors = [[54, 34, 120], [37, 105, 167], [20, 154, 145], [110, 198, 88], [253, 225, 67]];
  const scale = colors.length - 1;
  samples.forEach((value, i) => {
    const at = min === max ? scale / 2 : (value - min) / (max - min) * scale;
    const index = Math.min(scale - 1, Math.floor(at));
    for (let c = 0; c < 3; c++) {
      const start = colors[index][c];
      image.data[4*i + c] = start + (at - index) * (colors[index + 1][c] - start);
    }
    image.data[4*i + 3] = 255;
  });
  context.putImageData(image, 0, 0);
  const grid = [];
  for (const { value, label } of ticks(x0, x0 + dx, 5)) {
    grid.push(`<text x="${x(value)}" y="${height + 19}" text-anchor="middle">${label}</text>`);
  }
  for (const { value, label } of ticks(y0, y0 + dy, 5)) {
    grid.push(`<text x="-8" y="${y(value) + 4}" text-anchor="end">${label}</text>`);
  }
  for (const level of min === max ? [.5] : [0, .25, .5, .75, 1]) {
    grid.push(`<text x="347" y="${height * (1 - level) + 4}">${+(min + level * (max - min)).toPrecision(4)}</text>`);
  }
  const stops = colors.map((color, i) =>
    `<stop offset="${i / scale}" stop-color="rgb(${(min === max ? colors[2] : color).join(',')})"/>`).join('');
  chart.setAttribute('viewBox', '0 0 466 290');
  chart.innerHTML = `<g transform="translate(58 32)">
    <linearGradient id="lookup-scale" x2="0" y1="1" y2="0">${stops}</linearGradient>
    <image href="${canvas.toDataURL()}" width="${width}" height="${height}"/>
    <rect x="325" width="14" height="${height}" fill="url(#lookup-scale)"/>
    <g class="lookup-grid">${grid.join('')}<text y="-13">${escape(yLabel)}</text><text x="325" y="-13">${escape(unit)}</text>
      <text x="${width / 2}" y="${height + 42}" text-anchor="middle">${escape(xLabel)}</text></g>
    <g class="lookup-marker" pointer-events="none"></g></g>`;
  const area = chart.querySelector('image')!, marker = chart.querySelector('.lookup-marker')!;
  function probe(u: number, v: number) {
    const a = x0 + u * dx, b = y0 + (1 - v) * dy;
    marker.innerHTML = `<path d="M${x(a)} 0v${height}M0 ${y(b)}h${width}" stroke="white" stroke-dasharray="4 3"/>
      <circle cx="${x(a)}" cy="${y(b)}" r="5" fill="#172b42" stroke="white" stroke-width="2"/>`;
    report(a, b, columnAt(a)(b));
  }
  probe(.5, .5);
  chart.onpointermove = chart.onpointerdown = event => {
    if (!area.isConnected) return;
    const rect = area.getBoundingClientRect();
    const u = (event.clientX - rect.left) / rect.width, v = (event.clientY - rect.top) / rect.height;
    if (u >= 0 && u <= 1 && v >= 0 && v <= 1) probe(u, v);
  };
}
