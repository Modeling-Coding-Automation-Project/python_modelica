import { t } from './i18n.js';
import { Block, catalog, model, ParameterArray } from './model.js';
import { curveColor, format, interpolate, isAxis, isVector, parse, plotLookup } from './lookup-plot.js';
import { parameterKey } from './symbols.js';
import { $, dialog, icon, modal } from './ui.js';

const text = (name: string) => t('editor.battery.' + name);
const field = (name: string) => $<HTMLTextAreaElement>(`#battery-tables [data-param="${name}"]`);

interface Tables {
  socTable: number[];
  temperatureTable: number[];
  matrices: Record<string, number[][]>;
}

// Check just the displayed matrix for a live preview while the other tables are being resized.
function readTables(names: string[]): Tables | { name: string; error: string } {
  const socTable = parse(field('socTable').value);
  if (!isAxis(socTable)) return { name: 'socTable', error: text('axis') };
  if (socTable[0] < 0 || socTable.at(-1)! > 1) return { name: 'socTable', error: t('editor.invalid.fraction') };
  const temperatureTable = parse(field('temperatureTable').value);
  if (!isAxis(temperatureTable)) return { name: 'temperatureTable', error: text('axis') };
  if (temperatureTable[0] < 0) return { name: 'temperatureTable', error: text('temperature') };

  const rows = temperatureTable.length, columns = socTable.length;
  const matrices: Tables['matrices'] = {};
  for (const name of names) {
    const matrix = parse(field(name).value);
    if (!Array.isArray(matrix) || matrix.length !== rows || !matrix.every(isVector)
        || matrix.some(row => row.length !== columns)) {
      return { name, error: t('editor.battery.matrix', { rows, columns }) };
    }
    if (name !== 'EmTable' && matrix.some(row => row.some(n => n <= 0))) {
      return { name, error: text('positive') };
    }
    matrices[name] = matrix;
  }
  return { socTable, temperatureTable, matrices };
}

function plot(soc: number[], temperatures: number[], matrix: number[][], unit: string) {
  const labels = temperatures.map(temp => temp + ' K');
  $('#battery-legend').innerHTML = labels.map((label, i) =>
    `<span style="--curve:${curveColor(i)}">${label}</span>`).join('');
  const { mark, pick } = plotLookup($('#battery-chart'), soc, matrix, 'SOC', labels, unit, [0, 1]);
  const charge = $<HTMLInputElement>('#battery-charge'), temp = $<HTMLInputElement>('#battery-temperature');
  const result = $('#battery-value');
  function probe() {
    if (!charge.validity.valid || !temp.validity.valid) {
      mark();
      result.textContent = '—';
      return;
    }
    const s = charge.valueAsNumber;
    const value = interpolate(temperatures, matrix.map(row => interpolate(soc, row, s)), temp.valueAsNumber);
    result.textContent = `${+value.toPrecision(7)} ${unit}`;
    mark(s, value);
  }
  pick(s => {
    charge.value = String(+s.toFixed(4));
    probe();
  });
  temp.oninput = charge.oninput = probe;
  probe();
}

