import {
  hasNamedSignals, isEnthalpyFlow, isFlow, isPower, isQuality, nameOf, powerGroup, quantities, quantityLabel,
  Signal, waveformGroups, withUnit,
} from './results.js';
import { isGas, isTwoPhaseFluid } from './symbols.js';
import { Axes, NativePlot, nearestIndex, Scale } from './native-plot.js';
import { PlotSamples } from './plot-samples.js';
import { lineColor, plotTheme } from './plot-theme.js';
import { plotlySource, recovery } from './plotly-loader.js';
import { $, escape, icon, toast } from './ui.js';
import { language, t } from './i18n.js';

export type Arrangement = 'stack' | 'side' | 'overlay' | 'individual';
export interface Style { color: number | string; dash: string; marker: string; label: string }
export type Series = Signal & Style & { signalKey: string; values: Float64Array };
export interface Axis { title: string; values: Float64Array; key?: string }
export const number = (n: number) => String(+n.toPrecision(7));

type Options = Record<string, unknown>;
interface Graph extends HTMLDivElement {
  _fullLayout?: Axes;
  native?: NativePlot;
  on(name: 'plotly_click', callback: (event: { event: MouseEvent; points: {pointNumber: number}[] }) => void): void;
  on(name: 'plotly_relayout', callback: (changes: Options) => void): void;
}
// Plotly.js is served by Flask from the installed Python package.
declare const Plotly: {
  newPlot(el: Graph, data: Options[], layout: Options, config: Options): Promise<Graph>;
  update(el: Graph, data: Options, layout: Options): Promise<Graph>;
  relayout(el: Graph, update: Options): Promise<Graph>;
  restyle(el: Graph, update: Options): Promise<Graph>;
  purge(el: Graph): void;
  Plots: { resize(el: Graph): Promise<void> };
  downloadImage(el: Graph, options: Options): Promise<void>;
};

type Panel = { el: Graph; lines: Series[]; samples: PlotSamples[]; traces: ReturnType<typeof trace>[]; layout: Options; title: string };

function plotPosition(el: Graph, event: MouseEvent) {
  const axes = el.native?.axes ?? el._fullLayout;
  if (!axes) return;
  const rect = el.getBoundingClientRect();
  const x = (event.clientX - rect.left - axes.xaxis._offset) / axes.xaxis._length;
  const y = 1 - (event.clientY - rect.top - axes.yaxis._offset) / axes.yaxis._length;
  if (x >= 0 && x <= 1 && y >= 0 && y <= 1) return { axes, x, y };
}

// The right-hand axis carries the through variable. Position and angle
// keep their own panels so that neither shares an axis with velocity.
const overlays = [
  ['V', 'A'], ['activePower'], ['var'], ['VA'], ['Wb'], ['K', 'W'],
  ['Pa', 'm³/s'], ['m³'], ['massFlowPressure', 'kg/s'], ['J/kg'], ['kg'], ['J'],
  ['m'], ['m/s', 'N'], ['rad'], ['rad/s', 'N·m'], [''], ['W/K'], ['power'], ['lossPower'],
  ['controllerLog'],
];
const pairTitles = {
  electrical: 'viewer.mixed', thermal: 'viewer.thermalPair',
  isothermalLiquid: 'viewer.liquidPair', twoPhaseFluid: 'viewer.twoPhasePair',
  translational: 'viewer.translationalPair', rotational: 'viewer.rotationalPair',
  multibody: 'editor.controller.quaternion',
};

