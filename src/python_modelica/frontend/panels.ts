import { Canvas, coordinates } from './canvas.js';
import { connectedTerminals } from './connectivity.js';
import { preview } from './drawing.js';
import { onLanguageChange, t } from './i18n.js';
import { blockNames } from './symbols.js';
import { Block, catalog, config, domain, Kind, labels, model, Terminal } from './model.js';
import { $, escape, icon, toast } from './ui.js';

const smallScreen = matchMedia('(max-width: 860px)');

export function setPanelVisible(panel: 'library' | 'properties', visible: boolean) {
  const main = $('main');
  main.classList.toggle('no-' + panel, !visible);
  if (visible && smallScreen.matches) main.classList.add(panel === 'library' ? 'no-properties' : 'no-library');
}

export function initPanels(view: Canvas) {
  initLibrary(view);
  function adaptPanels() {
    setPanelVisible('library', !smallScreen.matches);
    setPanelVisible('properties', !smallScreen.matches);
    view.fit(true);
  }
  smallScreen.addEventListener('change', adaptPanels);
  adaptPanels();
}

function categoryKey(name: string, thermal: boolean) {
  return 'editor.category.' + (thermal && name === 'Sources' ? 'ThermalSources' : name);
}

function addCategory(parent: HTMLElement, name: string, path: string, hidden: Set<string>, count: number) {
  const root = parent.id === 'library-tree';
  const thermal = path.startsWith('Modelica.Thermal');
  const label = t(categoryKey(name, thermal));
  const button = document.createElement('button');
  button.dataset.category = name;
  button.title = path;
  if (root) button.id = thermal ? 'thermal' : 'electric';
  button.innerHTML = `${icon('down')}${root ? thermal ? icon('thermometer') : icon('bolt') : ''}${label}
    ${name === label.replaceAll(' ', '') ? '' : `<small>${name}</small>`}
    ${root ? `<span class="count">${count}</span>` : ''}`;
  const group = document.createElement('div');
  group.className = 'package';
  group.id = root ? thermal ? 'thermal-blocks' : 'blocks' : path.replaceAll('.', '-');
  group.hidden = hidden.has(path);
  button.setAttribute('aria-controls', group.id);
  button.setAttribute('aria-expanded', String(!group.hidden));
  button.onclick = () => {
    group.hidden = !group.hidden;
    button.setAttribute('aria-expanded', String(!group.hidden));
    if (group.hidden) hidden.add(path);
    else hidden.delete(path);
  };
  parent.append(button, group);
  return group;
}

function initLibrary(view: Canvas) {
  const search = $<HTMLInputElement>('#search');
  const tree = $('#library-tree');
  const collapsed = new Set<string>();
  const searchCollapsed = new Set<string>();
  // The catalog follows MSL package.order. Omit the outer Modelica package
  // and the final class name when building the expandable package hierarchy.
  const entries = config.catalog.map(({ type, prefix, modelicaClass }) => {
    const categories = modelicaClass.split('.').slice(1, -1);
    const names = categories.flatMap(name => {
      const key = categoryKey(name, categories[0] === 'Thermal');
      return [t(key, {}, 'ja'), t(key, {}, 'en')];
    });
    const terms = [blockNames(type), prefix, modelicaClass, ...names].join(' ').toLowerCase();
    return { type, modelicaClass, categories, terms };
  });

  function filter() {
    const query = search.value.trim().toLowerCase();
    const hidden = query ? searchCollapsed : collapsed;
    // Prefer a full term so AC matches the two AC sources and R the resistor.
    const exact = entries.filter(entry => entry.terms.split(/[ .]/).includes(query));
    const visible = exact.length ? exact : entries.filter(entry => entry.terms.includes(query));
    const groups = new Map<string, HTMLElement>();
    tree.replaceChildren();
    if (!visible.length) {
      tree.innerHTML = `<p class="muted">${t('editor.library.noResults')}</p>`;
      return;
    }
    for (const { type, categories, modelicaClass } of visible) {
      let parent = tree;
      let path = 'Modelica';
      for (const name of categories) {
        path += '.' + name;
        parent = groups.get(path) ?? addCategory(parent, name, path, hidden,
          visible.filter(e => e.categories[0] === categories[0]).length);
        groups.set(path, parent);
      }
      const tile = document.createElement('button');
      tile.className = 'tile';
      tile.dataset.type = type;
      tile.title = modelicaClass + '\n' + t('editor.library.add');
      tile.innerHTML = `${preview(type)}<strong>${labels[type]}</strong><span class="grip"></span>`;
      parent.append(tile);
    }
  }
  filter();
  onLanguageChange(() => {
    const top = tree.scrollTop;
    filter();
    tree.scrollTop = top;
  });
  search.oninput = () => {
    searchCollapsed.clear();
    tree.scrollTop = 0;
    filter();
  };
  tree.onpointerdown = e => {
    const tile = (e.target as Element).closest<HTMLButtonElement>('.tile');
    if (!tile || e.button !== 0 || model.closed) return;
    const type = tile.dataset.type as Kind;
    tile.setPointerCapture(e.pointerId);
    let ghost: HTMLElement | null = null;
    tile.onpointermove = ev => {
      if (!ghost && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) > 4) {
        ghost = document.createElement('div');
        ghost.id = 'ghost';
        ghost.innerHTML = preview(type);
        document.body.append(ghost);
      }
      if (ghost) ghost.style.transform = `translate(${ev.clientX}px, ${ev.clientY}px)`;
    };
    tile.onlostpointercapture = () => {
      ghost?.remove();
      tile.onpointermove = null;
      tile.onpointerup = null;
    };
    tile.onpointerup = ev => {
      const { left, top, width, height } = coordinates();
      if (!ghost) view.place(type);
      else if (ev.clientX > left && ev.clientX < left + width && ev.clientY > top && ev.clientY < top + height) {
        view.place(type, ev);
      }
    };
  };
  tree.onclick = e => {
    const tile = (e.target as Element).closest<HTMLButtonElement>('.tile');
    if (tile && !e.detail) view.place(tile.dataset.type as Kind);
  };
}