export function editBatteryTables(block: Block) {
  const entry = catalog.get(block.type)!;
  const initial = { ...entry.initial, ...block.initial };
  const tables = entry.parameters.filter(p => p.validation === 'batteryTable');
  const curves = tables.filter(p => Array.isArray(p.default) && Array.isArray(p.default[0]));
  const label = ({ name, unit }: typeof tables[number]) =>
    t(parameterKey(block.type, name)) + (unit ? ' [' + unit + ']' : '');
  modal(`${text('edit')} · ${block.name}`, `<div id="battery-editor">
    <div id="battery-tables">
      <p>${text('hint')}</p>
      ${tables.map(p => {
        const value = block.parameters[p.name] ?? p.default;
        if (!Array.isArray(value)) return '';
        return `<label>${label(p)} <code>${p.name}</code>
          <textarea data-param="${p.name}" spellcheck="false" rows="${Array.isArray(value[0]) ? 3 : 1}"
            aria-describedby="battery-error"${p.name === 'socTable' ? ' autofocus' : ''}>${format(value)}</textarea></label>`;
      }).join('')}
    </div>
    <section id="battery-preview" aria-label="${text('preview')}">
      <div class="battery-heading">
        <h3 id="battery-title"></h3>
        <div role="group" aria-label="${text('preview')}">
          ${curves.map(p => `<button data-curve="${p.name}" title="${label(p)}" aria-label="${label(p)}">
            ${p.name === 'tauTable' ? 'τ' : p.name.replace('Table', '')}</button>`).join('')}
        </div>
      </div>
      <p id="battery-message" role="status" hidden></p>
      <div id="battery-display">
        <div id="battery-legend"></div>
        <svg id="battery-chart" class="lookup-plot" role="img" aria-labelledby="battery-title battery-legend"></svg>
        <div class="battery-probe">
          <label>SOC<span class="input"><input type="number" id="battery-charge" value="${initial.soc}"
            step="any" required min="0" max="1"></span></label>
          <label>${text('probeT')} [K]<span class="input"><input type="number" id="battery-temperature"
            value="${initial.T}" step="any" required min="0"></span></label>
          <label>${text('value')}<output id="battery-value" for="battery-charge battery-temperature"></output></label>
        </div>
        <p>${text('probeHint')}</p>
      </div>
    </section>
  </div>
  <p id="battery-error" role="alert" hidden></p>
  <div class="buttons">
    <button id="battery-reset">${icon('undo')}${text('reset')}</button>
    <button id="battery-cancel" class="secondary">${t('editor.cancel')}</button>
    <button id="battery-apply" class="primary">${text('apply')}</button>
  </div>`);

  let selected = curves[0];
  function preview() {
    $('#battery-title').textContent = label(selected);
    for (const p of curves) {
      $(`[data-curve="${p.name}"]`).setAttribute('aria-pressed', String(p === selected));
      field(p.name).closest('label')!.classList.toggle('previewed', p === selected);
    }
    const data = readTables([selected.name]);
    $('#battery-display').hidden = 'error' in data;
    $('#battery-message').hidden = !('error' in data);
    if ('error' in data) {
      $('#battery-message').textContent = data.name + ' · ' + data.error;
    } else {
      plot(data.socTable, data.temperatureTable, data.matrices[selected.name], selected.unit);
    }
  }
  for (const p of curves) {
    const select = () => { selected = p; preview(); };
    $(`[data-curve="${p.name}"]`).onclick = () => {
      select();
      const fields = $('#battery-tables');
      if (fields.scrollHeight > fields.clientHeight) field(p.name).closest('label')!.scrollIntoView({ block: 'nearest' });
    };
    field(p.name).onfocus = select;
  }
  preview();

  const error = $('#battery-error');
  function clearError() {
    $('#battery-tables [aria-invalid]')?.removeAttribute('aria-invalid');
    error.hidden = true;
  }
  $('#battery-tables').oninput = () => { clearError(); preview(); };
  $('#battery-cancel').onclick = () => dialog.close();
  $('#battery-reset').onclick = () => {
    clearError();
    for (const p of tables) if (Array.isArray(p.default)) field(p.name).value = format(p.default);
    field('socTable').focus();
    preview();
  };
  $('#battery-apply').onclick = () => {
    clearError();
    const data = readTables(curves.map(p => p.name));
    if ('error' in data) {
      error.textContent = data.name + ' · ' + data.error;
      error.hidden = false;
      field(data.name).setAttribute('aria-invalid', 'true');
      field(data.name).focus();
      return;
    }
    const { socTable, temperatureTable, matrices } = data;
    const values: Record<string, ParameterArray> = { socTable, temperatureTable, ...matrices };
    dialog.close();
    // Apply all six arrays together so changing the axes takes a single undo.
    if (model.block !== block || tables.every(p =>
      JSON.stringify(values[p.name]) === JSON.stringify(block.parameters[p.name] ?? p.default))) return;
    model.update({ ...block, parameters: { ...block.parameters, ...values } });
    $('#edit-battery-tables').focus({ preventScroll: true });
  };
}
