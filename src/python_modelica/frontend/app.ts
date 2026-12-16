import { Canvas } from './canvas.js';
import { openExamples } from './examples.js';
import { Files } from './files.js';
import { onLanguageChange, t } from './i18n.js';
import { config, Diagram, model } from './model.js';
import { initPanels, renderInspector, setPanelVisible } from './panels.js';
import { $, dialog, icon, modal } from './ui.js';

type Menu = [string, string?][];
const menus: Record<string, Menu> = {
  File: [
    ['new', 'Ctrl+Alt+N'], ['open', 'Ctrl+O'], ['-'], ['save', 'Ctrl+S'], ['saveAs', 'Ctrl+Shift+S'],
    ['-'], ['import'], ['export'], ['-'], ['close', 'Ctrl+Alt+W'],
  ],
  Edit: [
    ['undo', 'Ctrl+Z'], ['redo', 'Ctrl+Y'], ['-'],
    ['selectAll', 'Ctrl+A'], ['copy', 'Ctrl+C'], ['paste', 'Ctrl+V'], ['-'],
    ['rotate', 'R'], ['duplicate', 'Ctrl+D'], ['delete', 'Delete'],
  ],
  View: [
    ['in', '+'], ['out', '−'], ['reset', '1'], ['fit', 'F'],
    ['-'], ['library'], ['properties'], ['grid', 'G'], ['snap', 'S'], ['-'], ['help', '?'],
  ],
};

const view = new Canvas();
const files = new Files(view);
const menu = $('#menu');
const main = $('main');
let clipboard: Diagram | undefined;
const activeField = () => document.querySelector<HTMLInputElement | HTMLSelectElement>('input:focus, select:focus');

function disabled(action: string) {
  if (files.running) return true;
  if (['save', 'saveAs', 'run', 'close', 'export', 'select', 'wire', 'hand'].includes(action)) return model.closed;
  if (['rotate', 'rotate-left', 'duplicate'].includes(action)) return !model.block;
  if (action === 'selectAll') return model.closed || !model.diagram.blocks.length;
  if (action === 'copy') return !model.selectedBlocks.length;
  if (action === 'paste') return model.closed || !clipboard;
  if (action === 'delete') return model.selected.size !== 1;
  if (action === 'undo') return !model.past.length;
  if (action === 'redo') return !model.future.length;
  return false;
}

function refresh(refreshFields = true) {
  view.render();
  if (refreshFields) renderInspector();
  const dirty = model.dirty;
  const title = model.title + (dirty ? ' *' : '');
  $('#project-name').textContent = title;
  $('#project-badge').textContent = model.path === null && model.name ? 'JSON' : '';
  const viewer = new URL('/', window.location.href);
  viewer.port = String(config.viewerPort);
  if (model.path) viewer.searchParams.set('path', model.path);
  $<HTMLAnchorElement>('#viewer-link').href = viewer.href;
  document.title = title + ' – Python Modelica';
  $('#block-count').textContent = t('editor.blocks', { count: model.diagram.blocks.length });
  $('#wire-count').textContent = t('editor.wires', { count: model.diagram.connections.length });
  const status = files.runStatus();
  $('#status span').textContent = status || t(dirty ? 'editor.dirty' : model.path !== null ? 'editor.saved' : 'editor.ready');
  $('#status').classList.toggle('dirty', dirty);
  $('#status').classList.toggle('running', files.running);
  $('#run').setAttribute('aria-busy', String(files.running));
  $('#run span').textContent = files.running ? status : t('editor.run');
  main.inert = $('nav').inert = files.running;
  $('#empty').hidden = model.closed || model.diagram.blocks.length !== 0;
  $('#closed').hidden = !model.closed;
  $('#library').classList.toggle('inactive', model.closed);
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
    view.grid && 'grid', view.snap && 'snap',
    !main.classList.contains('no-library') && 'library',
    !main.classList.contains('no-properties') && 'properties',
  ]);
  const title = (id: string) => t('editor.' + id) + (['new', 'open', 'saveAs', 'import'].includes(id) ? '…' : '');
  menu.innerHTML = menus[button.dataset.menu!].map(([id, key]) => id === '-' ? '<hr>' :
    `<button data-action="${id}" ${disabled(id) ? 'disabled' : ''}>
      <span>${checked.has(id) ? icon('check') : ''}</span>${title(id)}<kbd>${key || ''}</kbd></button>`).join('');
  menu.style.left = Math.min(button.getBoundingClientRect().left, window.innerWidth - 318) + 'px';
  menu.hidden = false;
}

