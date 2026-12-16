import { $, dialog, escape, icon, modal, toast } from './ui.js';
import { blockNames, labels, shape, symbolRotation, symbolViewBox } from './symbols.js';
import { language, onLanguageChange, t } from './i18n.js';
import { Arrangement, Charts, number, Style } from './charts.js';
import {
  isFlow, nameOf, Project, quantityKey, Result, ResultChanged, Signal, WaveformError, Waveforms,
} from './results.js';

interface EditorResult { path: string | null; result: string | null; dirty: boolean; running: boolean }
interface Sheet {
  index: number;
  selected: Map<string, Style>;
  layout: Arrangement;
  x: string;
}

const palette = ['#285deb', '#009987', '#e57022', '#9453d5', '#d84468', '#3286ba', '#897b16', '#324870'];
const project = $<HTMLSelectElement>('#project');
const search = $<HTMLInputElement>('#filter');
const xAxis = $<HTMLSelectElement>('#x-axis');
const quantityButtons = document.querySelectorAll<HTMLButtonElement>('#quantity button');
const list = $('#list');
const pages = new Map<string, Sheet[]>();
let sheet: Sheet;
let result: Waveforms | undefined;
let plotVersion = 0;
let displayed: { sheet: Sheet; x: string; keys: string[] } | undefined;
let path = new URLSearchParams(location.search).get('path') || '';
let quantity = '';
let request: AbortController | undefined;
let retryMetadata = false;
const charts = new Charts(editStyle);

function newSheet(index: number): Sheet {
  return { index, selected: new Map(), layout: 'individual', x: 'time' };
}

function select(signal: Signal, checked: boolean) {
  if (!checked) sheet.selected.delete(signal.key);
  else if (!sheet.selected.has(signal.key)) {
    const used = new Set(Array.from(sheet.selected.values(), s => s.color));
    const color = palette.find(c => !used.has(c)) ?? palette[sheet.selected.size % palette.length];
    sheet.selected.set(signal.key, { label: nameOf(signal), color, dash: 'solid', marker: '' });
  }
}

function editStyle(key: string) {
  const style = sheet.selected.get(key)!;
  const options = (values: string[]) => values.map(value =>
    `<option value="${value}">${t('viewer.style.' + (value || 'none'))}</option>`).join('');
  modal(t('viewer.style'), `<form id="style-form">
    <label>${t('viewer.legend')}<input id="line-label" class="input" maxlength="60" required></label>
    <label>${t('viewer.color')}<input id="color" type="color"></label>
    <label>${t('viewer.lineStyle')}<select id="dash">
      ${options(['solid', 'dash', 'dot', 'dashdot'])}
    </select></label>
    <label>${t('viewer.marker')}<select id="marker">
      ${options(['', 'circle', 'square', 'triangle-up', 'triangle-down', 'diamond', 'cross', 'x',
        'star', 'pentagon', 'hexagon'])}
    </select></label>
    <div class="buttons"><button type="button" class="secondary" id="cancel-style">${t('viewer.cancel')}</button>
      <button class="primary">${t('viewer.apply')}</button></div></form>`);
  const label = $<HTMLInputElement>('#line-label');
  const color = $<HTMLInputElement>('#color');
  const dash = $<HTMLSelectElement>('#dash');
  const marker = $<HTMLSelectElement>('#marker');
  label.value = style.label;
  color.value = style.color;
  dash.value = style.dash;
  marker.value = style.marker;
  $('#cancel-style').onclick = () => dialog.close();
  $('#style-form').onsubmit = e => {
    e.preventDefault();
    style.label = label.value.trim() || key;
    style.color = color.value;
    style.dash = dash.value;
    style.marker = marker.value;
    dialog.close();
    plot();
  };
}

