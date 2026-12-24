/** Local SVG rendering for browsers where the Plotly bundle cannot run. */
import type { Axis, Series } from './charts.js';
import type { PlotSamples } from './plot-samples.js';
import { lineColor, plotTheme } from './plot-theme.js';
import { isFlow } from './results.js';
import { escape } from './ui.js';

type Range = [number, number];
export interface Scale { range: Range; _offset: number; _length: number }
export interface Axes { xaxis: Scale; yaxis: Scale; yaxis2?: Scale }

function bounds(arrays: Float64Array[], pad: boolean): Range {
  let min = Infinity, max = -Infinity;
  for (const array of arrays) {
    for (const value of array) {
      min = Math.min(min, value);
      max = Math.max(max, value);
    }
  }
  const gap = max === min ? (Math.abs(min) * 0.05 || 1) : pad ? (max - min) / 18 : 0;
  return [min - gap, max + gap];
}

function fraction(value: number, [lo, hi]: Range) {
  return (value - lo) / (hi - lo);
}

function valueAt(scale: Scale, position: number) {
  const [lo, hi] = scale.range;
  return lo + (hi - lo) * position;
}

function ticks(axis: Scale, count: number) {
  const [lo, hi] = axis.range;
  const step = (hi - lo) / count;
  const power = 10 ** Math.floor(Math.log10(step));
  const size = power * ([1, 2, 2.5, 5, 10].find(n => n * power >= step) ?? 10);
  const first = Math.ceil(lo / size);
  const labels = [];
  for (let i = 0; i <= count; i++) {
    const value = (first + i) * size;
    if (value > hi) break;
    labels.push({ position: fraction(value, axis.range), label: format(value) });
  }
  return labels;
}

function format(value: number) {
  const label = String(+value.toPrecision(7));
  return label.length <= 9 ? label : value.toExponential(2);
}

export function nearestIndex(axis: Axis, target: number, initial = 0) {
  const { values } = axis;
  if (!axis.key) {
    // The time axis is strictly increasing, including for variable step sizes.
    let low = 0, high = values.length - 1;
    while (low < high) {
      const mid = Math.floor((low + high) / 2);
      if (values[mid] < target) low = mid + 1;
      else high = mid;
    }
    return low > 0 && target - values[low - 1] < values[low] - target ? low - 1 : low;
  }
  // A signal selected for the horizontal axis need not be monotonic.
  return values.reduce((best, value, i) =>
    Math.abs(value - target) < Math.abs(values[best] - target) ? i : best, initial);
}

const dashes: Record<string, string> = { solid: 'none', dash: '8 5', dot: '2 4', dashdot: '8 4 2 4' };

export class NativePlot {
  readonly axes: Axes;
  private pointers: { x: number; color: string }[] = [];
  private readonly svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');

  constructor(private host: HTMLElement, private x: Axis, private lines: Series[], private samples: PlotSamples[],
              private pick: (event: PointerEvent) => void, private pan: () => boolean) {
    const scale = (): Scale => ({ range: [0, 1], _offset: 0, _length: 1 });
    this.axes = { xaxis: scale(), yaxis: scale() };
    if (lines.some(line => line.unit !== lines[0].unit)) this.axes.yaxis2 = scale();
    this.svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    this.svg.classList.add('native-plot');
    this.svg.setAttribute('role', 'img');
    this.svg.setAttribute('aria-label', lines.map(line => line.label).join(', '));
    this.svg.style.touchAction = 'none';
    host.replaceChildren(this.svg);
    this.fit();
    this.interactions();
  }

  fit() {
    const { xaxis, yaxis, yaxis2 } = this.axes;
    xaxis.range = bounds([this.x.values], false);
    yaxis.range = bounds(this.lines.filter(s => !yaxis2 || !isFlow(s)).map(s => s.values), true);
    if (yaxis2) yaxis2.range = bounds(this.lines.filter(isFlow).map(s => s.values), true);
    this.draw();
  }

  cursors(points: { x: number; color: string }[]) {
    this.pointers = points;
    this.draw();
  }

