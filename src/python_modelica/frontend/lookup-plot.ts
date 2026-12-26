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

// Use the same edge clamping as the bilinear interpolation in blocks/battery.py.
export function interpolate(axis: number[], row: number[], at: number) {
  if (at <= axis[0]) return row[0];
  if (at >= axis.at(-1)!) return row.at(-1)!;
  const i = axis.findIndex(v => v >= at);
  const weight = (at - axis[i - 1]) / (axis[i] - axis[i - 1]);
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
                           [left, right]: [number, number] = [axis[0], axis.at(-1)!]) {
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
  const lines = rows.map((row, i) => {
    const points = row.map((v, j) => `${x(axis[j])},${y(v)}`).join(' ');
    const dots = row.map((v, j) => `<circle cx="${x(axis[j])}" cy="${y(v)}" r="3">
      <title>${escape(labels[i])} · ${escape(xLabel)} ${axis[j]} · ${v} ${escape(unit)}</title></circle>`).join('');
    return `<g stroke="${curveColor(i)}" stroke-width="2" fill="var(--surface)">
      <polyline points="0,${y(row[0])} ${points} ${width},${y(row.at(-1)!)}" fill="none" stroke-linejoin="round"/>
      ${dots}</g>`;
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
  return { mark, pick };
}