function buildList(signals: Signal[]) {
  list.replaceChildren();
  xAxis.replaceChildren(new Option('', 'time'));
  const kinds = new Set<string>(signals.map(s => s.quantity));
  $('#quantity').hidden = !kinds.size;
  $('#quantity').classList.toggle('mixed', kinds.size > 2);
  for (const button of quantityButtons) {
    const kind = button.dataset.kind!;
    button.hidden = !!kind && !kinds.has(kind);
  }
  const groups = new Map<string, HTMLDetailsElement>();
  for (const s of signals) {
    const name = nameOf(s);
    xAxis.add(new Option(name + ' [' + s.unit + ']', s.key));
    let group = groups.get(s.block);
    if (!group) {
      group = document.createElement('details');
      group.open = true;
      group.dataset.domain = s.unit === 'K' || s.unit === 'W' ? 'thermal' : 'electrical';
      group.innerHTML = `<summary>${icon('down')}
        <svg viewBox="${symbolViewBox(s.type)}" aria-hidden="true">
          <g transform="rotate(${-symbolRotation(s.type)})">${shape(s.type, false, false, true)}</g></svg>
        <strong>${escape(s.block)}</strong><span></span></summary>`;
      list.append(group);
      groups.set(s.block, group);
    }
    const row = document.createElement('label');
    row.className = 'signal';
    row.innerHTML = `<input type="checkbox">
      <span class="description"><span>${escape(name)}</span><small></small></span><i></i>`;
    const box = row.querySelector('input')!;
    box.value = s.key;
    box.onchange = () => { select(s, box.checked); plot(); };
    group.append(row);
  }
  translateList();
  selectQuantity(kinds.has(quantity) ? quantity : '');
}

function translateList() {
  xAxis.options[0].text = t('viewer.time');
  list.dataset.noMatch = t('viewer.noMatch');
  list.querySelectorAll<HTMLElement>('.signal').forEach((row, index) => {
    const s = result!.info.signals[index];
    const description = t(quantityKey(s));
    row.parentElement!.querySelector('summary span')!.textContent = labels[s.type];
    row.querySelector('small')!.textContent = description + ' [' + s.unit + ']';
    row.querySelector('input')!.setAttribute('aria-label', nameOf(s) + ' ' + description);
    row.title = s.key + '  ' + t(isFlow(s) ? 'viewer.through' : 'viewer.across');
  });
}

function visible(s: Signal) {
  if (quantity && quantity !== s.quantity) return false;
  const term = search.value.toLowerCase().trim();
  return !term || [s.key, nameOf(s), '[' + s.unit + ']', s.type, blockNames(s.type),
    t(quantityKey(s), {}, 'ja'), t(quantityKey(s), {}, 'en')].some(value => value.toLowerCase().includes(term));
}

function selectQuantity(kind: string) {
  quantity = kind;
  for (const button of quantityButtons) button.setAttribute('aria-pressed', String(button.dataset.kind === kind));
  filterList();
}

function filterList() {
  const signals = result?.info.signals || [];
  list.querySelectorAll<HTMLElement>('.signal').forEach((row, i) => row.hidden = !visible(signals[i]));
  for (const group of list.querySelectorAll('details')) {
    group.hidden = !group.querySelector('.signal:not([hidden])');
    if (search.value || quantity) group.open = true;
  }
  list.classList.toggle('no-match', !!signals.length && !signals.some(visible));
  $<HTMLButtonElement>('#check-all').disabled = !signals.some(visible);
}

function placeholder(title: string, message = '', detail = '') {
  const heading = $('#no-plot h2');
  heading.dataset.i18n = title;
  heading.textContent = t(title);
  const help = $('#no-plot p');
  if (message) help.dataset.i18n = message;
  else delete help.dataset.i18n;
  help.textContent = message ? t(message) : detail;
  $('#no-plot').hidden = false;
}

function requestError(error: unknown) {
  if (error instanceof WaveformError) return { key: error.message, text: t(error.message) };
  if (error instanceof Error && !(error instanceof TypeError || error instanceof SyntaxError)) {
    return { key: '', text: error.message }; // The API already translated the message.
  }
  return { key: 'viewer.networkError', text: t('viewer.networkError') };
}

function counts() {
  const count = displayed?.keys.length ?? 0;
  $('#chosen').textContent = t(count === 1 ? 'viewer.oneShown' : 'viewer.shown', { count });
  if (result) {
    const samples = result.info.samples;
    $('#samples').textContent = t(samples === 1 ? 'viewer.oneSample' : 'viewer.samples',
      { count: samples.toLocaleString(language()) });
  }
}

function clearPlot() {
  displayed = undefined;
  charts.draw([], { title: '', values: new Float64Array() }, sheet.layout);
  counts();
}

async function plot() {
  const version = ++plotVersion;
  // Suppress flashes for fast plots. A superseded render must never hide the
  // indicator for a later selection, even when both await the same transfer.
  const indicator = $('#plot-loading');
  const timer = window.setTimeout(() => {
    if (version === plotVersion) indicator.hidden = false;
  }, 250);
  try {
    await updatePlot(version);
  } finally {
    clearTimeout(timer);
    if (version === plotVersion) indicator.hidden = true;
  }
}

