import { gearTableChoices, hasClutchFriction, mechanicalTableChoices } from './gear-fields.js';
import { t } from './i18n.js';
import { isAxis, isVector, parse, plotLookup, vector } from './lookup-plot.js';
import { Block, catalog, model } from './model.js';
import { isGear, isNonlinearMechanics, parameterKey } from './symbols.js';
import { $, dialog, icon, modal } from './ui.js';

export function curveEditor(block: Block) {
  if (isNonlinearMechanics(block.type)) return block.parameters.parameterization ? 'mechanical' : 'polynomial';
  if (block.type === 'Synchronizer' && block.parameters.frictionModel === 2) return 'syncTemperature';
  if (hasClutchFriction(block.type) && block.parameters.frictionModel === 1) return 'gearFriction';
  if ((block.type === 'Leadscrew' || block.type === 'RackAndPinion') && block.parameters.losses === 2) return 'gearTemperature';
  if ((block.type === 'SimpleGear' || block.type === 'HarmonicDrive') && block.parameters.losses === 2) return 'gearEfficiency';
  if (block.type === 'TorqueConverter') return 'converter';
  return block.parameters.coreMode ? 'core' : '';
}

const mechanicalAxes = ['inputTable', 'effortTable'];

function vectorKeys(id: string, block: Block) {
  if (id === 'converter') return ['speedRatioTable', 'torqueRatioTable', 'driveCapacityTable', 'coastCapacityTable'];
  if (id === 'polynomial') return block.parameters.symmetry ? ['coefficients', 'negativeCoefficients'] : ['coefficients'];
  if (id === 'mechanical') return mechanicalAxes;
  if (id === 'gearFriction') return ['speedTable', 'frictionTable'];
  if (id === 'gearEfficiency') return ['torqueTable', 'efficiencyTable'];
  if (id === 'syncTemperature') return ['temperatureTable', 'frictionTemperatureTable', 'staticFrictionTable', 'maxTorqueTable'];
  if (id === 'gearTemperature') {
    return block.type === 'Leadscrew' ? ['temperatureTable', 'efficiencyTable', 'backEfficiencyTable']
      : ['temperatureTable', 'efficiencyTable'];
  }
  return block.parameters.coreMode === 1 ? ['currentTable', 'fluxTable'] : ['fieldTable', 'densityTable'];
}

// A synchronizer has two independent axes, but only one active interpolation setting.
export function smoothCurveAllowed(block: Block) {
  if (block.parameters.interpolation !== 1) return true;
  const id = curveEditor(block);
  if (!id || id === 'polynomial') return true;
  const axis = block.parameters[vectorKeys(id, block)[0]];
  return Array.isArray(axis) && axis.length >= 3;
}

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

function validMechanical([axis, row]: number[][], smooth: boolean) {
  const zero = axis.indexOf(0);
  return isAxis(axis) && row.length === axis.length && (!smooth || axis.length >= 3)
    && (zero < 0 || row[zero] === 0);
}

function validGear([axis, ...rows]: number[][], smooth: boolean, id: string, block: Block) {
  if (!isAxis(axis) || axis[0] < 0 || (smooth && axis.length < 3)) return false;
  if ((id === 'gearTemperature' || id === 'syncTemperature') && axis[0] === 0) return false;
  if (!rows.every(row => row.length === axis.length && row.every(y => y > 0))) return false;
  if (id === 'syncTemperature') return rows[0].every((kinetic, i) => kinetic < rows[1][i]);
  if (id === 'gearFriction') return rows[0].every(y => y < Number(block.parameters.staticFriction));
  return rows.every(row => row.every(y => y <= 1));
}

function validPolynomial(rows: number[][], spring: boolean) {
  return rows.every(row => row.length === 5 && (!spring || (row.filter(n => n !== 0).at(-1) ?? 0) > 0));
}

function polynomial([positive, negative = positive]: number[][], at: number) {
  const coefficients = at < 0 ? negative : positive;
  return at * coefficients.reduceRight((v, c) => v * Math.abs(at) + c, 0);
}

