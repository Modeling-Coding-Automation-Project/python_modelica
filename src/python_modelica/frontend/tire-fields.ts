import { plotLookup } from './lookup-plot.js';
import { Block, catalog, scalarParameters } from './model.js';
import { caption, quantity, section } from './property-fields.js';
import { parameterKey } from './symbols.js';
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
  for (const { name, unit, displayUnit } of catalog.get(b.type)!.parameters) {
    const label = `${caption(parameterKey(b.type, name))} <span class="alias">(${name})</span>`;
    const field = quantity('param', name, label, values[name], unit, { displayUnit });
    if (['B', 'C', 'D', 'E', 'vLow', 'slipMin', 'slipMax'].includes(name)) longitudinal += field;
    else if (['By', 'Cy', 'Dy', 'Ey', 'trail'].includes(name)) lateral += field;
    else contact += field;
  }
  return section('editor.parameters', contact + `<p class="initial-note">${caption('editor.hint.' + b.type)}</p>`)
    + section('editor.tire.longitudinal', longitudinal + plot('tire-x', lateral ? 'pureX' : 'force'))
    + (lateral ? section('editor.tire.lateral', lateral + plot('tire-y', 'pureY')) : '');
}

// Graph each direction in isolation. A 3D tire's instantaneous normal load
// is unknown until simulation, so plot force divided by load in that case.
export function previewTire(b: Block) {
  const p = scalarParameters(b.parameters);
  const spatial = b.type === 'MagicFormulaTire3D';
  function draw(lateral: boolean) {
    const chart = $<SVGSVGElement>(lateral ? '#tire-y' : '#tire-x');
    const [left, right] = lateral ? [-90, 90] : [p.slipMin, p.slipMax];
    const [B, C, D, E] = lateral ? [p.By, p.Cy, -p.Dy, p.Ey] : [p.B, p.C, p.D, p.E];
    const scale = spatial ? 1 : p.normalLoad;
    const value = (s: number) => {
      const x = B * (lateral ? s * Math.PI / 180 : s);
      return scale * D * Math.sin(C * Math.atan(x - E * (x - Math.atan(x))));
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