  draw() {
    const { xaxis, yaxis, yaxis2 } = this.axes;
    const width = this.host.clientWidth, height = this.host.clientHeight;
    if (!width || !height) return;
    const left = 80, top = 12;
    const w = Math.max(1, width - left - (yaxis2 ? 80 : 38)), h = Math.max(1, height - top - 50);
    xaxis._offset = left;
    xaxis._length = w;
    yaxis._offset = top;
    yaxis._length = h;
    const x = (value: number) => +(fraction(value, xaxis.range) * w).toFixed(2);
    this.svg.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
    this.svg.setAttribute('width', String(width));
    this.svg.setAttribute('height', String(height));
    const theme = plotTheme();
    const elements = [`<rect width="100%" height="100%" fill="${theme.background}"/>
      <g transform="translate(${left} ${top})" font-family="sans-serif" font-size="12" fill="${theme.tick}">
      <text x="${w/2}" y="${h+38}" text-anchor="middle">${escape(this.x.title)}</text>`];
    if (yaxis2) {
      // Long units such as rad/s need to run along the axis in the fixed margins.
      elements.push(`<g text-anchor="middle" dominant-baseline="middle">
        <text transform="translate(-68 ${h/2}) rotate(-90)">${this.lines.find(s => !isFlow(s))!.unit}</text>
        <text transform="translate(${w+68} ${h/2}) rotate(90)">${this.lines.find(isFlow)!.unit}</text>
      </g>`);
    }
    const columns = Math.max(1, Math.min(10, Math.floor(w / 92)));
    const rows = Math.max(2, Math.min(6, Math.floor(h / 35)));
    for (const { position: t, label } of ticks(xaxis, columns)) {
      elements.push(`<path d="M${w*t} 0v${h}" stroke="${theme.grid}"/>
        <text x="${w*t}" y="${h+19}" text-anchor="middle">${label}</text>`);
    }
    for (const { position: t, label } of ticks(yaxis, rows)) {
      const y = (1 - t) * h;
      elements.push(`<path d="M0 ${y}h${w}" stroke="${theme.grid}"/>
        <text x="-7" y="${y+4}" text-anchor="end">${label}</text>`);
      if (yaxis2) elements.push(`<text x="${w+7}" y="${y+4}">${format(valueAt(yaxis2, t))}</text>`);
    }
    elements.push(`<rect width="${w}" height="${h}" fill="none" stroke="${theme.axis}"/>
      <svg width="${w}" height="${h}" overflow="hidden">`);
    for (const [index, line] of this.lines.entries()) {
      const axis = yaxis2 && isFlow(line) ? yaxis2 : yaxis;
      const samples = this.samples[index];
      const view = samples.view(xaxis.range);
      const y = (value: number) => +((1 - fraction(value, axis.range)) * h).toFixed(2);
      const points = Array.from(view.y, (v, i) => samples.stepped && i
        ? `H${x(view.x[i])}V${y(v)}` : `${x(view.x[i])},${y(v)}`);
      const color = lineColor(line);
      elements.push(`<path class="series" d="M${points.join(' ')}" fill="none" stroke="${color}"
        stroke-width="2.3" stroke-linejoin="round" stroke-dasharray="${dashes[line.dash]}"/>`);
      if (line.marker || points.length === 1) {
        for (let i = 0; i < points.length; i += Math.ceil(points.length / 100)) {
          elements.push(`<circle transform="translate(${x(view.x[i])},${y(view.y[i])})" r="3" fill="${color}"/>`);
        }
      }
    }
    for (const point of this.pointers) {
      elements.push(`<path d="M${x(point.x)} 0v${h}" stroke="${point.color}" stroke-width="1.7" stroke-dasharray="5 4"/>`);
    }
    this.svg.innerHTML = elements.join('') + '</svg></g>';
  }