// One shared axis, one or more curves, and a single undo step for the entire table.
export function editCurves(block: Block) {
  const id = curveEditor(block);
  if (!id) return;
  const converter = id === 'converter';
  const byPolynomial = id === 'polynomial';
  const gear = isGear(block.type);
  const spring = byPolynomial && block.type.endsWith('Spring');
  const text = (key: string) => t(`editor.${id}.${key}`);
  const keys = vectorKeys(id, block);
  const field = (key: string) => catalog.get(block.type)!.parameters.find(p => p.name === key)!;
  function label(key: string) {
    const title = key === 'coefficients' && block.parameters.symmetry ? text('positive') : t(parameterKey(block.type, key));
    const { unit } = field(key);
    return title + (unit ? ' [' + unit + ']' : '');
  }
  const curves = byPolynomial ? mechanicalAxes : keys;
  const labels = curves.map(label);
  const inputUnit = field(curves[0]).unit;
  const choices: Record<string, string[]> = id === 'mechanical' || (gear && field('extrapolation').validation === 'driveExtrapolation')
    ? mechanicalTableChoices : gear ? gearTableChoices : {};
  const modes = Object.entries(choices).map(([key, options]) =>
    `<label>${label(key)}<span class="input solver">
      <select id="${id}-${key}" name="${key}">${options.map((mode, i) =>
        `<option value="${i}" ${block.parameters[key] === i ? 'selected' : ''}>${t('editor.mechanical.' + mode)}</option>`).join('')}
      </select>${icon('down')}</span></label>`).join('');
  const heading = curves.length > 2 ? `<span class="input solver">
    <select id="${id}-curve" aria-label="${text('preview')}">
      ${labels.slice(1).map((label, i) => `<option value="${i + 1}">${label}</option>`).join('')}
    </select>${icon('down')}</span>` : `<h3>${labels[1]}</h3>`;
  modal(`${text('edit')} · ${block.name}`, `<div id="${id}-editor" class="curve-editor">
    <div class="curve-tables">
      <p>${text('hint')}${spring ? ' ' + text('spring') : ''}</p>
      ${keys.map((name, i) => `<label>${label(name)} <code>${name}</code>
        <textarea data-param="${name}" rows="${curves.length > 2 ? 2 : 3}" spellcheck="false" aria-describedby="${id}-error"
          ${i === 0 ? 'autofocus' : ''}>${vector(block.parameters[name] as number[])}</textarea></label>`).join('')}
      ${modes ? `<div class="curve-modes">${modes}</div>` : ''}
      ${byPolynomial ? `<label>${text('range')} [${inputUnit}]
        <span class="input"><span>±</span><input type="number" id="polynomial-range" value="1" step="any"></span></label>` : ''}
      <p id="${id}-error" role="alert" hidden></p>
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
  const selectors = [...dialog.querySelectorAll<HTMLSelectElement>('.curve-modes select')];
  const choice = dialog.querySelector<HTMLSelectElement>(`#${id}-curve`);
  const range = dialog.querySelector<HTMLInputElement>('#polynomial-range');
  const chart = $<SVGSVGElement>(`#${id}-chart`);
  const result = $('.curve-preview output');
  const apply = $<HTMLButtonElement>(`#${id}-apply`);
  function preview() {
    const selected = choice ? Number(choice.value) : 1;
    const values = inputs.map(input => parse(input.value));
    const limit = range?.valueAsNumber ?? 1;
    const settings = Object.fromEntries(selectors.map(s => [s.name, Number(s.value)]));
    const smooth = settings.interpolation === 1;
    const valid = values.every(isVector) && (converter ? validConverter(values)
      : gear ? validGear(values, smooth, id, block)
      : byPolynomial ? validPolynomial(values, spring) : id === 'mechanical' ? validMechanical(values, smooth) : validCore(values));
    const error = $(`#${id}-error`);
    error.hidden = valid && limit > 0;
    apply.disabled = !error.hidden;
    chart.setAttribute('aria-label', labels[selected]);
    if (!valid || !(limit > 0)) {
      error.textContent = valid ? t('editor.invalid.positive')
        : smooth && isVector(values[0]) && values[0].length < 3 ? t('editor.mechanical.smoothMinimum')
        : text('invalid') + (spring ? ' ' + text('spring') : '');
      chart.replaceChildren();
      result.textContent = '';
      return;
    }
    let axis = values[0], row = values[selected];
    if (byPolynomial) {
      axis = Array.from({ length: 201 }, (_, i) => (i - 100) / 100 * limit);
      row = axis.map(at => polynomial(values, at));
    } else if (id === 'mechanical' && !axis.includes(0)) {
      // Insert the origin for the preview only. Preserve the user's original arrays.
      const at = axis.findIndex(n => n > 0);
      const index = at < 0 ? axis.length : at;
      axis = [...axis.slice(0, index), 0, ...axis.slice(index)];
      row = [...row.slice(0, index), 0, ...row.slice(index)];
    } else if (id === 'core') {
      axis = symmetric(axis);
      row = symmetric(row);
    }
    const unit = field(curves[selected]).unit;
    const { mark, pick, valueAt } = plotLookup(chart, axis, [row], labels[0], [labels[selected]], unit,
      undefined, byPolynomial ? 'sampled' : smooth ? 'smooth' : 'linear');
    const probe = (at: number) => {
      const value = byPolynomial ? polynomial(values, at) : valueAt(at);
      mark(at, value);
      result.textContent = `${+at.toPrecision(6)} ${inputUnit}  →  ${+value.toPrecision(6)} ${unit}`;
    };
    probe(byPolynomial ? limit / 2 : values[0][1]);
    pick(probe);
    return { ...settings, ...Object.fromEntries(keys.map((key, i) => [key, values[i]])) };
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
    inputs.forEach((input, i) => input.value = vector(field(keys[i]).default as number[]));
    selectors.forEach(select => select.value = String(field(select.name).default));
    if (range) range.value = '1';
    preview();
  };
  $(`#${id}-cancel`).onclick = () => dialog.close();
  apply.onclick = () => {
    const values = preview();
    if (!values || model.block !== block) return;
    dialog.close();
    if (Object.keys(values).some(k => JSON.stringify(values[k]) !== JSON.stringify(block.parameters[k]))) {
      model.update({ ...block, parameters: { ...block.parameters, ...values } });
      $(`#edit-${id}-table`).focus({ preventScroll: true });
    }
  };
}
