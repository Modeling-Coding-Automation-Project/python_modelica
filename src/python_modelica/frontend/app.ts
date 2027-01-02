import { navigation } from './navigation.js';
import { editAttitude } from './attitude.js';
import { editBeamShape } from './beam-shape.js';
import { editBatteryTables } from './battery-tables.js';
import { BlockSearch } from './block-search.js';
import { Canvas } from './canvas.js';
import { connectNearest } from './connect-nearest.js';
import { editCurves } from './curve-editor.js';
import { editEngine } from './engine-editor.js';
import { openExamples } from './examples.js';
import { Files, openInitialProject } from './files.js';
import { onLanguageChange, t } from './i18n.js';
import { config, Diagram, model, walk } from './model.js';
import { initPanels, renderInspector, renderLevel, setPanelVisible, tabProperty } from './panels.js';
import { groupSelection } from './subsystems.js';
import { isDark, setTheme } from './theme.js';
import { $, dialog, icon, modal } from './ui.js';

type Menu = [string, string?][];
const menus: Record<string, Menu> = {
  File: [
    ['new', 'Ctrl+Alt+N'], ['open', 'Ctrl+O'], ['-'], ['save', 'Ctrl+S'], ['saveAs', 'Ctrl+Shift+S'],
    ['-'], ['import'], ['export'], ['-'], ['close', 'Ctrl+Alt+W'],
  ],
  Edit: [
    ['undo', 'Ctrl+Z'], ['redo', 'Ctrl+Y'], ['-'],
    ['find', 'F'], ['selectAll', 'Ctrl+A'], ['cut', 'Ctrl+X'], ['copy', 'Ctrl+C'], ['paste', 'Ctrl+V'], ['-'],
    ['connect-nearest', 'L'], ['group', 'G'], ['rotate', 'R'], ['flip', 'T'], ['comment', 'Ctrl+Shift+X'], ['duplicate', 'Ctrl+D'], ['delete', 'Delete'],
  ],
  View: [
    ['lightMode'], ['darkMode'], ['-'],
    ['in', '+'], ['out', '−'], ['reset', '1'], ['fit', 'Space'],
    ['-'], ['library'], ['properties'], ['grid', 'G'], ['snap', 'S'], ['-'], ['help', '?'],
  ],
};

if (config.initialProject) await openInitialProject(config.initialProject);
const view = new Canvas();
const search = new BlockSearch(view);
const files = new Files(view);
const updateLinks = navigation();
const menu = $('#menu');
const main = $('main');
let clipboard: { diagram: Diagram; cut: boolean } | undefined;
const activeField = () => document.querySelector<HTMLInputElement | HTMLSelectElement>('input:focus, select:focus');

function disabled(action: string) {
  if (action === 'compile') return model.closed || files.busy || files.saving;
  if (files.busy && ['run', 'new', 'open', 'import', 'close'].includes(action)) return true;
  if (['save', 'saveAs', 'run', 'close', 'export', 'select', 'wire', 'hand', 'find'].includes(action)) return model.closed;
  if (['rotate', 'rotate-left', 'duplicate'].includes(action)) return !model.block;
  if (action === 'selectAll') return model.closed || !model.diagram.blocks.length;
  if (action === 'connect-nearest') return model.closed || model.insideComment || model.diagram.blocks.length < 2;
  if (action === 'group') return model.selected.size < 2;
  if (['cut', 'copy', 'flip', 'comment'].includes(action)) return !model.selectedBlocks.length;
  if (action === 'paste') return model.closed || !clipboard || (!model.trail.length && clipboard.diagram.blocks.some(b => b.type === 'Port'));
  if (action === 'delete') return !model.selected.size;
  if (action === 'undo') return !model.past.length;
  if (action === 'redo') return !model.future.length;
  return false;
}