function groupLines(lines: Series[], arrangement: Arrangement) {
  // A quaternion always occupies one panel of its own, even in unit-based layouts.
  const separate = new Map<string, Series[]>();
  for (const line of lines) {
    if (arrangement !== 'individual' && !line.components) continue;
    const group = separate.get(line.signalKey);
    if (group) group.push(line);
    else separate.set(line.signalKey, [line]);
  }
  if (arrangement === 'individual') return [...separate.values()];
  // Keep power separate from the temperature / heat-flow graph despite sharing W.
  const groups = arrangement === 'overlay' ? overlays : Object.keys(waveformGroups).map(key => [key]);
  // Gas and two-phase pressures pair with mass flow.
  const panels = groups.map(group => lines.filter(s => {
    if (s.components || s.parameter) return false;
    if (s.type === 'ControllerLog') return group.includes('controllerLog');
    if (isPower(s)) return group.includes(powerGroup(s));
    const massFlow = arrangement === 'overlay' && s.unit === 'Pa'
      && (isTwoPhaseFluid(s.type) || s.type === 'TwoPhaseFluidSensor' || (isGas(s.type) && s.quantity !== 'pfuel'));
    return group.includes(massFlow ? 'massFlowPressure' : s.unit);
  }));
  // A parameter symbol can have different meanings, even with the same unit
  // (e.g. voltage and amplitude). Group by a fixed locale across language changes.
  const parameters = new Map<string, Series[]>();
  for (const line of lines) {
    if (!line.parameter) continue;
    const key = line.quantity + ' ' + withUnit(quantityLabel(line, 'en'), line.unit);
    const group = parameters.get(key);
    if (group) group.push(line);
    else parameters.set(key, [line]);
  }
  return [...panels.filter(group => group.length), ...separate.values(), ...parameters.values()];
}

function panelName(lines: Series[]) {
  const [first] = lines;
  if (!first.parameter && lines.some(s => s.unit !== first.unit)) {
    if (lines.some(isEnthalpyFlow)) return t('viewer.liquidEnergyPair');
    if (lines.some(s => s.unit === 'kg/s')) return t(lines.some(s => s.quantity === 'dp') ? 'viewer.massFlowPair' : 'viewer.twoPhasePair');
    return t(pairTitles[quantities[first.unit].domain]);
  }
  if (isPower(first) && lines.some(s => quantityLabel(s) !== quantityLabel(first))) return withUnit(t('viewer.power'), first.unit);
  if (!first.parameter && lines.some(s => s.quantity !== first.quantity) && lines.some(hasNamedSignals)) {
    if (first.unit === '') return t(lines.every(isQuality) ? 'editor.controller.x' : 'viewer.dimensionless');
    if (first.unit === 'Wb' && lines.some(s => s.quantity === 'flux')) {
      return withUnit(t('editor.controller.flux') + ' / ' + t('viewer.fluxLinkage'), first.unit);
    }
    if (lines.some(isEnthalpyFlow)) {
      return withUnit(t(lines.every(isEnthalpyFlow) ? 'viewer.enthalpyFlow' : 'viewer.energyFlow'), first.unit);
    }
    return withUnit(t(quantities[first.unit].label), first.unit);
  }
  const both = lines.some(s => s.difference !== first.difference);
  const label = both && first.unit === 'K' ? t('viewer.temperatures') : quantityLabel(first, undefined, !both && first.difference);
  return withUnit(label, first.unit);
}

const styleTitle = (line: Series) => t('viewer.editStyle', { name: nameOf(line) });
const axisStyle = {
  showgrid: true, mirror: true, showline: true, ticks: 'outside', ticklen: 4, automargin: true,
  showspikes: true, spikecolor: '#8491a6', spikedash: 'dot', spikethickness: 1, spikemode: 'across',
};

function plotStyle() {
  const c = plotTheme();
  return {
    layout: {
      paper_bgcolor: c.background, plot_bgcolor: c.background,
      hoverlabel: { bgcolor: c.hover, bordercolor: c.border, font: { size: 12, color: c.text } },
      font: { family: '"Segoe UI", Arial, "Noto Sans CJK JP", sans-serif', color: c.text, size: 12 },
    },
    axis: {
      gridcolor: c.grid, zerolinecolor: c.zero, linecolor: c.axis, tickcolor: c.axis,
      tickfont: { color: c.tick, size: 12 },
    },
  };
}