// Translate labels in place so switching languages never blurs a draft value.
function caption(key: string) {
  return `<span data-i18n="${key}">${t(key)}</span>`;
}

function section(key: string, body: string) {
  return `<section><h3>${caption(key)}</h3>${body}</section>`;
}

function quantity(group: 'param' | 'setting' | 'initial', name: string, label: string, value: number,
                  unit: string, displayUnit = unit) {
  const scale = unit === 'rad' && displayUnit === 'deg' ? Math.PI / 180 : 1;
  // Round only the converted display value, e.g. 29.999999999999996 → 30.
  const shown = scale === 1 ? value : Number((value / scale).toPrecision(15));
  return `<label>${label}
    <span class="input"><input type="number" step="any" required data-${group}="${name}"
      data-scale="${scale}" value="${shown}"><span>${displayUnit}</span></span>
  </label>`;
}

function simulationSettings() {
  const { time_step, end_time, controller_time_step } = model.settings;
  return section('editor.settings', `
    ${quantity('setting', 'time_step', caption('editor.timeStep'), time_step, 's')}
    ${quantity('setting', 'end_time', caption('editor.endTime'), end_time, 's')}
    <label>${caption('editor.solver')}
      <span class="input solver">
        <select data-setting="solver">
          <option value="rk4" data-i18n="editor.rk4">${t('editor.rk4')}</option>
          <option value="euler" data-i18n="editor.euler">${t('editor.euler')}</option>
        </select>${icon('down')}
      </span>
    </label>`) + section('editor.controller.settings', `
    ${quantity('setting', 'controller_time_step', caption('editor.controller.period'), controller_time_step ?? time_step, 's')}
    <p class="initial-note">${caption('editor.controller.periodHint')}</p>`);
}

function terminalName(t: Terminal) {
  return `${model.diagram.blocks.find(b => b.id === t.block)!.name}.${t.pin}`;
}

function connected(b: Block) {
  return catalog.get(b.type)!.pins.map(pin => {
    const links = connectedTerminals(model.diagram.connections, { block: b.id, pin });
    const targets = links.map(link => `<button class="target-link" data-jump="${escape(link.block)}" title="${t('editor.jump')}" data-i18n-title="editor.jump">${terminalName(link)}</button>`);
    return `<div class="connection" data-domain="${domain(b.type, pin)}"><span class="pin-mark ${pin}"></span>${pin}${icon('link')}
      <div>${targets.join('') || `<span class="muted">${caption('editor.unconnected')}</span>`}</div></div>`;
  }).join('');
}

function parameterLabel(type: Kind, name: string) {
  return caption(`editor.parameter.${type}.${name}`);
}

const signalNames: Record<string, string> = { v: 'voltage', i: 'current', T: 'temperature', Q_flow: 'heatFlow' };
const units: Record<string, string> = { v: 'V', i: 'A', T: 'K', Q_flow: 'W' };