async function updatePlot(version: number) {
  const signals = result?.info.signals || [];
  const selected = sheet.selected;
  list.querySelectorAll<HTMLInputElement>('input').forEach(box => {
    const style = selected.get(box.value);
    box.checked = !!style;
    box.parentElement!.style.setProperty('--color', style?.color ?? 'transparent');
  });
  $('#count').textContent = selected.size + ' / ' + signals.length;
  $<HTMLButtonElement>('#clear').disabled = !selected.size;
  for (const tool of document.querySelectorAll('#layout button')) {
    tool.setAttribute('aria-pressed', String(tool.id === sheet.layout));
  }
  xAxis.value = sheet.x;
  const keys = selected.size ? new Set(['time', sheet.x, ...selected.keys()]) : new Set<string>();
  const loading = result?.load(keys, percent => {
    if (version !== plotVersion) return;
    status('viewer.loadingWave', false, ` ${percent}%`);
  });
  if (!result || !selected.size) {
    clearPlot();
    placeholder('viewer.choose', 'viewer.chooseHelp');
    if (result) ready(result.info);
    return;
  }
  if (loading) {
    // Keep a valid graph visible while adding a curve or updating this sheet.
    if (displayed && (displayed.sheet !== sheet || displayed.x !== sheet.x ||
        displayed.keys.some(key => !selected.has(key)))) clearPlot();
    $('#no-plot').hidden = true;
    $<HTMLButtonElement>('#export').disabled = true;
    status('viewer.loadingWave');
    try {
      await loading;
    } catch (error) {
      if (version !== plotVersion) return;
      status(displayed ? 'viewer.previousWave' : 'viewer.loadError', true);
      const { key, text } = requestError(error);
      if (!displayed) placeholder('viewer.waveError', key, text);
      if (error instanceof ResultChanged) void refresh();
      else if (displayed) toast(text, true);
      return;
    }
    // Another selection, page, or project may have taken over during the fetch.
    if (version !== plotVersion) return;
  }
  const values = result;
  const byKey = new Map(signals.map(s => [s.key, s]));
  // Map iteration preserves the order in which checkboxes were selected.
  const ordered = sheet.layout === 'individual'
    ? Array.from(selected.keys(), key => byKey.get(key)!)
    : signals.filter(s => selected.has(s.key));
  const lines = ordered.map(s => ({ ...s, ...selected.get(s.key)!, values: values.get(s.key)! }));
  const other = byKey.get(sheet.x);
  const title = other ? nameOf(other) + ' [' + other.unit + ']' : t('viewer.time');
  displayed = { sheet, x: sheet.x, keys: [...selected.keys()] };
  $('#no-plot').hidden = true;
  status('viewer.loading');
  await charts.draw(lines, { title, key: other?.key, values: values.get(sheet.x)! }, sheet.layout);
  if (version !== plotVersion) return;
  $<HTMLButtonElement>('#export').disabled = false;
  counts();
  ready(result.info);
}

function activate(next: Sheet) {
  sheet = next;
  renderTabs();
  plot();
}

