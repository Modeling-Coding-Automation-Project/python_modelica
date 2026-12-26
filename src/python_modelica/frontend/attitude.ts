import { normalizeAttitude, Quaternion, quaternionKeys, rotateAttitude, RotationMode } from './attitude-math.js';
import { attitudePreview } from './attitude-preview.js';
import { t } from './i18n.js';
import { fetchMesh } from './mechanism-scene.js';
import { Block, catalog, model, scalarParameters } from './model.js';
import { $, dialog, icon, modal } from './ui.js';

const identity: Quaternion = [1, 0, 0, 0];
const text = (name: string) => t('editor.attitude.' + name);

function field(key: string, label: string, value: number) {
  return `<label>${label}<span class="input">
    <input type="number" step="any" required data-rotation="${key}" value="${value}">
  </span></label>`;
}

function controls(q: Quaternion) {
  return `<label>${text('mode')}
      <span class="input solver"><select id="attitude-mode" autofocus>
        <option value="euler">${text('euler')}</option>
        <option value="axis">${text('axis')}</option>
        <option value="quaternion">${t('editor.controller.quaternion')}</option>
      </select>${icon('down')}</span>
    </label>
    <div data-mode="euler">
      <p>${text('eulerHint')}</p>
      <div class="angles">
        ${['roll', 'pitch', 'yaw'].map(key => field(key, text(key) + ' [deg]', 0)).join('')}
      </div>
    </div>
    <div data-mode="axis" hidden>
      <p>${text('axisHint')}</p>
      <div class="angles">
        ${['x', 'y', 'z'].map((key, i) => field(key, key.toUpperCase(), i === 0 ? 1 : 0)).join('')}
        ${field('angle', t('editor.parameter.FixedRotation.angle') + ' [deg]', 0)}
      </div>
    </div>
    <div data-mode="quaternion" hidden>
      <p>${text('quaternionHint')}</p>
      <div class="angles">
        ${quaternionKeys.map((key, i) => field('q' + i, `q${i} (${key})`, q[i])).join('')}
      </div>
    </div>
    <div class="attitude-actions">
      <button class="secondary" id="attitude-from-initial">${text('fromInitial')}</button>
      <button class="secondary" id="attitude-from-current">${text('fromCurrent')}</button>
    </div>
    <p id="attitude-error" role="alert" hidden></p>
    <p id="attitude-note"></p>
    <div class="attitude-result" aria-live="polite">
      <h3>${text('result')}</h3>
      <dl>${quaternionKeys.map(key => `<div><dt>${key}</dt><dd data-result="${key}"></dd></div>`).join('')}</dl>
    </div>`;
}

