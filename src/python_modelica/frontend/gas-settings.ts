import { t } from './i18n.js';
import { plotLookup } from './lookup-plot.js';
import { config, GasMixture, GasProperties, model } from './model.js';
import { caption, section } from './property-fields.js';
import { $, dialog, escape, icon, modal } from './ui.js';

const gas = (key: string) => t('editor.gas.' + key);
const unit = 'J/(kg·K)';
const shown = (value: number) => +value.toPrecision(7);

export function gasSummary() {
  return model.gas.components.map(c => escape(c.name) + ' ' + shown(c.fraction * 100) + '%').join(' · ');
}

export function gasSettings() {
  return section('editor.category.Gas', `<p class="initial-note gas-summary">${gasSummary()}</p>
    <button type="button" class="secondary edit-tables" id="edit-gas" aria-haspopup="dialog" aria-controls="dialog">
      ${icon('sliders')}${caption('editor.gas.edit')}
    </button>`);
}

function numberField(name: string, label: string, value?: number, suffix = '') {
  return `<span class="input"><input type="number" required step="any" name="${name}" aria-label="${label}"
    value="${value ?? ''}">${suffix ? `<span>${suffix}</span>` : ''}</span>`;
}

function knot([temperature, cp]: number[] = []) {
  return `<tr>
    <td>${numberField('temperature', gas('temperature'), temperature)}</td>
    <td>${numberField('cp', gas('cp'), cp)}</td>
    <td><div class="gas-row-actions">
      <button type="button" data-insert aria-label="${gas('insert')}" title="${gas('insert')}">+</button>
      <button type="button" aria-label="${gas('remove')}" title="${gas('remove')}">${icon('x')}</button>
    </div></td>
  </tr>`;
}

function componentFields({ components }: GasMixture) {
  return `<div class="gas-grid">
    <strong>${gas('name')}</strong><strong>${gas('fraction')}</strong><strong>R [${unit}]</strong>
    ${components.map(({ name, fraction, R }, i) => `
      <span class="input"><input required name="name" aria-label="${gas('name')} ${i+1}" value="${escape(name)}"></span>
      ${numberField('fraction', gas('fraction') + ' ' + (i+1), fraction)}
      ${numberField('R', gas('R') + ' ' + (i+1), R)}`).join('')}
  </div>
  <div id="gas-total"></div>
  <label>${gas('editTable')}
    <span class="input solver"><select id="gas-component">${components.map((c, i) =>
      `<option value="${i}">${escape(c.name)}</option>`).join('')}</select>${icon('down')}</span>
  </label>
  <div id="gas-knots"><table>
    <thead><tr><th>${gas('temperature')} [K]</th><th>${gas('cp')} [${unit}]</th><th></th></tr></thead>
    ${components.map(({ cp }, i) => `<tbody ${i ? 'hidden' : ''}>${cp.map(knot).join('')}</tbody>`).join('')}
  </table></div>
  <button type="button" id="gas-add" class="secondary">+ ${gas('add')}</button>`;
}

function properties(values: GasProperties) {
  const fields = [
    ['R', unit], ['cp', unit], ['cv', unit], ['gamma', ''], ['density', 'kg/m³'], ['h', 'J/kg'], ['u', 'J/kg'],
  ] as const;
  return `<dl>${fields.map(([key, suffix]) => `<dt>${gas(key)}</dt>
      <dd data-property="${key}">${shown(values[key])} ${suffix}</dd>`).join('')}</dl>
    <p class="initial-note">${t('editor.liquid.range')} ${values.cp_table[0][0]} – ${values.cp_table.at(-1)![0]} K<br>
      ${t('editor.gas.reference', { temperature: values.reference_temperature })}</p>`;
}

