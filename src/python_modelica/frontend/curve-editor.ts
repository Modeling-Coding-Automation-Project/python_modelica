import { t } from './i18n.js';
import { interpolate, isAxis, isVector, parse, plotLookup, vector } from './lookup-plot.js';
import { Block, catalog, model } from './model.js';
import { parameterKey } from './symbols.js';
import { $, dialog, icon, modal } from './ui.js';

function symmetric(values: number[]) {
  return values[0] === 0 ? values.slice(1).reverse().map(n => -n).concat(values) : values;
}

function validCore([x, y]: number[][]) {
  return isAxis(x) && isAxis(y) && x.length === y.length &&
    ((x[0] === 0 && y[0] === 0) || (x[0] < 0 && x.at(-1)! > 0 && y[0] < 0 && y.at(-1)! > 0));
}

function validConverter([speed, torque, drive, coast]: number[][]) {
  return isAxis(speed) && speed[0] === 0 && speed.at(-1) === 1
    && torque.length === speed.length && torque.every(n => n >= 1) && torque.at(-1) === 1
    && [drive, coast].every(row => row.length === speed.length && row.every(n => n >= 0) && row.at(-1) === 0);
}

// One shared axis, one or more curves, and a single undo step for the entire table.
export function editCurves(block: Block) {
  const converter = block.type === 'TorqueConverter';
  const id = converter ? 'converter' : 'core';
  const text = (key: string) => t(`editor.${id}.${key}`);
  const keys = converter ? ['speedRatioTable', 'torqueRatioTable', 'driveCapacityTable', 'coastCapacityTable']
    : block.parameters.coreMode === 1 ? ['currentTable', 'fluxTable'] : ['fieldTable', 'densityTable'];
  const fields = keys.map(key => catalog.get(block.type)!.parameters.find(p => p.name === key)!);
  const labels = fields.map(p => t(parameterKey(block.type, p.name)) + (p.unit ? ' [' + p.unit + ']' : ''));
  const heading = converter ? `<span class="input solver">
    <select id="converter-curve" aria-label="${text('preview')}">
      ${labels.slice(1).map((label, i) => `<option value="${i + 1}">${label}</option>`).join('')}
    </select>${icon('down')}</span>` : `<h3>${labels[1]}</h3>`;
  modal(`${text('edit')} · ${block.name}`, `<div id="${id}-editor" class="curve-editor">
    <div class="curve-tables">
      <p>${text('hint')}</p>
      ${fields.map(({ name }, i) => `<label>${labels[i]} <code>${name}</code>
        <textarea data-param="${name}" rows="${converter ? 2 : 3}" spellcheck="false" aria-describedby="${id}-error"
          ${i === 0 ? 'autofocus' : ''}>${vector(block.parameters[name] as number[])}</textarea></label>`).join('')}
      <p id="${id}-error" role="alert" hidden>${text('invalid')}</p>
    </div>
    <section id="${id}-preview" class="curve-preview">
      ${heading}
      <svg class="lookup-plot" id="${id}-chart" role="img"></svg>
      <output></output>
    </section>
  </div>
  <div class="buttons">
    <button id="${id}-reset" class="curve-reset">${icon('undo')}${t('editor.battery.reset')}</button>
    <button id="${id}-cancel" class="secondary">${t('editor.cancel')}</button>
    <button id="${id}-apply" class="primary">${t('editor.battery.apply')}</button>
  </div>`);
  const inputs = [...dialog.querySelectorAll<HTMLTextAreaElement>('.curve-tables textarea')];
  const choice = dialog.querySelector<HTMLSelectElement>('#converter-curve');
  const chart = $<SVGSVGElement>(`#${id}-chart`);
  const result = $('.curve-preview output');
  const apply = $<HTMLButtonElement>(`#${id}-apply`);
  function preview() {
    const selected = choice ? Number(choice.value) : 1;
    const values = inputs.map(input => parse(input.value));
    const valid = values.every(isVector) && (converter ? validConverter(values) : validCore(values));
    $(`#${id}-error`).hidden = valid;
    apply.disabled = !valid;
    chart.setAttribute('aria-label', labels[selected]);
    if (!valid) {
      chart.replaceChildren();
      result.textContent = '';
      return;
    }
    const x = values[0], y = values[selected];
    const axis = converter ? x : symmetric(x), row = converter ? y : symmetric(y);
    const unit = fields[selected].unit;
    const { mark, pick } = plotLookup(chart, axis, [row], labels[0], [labels[selected]], unit);
    function probe(at: number) {
      const value = interpolate(axis, row, at);
      mark(at, value);
      result.textContent = `${+at.toPrecision(6)} ${fields[0].unit}  →  ${+value.toPrecision(6)} ${unit}`;
    }
    probe(x[1]);
    pick(probe);
    return Object.fromEntries(keys.map((key, i) => [key, values[i]]));
  }
  preview();
  $('.curve-tables').oninput = preview;
  if (choice) {
    choice.onchange = preview;
    inputs.slice(1).forEach((input, i) => input.onfocus = () => {
      choice.value = String(i + 1);
      preview();
    });
  }
  $(`#${id}-reset`).onclick = () => {
    inputs.forEach((input, i) => input.value = vector(fields[i].default as number[]));
    preview();
  };
  $(`#${id}-cancel`).onclick = () => dialog.close();
  apply.onclick = () => {
    const values = preview();
    if (!values || model.block !== block) return;
    dialog.close();
    if (keys.some(k => JSON.stringify(values[k]) !== JSON.stringify(block.parameters[k]))) {
      model.update({ ...block, parameters: { ...block.parameters, ...values } });
      $(`#edit-${id}-table`).focus({ preventScroll: true });
    }
  };
}