// Keep signal order consistent even when the server serializes keys alphabetically.
function signals(type: Kind) {
  const { initial } = catalog.get(type)!;
  return Object.keys(signalNames).filter(key => key in initial);
}

function signalLabel(type: Kind, key: string) {
  return key === 'T' && domain(type, 'n') === 'thermal' ? 'difference' : signalNames[key];
}

function blockFields(b: Block) {
  if (b.type === 'Ground') return section('editor.reference', '<p>0 V</p>');
  if (b.type === 'ThermalReference') return section('editor.thermalReference', '<p>0 K</p>');
  if (b.type === 'PerfectInsulator') return section('editor.insulator', '<p>0 W</p>');
  const entry = catalog.get(b.type)!;
  const params = entry.parameters.map(p => {
    const label = `${parameterLabel(b.type, p.name)} <span class="alias">(${p.name})</span>`;
    if (p.name === 'control') {
      return `<label>${label}<span class="input solver">
        <select data-param="control">
          <option value="0" data-i18n="editor.switch.open">${t('editor.switch.open')}</option>
          <option value="1" data-i18n="editor.switch.closed">${t('editor.switch.closed')}</option>
        </select>${icon('down')}
      </span></label>`;
    }
    return quantity('param', p.name, label, b.parameters[p.name], p.unit, p.displayUnit);
  }).join('');
  const note = ['TemperatureSource', 'HeatFlowRateSource', 'ThermalMass', 'ResistorWithHeatTransfer'].includes(b.type)
    ? `<p class="initial-note">${caption('editor.hint.' + b.type)}</p>` : '';
  const initial = signals(b.type).map(key => quantity('initial', key, caption('editor.initial.' + signalLabel(b.type, key)),
    b.initial?.[key] ?? entry.initial[key], units[key])).join('');
  const hint = b.type === 'ResistorWithHeatTransfer' ? 'editor.initial.heatHint' : 'editor.initial.hint';
  return (params ? section('editor.parameters', params + note) : '')
    + section('editor.initial', `<div class="initial">${initial}</div><p class="initial-note">${caption(hint)}</p>`);
}

function sourceAlias(type: Kind) {
  if (type === 'ConstantVoltage') return 'v';
  if (type === 'ConstantCurrent') return 'i';
}

function controllerFields(b: Block) {
  const alias = sourceAlias(b.type);
  const entry = catalog.get(b.type)!;
  const hint = alias === 'v' ? 'editor.controller.voltageHint' : alias === 'i' ? 'editor.controller.currentHint'
    : b.type === 'IdealClosingSwitch' ? 'editor.controller.switchHint'
    : b.type === 'ResistorWithHeatTransfer' ? 'editor.controller.delayHint'
    : b.type === 'SineVoltage' || b.type === 'SineCurrent' ? 'editor.controller.phaseHint' : '';
  function checkbox(mode: 'read' | 'write', key: string) {
    const verb = t('editor.controller.' + mode);
    return `<label title="${key} · ${verb}">
      <input type="checkbox" data-${mode}="${key}" value="${key}" aria-label="${key} ${verb}"
        ${b.controller?.[mode]?.includes(key) ? 'checked' : ''}>
    </label>`;
  }
  function row(key: string, label: string, writable: boolean) {
    return `<tr><th scope="row">${label} <code>${key}</code></th>
      <td>${checkbox('read', key)}</td>
      <td>${writable ? checkbox('write', key) : '—'}</td></tr>`;
  }
  return section('editor.controller.io', `
    <table class="controller-io" aria-label="${t('editor.controller.io')}" data-i18n-aria-label="editor.controller.io">
      <thead><tr><th scope="col">${caption('editor.controller.signal')}</th><th scope="col" class="read">${caption('editor.controller.read')}</th>
        <th scope="col" class="write">${caption('editor.controller.write')}</th></tr></thead>
      <tbody>
        ${entry.parameters.map(p => row(p.name, parameterLabel(b.type, p.name), p.name !== 'delaySteps')).join('')}
        ${signals(b.type).map(key => row(key, caption('editor.controller.' + signalLabel(b.type, key)),
          key === alias)).join('')}
      </tbody>
    </table>
    <p class="initial-note">${caption('editor.controller.hint')}${hint ? ' ' + caption(hint) : ''}</p>`);
}