function refresh(refreshFields = true) {
  renderLevel();
  view.render();
  if (refreshFields) renderInspector();
  search.refresh();
  const dirty = model.dirty;
  const title = model.title + (dirty ? ' *' : '');
  $('#project-name').textContent = title;
  $('#project-badge').textContent = model.path === null && model.name ? 'JSON' : '';
  updateLinks(model.path);
  document.title = title + ' – Python Modelica';
  $('#block-count').textContent = t('editor.blocks', { count: model.diagram.blocks.length });
  $('#wire-count').textContent = t('editor.wires', { count: model.diagram.connections.length });
  const status = files.runStatus();
  $('#status span').textContent = files.saveQueued ? t(files.compiling ? 'editor.compileSaveQueued' : 'editor.saveQueued')
    : status || t(dirty ? 'editor.dirty' : model.path !== null ? 'editor.saved' : 'editor.ready');
  $('#status').classList.toggle('dirty', dirty);
  $('#status').classList.toggle('running', files.busy);
  const seconds = files.lastRunSeconds;
  const duration = $('#last-run-time');
  duration.hidden = seconds === undefined;
  if (seconds !== undefined) {
    duration.textContent = seconds <= 1 ? t('editor.lastRunShort') : t('editor.lastRun', { seconds: seconds.toFixed(2) });
  }
  $('#compile').setAttribute('aria-busy', String(files.compiling));
  $('#run').setAttribute('aria-busy', String(files.running));
  $('#run span').textContent = files.running ? status : t('editor.run');
  $('#empty').hidden = model.closed || model.diagram.blocks.length !== 0;
  $('#closed').hidden = !model.closed;
  $('#library').classList.toggle('inactive', model.closed);
  const flipped = model.selectedBlocks.filter(b => b.flipped).length;
  $('#toolbar [data-action=flip]').setAttribute('aria-pressed',
    !flipped ? 'false' : flipped === model.selected.size ? 'true' : 'mixed');
  for (const button of document.querySelectorAll<HTMLButtonElement>('button[data-action]')) {
    button.disabled = disabled(button.dataset.action!);
  }
}

function closeMenu() {
  menu.hidden = true;
  menu.replaceChildren();
  document.querySelector('[data-menu][aria-expanded=true]')?.setAttribute('aria-expanded', 'false');
}

function showMenu(button: HTMLElement) {
  const alreadyOpen = button.getAttribute('aria-expanded') === 'true';
  closeMenu();
  if (alreadyOpen) return;
  button.setAttribute('aria-expanded', 'true');
  const checked = new Set([
    isDark() ? 'darkMode' : 'lightMode',
    view.grid && 'grid', view.snap && 'snap',
    !main.classList.contains('no-library') && 'library',
    !main.classList.contains('no-properties') && 'properties',
  ]);
  function title(id: string) {
    if (id === 'comment' && model.selectionCommented) return t('editor.uncomment');
    return t('editor.' + id) + (['new', 'open', 'saveAs', 'import'].includes(id) ? '…' : '');
  }
  menu.innerHTML = menus[button.dataset.menu!].map(([id, key]) => id === '-' ? '<hr>' :
    `<button data-action="${id}" ${disabled(id) ? 'disabled' : ''}
      ${id === 'lightMode' || id === 'darkMode' ? `aria-pressed="${checked.has(id)}"` : ''}>
      <span>${checked.has(id) ? icon('check') : ''}</span>${title(id)}<kbd>${id === 'grid' && model.selected.size > 1 ? '' : key || ''}</kbd></button>`).join('');
  menu.style.left = Math.min(button.getBoundingClientRect().left, window.innerWidth - 318) + 'px';
  menu.hidden = false;
}

function insertExample(name: string) {
  if (dialog.open) return;
  async function insert() {
    view.cancel();
    if (!await model.insertExample(name)) return;
    view.fit(true);
    $('#canvas').focus();
  }

  if (!model.root.blocks.length) return insert();
  modal(t('editor.example.replace'), `<p>${t('editor.example.delete')}<br>${t('editor.example.unsaved')}</p>
    <div class="buttons">
      <button class="secondary" id="keep-diagram" autofocus>${t('editor.example.keep')}</button>
      <button class="danger" id="replace-diagram">${t('editor.example.insert')}</button>
    </div>`);
  $('#keep-diagram').onclick = () => dialog.close();
  $('#replace-diagram').onclick = () => {
    dialog.close();
    insert();
  };
}

