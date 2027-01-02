import { navigation } from './navigation.js';
import { $, dialog, escape, icon, modal, setupFileMenu, toast } from './ui.js';
import {
  blockNames, isClutchState, isGasForce, isGear, isLiquid, isSensor, isThreePhaseMotor, isThreePhasePower, labels, liquidDomain,
  multibodyKinds, sensorDomains, shape, symbolRotation, symbolViewBox,
} from './symbols.js';
import { language, onLanguageChange, t } from './i18n.js';
import { Arrangement, Charts, number, Style } from './charts.js';
import { lineColor, plotTheme } from './plot-theme.js';
import { onThemeChange } from './theme.js';
import { PhasorRow, renderPhasors, savePhasors } from './phasors.js';
import { SubsystemNode, subsystemTree } from './subsystem-tree.js';
import {
  isEnthalpyFlow, isFlow, isPower, isQuality, nameOf, powerGroup, Project, quantities, quantityLabel, Result,
  ResultChanged, Signal, traces, WaveformError, waveformGroups, Waveforms, WaveformSettings, withUnit,
} from './results.js';

interface EditorResult { path: string | null; result: string | null; dirty: boolean; running: boolean }
interface Sheet {
  index: number;
  name?: string;
  selected: Map<string, Map<string, Style>>; // signal -> scalar column -> style
  layout: Arrangement;
  x: string;
}

const project = $<HTMLSelectElement>('#project');
const saveProject = $<HTMLButtonElement>('#save-project');
const hideFileMenu = setupFileMenu();
const saveCharts = $<HTMLButtonElement>('#html');
const saveData = $<HTMLButtonElement>('#csv');
const search = $<HTMLInputElement>('#filter');
const xAxis = $<HTMLSelectElement>('#x-axis');
const quantityToggle = $('#quantity-toggle');
const quantityFilter = $('#quantity');
const allQuantities = $<HTMLInputElement>('#quantity [data-kind=""]');
const writeFilter = $('#quantity [data-kind=write]').parentElement!;
// Dimensionless variables need distinct filters.
const spool = { filter: 'spool', label: 'editor.controller.spool' };
const liftFraction = { filter: 'liftFraction', label: 'editor.controller.liftFraction' };
const quality = { filter: 'quality', label: 'editor.controller.x' };
const stateOfCharge = { filter: 'soc', label: 'editor.controller.soc' };
const driveline = ['clutchState', 'speedRatio', 'torqueRatio'].map(filter => ({ filter, label: 'editor.controller.' + filter }));
driveline.push({ filter: 'actualThrottle', label: 'editor.controller.engine.actualThrottle' });
// Core flux and the motor winding's flux linkage are both measured in Wb.
const coreFlux = { filter: 'coreFlux', label: 'editor.controller.flux' };
// Enthalpy flow also uses W.
const enthalpy = { filter: 'enthalpyFlow', label: 'viewer.enthalpyFlow' };
for (const { filter, label } of [...Object.values(waveformGroups), ...driveline, coreFlux, stateOfCharge, spool, liftFraction, quality, enthalpy]) {
  const option = document.createElement('label');
  option.innerHTML = `<input type="checkbox" data-kind="${filter}"><span data-i18n="${label}">${t(label)}</span>`;
  writeFilter.before(option);
}
const quantityOptions = quantityFilter.querySelectorAll<HTMLInputElement>('input:not([data-kind=""])');
const selectedKinds = new Set<string>();
const list = $('#list');
const expandAll = $<HTMLButtonElement>('#expand-signals');
const collapseAll = $<HTMLButtonElement>('#collapse-signals');
// Tree order can differ from the result columns, e.g. a root block after a subsystem.
const signalRows = new Map<Signal, HTMLLabelElement>();
const openBeforeFilter = new WeakMap<HTMLDetailsElement, boolean>();
const pages = new Map<string, { sheets: Sheet[]; active: number; phasors: boolean }>();
let sheet: Sheet;
let result: Waveforms | undefined;
let plotVersion = 0;
let displayed: { sheet: Sheet; x: string; keys: string[] } | undefined;
let phasors: PhasorRow[] | undefined;
let path = new URLSearchParams(location.search).get('path') || '';
const updateLinks = navigation(next => { if (path !== next) selectProject(next); });
updateLinks(path);
let request: AbortController | undefined;
let retryMetadata = false;
const charts = new Charts(editStyle);