function insertExample(diagram: Diagram) {
  if (files.running || dialog.open) return;
  function insert() {
    view.cancel();
    model.insertExample(diagram);
    view.fit(true);
  }

  if (!model.diagram.blocks.length) return insert();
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
    ['guide.place', 'place'], ['select', 'selection'], ['copy', 'copy'], ['wire', 'wire'],
    ['block.Ground', 'ground'], ['category.Thermal', 'thermal'],
    ['settings', 'simulation'], ['guide.controller', 'controller'], ['run', 'run'],
    ['guide.results', 'results'], ['guide.pan', 'pan'], ['guide.example', 'example'], ['button.save', 'save'],
  ];
  const shortcuts = [
    ['select', 'V'], ['wire', 'W'], ['pan', 'H'], ['fit', 'F'], ['rotation', 'R'], ['cancel', 'Esc'],
    ['selectAll', 'Ctrl+A'], ['copy', 'Ctrl+C'], ['paste', 'Ctrl+V'], ['duplicate', 'Ctrl+D'],
    ['button.save', 'Ctrl+S'], ['button.open', 'Ctrl+O'], ['undo', 'Ctrl+Z'], ['redo', 'Ctrl+Y'], ['run', 'Ctrl+Enter'],
  ];
  const target = t(config.desktop ? 'editor.guide.window' : 'editor.guide.tab');
  modal(t('editor.help'), `<div class="guide">
    ${topics.map(([title, key]) =>
      `<p><b>${t('editor.' + title)}</b> ${t('editor.guide.' + key + 'Text', { target })}</p>`).join('')}
    <h3>${t('editor.guide.shortcuts')}</h3>
    <div>${shortcuts.map(([label, key]) =>
      `<span>${t('editor.' + label)}<kbd>${key}</kbd></span>`).join('')}</div></div>`);
}

function execute(action: string) {
  closeMenu();
  if (disabled(action)) return;
  const b = model.block;
  switch (action) {
    case 'examples': openExamples(insertExample); break;
    case 'select': case 'wire': case 'hand': view.cancel(action); break;
    case 'grid': view.grid = !view.grid; view.render(); break;
    case 'snap': view.snap = !view.snap; view.updateTools(); break;
    case 'in': view.scale(view.zoom * 1.2); break;
    case 'out': view.scale(view.zoom / 1.2); break;
    case 'reset': view.scale(1); break;
    case 'fit': view.fit(); break;
    case 'rotate-left': case 'rotate':
      if (b) model.update({ ...b, rotation: (b.rotation + (action === 'rotate' ? 270 : 90)) % 360 });
      break;
    case 'selectAll': view.cancel(); model.selectBlocks(new Set(model.diagram.blocks.map(b => b.id))); break;
    case 'copy': clipboard = model.copy(); break;
    case 'paste': if (clipboard) view.paste(clipboard); break;
    case 'duplicate': view.paste(model.copy()); break;
    case 'delete': view.cancel(); model.remove(); break;
    case 'undo': case 'redo': view.cancel(); model.history(action === 'undo'); break;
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
  const button = target.closest<HTMLElement>('[data-menu]');
  if (button) return showMenu(button);
  const action = target.closest<HTMLElement>('[data-action]')?.dataset.action;
  if (action) execute(action);
});
document.addEventListener('keydown', e => {
  if (e.isComposing || dialog.open) return;
  const key = e.key.toLowerCase();
  const ctrl = e.ctrlKey || e.metaKey;
  if (ctrl && !e.shiftKey && !e.altKey && key === 'enter') {
    e.preventDefault();
    if (!e.repeat) execute('run');
    return;
  }
  if (files.running) {
    if (ctrl && ['s', 'o'].includes(key)) e.preventDefault();
    return;
  }
  const field = activeField();
  if (key === 'escape') {
    if (!menu.hidden) closeMenu();
    else if (field) field.blur();
    else { view.cancel(); model.select(''); }
    return;
  }
  const checkbox = field instanceof HTMLInputElement && field.type === 'checkbox';
  if (field && !ctrl && (!checkbox || key === ' ')) return;
  if (field instanceof HTMLInputElement && !checkbox && !['s', 'o', 'n', 'w'].includes(key)) return;
  if (ctrl && ['a', 'c', 'v'].includes(key) && (e.shiftKey || e.altKey || field instanceof HTMLSelectElement)) return;
  if (key === ' ' && !ctrl) {
    if (e.target instanceof HTMLElement && e.target.matches('#run, .panel-toggle, [data-action=examples]')) return;
    e.preventDefault();
    view.space = true;
    view.updateTools();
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
        a: 'selectAll', c: 'copy', v: 'paste', d: 'duplicate' }
    : { v: 'select', h: 'hand', w: 'wire', g: 'grid', s: 'snap', r: 'rotate', f: 'fit', '1': 'reset',
        '+': 'in', '=': 'in', '-': 'out', delete: 'delete', backspace: 'delete', '?': 'help' };
  if (shortcuts[key]) {
    e.preventDefault();
    field?.blur();
    execute(shortcuts[key]);
  } else if (!ctrl && key.startsWith('arrow') && model.selectedBlocks.length) {
    e.preventDefault();
    const step = view.snap ? 10 : 1;
    const dx = key === 'arrowleft' ? -step : key === 'arrowright' ? step : 0;
    const dy = key === 'arrowup' ? step : key === 'arrowdown' ? -step : 0;
    view.nudge({ x: dx, y: dy });
  }
});
function releaseSpace() { view.space = false; view.updateTools(); }
window.addEventListener('blur', releaseSpace);
document.addEventListener('keyup', e => { if (e.key === ' ') releaseSpace(); });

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
  if (dialog.open || activeField() || model.closed || files.running) return;
  const command = JSON.parse(e.data);
  if (command.action === 'fit') view.fit();
  if (command.action === 'tool') view.cancel(command.tool);
  if (command.action === 'select') {
    const block = model.diagram.blocks.find(b => b.name === command.name);
    if (block) { view.cancel(); model.select(block.id); }
  }
};