function trace(line: Series, samples: PlotSamples, secondary: boolean) {
  const markers = !!line.marker || line.values.length === 1;
  const color = lineColor(line);
  return {
    type: 'scatter', ...samples.view(), name: escape(line.label),
    yaxis: secondary ? 'y2' : 'y', mode: markers ? 'lines+markers' : 'lines',
    line: { color, width: 2.3, dash: line.dash, shape: samples.stepped ? 'hv' : 'linear' },
    marker: { color, symbol: line.marker || 'circle', size: 6, maxdisplayed: 100 },
    hovertemplate: '%{y:.7~g}' + (line.unit ? ' ' + line.unit : '') + '<extra>%{fullData.name}</extra>',
  };
}

function verticalAxis(traces: ReturnType<typeof trace>[], axis: 'y' | 'y2') {
  const series = traces.filter(s => s.yaxis === axis);
  const level = series[0].y[0];
  // Plotly pads a constant by ±1, hiding small nonzero levels on the zero line.
  // The sampled traces retain extrema, so even a short pulse prevents this fit.
  if (level !== 0 && Math.abs(level) < 1 && series.every(s => s.y.every(v => v === level))) {
    return { ...axisStyle, rangemode: 'tozero', minexponent: 6 };
  }
  return { ...axisStyle };
}