function newSheet(index: number): Sheet {
  return { index, selected: new Map(), layout: 'individual', x: 'time' };
}

function restore(settings?: WaveformSettings | null) {
  if (!settings?.sheets.length) return { sheets: [newSheet(1)], active: 1, phasors: true };
  const sheets = settings.sheets.map(({ selected, ...page }) => ({
    ...page,
    selected: new Map(selected.map(({ key, traces }) => [
      key, new Map(traces.map(({ key, ...style }) => [key, style])),
    ])),
  }));
  return { sheets, active: settings.active, phasors: settings.phasors };
}

function snapshot(): WaveformSettings | null {
  if (!result || !path) return null;
  $('#tabs').querySelector('input')?.blur();
  const { sheets, active } = pages.get(path)!;
  return {
    active, phasors: !!phasors,
    sheets: sheets.map(({ selected, ...page }) => ({
      ...page,
      selected: Array.from(selected, ([key, styles]) => ({
        key, traces: Array.from(styles, ([key, style]) => ({ key, ...style })),
      })),
    })),
  };
}

// A rerun may remove columns or change which traces belong to a signal.
function reconcile(sheets: Sheet[], signals: Signal[]) {
  const groups = new Map(signals.map(s => [s.key, traces(s).map(c => c.key)]));
  const columns = new Set([...groups.values()].flat());
  for (const page of sheets) {
    if (!columns.has(page.x)) page.x = 'time';
    for (const [key, styles] of page.selected) {
      const available = groups.get(key);
      for (const column of styles.keys()) if (!available?.includes(column)) styles.delete(column);
      if (!styles.size) page.selected.delete(key);
    }
  }
}

function select(signal: Signal, checked: boolean) {
  // Controller observations in a steady-state project are time series, not phasors.
  if (checked && phasors && signal.type === 'ControllerLog') setView(false);
  if (!checked) sheet.selected.delete(signal.key);
  else if (!sheet.selected.has(signal.key)) {
    const { palette } = plotTheme();
    const used = new Set(Array.from(sheet.selected.values()).flatMap(group => Array.from(group.values(), lineColor)));
    const next = palette.findIndex(c => !used.has(c));
    const styles = new Map<string, Style>();
    for (const trace of traces(signal)) {
      // Use the same component colors across all quaternion panels.
      const color = signal.components ? styles.size : next < 0 ? sheet.selected.size % palette.length : next;
      styles.set(trace.key, { label: nameOf(trace), color, dash: 'solid', marker: '' });
    }
    sheet.selected.set(signal.key, styles);
  }
}

function editStyle(signalKey: string, key: string) {
  const style = sheet.selected.get(signalKey)!.get(key)!;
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
  const initialColor = lineColor(style);
  color.value = initialColor;
  dash.value = style.dash;
  marker.value = style.marker;
  $('#cancel-style').onclick = () => dialog.close();
  $('#style-form').onsubmit = e => {
    e.preventDefault();
    style.label = label.value.trim() || key;
    if (color.value !== initialColor) style.color = color.value;
    style.dash = dash.value;
    style.marker = marker.value;
    dialog.close();
    plot();
  };
}

function filterKind(s: Signal) {
  if (s.type === 'ControllerLog') return waveformGroups.controllerLog.filter;
  if (s.parameter) return 'write';
  if (s.quantity === 'flux') return coreFlux.filter;
  if (s.quantity === 'soc') return stateOfCharge.filter;
  if (s.quantity === 'spool') return spool.filter;
  if (s.quantity === 'liftFraction') return liftFraction.filter;
  if (isClutchState(s.type, s.quantity)) return 'clutchState';
  if (s.quantity === 'speedRatio' || s.quantity === 'torqueRatio' || s.quantity === 'actualThrottle') return s.quantity;
  if (isQuality(s)) return quality.filter;
  if (isEnthalpyFlow(s)) return enthalpy.filter;
  if (isPower(s)) return powerGroup(s);
  return quantities[s.unit].filter;
}

