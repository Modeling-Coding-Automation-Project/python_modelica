import { plotLookup } from './lookup-plot.js';
import { Block, catalog, scalarParameters } from './model.js';
import { caption, quantity, section } from './property-fields.js';
import { isSpatialTire, parameterKey } from './symbols.js';
import { $ } from './ui.js';

function plot(id: string, label: string) {
  return `<div class="curve-preview">
    <span id="${id}-label">${caption('editor.tire.' + label)}</span>
    <svg id="${id}" class="lookup-plot" role="img" aria-labelledby="${id}-label"></svg>
    <output></output>
  </div>`;
}

export function tireFields(b: Block) {
  const values = scalarParameters(b.parameters);
  let contact = '', longitudinal = '', lateral = '';
  for (const { name, unit, displayUnit, default: fallback } of catalog.get(b.type)!.parameters) {
    const label = `${caption(parameterKey(b.type, name))} <span class="alias">(${name})</span>`;
    const field = quantity('param', name, label, values[name] ?? fallback, unit, { displayUnit });
    if (['B', 'C', 'D', 'E', 'Cx', 'relaxationX', 'vLow', 'slipMin', 'slipMax'].includes(name)) longitudinal += field;
    else if (['By', 'Cy', 'Dy', 'Ey', 'camberStiffness', 'relaxationY', 'trail'].includes(name)) lateral += field;
    else contact += field;
  }
  const hint = lateral ? 'editor.hint.MagicFormulaTire3D' : 'editor.hint.MagicFormulaTire';
  if (lateral && 'Cx' in values) {
    contact += `<p class="initial-note">${caption('editor.tire.previewLoad')} <span id="tire-load"></span></p>`;
  }
  return section('editor.parameters', contact + `<p class="initial-note">${caption(hint)}</p>`)
    + section('editor.tire.longitudinal', longitudinal + plot('tire-x', lateral ? 'pureX' : 'force'))
    + (lateral ? section('editor.tire.lateral', lateral + plot('tire-y', 'pureY')) : '');
}

// Pure slip in one direction. For a load-scaled brush, preview at the
// reference load, where Cx and Cy are the actual stiffnesses.
function pureForce(type: Block['type'], p: Record<string, number>, load: number, lateral: boolean, slip: number) {
  if ('B' in p) {
    const [B, C, D, E] = lateral ? [p.By, p.Cy, -p.Dy, p.Ey] : [p.B, p.C, p.D, p.E];
    const x = B * slip;
    return load * D * Math.sin(C * Math.atan(x - E * (x - Math.atan(x))));
  }
  if (!load || !p.muStatic) return 0;
  const s = lateral ? -Math.tan(slip) : slip;
  const demand = (lateral ? p.Cy : p.Cx) * Math.abs(s);
  if (type === 'BrushTire' || type === 'BrushTire3D') {
    const q = Math.min(1, demand / (3 * p.muStatic * load));
    return Math.sign(s) * (demand * (1 - q) ** 2 + p.muSliding * load * q ** 2 * (3 - 2 * q));
  }
  const limit = load * (p.muStatic - (p.muStatic - p.muSliding) * Math.min(1, Math.abs(s)));
  if (!limit) return 0;
  if (lateral) {
    const h = Math.max(0, 1 - demand / (3 * limit));
    return Math.sign(s) * Math.min(demand / 3, limit) * (1 + h + h * h);
  }
  return Math.sign(s) * (demand <= limit / 2 ? demand : limit * (1 - limit / (4 * demand)));
}

// A 3D tire's instantaneous normal load is unknown until simulation.
export function previewTire(b: Block) {
  const p = scalarParameters(b.parameters);
  const spatial = isSpatialTire(b.type);
  const load = spatial ? p.nominalLoad || 3000 : p.normalLoad;
  if (spatial && 'Cx' in p) $('#tire-load').textContent = load + ' N';
  function draw(lateral: boolean) {
    const chart = $<SVGSVGElement>(lateral ? '#tire-y' : '#tire-x');
    const [left, right] = lateral ? [-90, 90] : [p.slipMin, p.slipMax];
    const value = (s: number) => {
      const force = pureForce(b.type, p, load, lateral, lateral ? s * Math.PI / 180 : s);
      return spatial ? force / load : force;
    };
    const axis = Array.from({ length: 301 }, (_, i) => left + (right - left) * i / 300);
    const { mark, pick } = plotLookup(chart, axis, [axis.map(value)], lateral ? 'α [deg]' : 'κ',
      [lateral ? 'Fy' : 'Fx'], spatial ? '' : 'N', undefined, 'sampled');
    function probe(s: number) {
      const y = value(s);
      mark(s, y);
      chart.nextElementSibling!.textContent = `${+s.toPrecision(4)}${lateral ? '°' : ''} → ${+y.toPrecision(5)}${spatial ? '' : ' N'}`;
    }
    probe(lateral ? 5 : Math.min(.1, right));
    pick(probe);
  }
  draw(false);
  if (spatial) draw(true);
}
