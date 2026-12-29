import { engineChoices } from './engine-fields.js';
import { gearTableChoices } from './gear-fields.js';
import { t } from './i18n.js';
import { format, interpolate, isAxis, isVector, parse, pchipSlopes, plotHeatMap, plotLookup } from './lookup-plot.js';
import { Block, catalog, model, ParameterArray, scalarParameters } from './model.js';
import { parameterKey } from './symbols.js';
import { $, dialog, icon, modal } from './ui.js';

const rpmPerRad = 30 / Math.PI;
const fuelKeys = ['fuelTable', 'bsfcTable', 'pressureBsfcTable'];
const fuelAxis = (key: string) => key === 'pressureBsfcTable' ? 'pressureTable' : 'fuelTorqueTable';
const text = (key: string) => t('editor.engine.' + key);
const rounded = (n: number) => +n.toPrecision(6);

function curve(axis: number[], values: number[], smooth: boolean) {
  const slopes = smooth && axis.length >= 3 ? pchipSlopes(axis, values) : undefined;
  return (at: number) => interpolate(axis, values, at, slopes);
}

function mapColumns(speed: number[], load: number[], data: number[][], smooth: boolean) {
  const rows = data.map(row => curve(load, row, smooth));
  return (at: number) => curve(speed, rows.map(sample => sample(at)), smooth);
}

// Torque and power share a speed axis. The fuel maps also share a speed axis,
// and two share a torque axis. Preserve unaffected data and resample only when
// an axis has actually changed. As in the solver, interpolate load before speed.
function resample(previous: Block['parameters'], next: Block['parameters'], key: string) {
  const changed = (axis: string) => JSON.stringify(previous[axis]) !== JSON.stringify(next[axis]);
  if (!fuelKeys.includes(key)) {
    if (!changed('speedTable')) return;
    const other = key === 'powerTable' ? 'torqueTable' : 'powerTable';
    const sample = curve(previous.speedTable as number[], previous[other] as number[], !!previous.interpolation);
    next[other] = (next.speedTable as number[]).map(sample);
    return;
  }
  const speeds = next.fuelSpeedTable as number[], smooth = !!previous.fuelInterpolation;
  for (const other of fuelKeys) {
    const axis = fuelAxis(other);
    if (other === key || !(changed('fuelSpeedTable') || changed(axis))) continue;
    const sample = mapColumns(previous.fuelSpeedTable as number[], previous[axis] as number[], previous[other] as number[][], smooth);
    const columns = (next[axis] as number[]).map(sample);
    next[other] = speeds.map(rpm => columns.map(sample => sample(rpm)));
  }
}

function polynomial(p: Record<string, number>) {
  let peak = p.powerSpeed;
  let [a, b, c] = p.engineType === 1 ? [.6526, 1.6948, -1.3474] : [1, 1, -1];
  if (p.engineType === 2) {
    const ratio = p.maxTorque * p.torqueSpeed / rpmPerRad / p.maxPower;
    peak = p.maxPower / p.maxTorque * rpmPerRad * (3 + Math.sqrt(9 - 8 * ratio)) / 4;
    const r = p.torqueSpeed / peak;
    [a, b, c] = [(3 - 4*r) / (2*(1 - r)), r / (1 - r), -.5 / (1 - r)];
  }
  const torque = (rpm: number) => {
    const x = rpm / peak;
    return Math.max(0, p.maxPower * rpmPerRad / peak * (a + x * (b + c*x)));
  };
  return { torque, peak };
}

function plotPerformance(chart: SVGSVGElement, result: HTMLElement, parameters: Block['parameters'],
                         label: (key: string) => string, power: boolean) {
  const p = scalarParameters(parameters), speed = parameters.speedTable as number[];
  const { torque, peak } = polynomial(p);
  const tabular = curve(speed, (p.model === 2 ? parameters.powerTable : parameters.torqueTable) as number[], !!p.interpolation);
  const stop = p.maxSpeed + p.stallThreshold;
  const step = (n: number) => {
    const x = Math.max(0, Math.min(1, n / p.stallThreshold));
    return x * x * (3 - 2*x);
  };
  const available = (rpm: number) => {
    if (!rpm) return 0;
    const value = !p.model ? torque(rpm) : p.model === 2 ? tabular(rpm) * rpmPerRad / rpm : tabular(rpm);
    return value * step(rpm - p.stallSpeed + p.stallThreshold) * step(stop - rpm);
  };
  const valueAt = (rpm: number) => available(rpm) * (power ? rpm / rpmPerRad / 1000 : 1);
  // Include all in-range knots and limits even for narrow transition bands.
  const knots = p.model ? speed : [peak, p.torqueSpeed];
  const axis = [...new Set([...Array.from({ length: 251 }, (_, i) => stop * i / 250),
    p.stallSpeed - p.stallThreshold, p.stallSpeed, p.maxSpeed, ...knots.filter(rpm => rpm <= stop)])].sort((a, b) => a - b);
  const { mark, pick } = plotLookup(chart, axis, [axis.map(valueAt)], label('speedTable'),
    [power ? 'kW' : 'N·m'], power ? 'kW' : 'N·m', undefined, 'sampled');
  const probe = (rpm: number) => {
    mark(rpm, valueAt(rpm));
    result.textContent = `${rounded(rpm)} rpm  →  ${rounded(available(rpm))} N·m  ·  ${rounded(available(rpm) * rpm / rpmPerRad / 1000)} kW`;
  };
  probe(Math.min(p.maxSpeed, p.model ? speed[Math.floor(speed.length / 2)] : peak));
  pick(probe);
}