function signalGroup(s: Signal, local: string) {
  const group = document.createElement('details');
  group.dataset.block = s.block;
  if (s.type === 'ControllerLog') {
    group.dataset.domain = 'controllerLog';
    group.innerHTML = `<summary title='controller["log"]'>${icon('down')}${icon('wave')}
      <strong data-i18n="viewer.controllerLog">${t('viewer.controllerLog')}</strong><span>controller.py</span></summary>`;
    return group;
  }
  const angle = symbolRotation(s.type);
  if (isSensor(s.type)) group.dataset.domain = sensorDomains[s.type];
  else if (multibodyKinds.has(s.type)) group.dataset.domain = 'multibody';
  else if (isGasForce(s.type)) group.dataset.domain = 'gas';
  else if (isLiquid(s.type)) group.dataset.domain = liquidDomain(s.type);
  else if (isGear(s.type) || ['FrictionClutch', 'TorqueConverter', 'VariableRatioTransmission'].includes(s.type)) {
    group.dataset.domain = 'rotational';
  } else if (isThreePhaseMotor(s.type) || isThreePhasePower(s.type)) group.dataset.domain = 'threePhase';
  else if (!s.parameter) group.dataset.domain = quantities[s.unit].domain;
  group.innerHTML = `<summary title="${escape(s.block)}">${icon('down')}
    <svg viewBox="${symbolViewBox(s.type)}" aria-hidden="true">
      <g transform="rotate(${-angle})">${shape(s.type, angle, { mini: true })}</g></svg>
    <strong>${local}</strong><span></span></summary>`;
  return group;
}

function appendSignals(parent: HTMLElement, node: SubsystemNode<Signal>) {
  const groups = new Map<string, HTMLDetailsElement>();
  for (const s of node.items) {
    const local = escape(s.block.slice(s.block.lastIndexOf('.') + 1));
    // A physical block may itself be named controller_log.
    const id = s.type === 'ControllerLog' ? '' : s.block;
    let group = groups.get(id);
    if (!group) {
      group = signalGroup(s, local);
      parent.append(group);
      groups.set(id, group);
    }
    const row = document.createElement('label');
    row.className = 'signal';
    const prefix = s.type === 'ControllerLog' ? '' : local + '.<wbr>';
    const badge = s.parameter ? `<em>${t('editor.controller.write')}</em>` : '';
    row.innerHTML = `<input type="checkbox">
      <span class="description"><span>${prefix}${escape(s.quantity)}${badge}</span><small></small></span><i></i>`;
    const box = row.querySelector('input')!;
    box.value = s.key;
    box.onchange = () => { select(s, box.checked); plot(); };
    group.append(row);
    signalRows.set(s, row);
  }
  for (const [name, child] of node.children) {
    const branch = document.createElement('details');
    branch.dataset.subsystem = child.path;
    branch.innerHTML = `<summary title="${escape(child.path)}">${icon('down')}${icon('folder')}
      <strong>${escape(name)}</strong></summary>`;
    appendSignals(branch, child);
    parent.append(branch);
  }
}

const groupPath = (group: HTMLDetailsElement) => group.dataset.domain === 'controllerLog'
  ? '' : group.dataset.subsystem ?? group.dataset.block!;

function buildList(signals: Signal[]) {
  // Re-running a simulation updates the signals without changing the user's tree.
  const closed = new Set([...list.querySelectorAll('details')]
    .filter(group => !(openBeforeFilter.get(group) ?? group.open)).map(groupPath));
  signalRows.clear();
  list.replaceChildren();
  xAxis.replaceChildren(new Option('', 'time'));
  const kinds = new Set<string>(signals.map(filterKind));
  quantityToggle.hidden = !kinds.size;
  if (!kinds.size) quantityFilter.hidePopover();
  for (const input of quantityOptions) {
    const kind = input.dataset.kind!;
    input.parentElement!.hidden = !kinds.has(kind);
    if (!kinds.has(kind)) selectedKinds.delete(kind);
  }
  for (const s of signals) {
    const name = nameOf(s);
    if (s.components) {
      // A horizontal axis requires one scalar, grouped under its parent signal.
      const group = document.createElement('optgroup');
      group.label = name;
      for (const c of traces(s)) group.append(new Option(nameOf(c), c.key));
      xAxis.append(group);
    } else xAxis.add(new Option(withUnit(name, s.unit), s.key));
  }
  appendSignals(list, subsystemTree(signals, s => s.block));
  for (const group of list.querySelectorAll('details')) group.open = !closed.has(groupPath(group));
  translateList();
  updateQuantities();
}