function help() {
  const topics = [
    ['guide.place', 'place'], ['find', 'find'], ['select', 'selection'], ['copy', 'copy'], ['wire', 'wire'],
    ['comment', 'comment'], ['group', 'group'], ['block.Ground', 'ground'], ['category.ThreePhase', 'threePhase'],
    ['category.Thermal', 'thermal'], ['category.Mechanics', 'mechanics'], ['category.MultiBody', 'multibody'],
    ['category.IsothermalLiquid', 'isothermalLiquid'], ['category.ThermalLiquid', 'thermalLiquid'],
    ['category.TwoPhaseFluid', 'twoPhaseFluid'], ['category.Gas', 'gas'],
    ['settings', 'simulation'], ['guide.controller', 'controller'], ['compile', 'compile'], ['run', 'run'],
    ['guide.results', 'results'], ['guide.pan', 'pan'], ['guide.example', 'example'], ['button.save', 'save'],
  ];
  const shortcuts = [
    ['select', 'V'], ['wire', 'W'], ['pan', 'H'], ['fit', 'Space'], ['find', 'F'], ['properties', 'Tab'],
    ['rotation', 'R'], ['flip', 'T'], ['cancel', 'Esc'],
    ['connect-nearest', 'L'], ['selectAll', 'Ctrl+A'], ['group', 'G'], ['up', 'Esc'],
    ['cut', 'Ctrl+X'], ['copy', 'Ctrl+C'], ['paste', 'Ctrl+V'], ['duplicate', 'Ctrl+D'],
    ['comment', 'Ctrl+Shift+X'], ['button.save', 'Ctrl+S'], ['button.open', 'Ctrl+O'], ['undo', 'Ctrl+Z'], ['redo', 'Ctrl+Y'],
    ['compile', 'Ctrl+B'], ['run', 'Ctrl+Enter'],
  ];
  const target = t(config.desktop ? 'editor.guide.window' : 'editor.guide.tab');
  modal(t('editor.help'), `<div class="guide">
    ${topics.map(([title, key]) =>
      `<p><b>${t('editor.' + title)}</b> ${t('editor.guide.' + key + 'Text', { target })}</p>`).join('')}
    <h3>${t('editor.guide.shortcuts')}</h3>
    <p>${t('ui.screenKeys')}</p>
    <div>${shortcuts.map(([label, key]) =>
      `<span>${t('editor.' + label)}<kbd>${key}</kbd></span>`).join('')}</div></div>`);
}

