import { beamShapePreview } from './beam-shape-preview.js';
import { t } from './i18n.js';
import { format, isVector, parse } from './lookup-plot.js';
import { Block, model, scalarParameters } from './model.js';
import { InputError } from './property-fields.js';
import { $, dialog, icon, modal } from './ui.js';

const text = (key: string, args?: Record<string, number>) => t('editor.beamShape.' + key, args);
const axes = ['X', 'Y', 'Z'];

// Integrate rotations over each new interval and average strains over it.
// Integer interval boundaries avoid mixing values across coincident nodes.
export function resampleBeamRows(rows: number[][], count: number, kind: 'rotation' | 'strain') {
  const n = rows.length;
  const width = kind === 'rotation' ? count : n;
  return Array.from({ length: count }, (_, i) => {
    const row = [0, 0, 0];
    const start = i*n, end = start + n;
    for (let j = Math.floor(start / count); j*count < end; j++) {
      const overlap = Math.min(end, (j+1)*count) - Math.max(start, j*count);
      for (let k = 0; k < 3; k++) row[k] += rows[j][k] * (overlap / width);
    }
    if (kind === 'rotation' && Math.hypot(...row) >= Math.PI) throw new InputError('editor.invalid.beamRotation');
    return row;
  });
}

function readRows(value: string): number[][] | undefined {
  const source = value.trim();
  if (!source) return;
  if (source.startsWith('[')) {
    const rows = parse(source);
    if (isVector(rows)) return [rows];
    return Array.isArray(rows) && rows.every(isVector) ? rows : undefined;
  }
  const rows = source.split(/\r?\n/).map(line =>
    line.trim().split(/[,\t]/.test(line) ? /[,\t]/ : /\s+/).map(v => v.trim() ? Number(v) : NaN));
  return rows.every(isVector) ? rows : undefined;
}

function shapeControls(count: number) {
  return `<div class="beam-controls">
    <div class="beam-heading beam-toolbar">
      <div role="group" aria-label="${text('shape')}">
        <button id="beam-rotations">${text('rotations')}</button>
        <button id="beam-strains">${text('strains')}</button>
      </div>
      <strong>${text('elements', { count })}</strong><span id="beam-mode"></span>
    </div>
    <p id="beam-description"></p>
    <div class="beam-toolbar">
      <div role="group" aria-label="${text('format')}">
        <button id="beam-table-mode" aria-pressed="true">${icon('grid')}${text('table')}</button>
        <button id="beam-array-mode" aria-pressed="false">${text('array')}</button>
      </div>
      <div role="group" id="beam-unit" aria-label="${text('unit')}">
        <button id="beam-deg" aria-pressed="true">deg</button>
        <button id="beam-rad" aria-pressed="false">rad</button>
      </div>
      <button class="secondary" id="beam-clear-strains" hidden>${text('clearStrains')}</button>
      <button class="secondary" id="beam-copy">${icon('copy')}${t('editor.copy')}</button>
      <button class="secondary" id="beam-paste">${t('editor.paste')}</button>
    </div>
    <div id="beam-grid">
      <table aria-label="${text('table')}">
        <thead><tr><th scope="col">${text('element')}</th>${axes.map(() => '<th scope="col"></th>').join('')}</tr></thead>
        <tbody>${Array.from({ length: count }, (_, i) =>
          `<tr><th scope="row">${i+1}</th>${axes.map(axis =>
            `<td><input type="number" step="any" required data-axis="${axis}"
              aria-label="${text('element')} ${i+1} ${axis}"></td>`).join('')}</tr>`).join('')}</tbody>
      </table>
    </div>
    <textarea id="beam-array" spellcheck="false" hidden></textarea>
    <p id="beam-hint" role="status"></p><p id="beam-error" role="alert" hidden></p>
  </div>`;
}