export function editEngine(block: Block, fuel: boolean) {
  const p = scalarParameters(block.parameters);
  const polynomialOnly = !fuel && !p.model;
  const dataKey = fuel ? fuelKeys[p.fuelModel - 2] : p.model === 2 ? 'powerTable' : 'torqueTable';
  const keys = fuel ? ['fuelSpeedTable', fuelAxis(dataKey), dataKey] : polynomialOnly ? [] : ['speedTable', dataKey];
  const mode = fuel ? 'fuelInterpolation' : 'interpolation';
  const field = (key: string) => catalog.get(block.type)!.parameters.find(p => p.name === key)!;
  const label = (key: string) => {
    const { unit } = field(key);
    return t(parameterKey(block.type, key)) + (unit ? ` [${unit}]` : '');
  };
  const title = fuel ? text('editFuel') : polynomialOnly ? text('preview') : text('edit');
  const details = ['maxPower', 'powerSpeed', ...(p.engineType === 2 ? ['maxTorque', 'torqueSpeed'] : []),
    'maxSpeed', 'stallSpeed', 'stallThreshold'];
  const content = polynomialOnly ? `<h3>${t('editor.mechanical.' + engineChoices.engineType[p.engineType])}</h3>
    ${details.map(key => `<label>${label(key)} <code>${key === 'powerSpeed' ? rounded(polynomial(p).peak) : p[key]}</code></label>`).join('')}`
    : `<p>${text('resample')}</p>${keys.map((key, i) => `<label>${label(key)} <code>${key}</code>
      <textarea data-param="${key}" rows="${fuel && i === 2 ? 7 : 2}" spellcheck="false" aria-describedby="engine-error"
        ${i === 0 ? 'autofocus' : ''}>${format(block.parameters[key] as ParameterArray)}</textarea></label>`).join('')}
      <div class="curve-modes"><label>${label(mode)}<span class="input solver">
        <select id="engine-interpolation" name="${mode}">${gearTableChoices.interpolation.map((option, i) =>
          `<option value="${i}" ${p[mode] === i ? 'selected' : ''}>${t('editor.mechanical.' + option)}</option>`).join('')}
        </select>${icon('down')}</span></label></div>`;
  modal(`${title} · ${block.name}`, `<div id="engine-editor" class="curve-editor">
    <div class="curve-tables">
      <p>${text(fuel ? 'mapHint' : 'fullThrottle')}</p>${content}
      <p id="engine-error" role="alert" hidden></p>
    </div>
    <section class="curve-preview">
      ${fuel ? `<h3 id="engine-quantity">${label(dataKey)}</h3>` : ''}
      <span class="input solver"><select id="engine-curve" aria-label="${fuel ? label('fuelSpeedTable') : text('performance')}">
        ${fuel ? '' : `<option value="torque">${label('torqueTable')}</option>
        <option value="power" ${p.model === 2 ? 'selected' : ''}>${t(parameterKey(block.type, 'powerTable'))} [kW]</option>`}
      </select>${icon('down')}</span>
      <svg class="lookup-plot" id="engine-chart" role="img"></svg>
      <output></output>
    </section>
  </div>
  <div class="buttons">
    ${polynomialOnly ? `<button id="engine-cancel" class="primary">${t('ui.close')}</button>`
      : `<button id="engine-reset" class="curve-reset">${icon('undo')}${t('editor.battery.reset')}</button>
        <button id="engine-cancel" class="secondary">${t('editor.cancel')}</button>
        <button id="engine-apply" class="primary">${t('editor.battery.apply')}</button>`}
  </div>`);
  const inputs = [...dialog.querySelectorAll<HTMLTextAreaElement>('.curve-tables textarea')];
  const interpolation = dialog.querySelector<HTMLSelectElement>('#engine-interpolation');
  const choice = $<HTMLSelectElement>('#engine-curve');
  const chart = $<SVGSVGElement>('#engine-chart');
  const result = $('.curve-preview output');
  const error = $('#engine-error');
  const apply = dialog.querySelector<HTMLButtonElement>('#engine-apply');
  function preview() {
    const next = { ...block.parameters };
    const smooth = interpolation?.value === '1';
    function invalid(message: string) {
      error.hidden = false;
      error.textContent = message;
      if (apply) apply.disabled = true;
      chart.replaceChildren();
      result.textContent = '';
    }
    if (apply) apply.disabled = false;
    error.hidden = true;
    if (interpolation) {
      const values = inputs.map(input => parse(input.value)), axes = values.slice(0, -1), data = values.at(-1);
      if (!axes.every(isAxis) || axes.some(axis => axis[0] < 0)) return invalid(text('invalidAxis'));
      if (smooth && axes.some(axis => axis.length < 3)) return invalid(t('editor.mechanical.smoothMinimum'));
      const count = axes[0].length;
      const row = (v: unknown) => isVector(v) && v.length === axes.at(-1)!.length && v.every(n => n >= 0);
      if (fuel) {
        if (!Array.isArray(data) || data.length !== count || !data.every(row)) {
          return invalid(t('editor.engine.invalidMap', { rows: count, columns: axes[1].length }));
        }
      } else if (!row(data)) return invalid(t('editor.engine.invalidCurve', { count }));
      next[mode] = Number(smooth);
      keys.forEach((key, i) => next[key] = values[i] as ParameterArray);
    }
    if (fuel) {
      const speed = next.fuelSpeedTable as number[], load = next[keys[1]] as number[];
      const current = choice.value;
      choice.innerHTML = `<option value="map">${text('map')}</option>`
        + (p.fuelModel > 2 ? `<option value="flow">${text('flowMap')}</option>` : '')
        + speed.map(rpm => `<option value="${rpm}">${rpm} rpm</option>`).join('');
      choice.value = current;
      if (!choice.value) choice.value = String(speed[Math.floor(speed.length / 2)]);
      const flow = choice.value === 'flow', quantity = flow ? 'fuelTable' : dataKey;
      const matrix = next[dataKey] as number[][], unit = field(quantity).unit, loadUnit = field(keys[1]).unit;
      $('#engine-quantity').textContent = label(quantity);
      if (choice.value === 'map' || flow) {
        const columnAt = mapColumns(speed, load, matrix, smooth);
        const sample = (at: number) => {
          const column = columnAt(at);
          // Convert pressure to shaft torque, and g/kWh times power in W to g/s.
          const torque = p.fuelModel === 4 ? at * p.displacement / (2000 * Math.PI * p.revolutions) : at;
          return flow ? (rpm: number) => column(rpm) * torque * rpm / rpmPerRad / 3.6e6 : column;
        };
        plotHeatMap(chart, load, speed, label(keys[1]), label(keys[0]), unit, sample, (at, rpm, value) => {
          result.textContent = `${rounded(rpm)} rpm  ·  ${rounded(at)} ${loadUnit}  →  ${rounded(value)} ${unit}`;
        });
      } else {
        const values = matrix[speed.indexOf(Number(choice.value))];
        const { mark, pick, valueAt } = plotLookup(chart, load, [values], label(keys[1]), [label(dataKey)], unit,
          undefined, smooth ? 'smooth' : 'linear');
        const probe = (at: number) => {
          const y = valueAt(at);
          mark(at, y);
          result.textContent = `${rounded(at)} ${loadUnit}  →  ${rounded(y)} ${unit}`;
        };
        probe(load[Math.floor(load.length / 2)]);
        pick(probe);
      }
    } else plotPerformance(chart, result, next, label, choice.value === 'power');
    chart.setAttribute('aria-label', fuel ? $('#engine-quantity').textContent! : choice.selectedOptions[0].text);
    return next;
  }
  preview();
  choice.onchange = preview;
  $('#engine-cancel').onclick = () => dialog.close();
  if (!apply || !interpolation) return;
  $('.curve-tables').oninput = preview;
  $('#engine-reset').onclick = () => {
    inputs.forEach((input, i) => input.value = format(field(keys[i]).default as ParameterArray));
    interpolation.value = String(field(mode).default);
    preview();
  };
  apply.onclick = () => {
    const next = preview();
    if (!next || model.block !== block) return;
    resample(block.parameters, next, dataKey);
    dialog.close();
    if (JSON.stringify(next) !== JSON.stringify(block.parameters)) {
      model.update({ ...block, parameters: next });
      $(fuel ? '#edit-engine-fuel' : '#edit-engine-table').focus({ preventScroll: true });
    }
  };
}