function translateList() {
  xAxis.options[0].text = t('viewer.time');
  list.dataset.noMatch = t('viewer.noMatch');
  for (const [s, row] of signalRows) {
    const description = quantityLabel(s);
    if (s.type === 'ControllerLog') {
      row.querySelector('input')!.setAttribute('aria-label', nameOf(s) + ' ' + description);
      row.title = s.key + '  ' + description;
      continue;
    }
    row.parentElement!.querySelector('summary span')!.textContent = labels[s.type];
    row.querySelector('small')!.textContent = s.components
      ? description + ' (WXYZ)' : withUnit(description, s.unit);
    const label = nameOf(s) + ' ' + description;
    const motion = multibodyKinds.has(s.type) || (s.type === 'PropellerForce' && ['T', 'Q'].includes(s.quantity))
      || (isGasForce(s.type) && (/^f[xyz]?$/.test(s.quantity) || ['speed', 'drag', 'axialDrag'].includes(s.quantity)));
    const kind = s.parameter ? 'viewer.writeParameter' : isSensor(s.type) ? 'viewer.measurement'
      : s.internal ? 'viewer.internal' : motion ? 'viewer.motion'
      : isFlow(s) ? 'viewer.through' : 'viewer.across';
    row.querySelector('input')!.setAttribute('aria-label', s.parameter ? label + ' ' + t(kind) : label);
    row.title = s.components ? traces(s).map(nameOf).join(', ') : s.key + '  ' + t(kind);
  }
}

function visible(s: Signal) {
  if (selectedKinds.size && !selectedKinds.has(filterKind(s))) return false;
  const term = search.value.toLowerCase().trim();
  return !term || [s.key, nameOf(s), s.unit && '[' + s.unit + ']', s.type,
    s.type === 'ControllerLog' ? 'controller.py' : blockNames(s.type),
    ...(s.components ? traces(s).flatMap(c => [c.key, nameOf(c)]) : []),
    s.parameter ? t('viewer.writeParameter') : s.internal ? t('viewer.internal') : '',
    quantityLabel(s, 'ja'), quantityLabel(s, 'en')].some(value => value.toLowerCase().includes(term));
}

function updateQuantities() {
  const names = [];
  allQuantities.checked = !selectedKinds.size;
  for (const input of quantityOptions) {
    input.checked = selectedKinds.has(input.dataset.kind!);
    if (input.checked) names.push(input.parentElement!.textContent!);
  }
  quantityToggle.title = names.length ? names.join(language() === 'ja' ? '、' : ', ') : t('ui.all');
  $('#quantity-summary').textContent = names.length > 2
    ? t('viewer.selectedTypes', { count: names.length }) : quantityToggle.title;
  filterList();
}

function filterList() {
  const filtering = search.value.trim() || selectedKinds.size;
  let matches = false;
  for (const [signal, row] of signalRows) {
    row.hidden = !visible(signal);
    if (!row.hidden) matches = true;
  }
  for (const group of list.querySelectorAll('details')) {
    group.hidden = !group.querySelector('.signal:not([hidden])');
    if (filtering && !group.hidden) {
      if (!openBeforeFilter.has(group)) openBeforeFilter.set(group, group.open);
      group.open = true;
    } else if (openBeforeFilter.has(group)) {
      group.open = openBeforeFilter.get(group)!;
      openBeforeFilter.delete(group);
    }
  }
  list.classList.toggle('no-match', signalRows.size > 0 && !matches);
  expandAll.disabled = collapseAll.disabled = !matches;
  $<HTMLButtonElement>('#check-all').disabled = !matches;
  if (phasors) updatePhasors();
}

function setAllExpanded(expanded: boolean) {
  for (const group of list.querySelectorAll<HTMLDetailsElement>('details:not([hidden])')) group.open = expanded;
  list.scrollTop = 0;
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
  const count = phasors?.length ?? displayed?.keys.length ?? 0;
  $('#chosen').textContent = t(count === 1 ? 'viewer.oneShown' : 'viewer.shown', { count });
  if (result) {
    const samples = result.info.samples;
    $('#samples').textContent = t(samples === 1 ? 'viewer.oneSample' : 'viewer.samples',
      { count: samples.toLocaleString(language()) });
  }
}