export function saveFile(filename: string, content: string | BlobPart[], type: string) {
  const link = document.createElement('a');
  link.download = filename;
  link.href = URL.createObjectURL(new Blob(typeof content === 'string' ? [content] : content, { type }));
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

// Offline HTML uses Plotly's own toolbar. Its dictionary keys are the English
// labels, and the braces around the cloud service name mark a link in Plotly.
function exportConfig() {
  const locale = language();
  const keys = [
    'viewer.plotly.download', 'viewer.plotly.preparing', 'viewer.plotly.success', 'viewer.plotly.failure',
    'viewer.plotly.zoom', 'viewer.plotly.pan', 'viewer.plotly.zoomIn', 'viewer.plotly.zoomOut',
    'viewer.plotly.box', 'viewer.plotly.lasso', 'viewer.plotly.auto', 'ui.resetAxes',
    'viewer.plotly.zoomTip', 'viewer.plotly.legendTip', 'viewer.plotly.shareChart',
    'viewer.plotly.shareTitle', 'viewer.plotly.shareBody', 'viewer.plotly.account',
    'viewer.cancel', 'viewer.plotly.share',
  ];
  const values = { cloud: '{Plotly Cloud}' };
  const dictionary = Object.fromEntries(keys.map(key => [t(key, values, 'en'), t(key, values)]));
  return { responsive: true, scrollZoom: true, displaylogo: false, locale, locales: { [locale]: { dictionary } } };
}

export class Charts {
  private readonly container = $('#graphs');
  private panels: Panel[] = [];
  private lines: Series[] = [];
  private x: Axis = { title: '', values: new Float64Array() };
  private mode: 'zoom' | 'pan' = 'zoom';
  private measuring = false;
  private points: (number | undefined)[] = [];
  private notified = false;
  private resize = new ResizeObserver(entries => {
    for (const entry of entries) {
      const el = entry.target as Graph;
      if (el.native) el.native.draw();
      else if (el._fullLayout && el.clientHeight && el.clientWidth) void Plotly.Plots.resize(el);
    }
  });

  constructor(private edit: (signalKey: string, key: string) => void) {
    $('#zoom').onclick = () => this.setMode('zoom');
    $('#pan').onclick = () => this.setMode('pan');
    $('#fit').onclick = () => {
      for (const { el } of this.panels) {
        if (el.native) {
          el.native.fit();
          continue;
        }
        if (!el._fullLayout) continue;
        const changes: Options = { 'xaxis.autorange': true, 'yaxis.autorange': true };
        if (el._fullLayout?.yaxis2) changes['yaxis2.autorange'] = true;
        void Plotly.relayout(el, changes);
      }
    };
    this.setMode('zoom');
    $('#measure').onclick = () => this.measure(!this.measuring);
    $('#exit-measure').onclick = () => this.measure(false);
    $('#reset-points').onclick = () => this.measure(true);
  }

  private setMode(mode: 'zoom' | 'pan') {
    this.mode = mode;
    for (const tool of ['zoom', 'pan']) $('#' + tool).setAttribute('aria-pressed', String(tool === mode));
    for (const { el } of this.panels) {
      if (!el.native && el._fullLayout) void Plotly.relayout(el, { dragmode: mode });
    }
  }

  draw(lines: Series[], x: Axis, arrangement: Arrangement) {
    this.resize.disconnect();
    for (const { el } of this.panels) {
      if (!el.native && el._fullLayout) Plotly.purge(el);
    }
    this.container.replaceChildren();
    this.panels = [];
    this.lines = lines;
    this.x = x;
    this.container.hidden = !lines.length;
    $<HTMLButtonElement>('#export').disabled = true;
    for (const id of ['zoom', 'pan', 'fit', 'measure']) {
      $<HTMLButtonElement>('#' + id).disabled = !lines.length;
    }
    this.measure(this.measuring && !!lines.length);
    if (!lines.length) return;
    const groups = groupLines(lines, arrangement);
    this.container.className = groups.length > 1 ? arrangement : '';
    for (const [index, group] of groups.entries()) {
      this.panels.push(this.panel(group, arrangement === 'individual' ? index : undefined));
    }
    return Promise.all(this.panels.map(panel => this.render(panel)));
  }

  // Only change labels. A full draw would reset zoom, cursors and sampled views.
  translate() {
    if (!this.x.key) this.x.title = t('viewer.time');
    for (const panel of this.panels) {
      const { el, lines, layout } = panel;
      const card = el.parentElement!;
      panel.title = panelName(lines);
      card.querySelector('h3 span')!.textContent = panel.title;
      card.querySelectorAll<HTMLButtonElement>('.legend button').forEach((button, i) => {
        button.title = styleTitle(lines[i]);
      });
      if (this.x.key) continue;
      if (el.native) el.native.draw();
      else if (el._fullLayout) void Plotly.relayout(el, { 'xaxis.title.text': this.x.title });
      else (layout.xaxis as { title: Options }).title.text = this.x.title;
    }
    this.readout();
  }

  retheme() {
    const style = plotStyle();
    for (const { el, lines, traces, layout } of this.panels) {
      const colors = lines.map(lineColor);
      el.parentElement!.querySelectorAll<HTMLElement>('.legend i').forEach((swatch, i) => {
        swatch.style.background = colors[i];
      });
      if (el.native) {
        el.native.draw();
        continue;
      }
      // Update just the colors, keeping zoom, drag mode and sampled data intact.
      const changes: Options = { ...style.layout };
      for (const name of ['xaxis', 'yaxis', 'yaxis2']) {
        if (!layout[name]) continue;
        for (const [key, value] of Object.entries(style.axis)) changes[name + '.' + key] = value;
      }
      if (el._fullLayout) {
        void Plotly.update(el, { 'line.color': colors, 'marker.color': colors }, changes);
      } else {
        // Plotly may still be loading when the editor changes themes.
        Object.assign(layout, style.layout);
        for (const name of ['xaxis', 'yaxis', 'yaxis2']) {
          if (layout[name]) Object.assign(layout[name], style.axis);
        }
        traces.forEach((s, i) => { s.line.color = s.marker.color = colors[i]; });
      }
    }
    if (this.points.length) this.updatePoints();
  }

  private async render({ el, lines, samples, traces, layout }: Panel) {
    try {
      if (recovery) {
        await recovery;
        if (!el.isConnected) return;
      }
      await Plotly.newPlot(el, traces, layout, {
        displayModeBar: false, scrollZoom: false, doubleClick: 'autosize', showTips: false,
      });
      if (!el.isConnected) return;
      if (samples[0].reduced) {
        let frame = 0;
        el.on('plotly_relayout', changes => {
          if (!Object.keys(changes).some(key => key.startsWith('xaxis.range') || key === 'xaxis.autorange')) return;
          cancelAnimationFrame(frame);
          frame = requestAnimationFrame(() => {
            if (!el.isConnected || !el._fullLayout) return;
            const views = samples.map(sample => sample.view(el._fullLayout!.xaxis.range));
            void Plotly.restyle(el, { x: views.map(v => v.x), y: views.map(v => v.y) });
          });
        });
      }
      // Plotly also counts right presses towards its double-click zoom reset.
      el.addEventListener('mousedown', event => {
        if (this.measuring && event.button === 2 && plotPosition(el, event)) event.stopPropagation();
      }, { capture: true });
      el.on('plotly_click', ({ event, points }) => {
        if (event.button !== 0 || !points.length) return;
        // The click position is more current than Plotly's throttled hover sample.
        this.pick(el, event, 0, points[0].pointNumber);
      });
    } catch (error) {
      if (!el.isConnected) return;
      if (!this.notified) {
        this.notified = true;
        console.warn(t('viewer.svg'), error);
        toast(t('viewer.svg'));
      }
      el.className = 'plot';
      const badge = document.createElement('span');
      badge.className = 'svg-badge';
      badge.textContent = 'SVG';
      badge.dataset.i18nTitle = 'viewer.svgHint';
      badge.title = t('viewer.svgHint');
      el.parentElement!.querySelector('h3')!.append(badge);
      el.native = new NativePlot(el, this.x, lines, samples, event => this.pick(el, event, 0), () => this.mode === 'pan');
    }
    this.resize.observe(el);
    el.addEventListener('contextmenu', event => {
      if (event.button === 2) this.pick(el, event, 1);
    }, { capture: true });
    el.addEventListener('wheel', e => this.wheel(el, e), { capture: true, passive: false });
  }

  private pick(el: Graph, event: MouseEvent, cursor: 0 | 1, initial = 0) {
    if (!this.measuring) return;
    const position = plotPosition(el, event);
    if (!position) return;
    if (event.type === 'contextmenu') event.preventDefault();
    const [low, high] = position.axes.xaxis.range;
    this.points[cursor] = nearestIndex(this.x, low + position.x * (high - low), initial);
    this.updatePoints();
  }

  private panel(lines: Series[], individualIndex?: number): Panel {
    const left = lines.find(s => !isFlow(s));
    const right = lines.find(isFlow);
    const mixed = !!left && !!right;
    const title = panelName(lines);
    const card = document.createElement('section');
    card.className = 'plot-card';
    if (lines[0].components) card.classList.add('quaternion-panel');
    if (individualIndex !== undefined) {
      // Fill each 3×3 grid down columns, then start a new grid below it.
      const row = Math.floor(individualIndex / 9) * 3 + individualIndex % 3;
      const column = Math.floor(individualIndex / 3) % 3;
      card.style.gridRow = String(row + 1);
      card.style.gridColumn = String(column + 1);
    }
    card.innerHTML = `<div class="plot-heading"><h3><span></span></h3><div class="legend"></div>
      <button class="camera" data-i18n-title="viewer.saveImage" data-i18n-aria-label="viewer.saveImage"
        title="${t('viewer.saveImage')}" aria-label="${t('viewer.saveImage')}">${icon('camera')}</button></div>`;
    card.querySelector('h3 span')!.textContent = title;
    for (const line of lines) {
      const button = document.createElement('button');
      button.title = styleTitle(line);
      const label = mixed ? withUnit(line.label, line.unit) : line.label;
      button.innerHTML = '<i></i><span>' + escape(label) + '</span>';
      button.querySelector('i')!.style.background = lineColor(line);
      button.onclick = () => this.edit(line.signalKey, line.key);
      card.querySelector('.legend')!.append(button);
    }
    const el = document.createElement('div') as Graph;
    el.className = 'plot';
    card.append(el);
    this.container.append(card);
    // Hold discrete signals until the next sample when plotting against time.
    const samples = lines.map(s => {
      const switched = (s.quantity === 'v' && (s.type === 'PulseGenerator' || s.type === 'Comparator'))
        || (s.quantity === 'M' && s.type === 'FrictionClutch');
      return new PlotSamples(this.x.values, s.values, !this.x.key && (s.type === 'ControllerLog' || s.parameter || switched));
    });
    const traces = lines.map((s, i) => trace(s, samples[i], mixed && isFlow(s)));
    const style = plotStyle();
    const layout: Options = {
      ...style.layout,
      autosize: true, showlegend: false, dragmode: this.mode,
      margin: { l: 62, r: mixed ? 65 : 26, b: 51, t: 10 },
      hovermode: 'x unified', hoverdistance: -1,
      xaxis: { ...axisStyle, ...style.axis, title: { text: escape(this.x.title), standoff: 8 }, hoverformat: '.7~g' },
      yaxis: { ...verticalAxis(traces, 'y'), ...style.axis, ...(mixed ? { title: { text: left.unit } } : { nticks: 7 }) },
    };
    if (mixed) {
      layout.yaxis2 = { ...verticalAxis(traces, 'y2'), ...style.axis, showgrid: false, overlaying: 'y', side: 'right', title: { text: right.unit } };
    }
    card.querySelector<HTMLButtonElement>('.camera')!.onclick = async () => {
      try {
        if (el.native) await el.native.png();
        else {
          await Plotly.relayout(el, { showlegend: true, 'yaxis.title.text': mixed ? left.unit : panelName(lines) });
          try {
            await Plotly.downloadImage(el, { format: 'png', filename: 'plot', scale: 2 });
          } finally {
            await Plotly.relayout(el, { showlegend: false, 'yaxis.title.text': mixed ? left.unit : '' });
          }
        }
      } catch {
        toast(t('viewer.imageError'), true);
      }
    };
    return { el, lines, samples, traces, layout, title };
  }

  // Match the reference plotter: horizontal wheel zoom is shared by all panels.
  private wheel(el: Graph, event: WheelEvent) {
    if (event.ctrlKey || event.metaKey) return;
    const position = plotPosition(el, event);
    if (!position) return;
    const { axes, x, y } = position;
    event.preventDefault();
    const scale = (axis: Scale, position: number): [number, number] => {
      const [lo, hi] = axis.range;
      const pivot = lo + (hi - lo) * position;
      const factor = event.deltaY > 0 ? 1.2 : 1 / 1.2;
      return [pivot + (lo - pivot) * factor, pivot + (hi - pivot) * factor];
    };
    if (event.shiftKey) {
      if (el.native) {
        axes.yaxis.range = scale(axes.yaxis, y);
        if (axes.yaxis2) axes.yaxis2.range = scale(axes.yaxis2, y);
        el.native.draw();
        return;
      }
      const changes: Options = { 'yaxis.range': scale(axes.yaxis, y) };
      if (axes.yaxis2) changes['yaxis2.range'] = scale(axes.yaxis2, y);
      void Plotly.relayout(el, changes);
    } else {
      const range = scale(axes.xaxis, x);
      for (const panel of this.panels) {
        const native = panel.el.native;
        if (native) {
          native.axes.xaxis.range = range;
          native.draw();
        } else if (panel.el._fullLayout) void Plotly.relayout(panel.el, { 'xaxis.range': range });
      }
    }
  }

  private measure(on: boolean) {
    this.measuring = on;
    this.points = [];
    $('#measure').setAttribute('aria-pressed', String(on));
    $('#readout').hidden = !on;
    this.updatePoints();
  }

  private updatePoints() {
    const colors = plotTheme().cursors;
    const positions = this.points.flatMap((index, i) =>
      index === undefined ? [] : [{ x: this.x.values[index], color: colors[i] }]);
    const shapes = positions.map(({ x, color }) => ({
      type: 'line', x0: x, x1: x, y0: 0, y1: 1, xref: 'x', yref: 'paper',
      line: { color, width: 1.7, dash: 'dash' },
    }));
    for (const { el } of this.panels) {
      if (el.native) el.native.cursors(positions);
      else if (el._fullLayout) void Plotly.relayout(el, { shapes });
    }
    this.readout();
  }

  private readout() {
    const [a, b] = this.points;
    const row = (label: string, values: Float64Array, abs = false) => {
      const value = (index?: number) => index === undefined ? '—' : number(values[index]);
      const diff = a === undefined || b === undefined ? undefined : values[b] - values[a];
      return '<tr><th>' + escape(label) + '</th><td>' + value(a) + '</td><td>' + value(b) +
        '</td><td>' + (diff === undefined ? '—' : number(abs ? Math.abs(diff) : diff)) + '</td></tr>';
    };
    $('#values').innerHTML = `<thead><tr><th>${t('viewer.variable')}</th><th>C1</th><th>C2</th>
      <th>${t('viewer.difference')}</th></tr></thead><tbody>` +
      row(this.x.title, this.x.values, true) + this.lines.map(s => row(withUnit(s.label, s.unit), s.values)).join('') + '</tbody>';
  }

  csv(filename: string, time: Float64Array) {
    const columns = this.x.key && !this.lines.some(s => s.key === this.x.key) ? [this.x, ...this.lines] : this.lines;
    // Controller log names can contain commas and quotes.
    const header = ['time', ...columns.map(({ key = '' }) => /[",\r\n]/.test(key) ? '"' + key.replaceAll('"', '""') + '"' : key)];
    const parts: BlobPart[] = [header.join(',')];
    // Export every sample without building a single multi-million-row string.
    const encoder = new TextEncoder();
    const batch = 8192;
    for (let start = 0; start < time.length; start += batch) {
      const rows = Array.from(time.subarray(start, start + batch),
        (t, i) => [t, ...columns.map(s => s.values[start + i])].join(','));
      parts.push(encoder.encode('\r\n' + rows.join('\r\n')));
    }
    saveFile(filename + '.csv', parts, 'text/csv');
  }

  async html(filename: string) {
    // The exported file must continue working offline away from the local server.
    const header = () => `<!doctype html><html lang="${language()}"><meta charset="utf-8"><title>${escape(filename)}</title>
      <style>body{background:${plotTheme().background};color:${plotTheme().text}}</style>`;
    if (this.panels.some(p => p.el.native)) {
      const body = this.panels.map(({ el, lines, title }) => {
        const labels = lines.map(s => `<span style="color:${lineColor(s)}">${escape(withUnit(s.label, s.unit))}</span>`);
        return `<h3>${title} &nbsp; ${labels.join(' &nbsp; ')}</h3>` + el.querySelector('svg')!.outerHTML;
      }).join('');
      saveFile(filename + '.html', header() + '<style>svg{max-width:100%;height:auto}</style>' + body, 'text/html');
      return;
    }
    const bundle = await plotlySource();
    const plots = this.panels.map(p => ({ data: p.traces, layout: {
      ...p.layout, showlegend: true, height: 420, title: { text: p.title },
      margin: { l: 75, r: 65, t: 55, b: 55 },
    } }));
    const data = JSON.stringify({ plots, config: exportConfig() }, (_, v) => v instanceof Float64Array ? Array.from(v) : v)
      .replaceAll('<', '\\u003c');
    saveFile(filename + '.html', header() + '<script>' + bundle + '</script><body><script>const {plots,config}=' + data +
      ';for(const p of plots)Plotly.newPlot(document.body.appendChild(document.createElement("div")),' +
      'p.data,p.layout,config)</script>', 'text/html');
  }
}