function renderTabs() {
  const tabs = $('#tabs');
  tabs.replaceChildren();
  const sheets = pages.get(path)!;
  for (const page of sheets) {
    const tab = document.createElement('div');
    tab.className = 'tab';
    const open = document.createElement('button');
    const title = t('viewer.sheet', { index: page.index });
    open.textContent = title;
    open.setAttribute('aria-pressed', String(page === sheet));
    open.onclick = () => activate(page);
    tab.append(open);
    if (sheets.length > 1) {
      const close = document.createElement('button');
      close.title = t('viewer.closeSheet', { title });
      close.innerHTML = icon('x');
      close.onclick = () => {
        const i = sheets.indexOf(page);
        sheets.splice(i, 1);
        activate(page === sheet ? sheets[Math.max(0, i - 1)] : sheet);
      };
      tab.append(close);
    }
    tabs.append(tab);
  }
  tabs.querySelector('[aria-pressed=true]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

function show(data: Result) {
  const previous = result?.info.path === data.path ? sheet : undefined;
  if (!previous || result?.info.revision !== data.revision) {
    result?.cancelExcept();
    result = new Waveforms(data);
  }
  const keys = new Set(data.signals.map(s => s.key));
  const saved = pages.get(path);
  if (!saved) {
    pages.set(path, [newSheet(1)]);
  } else {
    for (const savedSheet of saved) {
      for (const key of savedSheet.selected.keys()) if (!keys.has(key)) savedSheet.selected.delete(key);
      if (!keys.has(savedSheet.x)) savedSheet.x = 'time';
    }
  }
  buildList(data.signals);
  activate(previous ?? pages.get(path)![0]);
  counts();
  $('#duration').textContent = number(data.start) + ' – ' + number(data.end) + ' s';
  $('#duration').hidden = $('#samples').hidden = false;
  xAxis.disabled = $<HTMLButtonElement>('#new-sheet').disabled = false;
  if (!data.signals.length) placeholder('viewer.noSignals', 'viewer.noSignalsHelp');
}

function empty(reason: string, help = '', detail = '') {
  result?.cancelExcept();
  result = undefined;
  sheet = newSheet(1);
  buildList([]);
  $('#tabs').replaceChildren();
  $('#duration').hidden = $('#samples').hidden = true;
  xAxis.disabled = $<HTMLButtonElement>('#new-sheet').disabled = true;
  plot();
  placeholder(reason, help, detail);
}

let connection = { key: 'viewer.loading', progress: '' };
function status(key: string, warning = false, progress = '') {
  connection = { key, progress };
  $('#connection span').textContent = t(key) + progress;
  $('#connection').classList.toggle('warning', warning);
}

function ready(info: Project) {
  status(info.stale ? 'viewer.stale' : 'viewer.ready', info.stale);
}

async function requestJSON<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal });
  const data = await response.json();
  if (!response.ok) throw Error(data.error);
  return data;
}

function switchProject(next: string) {
  if (path === next) return;
  path = next;
  history.replaceState(null, '', '?' + new URLSearchParams({ path }));
  search.value = '';
  empty('ui.loadingResults');
}

async function refresh(reason: 'open' | 'reload' | 'select' | 'poll' = 'poll') {
  const force = reason === 'reload' || reason === 'select';
  if (request && !force) return;
  request?.abort();
  const current = request = new AbortController();
  let data: Result | undefined;
  let editor: EditorResult | undefined;
  try {
    // A periodic check must not override a project selected for comparison.
    if (reason === 'reload' || (reason === 'open' && !path)) {
      status('viewer.contacting');
      try {
        editor = await requestJSON<EditorResult>('/api/results/editor', current.signal);
      } catch (error) {
        if (!current.signal.aborted) console.warn(t('viewer.noEditor'), error);
      }
      if (current.signal.aborted) return;
      if (editor?.path) switchProject(editor.path);
    }
    const { projects } = await requestJSON<{ projects: Project[] }>('/api/results', current.signal);
    if (current.signal.aborted) return;
    if (!path && projects.length) path = projects[0].path;
    const info = projects.find(p => p.path === path);
    const names = projects.map(p => p.path);
    if (!info) names.unshift(path);
    if (Array.from(project.options, o => o.value).join('\n') !== names.join('\n')) {
      project.replaceChildren(...names.map(name => new Option(name || t('viewer.emptyProject'), name)));
    }
    project.value = path;
    project.disabled = !projects.length;
    project.title = editor?.result ?? (info ? path + '/result.npz' : path);
    if (!info) {
      status('viewer.waiting');
      empty('viewer.empty', 'viewer.emptyHelp');
      return;
    }
    const currentInfo = result?.info;
    if (force || retryMetadata || currentInfo?.path !== path ||
        currentInfo.revision !== info.revision || currentInfo.stale !== info.stale) {
      status('viewer.loading');
      data = await requestJSON<Result>('/api/results/data?' + new URLSearchParams({ path }), current.signal);
      if (current.signal.aborted) return;
      retryMetadata = false;
    }
  } catch (error) {
    if (current.signal.aborted) return;
    retryMetadata = true;
    status(result ? 'viewer.previousResult' : 'viewer.loadError', true);
    const { key, text } = requestError(error);
    if (!result) empty('viewer.resultsError', key, text);
    else if (reason !== 'poll') toast(text, true);
    return;
  } finally {
    if (request === current) request = undefined;
  }
  // Rendering errors must not discard the signals from a successful request.
  if (data) show(data);
  if (editor?.path && editor.running) toast(t('viewer.running'));
  else if (editor?.path && editor.dirty) toast(t('viewer.dirty'));
  else if (reason === 'reload' && editor?.result) toast(t('viewer.reloaded', { path: editor.result }));
  else if (reason === 'reload' && !editor?.path) toast(t('viewer.reloadHere'));
}

function selectProject(next: string) {
  switchProject(next);
  void refresh('select');
}