export function editBeamShape(block: Block) {
  const { elements, length, kappa1, kappa2, kappa3, initialStraightA = 0, initialStraightB = 0,
    red, green, blue } = scalarParameters(block.parameters);
  const saved = (block.parameters.initialRotations ?? []) as number[][];
  const savedStrains = (block.parameters.initialStrains ?? []) as number[][];
  const natural = Array.from({ length: elements }, () => [kappa1, kappa2, kappa3].map(v => v * length / elements));
  let custom = !!saved.length, rotations = custom ? saved : natural;
  let editingStrains = false, strains = savedStrains;
  let scale = Math.PI / 180;
  let selected = 0;

  modal(`${text('edit')} · ${block.name}`, `<div id="beam-shape">
    ${shapeControls(elements)}
    <div class="attitude-view">
      <div class="attitude-legend">
        <span style="--paint: rgb(${red}, ${green}, ${blue})">${text('shape')}</span>
        <span style="--paint: #f59e0b" id="beam-selected"></span>
      </div>
      <button id="beam-reset-view" aria-controls="beam-shape-preview">
        ${icon('camera')}${t('editor.attitude.resetView')}
      </button>
      <div class="attitude-scene"><canvas id="beam-shape-preview" aria-label="${text('preview')}"></canvas></div>
      <p>${icon('hand')}${text('drag')}</p>
    </div>
  </div>
  <div class="buttons attitude-buttons">
    <button id="beam-shape-reset">${icon('undo')}${text('reset')}</button>
    <button id="beam-shape-cancel" class="secondary">${t('editor.cancel')}</button>
    <button id="beam-shape-apply" class="primary">${t('editor.attitude.apply')}</button>
  </div>`);

  const grid = $('#beam-grid');
  const rows = [...grid.querySelectorAll('tbody tr')];
  const inputs = rows.map(row => [...row.querySelectorAll('input')]);
  const array = $<HTMLTextAreaElement>('#beam-array');
  const apply = $<HTMLButtonElement>('#beam-shape-apply');
  const hint = $('#beam-hint'), error = $('#beam-error');
  const preview = beamShapePreview($<HTMLCanvasElement>('#beam-shape-preview'), block, index => {
    if (apply.disabled) return;
    switchView(false);
    inputs[index][0].focus();
    rows[index].scrollIntoView({ block: 'nearest' });
  });
  $('#beam-reset-view').onclick = preview.resetView;
  dialog.addEventListener('close', preview.destroy, { once: true });

  function select(index: number) {
    rows[selected].classList.remove('selected');
    selected = index;
    rows[selected].classList.add('selected');
    $('#beam-selected').textContent = text('selected', { index: index+1 });
    preview.update(rotations, strains, selected);
  }

  function feedback(message = '') {
    error.hidden = !message;
    error.textContent = message;
    hint.hidden = !!message;
    hint.textContent = text(editingStrains ? 'strainHint'
      : !custom && initialStraightA + initialStraightB ? 'autoHint' : grid.hidden ? 'arrayHint' : 'tableHint');
    $('#beam-mode').textContent = text(editingStrains && !strains.length ? 'unset' : custom ? 'custom' : 'auto');
    apply.disabled = !!message;
    for (const id of ['rotations', 'strains', 'table-mode', 'array-mode', 'deg', 'rad', 'copy']) {
      $<HTMLButtonElement>('#beam-' + id).disabled = !!message;
    }
  }

  function shown() {
    if (editingStrains) return strains.length ? strains : Array.from({ length: elements }, () => [0, 0, 0]);
    return rotations.map(row => row.map(v => scale === 1 ? v : Number((v / scale).toPrecision(15))));
  }

  function switchField(strain: boolean) {
    editingStrains = strain;
    $('#beam-rotations').setAttribute('aria-pressed', String(!strain));
    $('#beam-strains').setAttribute('aria-pressed', String(strain));
    $('#beam-unit').hidden = strain;
    $('#beam-clear-strains').hidden = !strain;
    $('#beam-description').textContent = text(strain ? 'strainDescription' : 'hint');
    array.dataset.param = strain ? 'initialStrains' : 'initialRotations';
    array.setAttribute('aria-label', t('editor.parameter.FlexibleBeam.' + array.dataset.param));
    const labels = strain ? ['shear', 'shear', 'axial'] : ['bend', 'bend', 'twist'];
    grid.querySelectorAll('thead th:not(:first-child)').forEach((cell, i) => {
      cell.textContent = text(labels[i]) + ' ' + axes[i];
    });
    switchView(grid.hidden);
  }

  function switchView(asArray: boolean) {
    grid.hidden = asArray;
    array.hidden = !asArray;
    for (const [id, on] of Object.entries({ 'table-mode': !asArray, 'array-mode': asArray, deg: scale !== 1, rad: scale === 1 })) {
      $('#beam-' + id).setAttribute('aria-pressed', String(on));
    }
    const values = shown();
    if (asArray) array.value = format(values);
    else values.forEach((row, i) => row.forEach((v, j) => inputs[i][j].value = String(v)));
    feedback();
    select(selected);
  }

  function read() {
    const values = grid.hidden ? readRows(array.value) : inputs.map(row => row.map(input => input.valueAsNumber));
    if (!values || values.length !== elements || values.some(row => row.length !== 3)) {
      feedback(text('invalid', { count: elements }));
      return;
    }
    const previous = shown();
    const next = editingStrains ? values : values.map((row, i) =>
      row.map((v, j) => v === previous[i][j] ? rotations[i][j] : v * scale));
    let invalid = -1;
    next.forEach((row, i) => {
      const bad = !isVector(row) || (editingStrains ? row[2] <= -1 : Math.hypot(...row) >= Math.PI);
      rows[i].classList.toggle('invalid', bad);
      if (bad && invalid < 0) invalid = i;
    });
    if (invalid >= 0) {
      feedback(text(editingStrains ? 'invalidStrain' : 'invalidRow', { index: invalid+1 }));
      return;
    }
    if (editingStrains) strains = next;
    else rotations = next;
    custom = true;
    feedback();
    select(selected);
  }

  function paste(source: string, row = 0, col = 0) {
    const values = readRows(source);
    if (!values?.length || !values[0].length || values.some(r => r.length !== values[0].length)
        || row + values.length > elements || col + values[0].length > 3
        || (grid.hidden && (values.length !== elements || values[0].length !== 3))) {
      hint.hidden = false;
      hint.textContent = text('pasteError', { count: elements });
      return;
    }
    if (grid.hidden) array.value = format(values);
    else values.forEach((r, i) => r.forEach((v, j) => inputs[row+i][col+j].value = String(v)));
    read();
  }

  rows.forEach((row, i) => row.querySelector('th')!.onclick = () => inputs[i][0].focus());
  inputs.forEach((row, i) => row.forEach((input, j) => {
    input.onfocus = () => { select(i); input.select(); };
    input.onkeydown = e => {
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown' || e.key === 'Enter') {
        e.preventDefault();
        inputs[i + (e.key === 'ArrowUp' || e.shiftKey ? -1 : 1)]?.[j].focus();
      }
    };
    input.onpaste = e => {
      const source = e.clipboardData?.getData('text/plain');
      if (!source) return;
      e.preventDefault();
      paste(source, i, j);
    };
  }));
  grid.oninput = array.oninput = read;
  $('#beam-rotations').onclick = () => switchField(false);
  $('#beam-strains').onclick = () => switchField(true);
  $('#beam-clear-strains').onclick = () => {
    strains = [];
    rows.forEach(row => row.classList.remove('invalid'));
    switchView(grid.hidden);
  };
  $('#beam-table-mode').onclick = () => switchView(false);
  $('#beam-array-mode').onclick = () => { switchView(true); array.select(); };
  $('#beam-deg').onclick = () => { scale = Math.PI / 180; switchView(grid.hidden); };
  $('#beam-rad').onclick = () => { scale = 1; switchView(grid.hidden); };
  $('#beam-copy').onclick = async () => {
    const source = grid.hidden ? array.value : shown().map(row => row.join('\t')).join('\n');
    try {
      await navigator.clipboard.writeText(source);
      hint.textContent = text('copied');
    } catch {
      if (!grid.isConnected || !dialog.open) return;
      switchView(true);
      array.select();
      hint.textContent = text('copyKey');
    }
  };
  $('#beam-paste').onclick = async () => {
    try {
      const source = await navigator.clipboard.readText();
      if (grid.isConnected && dialog.open) paste(source);
    } catch {
      if (!grid.isConnected || !dialog.open) return;
      if (!apply.disabled) switchView(true);
      if (grid.hidden) array.select();
      else inputs[0][0].focus();
      hint.textContent = text('pasteKey');
    }
  };
  $('#beam-shape-reset').onclick = () => {
    custom = false;
    rotations = natural;
    strains = [];
    rows.forEach(row => row.classList.remove('invalid'));
    switchField(false);
  };
  $('#beam-shape-cancel').onclick = () => dialog.close();
  apply.onclick = () => {
    dialog.close();
    const initialRotations = custom ? rotations : [];
    const strainsChanged = JSON.stringify(savedStrains) !== JSON.stringify(strains);
    if (model.block !== block || (!strainsChanged && JSON.stringify(saved) === JSON.stringify(initialRotations))) return;
    const parameters: Block['parameters'] = { ...block.parameters, initialRotations };
    if (strainsChanged) parameters.initialStrains = strains;
    if (!custom && initialStraightA + initialStraightB >= elements) {
      Object.assign(parameters, { initialStraightA: 0, initialStraightB: 0 });
    }
    model.update({ ...block, parameters });
    $('#edit-beam-shape').focus({ preventScroll: true });
  };
  switchField(false);
}