function setView(preferPhasors: boolean) {
  const info = result?.info;
  const available = !!info?.signals.some(s => s.phasor);
  const active = available && preferPhasors;
  if (available) pages.get(path)!.phasors = active;
  phasors = active ? [] : undefined;
  $('#result-mode').hidden = !available;
  $('#show-phasors').setAttribute('aria-pressed', String(active));
  $('#show-waveforms').setAttribute('aria-pressed', String(!active));
  $('#plots').classList.toggle('phasor-mode', active);
  $('#phasors').hidden = $('#phasor-hint').hidden = !active;
  $('#phasor-frequency').hidden = !active || info?.frequency === undefined;
  if (info?.frequency !== undefined) $('#phasor-frequency').textContent = number(info.frequency) + ' Hz';
  $('#workspace-results').hidden = $('#wheel-hint').hidden = saveCharts.hidden = active;
  $('#duration').hidden = $('#samples').hidden = active || !info;
  const label = $('#csv [data-i18n]');
  label.dataset.i18n = active ? 'viewer.savePhasors' : 'ui.saveData';
  label.textContent = t(label.dataset.i18n);
  if (!active) $('#phasor-table tbody').replaceChildren();
}

function updatePhasors() {
  // Keep checked signals across searches, just as the waveform plot does.
  const signals = [...signalRows.keys()].filter(s => s.type !== 'ControllerLog');
  const selected = signals.filter(s => sheet.selected.has(s.key));
  const visible = selected.length ? selected : signals.filter(s => !signalRows.get(s)!.hidden);
  phasors = renderPhasors(visible);
  saveData.disabled = !phasors.length;
  saveCharts.disabled = true;
  counts();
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

function updateSwatches() {
  list.querySelectorAll<HTMLInputElement>('input').forEach(box => {
    const styles = sheet.selected.get(box.value);
    box.checked = !!styles;
    const colors = styles ? Array.from(styles.values(), lineColor) : [];
    const swatch = colors.length > 1 ? 'linear-gradient(to right, ' + colors.map((color, i) =>
      `${color} ${100 * i / colors.length}% ${100 * (i + 1) / colors.length}%`).join(', ') + ')' : colors[0];
    box.parentElement!.style.setProperty('--color', swatch ?? 'transparent');
  });
}

async function updatePlot(version: number) {
  const signals = result?.info.signals || [];
  const selected = sheet.selected;
  updateSwatches();
  $('#count').textContent = selected.size + ' / ' + signals.length;
  $<HTMLButtonElement>('#clear').disabled = !selected.size;
  for (const tool of document.querySelectorAll('#layout button')) {
    tool.setAttribute('aria-pressed', String(tool.id === sheet.layout));
  }
  xAxis.value = sheet.x;
  if (result && phasors) {
    result.cancelExcept();
    if (displayed) clearPlot();
    updatePhasors();
    ready(result.info);
    return;
  }
  saveData.disabled = saveCharts.disabled = true;
  const keys = selected.size ? new Set(['time', sheet.x]) : new Set<string>();
  for (const styles of selected.values()) for (const key of styles.keys()) keys.add(key);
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
  const lines = ordered.flatMap(s => {
    const styles = selected.get(s.key)!;
    return traces(s).filter(c => styles.has(c.key)).map(c => ({
      ...c, ...styles.get(c.key)!, signalKey: s.key, values: values.get(c.key)!,
    }));
  });
  const other = sheet.x === 'time' ? undefined : signals.flatMap(traces).find(c => c.key === sheet.x);
  const title = other ? withUnit(nameOf(other), other.unit) : t('viewer.time');
  displayed = { sheet, x: sheet.x, keys: [...selected.keys()] };
  $('#no-plot').hidden = true;
  status('viewer.loading');
  await charts.draw(lines, { title, key: other?.key, values: values.get(sheet.x)! }, sheet.layout);
  if (version !== plotVersion) return;
  saveData.disabled = saveCharts.disabled = false;
  counts();
  ready(result.info);
}

function activate(next: Sheet, button?: HTMLButtonElement) {
  sheet = next;
  pages.get(path)!.active = next.index;
  if (button) {
    // Keep the clicked button in place for the second click and keyboard focus.
    $('#tabs').querySelector('[aria-pressed=true]')?.setAttribute('aria-pressed', 'false');
    button.setAttribute('aria-pressed', 'true');
    button.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  } else renderTabs();
  plot();
}

function renameSheet(page: Sheet, open: HTMLButtonElement) {
  if (page !== sheet) activate(page, open);
  const input = document.createElement('input');
  input.setAttribute('aria-label', t('viewer.sheetName'));
  input.value = open.textContent!;
  let cancelled = false;
  input.onkeydown = event => {
    if (event.isComposing || (event.key !== 'Enter' && event.key !== 'Escape')) return;
    event.preventDefault();
    cancelled = event.key === 'Escape';
    input.blur();
    open.focus();
  };
  input.onblur = () => {
    if (!cancelled) {
      const name = input.value.replace(/[\p{Cc}\p{Zl}\p{Zp}]/gu, ' ').trim();
      const fallback = t('viewer.sheet', { index: page.index });
      if (name && name !== fallback) page.name = name;
      else delete page.name;
      open.textContent = page.name ?? fallback;
      const close = input.nextElementSibling;
      if (close instanceof HTMLButtonElement) close.title = t('viewer.closeSheet', { title: open.textContent });
    }
    input.replaceWith(open);
  };
  open.replaceWith(input);
  input.focus();
  input.select();
}

function renderTabs() {
  const tabs = $('#tabs');
  tabs.replaceChildren();
  const { sheets } = pages.get(path)!;
  for (const page of sheets) {
    const tab = document.createElement('div');
    tab.className = 'tab';
    const open = document.createElement('button');
    const title = page.name ?? t('viewer.sheet', { index: page.index });
    open.textContent = title;
    open.setAttribute('aria-pressed', String(page === sheet));
    open.setAttribute('aria-keyshortcuts', 'F2');
    open.onclick = () => {
      open.focus();
      if (page !== sheet) activate(page, open);
    };
    open.ondblclick = () => renameSheet(page, open);
    open.onkeydown = event => {
      if (event.key !== 'F2' || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      renameSheet(page, open);
    };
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
  if (!data.signals.length) {
    empty('viewer.noSignals', 'viewer.noSignalsHelp');
    ready(data);
    return;
  }
  if (result?.info.path !== data.path || result.info.revision !== data.revision) {
    result?.cancelExcept();
    result = new Waveforms(data);
  }
  // Read the saved settings only once per project. Polling or rerunning must
  // not replace edits made since the project was opened in this viewer.
  const view = pages.get(path) ?? restore(data.waveforms);
  pages.set(path, view);
  reconcile(view.sheets, data.signals);
  buildList(data.signals);
  setView(view.phasors);
  activate(view.sheets.find(s => s.index === view.active) ?? view.sheets[0]);
  counts();
  $('#duration').textContent = number(data.start) + ' – ' + number(data.end) + ' s';
  xAxis.disabled = $<HTMLButtonElement>('#new-sheet').disabled = false;
  saveProject.disabled = !path;
}

function empty(reason: string, help = '', detail = '') {
  result?.cancelExcept();
  result = undefined;
  saveProject.disabled = true;
  sheet = newSheet(1);
  setView(false);
  buildList([]);
  $('#tabs').replaceChildren();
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
  updateLinks(path);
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
    if (!path && projects.length) {
      path = projects[0].path;
      updateLinks(path);
    }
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
saveProject.onclick = async () => {
  const current = path;
  const waveforms = snapshot();
  if (!waveforms) return;
  saveProject.disabled = true;
  try {
    const response = await fetch('/api/results/waveforms', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: current, waveforms }),
    });
    if (!response.ok) throw Error((await response.json().catch(() => ({}))).error || response.statusText);
    if (current === path) toast(t('viewer.saved'));
  } catch (error) {
    toast(t('viewer.saveError') + ' ' + (error as Error).message, true);
  } finally {
    if (current === path) saveProject.disabled = !result;
  }
};
search.oninput = filterList;
expandAll.onclick = () => setAllExpanded(true);
collapseAll.onclick = () => setAllExpanded(false);
quantityFilter.onchange = event => {
  const input = event.target as HTMLInputElement;
  const kind = input.dataset.kind!;
  if (!kind) selectedKinds.clear();
  else if (input.checked) selectedKinds.add(kind);
  else selectedKinds.delete(kind);
  updateQuantities();
};
function positionQuantities() {
  const { left, bottom, width } = quantityToggle.getBoundingClientRect();
  quantityFilter.style.left = left + 'px';
  quantityFilter.style.top = bottom + 4 + 'px';
  quantityFilter.style.width = width + 'px';
  quantityFilter.style.maxHeight = Math.max(0, innerHeight - bottom - 12) + 'px';
}
quantityFilter.addEventListener('beforetoggle', event => {
  if (event.newState === 'open') positionQuantities();
});
window.addEventListener('resize', () => {
  if (!quantityFilter.matches(':popover-open')) return;
  if (quantityToggle.offsetWidth) positionQuantities();
  else quantityFilter.hidePopover();
});
$('#clear').onclick = () => { sheet.selected.clear(); plot(); };
$('#check-all').onclick = () => {
  for (const [signal, row] of signalRows) if (!row.hidden) select(signal, true);
  plot();
};
xAxis.onchange = () => { sheet.x = xAxis.value; plot(); };
$('#show-phasors').onclick = () => { setView(true); plot(); };
$('#show-waveforms').onclick = () => { setView(false); plot(); };
for (const button of document.querySelectorAll<HTMLButtonElement>('#layout button')) {
  button.onclick = () => { sheet.layout = button.id as Arrangement; plot(); };
}
$('#new-sheet').onclick = () => {
  const { sheets } = pages.get(path)!;
  const indexes = sheets.map(p => p.index);
  let index = 1;
  while (indexes.includes(index)) index++;
  const next = newSheet(index);
  sheets.push(next);
  activate(next);
};
$('#hide-list').onclick = () => $('main').classList.add('collapsed');
$('#show-list').onclick = () => $('main').classList.remove('collapsed');
saveData.onclick = () => {
  hideFileMenu();
  if (phasors) return savePhasors(phasors, result?.info.frequency);
  const time = result?.get('time');
  if (time) charts.csv('result', time);
};
saveCharts.onclick = () => {
  hideFileMenu();
  void charts.html('result').catch(() => toast(t('viewer.htmlError'), true));
};
$('#guide').onclick = () => {
  const row = (action: string, help: string, shift = false) =>
    `<tr><th scope="row">${shift ? '<kbd>Shift</kbd> + ' : ''}${t(action)}</th><td>${t(help)}</td></tr>`;
  const more = (title: string, help: string) => `<p><b>${t(title)}</b> ${t(help)}</p>`;
  modal(t('viewer.guide'), `<div class="guide">
    <p>${t('ui.screenKeys')}</p>
    ${$('#result-mode').hidden ? '' : more('viewer.phasors', 'viewer.guide.phasorHelp')}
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
    ${more('editor.save', 'viewer.guide.saveHelp')}
    ${more('ui.export', 'viewer.guide.exportHelp')}
  </div>`);
};
window.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
    e.preventDefault();
    if (!e.repeat) saveProject.click();
    return;
  }
  if (dialog.open || e.target instanceof HTMLInputElement || e.ctrlKey || e.metaKey) return;
  if (quantityFilter.matches(':popover-open')) return;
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
onThemeChange(() => {
  updateSwatches();
  charts.retheme();
});
onLanguageChange(() => {
  $('#toast').hidden = true;
  translateList();
  updateQuantities();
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
// The editor requests the current view when saving a project. Respond even
// without a result so the server can keep the project's existing settings.
let lastActive = Date.now();
for (const action of ['focus', 'pointerdown', 'wheel', 'keydown']) {
  window.addEventListener(action, () => lastActive = Date.now());
}
events.addEventListener('waveform-request', event => {
  const { id } = JSON.parse(event.data);
  void fetch('/api/results/waveforms/reply', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id, path: path || null, active: lastActive, waveforms: snapshot() }),
  }).catch(error => console.warn(t('viewer.saveError'), error));
});
void refresh('open');
window.setInterval(() => { if (!document.hidden) void refresh(); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(); });