project.onchange = () => selectProject(project.value);
$('#refresh').onclick = () => void refresh('reload');
search.oninput = filterList;
for (const button of quantityButtons) button.onclick = () => selectQuantity(button.dataset.kind!);
$('#clear').onclick = () => { sheet.selected.clear(); plot(); };
$('#check-all').onclick = () => { result?.info.signals.filter(visible).forEach(s => select(s, true)); plot(); };
xAxis.onchange = () => { sheet.x = xAxis.value; plot(); };
for (const button of document.querySelectorAll<HTMLButtonElement>('#layout button')) {
  button.onclick = () => { sheet.layout = button.id as Arrangement; plot(); };
}
$('#new-sheet').onclick = () => {
  const indexes = pages.get(path)!.map(p => p.index);
  let index = 1;
  while (indexes.includes(index)) index++;
  const next = newSheet(index);
  pages.get(path)!.push(next);
  activate(next);
};
$('#hide-list').onclick = () => $('main').classList.add('collapsed');
$('#show-list').onclick = () => $('main').classList.remove('collapsed');
$('#csv').onclick = () => {
  $('#formats').hidePopover();
  const time = result?.get('time');
  if (time) charts.csv('result', time);
};
$('#html').onclick = () => {
  $('#formats').hidePopover();
  void charts.html('result').catch(() => toast(t('viewer.htmlError'), true));
};
$('#guide').onclick = () => {
  const row = (action: string, help: string, shift = false) =>
    `<tr><th scope="row">${shift ? '<kbd>Shift</kbd> + ' : ''}${t(action)}</th><td>${t(help)}</td></tr>`;
  const more = (title: string, help: string) => `<p><b>${t(title)}</b> ${t(help)}</p>`;
  modal(t('viewer.guide'), `<div class="guide">
    <table>
      <caption>${t('viewer.guide.controls')}</caption>
      <thead><tr><th scope="col">${t('viewer.guide.action')}</th><th scope="col">${t('viewer.guide.effect')}</th></tr></thead>
      <tbody>
        ${row('viewer.guide.drag', 'viewer.guide.zoom')}
        ${row('viewer.guide.drag', 'viewer.guide.pan', true)}
        ${row('viewer.guide.wheel', 'viewer.guide.horizontal')}
        ${row('viewer.guide.wheel', 'viewer.guide.vertical', true)}
        ${row('viewer.guide.doubleClick', 'viewer.guide.reset')}
        <tr><th scope="row">${t('viewer.measure')}<small>${t('viewer.guide.dual')}</small></th>
          <td>${t('viewer.guide.measure')}</td></tr>
      </tbody>
    </table>
    ${more('viewer.guide.refresh', 'viewer.guide.refreshHelp')}
    ${more('ui.variables', 'viewer.guide.variablesHelp')}
    ${more('viewer.guide.layout', 'viewer.guide.layoutHelp')}
    ${more('viewer.guide.sheets', 'viewer.guide.sheetsHelp')}
    ${more('ui.export', 'viewer.guide.exportHelp')}
  </div>`);
};
window.addEventListener('keydown', e => {
  if (dialog.open || e.target instanceof HTMLInputElement || e.ctrlKey || e.metaKey) return;
  if (e.key === '/') {
    e.preventDefault();
    $('#show-list').click();
    search.focus();
  }
  if (e.key === 'Escape') $('#exit-measure').click();
});
const narrow = matchMedia('(max-width: 760px)');
$('main').classList.toggle('collapsed', narrow.matches);
narrow.onchange = () => $('main').classList.toggle('collapsed', narrow.matches);
onLanguageChange(() => {
  $('#toast').hidden = true;
  translateList();
  if (result) renderTabs();
  counts();
  $('#connection span').textContent = t(connection.key) + connection.progress;
  for (const option of project.options) if (!option.value) option.text = t('viewer.emptyProject');
  charts.translate();
  // Request a fresh, localized error if the server couldn't read this result.
  if (connection.key === 'viewer.loadError') {
    if (retryMetadata) void refresh();
    else if (result) void plot();
  }
});
empty('ui.loadingResults');
// A completed run identifies the project directly, even if another editor tab
// has since gained focus or this viewer is in the background.
const events = new EventSource('/api/results/events');
events.addEventListener('simulation-complete', event => {
  selectProject(JSON.parse(event.data).path);
});
void refresh('open');
window.setInterval(() => { if (!document.hidden) void refresh(); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(); });