export function editAttitude(block: Block) {
  const initial = { ...catalog.get(block.type)!.initial, ...block.initial };
  const saved = quaternionKeys.map(key => initial[key]) as Quaternion;
  const opening = normalizeAttitude(saved);
  let current = opening;
  const { red, green, blue } = block.parameters;
  modal(`${text('edit')} · ${block.name}`, `<div id="attitude">
    <div class="attitude-controls">${controls(saved)}</div>
    <div class="attitude-view">
      <div class="attitude-legend">
        <span>${text('origin')}</span>
        <span style="--paint: rgb(${red}, ${green}, ${blue})">${text('current')}</span>
      </div>
      <button type="button" id="attitude-reset-view" aria-controls="attitude-preview">
        ${icon('camera')}${text('resetView')}
      </button>
      <div class="attitude-scene">
        <canvas id="attitude-preview" aria-label="${text('preview')}"></canvas>
        <span id="attitude-status" role="status" hidden></span>
      </div>
      <p>${icon('hand')}${text('drag')}</p>
    </div>
  </div>
  <div class="buttons attitude-buttons">
    <button id="attitude-reset">${icon('undo')}${text('reset')}</button>
    <button id="attitude-cancel" class="secondary">${t('editor.cancel')}</button>
    <button id="attitude-apply" class="primary">${text('apply')}</button>
  </div>`);

  const preview = attitudePreview($<HTMLCanvasElement>('#attitude-preview'), scalarParameters(block.parameters));
  $('#attitude-reset-view').onclick = preview.resetView;
  const controller = new AbortController();
  dialog.addEventListener('close', () => {
    controller.abort();
    preview.destroy();
  }, { once: true });
  if (block.parameters.shape === 3) {
    const status = $('#attitude-status');
    status.hidden = false;
    status.textContent = t('editor.file.loading');
    const path = model.path ?? '', file = block.mesh;
    async function loadMesh() {
      if (!file) throw Error(t('editor.invalid.meshPath'));
      const bounds = await model.fetchMesh(path, file);
      if (controller.signal.aborted) return;
      if (!bounds) throw Error(t('editor.mb.meshSaveHint'));
      const url = '/api/projects/mesh?' + new URLSearchParams({ path, file, vertices: '1' });
      const vertices = await fetchMesh(url, controller.signal);
      if (controller.signal.aborted) return;
      if (!preview.setMesh(bounds, vertices)) throw Error(t('mechanism.graphicsError'));
      status.hidden = true;
    }
    void loadMesh().catch(error => {
      if (!controller.signal.aborted) status.textContent = error.message || t('editor.file.server');
    });
  }
  const mode = $<HTMLSelectElement>('#attitude-mode');
  const error = $('#attitude-error'), note = $('#attitude-note');
  const apply = $<HTMLButtonElement>('#attitude-apply');

  function feedback(edited: boolean, invalid = '') {
    error.textContent = invalid;
    error.hidden = !invalid;
    note.hidden = !!invalid;
    note.textContent = text(edited ? 'pending' : 'baseHint');
    note.classList.toggle('pending', edited);
    apply.disabled = edited;
  }

  function show(q: Quaternion) {
    current = q;
    feedback(false);
    quaternionKeys.forEach((key, i) => {
      const result = $(`[data-result=${key}]`);
      result.textContent = (Math.abs(q[i]) < 5e-9 ? 0 : q[i]).toFixed(8);
      result.title = String(q[i]);
    });
    preview.update(q);
  }

  function rotate(base: Quaternion) {
    const fields = [...dialog.querySelectorAll<HTMLInputElement>('[data-mode]:not([hidden]) input')];
    const missing = fields.find(input => !Number.isFinite(input.valueAsNumber));
    if (missing) {
      feedback(true, t('editor.invalid.number'));
      missing.focus();
      return;
    }
    let next: Quaternion;
    try {
      next = rotateAttitude(base, mode.value as RotationMode, fields.map(input => input.valueAsNumber));
    } catch (e) {
      if (!(e instanceof RangeError)) throw e;
      feedback(true, text(mode.value === 'axis' ? 'zeroAxis' : 'zeroQuaternion'));
      fields[0].focus();
      return;
    }
    show(next);
  }

  for (const group of dialog.querySelectorAll<HTMLElement>('[data-mode]')) {
    group.oninput = () => feedback(true);
  }
  mode.onchange = () => {
    for (const group of dialog.querySelectorAll<HTMLElement>('[data-mode]')) {
      group.hidden = group.dataset.mode !== mode.value;
    }
    feedback(false);
  };
  $('#attitude-from-initial').onclick = () => rotate(identity);
  $('#attitude-from-current').onclick = () => rotate(current);
  $('#attitude-reset').onclick = () => show(identity);
  $('#attitude-cancel').onclick = () => dialog.close();
  apply.onclick = () => {
    dialog.close();
    // All rotations in this dialog form a single undoable change.
    if (model.block !== block || current === opening || current.every((v, i) => v === saved[i])) return;
    quaternionKeys.forEach((key, i) => { initial[key] = current[i]; });
    model.update({ ...block, initial });
    $('#edit-attitude').focus({ preventScroll: true });
  };
  show(current);
}