  private interactions() {
    const { xaxis, yaxis, yaxis2 } = this.axes;
    const position = (e: PointerEvent): Range => {
      const rect = this.svg.getBoundingClientRect();
      return [(e.clientX - rect.left - xaxis._offset) / xaxis._length,
        1 - (e.clientY - rect.top - yaxis._offset) / yaxis._length];
    };
    let drag: { pointer: number; start: Range; moving: boolean } | undefined;
    const mask = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    mask.setAttribute('class', 'native-zoom');
    mask.setAttribute('fill-rule', 'evenodd');
    mask.setAttribute('pointer-events', 'none');
    // Use the same bounds for the preview and the final zoom, including a
    // horizontal or vertical drag that leaves the other axis unchanged.
    const span = (axis: Scale, a: number, b: number): Range | undefined => {
      b = Math.max(0, Math.min(1, b));
      if (Math.abs(a - b) * axis._length >= 4) return [Math.min(a, b), Math.max(a, b)];
    };
    const preview = ([sx, sy]: Range, x: number, y: number) => {
      const horizontal = span(xaxis, sx, x), vertical = span(yaxis, sy, y);
      if (!horizontal && !vertical) return mask.remove();
      const [x0, x1] = horizontal ?? [0, 1], [y0, y1] = vertical ?? [0, 1];
      const { _offset: left, _length: w } = xaxis;
      const { _offset: top, _length: h } = yaxis;
      mask.setAttribute('d', `M${left},${top}h${w}v${h}h${-w}Z` +
        `M${left + x0 * w},${top + (1 - y1) * h}H${left + x1 * w}V${top + (1 - y0) * h}H${left + x0 * w}Z`);
      if (!mask.isConnected) this.svg.append(mask);
    };
    const clear = () => {
      drag = undefined;
      mask.remove();
    };
    const tip = document.createElement('div');
    tip.className = 'native-hover';
    tip.hidden = true;
    this.host.append(tip);
    this.svg.onpointerleave = () => tip.hidden = true;
    this.svg.onpointermove = e => {
      const [x, y] = position(e);
      if (drag) {
        if (drag.pointer === e.pointerId && !drag.moving) preview(drag.start, x, y);
        return;
      }
      tip.hidden = x < 0 || x > 1 || y < 0 || y > 1;
      if (tip.hidden) return;
      const i = nearestIndex(this.x, valueAt(xaxis, x));
      tip.textContent = [this.x.title + '　' + format(this.x.values[i]),
        ...this.lines.map(s => s.label + '　' + format(s.values[i]) + (s.unit ? ' ' + s.unit : ''))].join('\n');
      const left = xaxis._offset + xaxis._length * x;
      tip.style.left = Math.max(0, x < 0.5 ? left + 10 : left - tip.offsetWidth - 10) + 'px';
    };
    this.svg.onpointerdown = e => {
      if (e.button !== 0 || drag) return;
      const [x, y] = position(e);
      if (x < 0 || x > 1 || y < 0 || y > 1) return;
      tip.hidden = true;
      drag = { pointer: e.pointerId, start: [x, y], moving: this.pan() || e.shiftKey };
      this.svg.setPointerCapture(e.pointerId);
    };
    this.svg.onpointercancel = this.svg.onlostpointercapture = e => {
      if (drag?.pointer === e.pointerId) clear();
    };
    this.svg.ondblclick = () => this.fit();
    this.svg.onpointerup = e => {
      if (drag?.pointer !== e.pointerId) return;
      const { start: [sx, sy], moving } = drag;
      clear();
      const [ex, ey] = position(e);
      const change = (axis: Scale, a: number, b: number) => {
        const range = moving ? [a - b, 1 + a - b] : span(axis, a, b);
        if (range) axis.range = [valueAt(axis, range[0]), valueAt(axis, range[1])];
      };
      if (Math.abs(ex - sx) * xaxis._length < 4 && Math.abs(ey - sy) * yaxis._length < 4) {
        this.pick(e);
        return;
      }
      change(xaxis, sx, ex);
      change(yaxis, sy, ey);
      if (yaxis2) change(yaxis2, sy, ey);
      this.draw();
    };
  }

  async png() {
    const image = new Image();
    const url = URL.createObjectURL(new Blob([this.svg.outerHTML], { type: 'image/svg+xml' }));
    try {
      image.src = url;
      await image.decode();
      const canvas = document.createElement('canvas');
      canvas.width = image.width * 2;
      canvas.height = image.height * 2;
      canvas.getContext('2d')!.drawImage(image, 0, 0, canvas.width, canvas.height);
      const link = document.createElement('a');
      link.download = 'plot.png';
      link.href = canvas.toDataURL();
      link.click();
    } finally {
      URL.revokeObjectURL(url);
    }
  }
}