function execute(action: string) {
  closeMenu();
  if (disabled(action)) return;
  const b = model.block;
  switch (action) {
    case 'lightMode': setTheme('light'); break;
    case 'darkMode': setTheme('dark'); break;
    case 'examples': openExamples(insertExample); break;
    case 'edit-battery-tables': if (b?.type === 'BatteryCell') editBatteryTables(b); break;
    case 'edit-engine-table':
    case 'edit-engine-fuel': if (b?.type === 'GenericEngine') editEngine(b, action === 'edit-engine-fuel'); break;
    case 'edit-core-table':
    case 'edit-converter-table':
    case 'edit-gearFriction-table':
    case 'edit-gearEfficiency-table':
    case 'edit-gearTemperature-table':
    case 'edit-syncTemperature-table':
    case 'edit-polynomial-table':
    case 'edit-mechanical-table': if (b) editCurves(b); break;
    case 'edit-attitude': if (b?.type === 'Body') editAttitude(b); break;
    case 'edit-beam-shape': if (b?.type === 'FlexibleBeam') editBeamShape(b); break;
    case 'select': case 'wire': case 'hand': view.cancel(action); break;
    case 'grid': view.grid = !view.grid; view.render(); break;
    case 'snap': view.snap = !view.snap; view.updateTools(); break;
    case 'in': view.scale(view.zoom * 1.2); break;
    case 'out': view.scale(view.zoom / 1.2); break;
    case 'reset': view.scale(1); break;
    case 'fit': view.fit(); break;
    case 'find': search.open(); break;
    case 'connect-nearest':
      if (!view.idle) view.cancel();
      connectNearest();
      $('#canvas').focus();
      break;
    case 'group': view.cancel(); groupSelection(); $('#canvas').focus(); break;
    case 'enter-subsystem': if (b?.diagram) view.openLevel([...model.trail, b]); break;
    case 'up': view.openLevel(model.trail.slice(0, -1), model.trail.at(-1)?.id); break;
    case 'rotate-left': case 'rotate':
      // Rotation is applied before horizontal reflection, which reverses its handedness.
      if (b) {
        const turn = action === 'rotate' ? -90 : 90;
        model.update({ ...b, rotation: (b.rotation + (b.flipped ? -turn : turn) + 360) % 360 });
      }
      break;
    case 'flip': model.flipSelected(); break;
    case 'comment': view.cancel(); model.toggleComment(); $('#canvas').focus(); break;
    case 'selectAll': view.cancel(); model.selectBlocks(new Set(model.diagram.blocks.map(b => b.id))); break;
    case 'cut': case 'copy':
      clipboard = { diagram: model.copy(), cut: action === 'cut' };
      if (clipboard.cut) {
        view.cancel();
        model.remove();
      }
      break;
    case 'paste': if (clipboard) view.paste(clipboard.diagram, clipboard.cut); break;
    case 'duplicate': view.paste(model.copy()); break;
    case 'delete': view.cancel(); model.remove(); break;
    case 'undo': case 'redo': {
      const depth = model.trail.length;
      view.cancel();
      model.history(action === 'undo');
      if (depth !== model.trail.length) view.fit(true);
      break;
    }
    case 'minimize': $('.navigator').classList.toggle('minimized'); break;
    case 'library': case 'properties': {
      const keyboard = document.activeElement?.matches('.panel-toggle:focus-visible');
      const visible = main.classList.contains('no-' + action);
      setPanelVisible(action, visible);
      if (keyboard) $(`.panel-toggle[aria-controls=${action}][aria-expanded=${visible}]`).focus();
      else $('#canvas').focus();
      break;
    }
    case 'help': help(); break;
    default: files.command(action);
  }
}