function editController(block: Block, input: HTMLInputElement) {
  const mode = input.dataset.read ? 'read' : 'write';
  const controller = { ...block.controller };
  const keys = new Set(controller[mode]);
  if (input.checked) {
    const alias = sourceAlias(block.type);
    if (mode === 'write' && alias && input.value.toLowerCase() === alias) {
      // V/v and I/i each target a single DC source parameter.
      const other = input.value === alias ? alias.toUpperCase() : alias;
      keys.delete(other);
      $<HTMLInputElement>(`#inspector [data-write="${other}"]`).checked = false;
    }
    keys.add(input.value);
  } else keys.delete(input.value);
  if (keys.size) controller[mode] = [...keys];
  else delete controller[mode];
  const next = { ...block };
  if (controller.read?.length || controller.write?.length) next.controller = controller;
  else delete next.controller;
  model.update(next, false);
}

function fields(b: Block) {
  const entry = catalog.get(b.type)!;
  return `<section>
    <div class="component" data-domain="${domain(b.type, 'p')}" title="${entry.modelicaClass}">
      <div>${preview(b.type, b.parameters.control === 1)}</div>
      <strong>${caption('editor.block.' + b.type)}</strong>
    </div>
    <label>${caption('editor.name')}<input id="block-name" type="text" autocomplete="off" spellcheck="false" value="${b.name}"></label>
  </section>` + blockFields(b) + controllerFields(b)
    + section('editor.position', `<div class="position">
        <label><span class="input"><span>X</span><input type="number" step="any" data-pos="x" value="${b.x}"></span></label>
        <label><span class="input"><span>Y</span><input type="number" step="any" data-pos="y" value="${b.y}"></span></label>
      </div>
      <div class="rotation"><span>${caption('editor.rotation')}</span>
        <div><button data-action="rotate-left" title="${t('editor.rotateLeft')}" data-i18n-title="editor.rotateLeft">${icon('rotateLeft')}</button>
        <span>${b.rotation}°</span>
        <button data-action="rotate" title="${t('editor.rotate')}" data-i18n-title="editor.rotate">${icon('rotate')}</button></div>
      </div>`)
    + section('editor.terminals', connected(b));
}

let inspectedBlock: string | undefined;

class InputError extends Error {
  constructor(readonly key: string) { super(key); }
}

function showError(input: HTMLInputElement, key: string) {
  input.dataset.error = key;
  input.setCustomValidity(t(key, { param: input.dataset.param ?? '' }));
}

onLanguageChange(() => {
  // The selection count is interpolated and cannot use a static data-i18n label.
  if (model.selected.size > 1) renderInspector();
  for (const input of document.querySelectorAll<HTMLInputElement>('#inspector input[data-error]')) {
    if (input.validity.customError) showError(input, input.dataset.error!);
  }
});

export function renderInspector() {
  const el = $('#inspector');
  const wire = model.wire;
  const block = model.block;
  const count = model.selected.size;
  if (inspectedBlock !== block?.id || count > 1) {
    inspectedBlock = block?.id;
    el.scrollTop = 0;
  }
  if (model.closed) {
    el.replaceChildren();
  } else if (count > 1) {
    el.innerHTML = `<section>
      <h3>${t('editor.selectedBlocks', { count })}</h3>
      <p class="initial-note">${t('editor.selectionHint')}</p>
    </section>`;
  } else if (block) {
    el.innerHTML = fields(block);
    const control = el.querySelector<HTMLSelectElement>('select[data-param=control]');
    if (control) {
      control.value = String(block.parameters.control);
      control.onchange = () => {
        const current = model.block;
        if (current?.id === block.id) {
          const value = Number(control.value);
          model.update({ ...current, parameters: { ...current.parameters, control: value } }, false);
          el.querySelector('.component > div')!.innerHTML = preview(current.type, value === 1);
        }
      };
    }
  } else if (wire) {
    el.innerHTML = section('editor.wire', `<div class="wire-info">${terminalName(wire.from)} ${icon('link')} ${terminalName(wire.to)}</div>
      <button data-action="delete" class="secondary">${icon('trash')}${caption('editor.wire.remove')}</button>`);
  } else {
    el.innerHTML = simulationSettings()
      + `<div class="no-selection">${icon('pointer')}<p>${caption('editor.inspectHint')}</p></div>`;
    const solver = el.querySelector('select')!;
    solver.value = model.settings.solver;
    solver.onchange = () => {
      if (solver.value === 'euler' || solver.value === 'rk4') model.updateSettings({ solver: solver.value });
    };
  }
  for (const input of el.querySelectorAll('input')) {
    if (input.type === 'checkbox') {
      input.onchange = () => {
        const current = model.block;
        if (current && current.id === block?.id) editController(current, input);
      };
      continue;
    }
    input.oninput = () => input.setCustomValidity('');
    input.onkeydown = e => {
      if (e.isComposing) return;
      if (e.key === 'Escape') {
        e.stopPropagation();
        input.value = input.defaultValue;
        input.setCustomValidity('');
      }
      if (e.key === 'Enter' || e.key === 'Escape') input.blur();
    };
    input.onchange = () => {
      if (input.value === input.defaultValue) return;
      try {
        const current = model.block;
        if (input.dataset.setting) editTime(input);
        else if (current && current.id === block?.id) model.update(edited(current, input), false);
        input.defaultValue = input.value;
      } catch (error) {
        if (!(error instanceof InputError)) throw error;
        showError(input, error.key);
        toast(input.validationMessage, true);
      }
    };
  }
  el.onclick = e => {
    const jump = (e.target as Element).closest<HTMLElement>('[data-jump]');
    if (jump) model.select(jump.dataset.jump!);
  };
}