// Keep the draft separate from model.gas. A successful preview validates all
// three tables, including the two hidden by the component selector.
export function editGas() {
  modal(gas('edit'), `<div class="curve-editor" id="gas-editor">
    <div class="curve-tables">
      <p>${gas('hint')}</p>
      <div id="gas-components"></div>
      <p id="gas-error" role="alert" hidden></p>
    </div>
    <section class="curve-preview">
      <h3>${gas('mixture')}</h3>
      <div class="position">
        <label>${gas('temperature')}${numberField('probeT', gas('temperature'), 293.15, 'K')}</label>
        <label>${gas('pressure')}${numberField('probeP', gas('pressure'), 101325, 'Pa')}</label>
      </div>
      <div id="gas-properties" aria-live="polite"></div>
      <h3>${gas('cp')} [${unit}]</h3>
      <svg id="gas-chart" class="lookup-plot" role="img" aria-label="${gas('cp')}"></svg>
    </section>
  </div>
  <div class="buttons">
    <button id="gas-reset" class="curve-reset">${icon('undo')}${t('editor.battery.reset')}</button>
    <button id="gas-cancel" class="secondary">${t('editor.cancel')}</button>
    <button id="gas-apply" class="primary" disabled>${t('editor.battery.apply')}</button>
  </div>`);
  const editor = $('#gas-editor'), form = $('#gas-components');
  const probeT = $<HTMLInputElement>('#gas-editor [name=probeT]');
  const probeP = $<HTMLInputElement>('#gas-editor [name=probeP]');
  const apply = $<HTMLButtonElement>('#gas-apply'), error = $('#gas-error');
  const result = $('#gas-properties'), chart = $<SVGSVGElement>('#gas-chart');
  let latest = 0;
  let timer: number;
  let validated: GasMixture | undefined;

  function preview() {
    const request = ++latest;
    clearTimeout(timer);
    validated = undefined;
    apply.disabled = true;
    error.hidden = true;
    const inputs = (name: string) => [...form.querySelectorAll<HTMLInputElement>(`[name=${name}]`)];
    const names = inputs('name'), fractions = inputs('fraction'), constants = inputs('R');
    const tables = [...form.querySelectorAll('tbody')];
    const components = tables.map((body, i) => ({
      name: names[i].value.trim(), fraction: fractions[i].valueAsNumber, R: constants[i].valueAsNumber,
      cp: [...body.rows].map((row): [number, number] => {
        const [temp, cp] = row.querySelectorAll('input');
        return [temp.valueAsNumber, cp.valueAsNumber];
      }),
    }));
    const total = components.reduce((sum, c) => sum + c.fraction, 0);
    $('#gas-total').textContent = gas('total') + ' ' + (Number.isFinite(total) ? shown(total) : '—') + ' / 1';
    const choice = $<HTMLSelectElement>('#gas-component');
    components.forEach(({ name }, i) => { choice.options[i].textContent = name || String(i + 1); });
    const temperature = probeT.valueAsNumber, pressure = probeP.valueAsNumber;
    function fail(message: string) {
      result.replaceChildren();
      chart.replaceChildren();
      error.textContent = message;
      error.hidden = false;
    }
    const invalid = editor.querySelector('input:invalid');
    if (invalid) {
      const i = tables.findIndex(body => body.contains(invalid));
      return fail((i >= 0 ? choice.options[i].textContent + ' · ' : '') + gas('required'));
    }
    // Coalesce edits and ignore responses superseded by a newer draft.
    timer = window.setTimeout(async () => {
      try {
        const data = await model.fetchGasProperties({ components }, temperature, pressure);
        if (request !== latest || !editor.isConnected) return;
        result.innerHTML = properties(data);
        const axis = data.cp_table.map(([t]) => t), cp = data.cp_table.map(([, c]) => c);
        const { mark, pick } = plotLookup(chart, axis, [cp], gas('temperature') + ' [K]', [gas('cp')], unit);
        mark(temperature, data.cp);
        pick(at => {
          probeT.value = String(Math.max(axis[0], Math.min(axis.at(-1)!, shown(at))));
          preview();
        });
        validated = { components };
        apply.disabled = false;
      } catch (e) {
        if (request === latest && editor.isConnected) fail((e as Error).message);
      }
    }, 100);
  }

  function load(mixture: GasMixture) {
    form.innerHTML = componentFields(mixture);
    const choice = $<HTMLSelectElement>('#gas-component');
    const tables = [...form.querySelectorAll('tbody')];
    const table = () => tables[choice.selectedIndex];
    choice.onchange = () => {
      tables.forEach(body => { body.hidden = body !== table(); });
      $('#gas-knots').scrollTop = 0;
    };
    $('#gas-add').onclick = () => {
      table().insertAdjacentHTML('beforeend', knot());
      table().rows[table().rows.length - 1].querySelector('input')!.focus();
      preview();
    };
    $('#gas-knots').onclick = e => {
      const button = (e.target as Element).closest('button');
      if (!button) return;
      const row = button.closest('tr')!;
      if (button.hasAttribute('data-insert')) {
        row.insertAdjacentHTML('beforebegin', knot());
        row.previousElementSibling!.querySelector('input')!.focus();
      } else {
        row.remove();
      }
      preview();
    };
    const active = mixture.components.filter(c => c.fraction > 0);
    const low = Math.max(...active.map(c => c.cp[0][0]));
    const high = Math.min(...active.map(c => c.cp.at(-1)![0]));
    probeT.value = String(Math.max(low, Math.min(high, 293.15)));
    probeP.value = '101325';
    preview();
  }
  load(model.gas);
  editor.oninput = e => { if (e.target instanceof HTMLInputElement) preview(); };
  $('#gas-reset').onclick = () => load(config.gasDefaults);
  $('#gas-cancel').onclick = () => dialog.close();
  apply.onclick = () => {
    if (!validated) return;
    dialog.close();
    model.setGas(validated);
    $('#edit-gas').focus({ preventScroll: true });
  };
  dialog.addEventListener('close', () => { ++latest; clearTimeout(timer); }, { once: true });
}