document.addEventListener('pointerdown', e => {
  if (!(e.target as Element).closest('nav')) closeMenu();
});
document.addEventListener('click', e => {
  const target = e.target as Element;
  if (target.closest('#help')) closeMenu();
  const button = target.closest<HTMLElement>('[data-menu]');
  if (button) return showMenu(button);
  const action = target.closest<HTMLElement>('[data-action]')?.dataset.action;
  if (action) execute(action);
});
document.addEventListener('keydown', e => {
  if (e.isComposing || dialog.open) return;
  const key = e.key.toLowerCase();
  const ctrl = e.ctrlKey || e.metaKey;
  if (key === 'tab' && !ctrl && !e.altKey && menu.hidden && !model.closed) {
    tabProperty(e);
    return;
  }
  if (ctrl && !e.shiftKey && !e.altKey && (key === 'enter' || key === 'b')) {
    e.preventDefault();
    if (!e.repeat) execute(key === 'b' ? 'compile' : 'run');
    return;
  }
  const field = activeField();
  if (key === 'escape') {
    if (e.repeat) return;
    if (!menu.hidden) closeMenu();
    else if (search.visible && (!field || field.id === 'block-query')) {
      e.preventDefault();
      search.close();
    } else if (field) field.blur();
    else if (model.trail.length && view.idle) execute('up');
    else { view.cancel(); model.select(''); }
    return;
  }
  const checkbox = field instanceof HTMLInputElement && field.type === 'checkbox';
  if (field && !ctrl && (!checkbox || key === ' ')) return;
  if (field instanceof HTMLInputElement && !checkbox && !['s', 'o', 'n', 'w'].includes(key)) return;
  if (ctrl && e.shiftKey && !e.altKey && key === 'x' && !disabled('comment')) {
    e.preventDefault();
    if (!e.repeat) execute('comment');
    return;
  }
  if (ctrl && ['a', 'x', 'c', 'v'].includes(key) && (e.shiftKey || e.altKey || field instanceof HTMLSelectElement)) return;
  if (ctrl && key === 'c' && disabled('copy')) return; // Allow copying instructions from the inspector.
  if (key === 'l' && (e.shiftKey || e.altKey)) return;
  if (key === ' ' && !ctrl && !e.altKey) {
    if (e.target instanceof HTMLElement && e.target.matches(
      '#compile, #run, #inspector summary, #cpp-warning button, .panel-toggle, .library-actions button, [aria-haspopup=dialog], #block-search button, #subsystem-up, [data-action=group], [data-action=enter-subsystem]')) return;
    e.preventDefault();
    if (!e.repeat) view.pressSpace();
    return;
  }
  if (key === '/' && !ctrl) {
    e.preventDefault();
    setPanelVisible('library', true);
    $<HTMLInputElement>('#search').select();
    return;
  }
  const shortcuts: Record<string, string> = ctrl
    ? { s: e.shiftKey ? 'saveAs' : 'save', o: 'open', n: 'new', w: 'close', z: e.shiftKey ? 'redo' : 'undo', y: 'redo',
        a: 'selectAll', x: 'cut', c: 'copy', v: 'paste', d: 'duplicate' }
    : { v: 'select', h: 'hand', w: 'wire', l: 'connect-nearest', g: model.selected.size > 1 ? 'group' : 'grid',
        s: 'snap', r: 'rotate', t: 'flip', f: 'find', '1': 'reset',
        '+': 'in', '=': 'in', '-': 'out', delete: 'delete', backspace: 'delete', '?': 'help' };
  if (shortcuts[key]) {
    e.preventDefault();
    if ((key === 'g' || key === 't' || key === 'l') && e.repeat) return;
    field?.blur();
    execute(shortcuts[key]);
  } else if (!ctrl && key.startsWith('arrow') && model.selectedBlocks.length) {
    e.preventDefault();
    const step = view.snapStep;
    const dx = key === 'arrowleft' ? -step : key === 'arrowright' ? step : 0;
    const dy = key === 'arrowup' ? step : key === 'arrowdown' ? -step : 0;
    view.nudge({ x: dx, y: dy });
  }
});
window.addEventListener('blur', () => view.releaseSpace(false));
document.addEventListener('keyup', e => {
  if (e.key === ' ') view.releaseSpace(!dialog.open && !activeField());
});

model.onChange = refresh;
onLanguageChange(() => {
  closeMenu();
  $('#toast').hidden = true;
  refresh(false);
});
refresh();
$('#coordinates').textContent = 'X: 0   Y: 0';
initPanels(view);

let lastActive = Date.now();
for (const action of ['focus', 'pointerdown', 'keydown']) {
  window.addEventListener(action, () => lastActive = Date.now());
}

const events = new EventSource('/api/events');
// The viewer may ask while a field or dialog is open. Reporting the current
// saved path must not commit an edit, save the project, or start a simulation.
events.addEventListener('result-request', e => {
  const { id } = JSON.parse(e.data);
  const field = document.querySelector<HTMLInputElement>('#inspector input:focus');
  const dirty = model.dirty || (!!field && field.value !== field.defaultValue);
  void fetch('/api/editor/result', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id, path: model.path, active: lastActive, dirty, running: files.running }),
  }).catch(error => console.warn(t('editor.viewerError'), error));
});
events.onmessage = e => {
  const command = JSON.parse(e.data);
  if (command.action === 'waveforms') {
    if (command.path === model.path) model.waveforms = command.waveforms;
    return;
  }
  if (command.action === 'camera') {
    if (command.path === model.path) model.camera = command.camera;
    return;
  }
  if (dialog.open || activeField() || model.closed || files.busy) return;
  if (command.action === 'fit') view.fit();
  if (command.action === 'tool') view.cancel(command.tool);
  if (command.action === 'select') {
    for (const entry of walk(model.root)) {
      if (entry.qualifiedName === command.name) return view.reveal(entry.block, entry.path);
    }
  }
};
