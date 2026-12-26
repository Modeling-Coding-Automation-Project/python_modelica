import { t } from './i18n.js';
import { interpolate, isAxis, parse, plotLookup, vector } from './lookup-plot.js';
import { Block, catalog, model } from './model.js';
import { parameterKey } from './symbols.js';
import { $, dialog, icon, modal } from './ui.js';

function symmetric(values: number[]) {
  return values[0] === 0 ? values.slice(1).reverse().map(n => -n).concat(values) : values;
}

export function editCoreTable(block: Block) {
  const keys = block.parameters.coreMode === 1 ? ['currentTable', 'fluxTable'] : ['fieldTable', 'densityTable'];
  const fields = keys.map(key => catalog.get(block.type)!.parameters.find(p => p.name === key)!);
  const labels = fields.map(p => t(parameterKey(block.type, p.name)) + ' [' + p.unit + ']');
  modal(`${t('editor.core.edit')} · ${block.name}`, `<div id="core-editor">
    <div id="core-tables">
      <p>${t('editor.core.hint')}</p>
      ${fields.map(({ name }, i) => `<label>${labels[i]} <code>${name}</code>
        <textarea data-param="${name}" rows="3" spellcheck="false" aria-describedby="core-error"
          ${i === 0 ? 'autofocus' : ''}>${vector(block.parameters[name] as number[])}</textarea></label>`).join('')}
      <p id="core-error" role="alert" hidden>${t('editor.core.invalid')}</p>
    </div>
    <section id="core-preview">
      <h3>${labels[1]}</h3>
      <svg class="lookup-plot" id="core-chart" role="img" aria-label="${labels[1]}"></svg>
      <output></output>
    </section>
  </div>
  <div class="buttons">
    <button id="core-reset">${icon('undo')}${t('editor.battery.reset')}</button>
    <button id="core-cancel" class="secondary">${t('editor.cancel')}</button>
    <button id="core-apply" class="primary">${t('editor.battery.apply')}</button>
  </div>`);
  const inputs = [...document.querySelectorAll<HTMLTextAreaElement>('#core-tables textarea')];
  const chart = $<SVGSVGElement>('#core-chart');
  const result = $('#core-preview output');
  function preview() {
    const [x, y] = inputs.map(input => parse(input.value));
    const valid = isAxis(x) && isAxis(y) && x.length === y.length &&
      ((x[0] === 0 && y[0] === 0) || (x[0] < 0 && x.at(-1)! > 0 && y[0] < 0 && y.at(-1)! > 0));
    $('#core-error').hidden = valid;
    $<HTMLButtonElement>('#core-apply').disabled = !valid;
    if (!valid) {
      chart.replaceChildren();
      result.textContent = '';
      return;
    }
    const axis = symmetric(x), row = symmetric(y);
    const { mark, pick } = plotLookup(chart, axis, [row], labels[0], [labels[1]], fields[1].unit);
    function probe(at: number) {
      const value = interpolate(axis, row, at);
      mark(at, value);
      result.textContent = `${+at.toPrecision(6)} ${fields[0].unit}  →  ${+value.toPrecision(6)} ${fields[1].unit}`;
    }
    probe(x[1]);
    pick(probe);
    return { [keys[0]]: x, [keys[1]]: y };
  }
  preview();
  $('#core-tables').oninput = preview;
  $('#core-reset').onclick = () => {
    inputs.forEach((input, i) => input.value = vector(fields[i].default as number[]));
    preview();
  };
  $('#core-cancel').onclick = () => dialog.close();
  $('#core-apply').onclick = () => {
    const values = preview();
    if (!values || model.block !== block) return;
    dialog.close();
    if (keys.some(k => JSON.stringify(values[k]) !== JSON.stringify(block.parameters[k]))) {
      model.update({ ...block, parameters: { ...block.parameters, ...values } });
      $('#edit-core-table').focus({ preventScroll: true });
    }
  };
}