// Match the backend's decimal ratios, including 0.3 / 0.1 and scientific notation.
function isMultiple(period: number, step: number) {
  function decimal(value: number) {
    const [mantissa, exponent] = value.toExponential().split('e');
    const digits = mantissa.replace('.', '');
    return { coefficient: BigInt(digits), exponent: Number(exponent) + 1 - digits.length };
  }
  const a = decimal(period), b = decimal(step);
  const scale = Math.min(a.exponent, b.exponent);
  const dividend = a.coefficient * 10n ** BigInt(a.exponent - scale);
  const divisor = b.coefficient * 10n ** BigInt(b.exponent - scale);
  return dividend % divisor === 0n;
}

function editTime(input: HTMLInputElement) {
  if (input.dataset.setting === 'end_time') {
    const value = input.valueAsNumber;
    if (!Number.isFinite(value)) throw new InputError('editor.invalid.number');
    if (value < 0) throw new InputError('editor.invalid.endTime');
    model.updateSettings({ end_time: value });
    return;
  }
  const base = $<HTMLInputElement>('[data-setting=time_step]');
  const control = $<HTMLInputElement>('[data-setting=controller_time_step]');
  const step = base.valueAsNumber;
  const automatic = (!control.value && !control.validity.badInput) ||
    (model.settings.controller_time_step === undefined && control.value === control.defaultValue);
  const period = automatic ? step : control.valueAsNumber;
  if (!Number.isFinite(step) || !Number.isFinite(period)) throw new InputError('editor.invalid.number');
  if (step <= 0) throw new InputError('editor.invalid.timeStep');
  if (period <= 0 || !isMultiple(period, step)) throw new InputError('editor.invalid.period');
  model.updateSettings({ time_step: step, controller_time_step: automatic ? undefined : period });
  base.defaultValue = base.value;
  if (automatic) control.value = String(step);
  control.defaultValue = control.value;
  for (const field of [base, control]) field.setCustomValidity('');
}

function edited(block: Block, input: HTMLInputElement): Block {
  if (input.id === 'block-name') {
    const name = input.value.trim();
    if (!/^[a-zA-Z_]\w*$/.test(name) || config.keywords.includes(name)) {
      throw new InputError('editor.invalid.name');
    }
    if (model.diagram.blocks.some(b => b.id !== block.id && b.name === name)) throw new InputError('editor.invalid.duplicate');
    input.value = name;
    return { ...block, name };
  }
  const value = input.valueAsNumber * Number(input.dataset.scale ?? 1);
  if (!Number.isFinite(value)) throw new InputError('editor.invalid.number');
  const { param, pos, initial } = input.dataset;
  if (pos) return { ...block, [pos]: value };
  const entry = catalog.get(block.type)!;
  if (initial) {
    if (block.type === 'ThermalMass' && initial === 'T' && value < 0) throw new InputError('editor.invalid.temperature');
    return { ...block, initial: { ...entry.initial, ...block.initial, [initial]: value } };
  }
  const rule = entry.parameters.find(p => p.name === param)!.validation;
  if (rule === 'nonnegative' && value < 0) throw new InputError('editor.invalid.nonnegative');
  if (rule === 'positive' && value <= 0) throw new InputError('editor.invalid.positive');
  if (rule === 'epsilon' && (value < 0 || value > 1)) throw new InputError('editor.invalid.epsilon');
  if (rule === 'delaySteps' && (!Number.isSafeInteger(value) || value < 0)) throw new InputError('editor.invalid.delaySteps');
  return { ...block, parameters: { ...block.parameters, [param!]: value } };
}
