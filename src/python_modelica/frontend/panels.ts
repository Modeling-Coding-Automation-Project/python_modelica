import { quaternionKeys } from './attitude-math.js';
import { resampleBeamRows } from './beam-shape.js';
import { Canvas, coordinates } from './canvas.js';
import { activeConnections, connectedTerminals } from './connectivity.js';
import { activeEngineParameter, engineChoices, engineFields, validateEngine } from './engine-fields.js';
import { curveEditor, smoothCurveAllowed } from './curve-editor.js';
import { preview } from './drawing.js';
import { onLanguageChange, t } from './i18n.js';
import { bindLiquids, concentrationBounds, editLiquid, isothermalLabel, liquidSettings } from './liquid-settings.js';
import { editGas, gasSettings, gasSummary } from './gas-settings.js';
import {
  activeGearParameter, gearChoices, gearFields, mechanicalTableChoices, validateGear,
} from './gear-fields.js';
import { caption, InputError, quantity, section, settingChoice, settingSelect } from './property-fields.js';
import { validLibraryPath } from './subsystem-libraries.js';
import { previewTire, tireFields } from './tire-fields.js';
import {
  baseDevice, blockNames, bodyShapes, fluidTransferHint, hasHeatPort, isLiquid, isMultibodyInterface, isRLC,
  isNonlinearMechanics, isSensor, isThreePhaseMotor, isThreePhasePower, isTransformer, isTransistor,
  isGas, isGear, isSpatialTire, isThermalLiquid, isTire, isTwoPhaseFluid, multibodyKinds, parameterKey, signalLabel,
} from './symbols.js';
import {
  Block, catalog, config, displayQuantity, domain, Domain, domainCategories, Kind, labels, model, pinDomain, pins,
  propertyUnit, scalarParameters, simulationModes, symbolDomain, Terminal, walk,
} from './model.js';
import { $, escape, icon, toast } from './ui.js';

export const smallScreen = matchMedia('(max-width: 860px)');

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

export function renderLevel() {
  const nested = model.trail.length > 0;
  $('#subsystem-path').hidden = !nested;
  const path = [model.title, ...model.trail.map(b => b.commented ? b.name + ' (' + t('editor.commented') + ')' : b.name)].join('  ›  ');
  $('#level-name').textContent = path;
  $('#level-name').title = path;
  const port = document.querySelector<HTMLButtonElement>('#library [data-type=Port]');
  if (port) {
    port.disabled = !nested;
    port.title = catalog.get('Port')!.modelicaClass + '\n' + t(nested ? 'editor.library.add' : 'editor.port.inside');
  }
}

const libraryRoots: Record<string, { id: string; icon: string; group: string }> = {
  Electrical: { id: 'electric', icon: 'bolt', group: 'blocks' },
  ThreePhase: { id: 'three-phase', icon: 'threePhase', group: 'three-phase-blocks' },
  Thermal: { id: 'thermal', icon: 'thermometer', group: 'thermal-blocks' },
  Mechanics: { id: 'mechanics', icon: 'gear', group: 'mechanics-blocks' },
  MultiBody: { id: 'multibody', icon: 'box', group: 'multibody-blocks' },
  IsothermalLiquid: { id: 'isothermal-liquid', icon: 'liquid', group: 'isothermal-liquid-blocks' },
  ThermalLiquid: { id: 'thermal-liquid', icon: 'thermalLiquid', group: 'thermal-liquid-blocks' },
  TwoPhaseFluid: { id: 'two-phase-fluid', icon: 'twoPhaseFluid', group: 'two-phase-fluid-blocks' },
  Gas: { id: 'gas', icon: 'gas', group: 'gas-blocks' },
  Blocks: { id: 'routing', icon: 'blocks', group: 'routing-blocks' },
};

function categoryKey(name: string, family: string) {
  if (name === 'Sources' && ['IsothermalLiquid', 'ThermalLiquid', 'TwoPhaseFluid', 'Gas'].includes(family)) {
    return 'editor.category.LiquidSources';
  }
  if (family === 'MultiBody' && name === 'Sources') return 'editor.category.MechanicalSources';
  if (family === 'Mechanics' && (name === 'Components' || name === 'Sources')) return 'editor.category.Mechanical' + name;
  return 'editor.category.' + (family === 'Thermal' && name === 'Sources' ? 'ThermalSources' : name);
}

function addCategory(parent: HTMLElement, name: string, path: string, hidden: Set<string>, count: number) {
  const root = parent.id === 'library-tree' ? libraryRoots[name] : undefined;
  const key = categoryKey(name, path.split('.')[1]);
  const label = t(key);
  const english = t(key, {}, 'en');
  const button = document.createElement('button');
  button.dataset.category = name;
  button.title = path;
  if (root) button.id = root.id;
  button.innerHTML = `${icon('down')}${root ? icon(root.icon) : ''}${label}
    ${label === english ? '' : `<small>${english}</small>`}
    ${root ? `<span class="count">${count}</span>` : ''}`;
  const group = document.createElement('div');
  group.className = 'package';
  group.id = root?.group ?? path.replaceAll('.', '-');
  button.setAttribute('aria-controls', group.id);
  function setExpanded(expanded: boolean) {
    group.hidden = !expanded;
    button.setAttribute('aria-expanded', String(expanded));
    if (expanded) hidden.delete(path);
    else hidden.add(path);
  }
  setExpanded(!hidden.has(path));
  button.onclick = () => setExpanded(group.hidden);
  parent.append(button, group);
  return { group, setExpanded };
}

// Inertia and Rotational Inerter share the Japanese label 回転慣性.
function alternateName(type: Kind) {
  if (type !== 'Inertia' && type !== 'RotationalInerter') return '';
  return `<small class="alternate-name">${t('editor.block.' + type, {}, 'en')}</small>`;
}

function initLibrary(view: Canvas) {
  const search = $<HTMLInputElement>('#search');
  const tree = $('#library-tree');
  const expandAll = $<HTMLButtonElement>('#library-expand-all');
  const collapseAll = $<HTMLButtonElement>('#library-collapse-all');
  const groups = new Map<string, ReturnType<typeof addCategory>>();
  const collapsed = new Set<string>();
  const searchCollapsed = new Set<string>();
  // Omit the root package and final class name when building the category tree.
  const entries = config.catalog.map(({ type, prefix, modelicaClass }) => {
    const categories = modelicaClass.split('.').slice(1, -1);
    const names = categories.flatMap(name => {
      const key = categoryKey(name, categories[0]);
      return [t(key, {}, 'ja'), t(key, {}, 'en')];
    });
    const terms = [blockNames(type), prefix, modelicaClass, ...names].join(' ').toLowerCase();
    return { type, modelicaClass, categories, terms };
  });

  function setAllExpanded(expanded: boolean) {
    for (const category of groups.values()) category.setExpanded(expanded);
    tree.scrollTop = 0;
  }
  expandAll.onclick = () => setAllExpanded(true);
  collapseAll.onclick = () => setAllExpanded(false);

  function filter() {
    const query = search.value.trim().toLowerCase();
    const hidden = query ? searchCollapsed : collapsed;
    // Prefer full terms, so R finds the resistor.
    const exact = entries.filter(entry => entry.terms.split(/[ .]/).includes(query));
    const visible = exact.length ? exact : entries.filter(entry => entry.terms.includes(query));
    groups.clear();
    tree.replaceChildren();
    expandAll.disabled = collapseAll.disabled = !visible.length;
    if (!visible.length) {
      tree.innerHTML = `<p class="muted">${t('editor.library.noResults')}</p>`;
      return;
    }
    for (const { type, categories, modelicaClass } of visible) {
      let parent = tree;
      let path = 'Modelica';
      for (const name of categories) {
        path += '.' + name;
        let category = groups.get(path);
        if (!category) {
          category = addCategory(parent, name, path, hidden,
            visible.filter(e => e.categories[0] === categories[0]).length);
          groups.set(path, category);
        }
        parent = category.group;
      }
      const tile = document.createElement('button');
      tile.className = 'tile';
      tile.dataset.type = type;
      tile.title = modelicaClass + '\n' + t('editor.library.add');
      tile.innerHTML = `${preview(type)}<strong>${labels[type]}${alternateName(type)}</strong><span class="grip"></span>`;
      parent.append(tile);
    }
    renderLevel();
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
    if (!tile || tile.disabled || e.button !== 0 || model.closed) return;
    const type = tile.dataset.type as Kind;
    tile.setPointerCapture(e.pointerId);
    let ghost: HTMLElement | null = null;
    const overCanvas = (ev: PointerEvent) => {
      const { left, top, width, height } = coordinates();
      return ev.clientX > left && ev.clientX < left + width && ev.clientY > top && ev.clientY < top + height;
    };
    const clearDrag = () => {
      window.removeEventListener('keydown', cancelDrag, true);
      if (ghost?.hidden) view.render();
      ghost?.remove();
      tile.onpointermove = tile.onpointerup = tile.onlostpointercapture = null;
    };
    const cancelDrag = (ev: KeyboardEvent) => {
      if (ev.key !== 'Escape') return;
      ev.preventDefault();
      ev.stopPropagation();
      clearDrag();
      if (tile.hasPointerCapture(e.pointerId)) tile.releasePointerCapture(e.pointerId);
    };
    tile.onpointermove = ev => {
      if (!ghost && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) > 4) {
        ghost = document.createElement('div');
        ghost.id = 'ghost';
        ghost.innerHTML = preview(type);
        // The full-size preview uses diagram units. Align its origin with the pointer.
        const { x, y } = ghost.querySelector('svg')!.viewBox.baseVal;
        ghost.style.left = x + 'px';
        ghost.style.top = y + 'px';
        document.body.append(ghost);
        window.addEventListener('keydown', cancelDrag, true);
      }
      if (!ghost) return;
      const inserting = overCanvas(ev) && view.previewPlacement(type, ev);
      if (!inserting && ghost.hidden) view.render();
      ghost.hidden = inserting;
      ghost.style.transform = `translate(${ev.clientX}px, ${ev.clientY}px)`;
    };
    tile.onlostpointercapture = clearDrag;
    tile.onpointerup = ev => {
      if (!ghost) view.place(type);
      else if (overCanvas(ev)) view.place(type, ev);
    };
  };
  tree.onclick = e => {
    const tile = (e.target as Element).closest<HTMLButtonElement>('.tile');
    if (tile && !tile.disabled && !e.detail) view.place(tile.dataset.type as Kind);
  };
}

function variableStep() {
  return model.settings.solver === 'rk45' || model.settings.solver === 'radau';
}

function adaptiveOptions() {
  const { time_step, max_step = time_step, rtol = 1e-6, atol = 1e-9, output_interval = time_step } = model.settings;
  return { max_step, rtol, atol, output_interval };
}

function fluidPressureRange() {
  const { minPressure, maxPressure } = model.twoPhaseFluid;
  return `<p class="initial-note">${caption('editor.twoPhaseRange')} ${minPressure.toLocaleString('en-US')} – ${maxPressure.toLocaleString('en-US')} Pa</p>`;
}

function twoPhaseSettings() {
  const options = config.twoPhaseFluids.map(({ id, label }) => {
    const key = 'editor.fluid.' + id;
    return ['Water', 'R290', 'R600a', 'R717', 'R744'].includes(id)
      ? `<option value="${id}" data-i18n="${key}">${t(key)}</option>`
      : `<option value="${escape(id)}">${escape(label)}</option>`;
  }).join('');
  return section('editor.category.TwoPhaseFluid', settingSelect('two_phase_fluid', 'editor.workingFluid', options)
    + fluidPressureRange() + `<p class="initial-note">${caption('editor.twoPhaseHint')}</p>`);
}

function phasorAnalysis() {
  return [...walk(model.root)].some(({ block, path }) => block.type === 'ThreePhaseVoltageSource'
    && block.parameters.steadyState === 1 && !block.commented && !path.some(b => b.commented));
}

const domains = Object.keys(domainCategories) as Domain[];

function timeStepSettings(variable: boolean) {
  const { time_step, domain_time_steps } = model.settings;
  const fields = domain_time_steps ? `
    <p class="initial-note">${caption('editor.domainStepHint')}</p>
    <fieldset class="vector stacked domain-steps">
      ${domains.map(key => quantity('domain-step', key, caption('editor.category.' + domainCategories[key]),
        domain_time_steps[key] ?? time_step, 's')).join('')}
    </fieldset>` : '';
  return quantity('setting', 'time_step', caption(variable ? 'editor.controller.basePeriod' : 'editor.timeStep'), time_step, 's')
    + settingChoice('time_step_mode', 'editor.timeStepMode', ['uniform', 'perDomain']) + fields;
}

function simulationSettings() {
  const { time_step, end_time, controller_time_step } = model.settings;
  const { max_step, rtol, atol, output_interval } = adaptiveOptions();
  const variable = variableStep();
  const methods = variable ? ['rk45', 'radau'] : ['rk4', 'euler'];
  const adaptive = variable ? `
    ${quantity('setting', 'max_step', caption('editor.maxStep'), max_step, 's')}
    ${quantity('setting', 'rtol', caption('editor.rtol'), rtol, '')}
    ${quantity('setting', 'atol', caption('editor.atol'), atol, '')}` : '';
  const samples = variable ? section('editor.sampling', `
    ${quantity('setting', 'output_interval', caption('editor.outputInterval'), output_interval, 's')}
    <p class="initial-note">${caption('editor.samplingHint')}</p>`) : '';
  return section('editor.settings', `
    ${phasorAnalysis() ? `<p class="initial-note">${caption('editor.power.steadySampling')}</p>` : ''}
    ${variable ? '' : timeStepSettings(variable)}
    ${quantity('setting', 'end_time', caption('editor.endTime'), end_time, 's')}
    ${settingChoice('simulation_mode', 'editor.simulationMode', simulationModes)}
    <div id="cpp-warning" hidden>
      <p id="cpp-message" role="alert"></p>
      <button type="button">${icon('refresh')}${caption('editor.cppRecheck')}</button>
    </div>
    ${settingChoice('solver_type', 'editor.solverType', ['fixed', 'variable'])}
    ${settingChoice('solver', 'editor.solver', methods)}${adaptive}`) + samples + section('editor.controller.settings', `
    ${variable ? timeStepSettings(variable) : ''}
    ${quantity('setting', 'controller_time_step', caption('editor.controller.period'), controller_time_step ?? time_step, 's')}
    <p class="initial-note">${caption(variable ? 'editor.controller.sampleHint' : 'editor.controller.periodHint')}</p>`) + section('editor.category.MultiBody', `
    ${quantity('setting', 'gravity', caption('editor.gravity'), model.settings.gravity ?? 9.80665, 'm/s²')}
    <p class="initial-note">${caption('editor.worldAxes')}</p>`)
    + liquidSettings() + twoPhaseSettings() + gasSettings();
}

let cppCheck = 0;
async function checkCppLibraries() {
  const request = ++cppCheck;
  const warning = document.getElementById('cpp-warning');
  if (!warning) return;
  if (model.settings.simulation_mode !== 'cpp') {
    warning.hidden = true;
    $('#cpp-message').textContent = '';
    return;
  }
  let message: string | null;
  try {
    const response = await fetch('/api/cpp/libraries');
    if (!response.ok) throw Error();
    message = (await response.json()).warning;
  } catch {
    message = t('editor.cppCheckFailed');
  }
  // A later selection, language change or retry supersedes this response.
  if (request !== cppCheck || !warning.isConnected) return;
  $('#cpp-message').textContent = message;
  warning.hidden = !message;
}

function pinName(block: Block, pin: string) {
  return block.diagram?.blocks.find(b => b.id === pin)?.name ?? pin;
}

function terminalName(t: Terminal) {
  const block = model.diagram.blocks.find(b => b.id === t.block)!;
  return escape(`${block.name}.${pinName(block, t.pin)}`);
}

function connected(b: Block) {
  const wires = model.insideComment ? [] : activeConnections(model.diagram);
  return pins(b).map(pin => {
    const links = connectedTerminals(wires, { block: b.id, pin });
    const targets = links.map(link => `<button class="target-link" data-jump="${escape(link.block)}" title="${t('editor.jump')}" data-i18n-title="editor.jump">${terminalName(link)}</button>`);
    return `<div class="connection" data-domain="${pinDomain(b, pin) ?? ''}"><span class="pin-mark ${b.diagram ? 'p' : pin}"></span>${escape(pinName(b, pin))}${icon('link')}
      <div>${targets.join('') || `<span class="muted">${caption('editor.unconnected')}</span>`}</div></div>`;
  }).join('');
}

function parameterLabel(type: Kind, name: string) {
  return caption(parameterKey(type, name));
}

const liquidInitial: Record<string, [string, string]> = {
  P: ['P', 'Pa'],
  h: ['h', 'J/kg'], M: ['M', 'kg'], U: ['U', 'J'],
  T: ['temperature', 'K'], pA: ['pA', 'Pa'], pB: ['pB', 'Pa'], pMid: ['pMid', 'Pa'], volume: ['volume', 'm³'], spool: ['spool', ''],
  s: ['relativePosition', 'm'], v: ['relativeVelocity', 'm/s'], f: ['force', 'N'],
  phi: ['relativeAngle', 'rad'], w: ['relativeAngularVelocity', 'rad/s'], tau: ['torque', 'N·m'],
};

// Signal order and units depend on the domain (v can mean voltage or velocity).
function signals(type: Kind) {
  const { initial } = catalog.get(type)!;
  if (isSensor(type)) return []; // All sensor outputs come from the catalog's measurements.
  if (isLiquid(type)) return Object.keys(initial).map(key => [key, ...liquidInitial[key]]);
  if (isRLC(type)) return Object.keys(initial).map(key => [key, key, key.startsWith('i') ? 'A' : 'V']);
  if (type === 'DCDCConverter') return Object.keys(initial).map(key =>
    [key, signalLabel(type, key), key === 'T' ? 'K' : key === 'Q_flow' ? 'W' : key.startsWith('v') ? 'V' : 'A']);
  if (isTransformer(type)) return Object.keys(initial).map(key =>
    [key, key, key === 'flux' ? 'Wb' : key.startsWith('v') ? 'V' : 'A']);
  if (type === 'ContactForce') return ['gap', 'fn', 'ft', 'fx', 'fy', 'fz']
    .map(key => [key, key, key === 'gap' ? 'm' : 'N']);
  if (isSpatialTire(type)) {
    const units: Record<string, string> = { gap: 'm', slip: '', alpha: 'rad', camber: 'rad', v: 'm/s', w: 'rad/s' };
    return Object.keys(initial).map(key => [key, signalLabel(type, key), units[key] ?? (key.startsWith('m') ? 'N·m' : 'N')]);
  }
  if (type === 'FixedWingForce') return Object.keys(initial)
    .map(key => [key, signalLabel(type, key), key === 'speed' ? 'm/s' : key === 'alpha' ? 'rad' : 'N']);
  if (type === 'Body' || type === 'Spherical') {
    const vectors = type === 'Body' ? bodyVectors : sphericalVectors;
    // The four initial components form a single controller argument and port.
    return vectors.flatMap(([label, unit, keys]) =>
      label === 'quaternion' ? [['q', label, unit]] : keys.map(key => [key, label, unit]));
  }
  if (multibodyKinds.has(type)) return ['', '1', '2'].flatMap(i => [
    ['s' + i, 'relativePosition', 'm'], ['v' + i, 'relativeVelocity', 'm/s'],
    ['phi' + i, 'relativeAngle', 'rad'], ['w' + i, 'relativeAngularVelocity', 'rad/s'],
  ]).filter(([key]) => key in initial);
  const negativeDomain = domain(type, 'n');
  const relative = negativeDomain === 'translational' && type !== 'Mass';
  if (symbolDomain(type) === 'translational') return [
    ['s', relative ? 'relativePosition' : 'position', 'm'],
    ['v', relative ? 'relativeVelocity' : 'velocity', 'm/s'], ['f', 'force', 'N'],
  ];
  // A motor measures shaft motion relative to the support.
  const relativeRotation = type === 'DCMotor' || type === 'StepperMotor' || isThreePhaseMotor(type)
    || (negativeDomain === 'rotational' && type !== 'Inertia');
  return [
    ['v', 'voltage', 'V'], ['i', 'current', 'A'],
    ['flux', 'flux', 'Wb'], ['iMag', 'windingCurrent', 'A'],
    ['soc', 'soc', ''], ['vRC', 'vRC', 'V'],
    ['ia', 'ia', 'A'], ['ib', 'ib', 'A'],
    ['vGS', 'vGS', 'V'], ['iG', 'iG', 'A'],
    ['vGK', 'vGK', 'V'], ['iGK', 'iGK', 'A'], ['vControl', 'vControl', 'V'],
    ['id', 'id', 'A'], ['iq', 'iq', 'A'], ['iAlpha', 'iAlpha', 'A'], ['iBeta', 'iBeta', 'A'],
    ['psiAlpha', 'psiAlpha', 'Wb'], ['psiBeta', 'psiBeta', 'Wb'], ['i0', 'i0', 'A'],
    ['T', negativeDomain === 'thermal' ? 'difference' : 'temperature', 'K'], ['Q_flow', 'heatFlow', 'W'],
    ['phi', relativeRotation ? 'relativeAngle' : 'angle', 'rad'],
    ['w', relativeRotation ? 'relativeAngularVelocity' : 'angularVelocity', 'rad/s'], ['tau', 'torque', 'N·m'],
  ].filter(([key]) => key in initial);
}

const bodyVectors: [string, string, readonly string[]][] = [
  ['position', 'm', ['x', 'y', 'z']],
  ['quaternion', '', quaternionKeys],
  ['velocity', 'm/s', ['vx', 'vy', 'vz']],
  ['angularVelocity', 'rad/s', ['wx', 'wy', 'wz']],
];
const sphericalVectors: typeof bodyVectors = [
  ['quaternion', '', quaternionKeys],
  ['relativeAngularVelocity', 'rad/s', ['wx', 'wy', 'wz']],
];
const dimensions = ['lengthX', 'lengthY', 'lengthZ'];
const channels = ['red', 'green', 'blue'];
const center = ['r_CM_x', 'r_CM_y', 'r_CM_z'];
const contactShapes = ['editor.mb.convexHull', 'editor.mb.roadSurface', 'editor.mb.triangleMesh'];

function hexColor(parameters: Block['parameters']) {
  return '#' + channels.map(key => parameters[key].toString(16).padStart(2, '0')).join('');
}

function recenter(parameters: Block['parameters']) {
  const p = scalarParameters(parameters);
  const imported = bodyShapes[p.shape].imported;
  dimensions.forEach((key, i) => { parameters[center[i]] = imported ? 0 : p[key] / 2; });
}

function gasPropertyNote() {
  return `<p class="initial-note gas-summary">${caption('editor.gas.shared')}<br><strong>${gasSummary()}</strong></p>`;
}

function multibodyFields(b: Block) {
  const p = scalarParameters(b.parameters);
  const entry = catalog.get(b.type)!;
  const initial = { ...entry.initial, ...b.initial };
  const note = (key: string) => `<p class="initial-note">${caption('editor.mb.' + key)}</p>`;
  function scalar(key: string) {
    const param = entry.parameters.find(param => param.name === key)!;
    return quantity('param', key, parameterLabel(b.type, key) + ' (' + key + ')',
      p[key] ?? param.default, param.unit, { displayUnit: param.displayUnit });
  }
  function initialVectors(vectors: typeof bodyVectors) {
    return vectors.map(([label, unit, keys]) =>
      vector('editor.controller.' + label, unit, keys, keys, 'initial')).join('');
  }
  function vector(label: string, unit: string, keys: readonly string[], names: readonly string[] = ['X', 'Y', 'Z'],
                  group: 'initial' | 'param' = 'param') {
    const values = group === 'initial' ? initial : p;
    const legend = label ? `<legend>${caption(label)}${unit ? `<small>[${propertyUnit(unit)}]</small>` : ''}</legend>` : '';
    const attitude = b.type === 'Body' && label === 'editor.controller.quaternion';
    const meshSize = keys === dimensions && bodyShapes[p.shape].imported;
    const readOnly = attitude || meshSize;
    // Show the full precision of imported dimensions and mounting positions.
    const stacked = meshSize || b.type === 'FixedTranslation';
    return `<fieldset class="vector${keys.length === 4 ? ' quaternion' : stacked ? ' stacked' : ''}">${legend}
      ${keys.map((key, i) => quantity(group, key, names[i], values[key], unit, { vector: true, readOnly })).join('')}
      ${attitude ? `<button class="secondary" id="edit-attitude" data-action="edit-attitude"
        aria-haspopup="dialog" aria-controls="dialog">${icon('box')}${caption('editor.attitude.edit')}</button>` : ''}
    </fieldset>`;
  }
  if (b.type === 'WorldForce' || b.type === 'WorldTorque') {
    const load = b.type === 'WorldForce'
      ? vector('editor.controller.force', 'N', ['fx', 'fy', 'fz'])
      : vector('editor.controller.torque', 'N·m', ['tx', 'ty', 'tz']);
    return section('editor.parameters', load + `<p class="initial-note">${caption('editor.mb.sourceHint')}</p>`);
  }
  if (b.type === 'Fixed') {
    if (b.commented || model.insideComment) return '';
    const body = model.fixedBody(b);
    if (body) return section('editor.mb.fixedBody', `<strong>${escape(body.qualifiedName)}</strong>` + note('fixedBodyHint'));
    return section('editor.mb.fixedFrame', note('fixedHint'));
  }
  function selector(key: 'shape' | 'contactShape' | 'tensionOnly', labels: string[]) {
    return `<label>${parameterLabel(b.type, key)}
      <span class="input solver"><select data-param="${key}">
        ${labels.map((label, i) => `<option value="${i}" data-i18n="${label}">${t(label)}</option>`).join('')}
      </select>${icon('down')}</span>
    </label>`;
  }
  function colorFields(imported = false) {
    return `<label class="body-color">${caption(imported ? 'editor.mb.meshColor' : 'editor.mb.color')}
      <input type="color" id="body-color" value="${hexColor(p)}"></label>
      ${vector('', '', channels, ['R', 'G', 'B'])}`;
  }
  if (b.type === 'FlexibleBeam') {
    const custom = Array.isArray(b.parameters.initialRotations) && b.parameters.initialRotations.length;
    const strains = Array.isArray(b.parameters.initialStrains) && b.parameters.initialStrains.length;
    const shape = `<button class="secondary" id="edit-beam-shape" data-action="edit-beam-shape"
      aria-haspopup="dialog" aria-controls="dialog">${icon('box')}${caption('editor.beamShape.edit')}</button>`;
    return section('editor.mb.beamGeometry', ['length', 'elements', 'radius', 'massPerLength'].map(scalar).join('')
      + note('beamHint'))
      + section('editor.mb.beamInitial', shape + (custom ? note(strains ? 'beamStrainHint' : 'beamCustomHint')
        : scalar('initialStraightA') + scalar('initialStraightB') + note('beamInitialHint')))
      + section('editor.mb.beamElasticity', selector('tensionOnly', ['editor.mb.beamSolid', 'editor.mb.beamCable'])
        + ['EA', 'GA1', 'GA2', 'EI1', 'EI2', 'GJ', 'damping'].map(scalar).join('') + note('beamCableHint'))
      + section('editor.mb.beamRest', ['kappa1', 'kappa2', 'kappa3'].map(scalar).join(''))
      + section('editor.mb.appearance', scalar('displayWidth') + scalar('displayThickness')
        + note('beamDisplayHint') + colorFields());
  }
  if (b.type === 'ContactForce') {
    return section('editor.mb.contactLaw', ['k', 'c', 'mu', 'v_small'].map(scalar).join('') + note('contactHint'))
      + section('editor.mb.staticFriction', ['v_static', 'mu_static'].map(scalar).join('') + note('staticFrictionHint'))
      + section('editor.mb.slidingFriction', ['mu_stribeck', 'viscous'].map(scalar).join('') + note('frictionHint'));
  }
  if (b.type === 'FixedWingForce') {
    return section('editor.parameters', scalar('S') + scalar('incidence') + scalar('rho')
      + vector('editor.mb.wind', 'm/s', ['windX', 'windY', 'windZ']) + note('wingHint'))
      + section('editor.mb.aerodynamics', ['CL0', 'CLalpha', 'CLmax', 'CD0', 'k'].map(scalar).join(''));
  }
  if (b.type === 'FixedRotation' || b.type === 'FixedTranslation') {
    const fields = b.type === 'FixedTranslation'
      ? vector('editor.mb.translation', 'm', ['offset_x', 'offset_y', 'offset_z'])
      : vector('editor.mb.axis', '', ['nx', 'ny', 'nz']) + scalar('angle');
    return section('editor.parameters', fields + note('transformHint'));
  }
  if (b.type === 'IntakeDrag') {
    return section('editor.parameters', vector('editor.mb.wind', 'm/s', ['windX', 'windY', 'windZ'])
      + `<p class="initial-note">${caption('editor.hint.IntakeDrag')}</p>` + gasPropertyNote());
  }
  if (isMultibodyInterface(b.type)) {
    const axis = vector('editor.mb.axis', '', ['nx', 'ny', 'nz']);
    if (b.type === 'JetForce') {
      return section('editor.parameters', scalar('area') + axis + scalar('intakeDrag')
        + `<p class="initial-note">${caption('editor.hint.JetForce')}</p>` + gasPropertyNote());
    }
    const propeller = b.type === 'PropellerForce' ? scalar('CT') + scalar('CQ') + scalar('rho') : '';
    return section('editor.parameters', axis + propeller + scalar('timeConstant') + scalar('delaySteps')
      + `<p class="initial-note">${caption('editor.hint.' + b.type)}</p>`) + initialFields(b);
  }
  if (b.type !== 'Body') {
    const axes = b.type === 'Spherical' ? '' : vector(b.type === 'Planar' ? 'editor.mb.normal' : 'editor.mb.axis',
      '', ['nx', 'ny', 'nz']);
    const second = b.type === 'Universal' ? vector('editor.mb.axis2', '', ['n2x', 'n2y', 'n2z']) : '';
    const hint = b.type === 'Universal' ? note('universalHint') : b.type === 'Planar' ? note('planarHint') : '';
    const coefficients = entry.parameters.filter(({ name }) => name.startsWith('k') || name.startsWith('d'))
      .map(({ name }) => scalar(name)).join('');
    const inputs = b.type === 'Spherical'
      ? initialVectors(sphericalVectors) + note('sphericalHint')
      : signals(b.type).map(([key, label, unit]) =>
        quantity('initial', key, caption('editor.controller.' + label) + ' (' + key + ')', initial[key], unit)).join('');
    return section('editor.parameters', axes + second + hint
      + vector('editor.mb.offset', 'm', ['offset_x', 'offset_y', 'offset_z']) + note('jointHint'))
      + section('editor.mb.springDamper', coefficients
        + note(b.type === 'Spherical' ? 'sphericalSpringHint' : 'springDamperHint'))
      + section('editor.initial', inputs);
  }
  const inertia = ['I_11', 'I_22', 'I_33', 'I_21', 'I_31', 'I_32'];
  const shape = bodyShapes[p.shape];
  const mesh = shape.imported ? `
    <label><span class="mesh-caption">${caption('editor.mb.meshPath')}
      <small aria-hidden="true">${escape(b.mesh?.split(/[\\/]/).at(-1) ?? '')}</small></span>
      <span class="input"><input id="mesh-path" type="text" required autocomplete="off" spellcheck="false"
        placeholder="./model.fbx" value="${escape(b.mesh ?? '')}" title="${escape(b.mesh ?? '')}"></span>
    </label>
    ${note('meshHint')}
    ${!model.path ? note('meshSaveHint') : ''}` : '';
  return section('editor.mb.appearance', `
    ${selector('shape', bodyShapes.map(({ label }) => label))}
    ${mesh}
    ${!shape.imported || (model.path && b.mesh) ? vector(shape.size, 'm', dimensions) : ''}
    ${shape.hint ? `<p class="initial-note">${caption(shape.hint)}</p>` : ''}
    ${shape.imported ? selector('contactShape', contactShapes)
      + `<p class="initial-note">${caption(contactShapes[p.contactShape ?? 0] + 'Hint')}</p>` : note('bodyContactHint')}
    ${colorFields(shape.imported)}`)
    + section('editor.mb.massProperties', quantity('param', 'm', parameterLabel(b.type, 'm') + ' (m)', p.m, 'kg')
      + vector('editor.mb.center', 'm', center)
      + note(shape.imported ? 'meshCenterHint' : 'centerHint')
      + vector('editor.mb.inertia', 'kg·m²', inertia, inertia))
    + section('editor.initial', initialVectors(bodyVectors)
      + `<p class="initial-note">${caption('editor.mb.poseHint')}</p>`);
}

function initialFields(b: Block) {
  const entry = catalog.get(b.type)!;
  if (!Object.keys(entry.initial).length) return '';
  const values = model.initialValues(b);
  const fields = signals(b.type).filter(([key]) => {
    if (b.type === 'BatteryCell') return ['soc', 'vRC', 'T'].includes(key);
    if (b.type === 'NonlinearInductor') return key === 'flux';
    if (b.type === 'NonlinearTransformer') {
      return key === 'flux' || key === 'i1' || (key === 'i2' && b.parameters.L2 !== 0);
    }
    return true;
  });
  const initial = fields.map(([key, label, unit]) => quantity('initial', key, caption('editor.initial.' + label),
    values[key], unit)).join('');
  const hint = b.type === 'VariableRatioTransmission' ? 'editor.initial.transmissionHint'
    : hasHeatPort(b.type) ? 'editor.initial.heatHint' : isRLC(b.type) ? 'editor.power.initialHint' : 'editor.initial.hint';
  return section('editor.initial', `<div class="initial">${initial}</div><p class="initial-note">${caption(hint)}</p>`);
}

function dividerRatio(parameters: Block['parameters']) {
  const { Vref, Vns, Vps } = scalarParameters(parameters);
  return Number(((Vref - Vns) / (Vps - Vns)).toPrecision(12));
}

function validClutchLimits(parameters: Block['parameters']) {
  const { tK, tP, tM, unidirectional } = scalarParameters(parameters);
  return tP >= tK && (unidirectional === 1 || tM <= -tK);
}

const parameterChoices: Record<string, string[]> = {
  coreMode: ['singleKnee', 'fluxCurrent', 'bhCurve'],
  loadMode: ['series', 'parallel', 'rated'],
  rlcMode: ['series', 'parallel'],
  lineModel: ['pi', 'l'],
  steadyState: ['transient', 'steady'],
  directionality: ['bidirectional', 'unidirectional'],
  initialLock: ['unlocked', 'locked'],
  parameterization: ['polynomial', 'lookup'],
  symmetry: ['symmetric', 'twoSided'],
  ...mechanicalTableChoices,
  reverse: ['sameDirection', 'oppositeDirection'],
  losses: ['lossless', 'constantEfficiency'],
};

function activeParameter(b: Block, key: string) {
  if (b.type === 'Body' && key === 'contactShape') return b.parameters.shape === 3;
  if (model.usesLiquidProperty(b, key)) return false;
  if (b.type === 'GenericEngine') return activeEngineParameter(b, key);
  if (isGear(b.type)) return activeGearParameter(b, key);
  if (isNonlinearMechanics(b.type)) {
    if (key === 'symmetry') return b.parameters.parameterization === 0;
    if (key === 'interpolation' || key === 'extrapolation') return b.parameters.parameterization === 1;
  }
  if (b.type === 'VariableRatioTransmission' && (key === 'efficiency' || key === 'powerThreshold')) {
    return b.parameters.losses === 1;
  }
  if (b.type === 'NonlinearInductor' || b.type === 'NonlinearTransformer') {
    if (['L', 'Lsat', 'fluxSat'].includes(key)) return b.parameters.coreMode === 0;
    if (['coreArea', 'coreLength'].includes(key)) return b.parameters.coreMode === 2;
  }
  if (!isRLC(b.type) || key === 'mode') return true;
  return b.parameters.mode === 2 ? ['V', 'f', 'P', 'Q'].includes(key) : ['R', 'L', 'C'].includes(key);
}

function blockFields(b: Block) {
  if (isTire(b.type)) return tireFields(b);
  if (multibodyKinds.has(b.type) || isMultibodyInterface(b.type)) return multibodyFields(b);
  if (b.type === 'Ground') return section('editor.reference', '<p>0 V</p>');
  if (b.type === 'ThermalReference') return section('editor.thermalReference', '<p>0 K</p>');
  if (b.type === 'PerfectInsulator') return section('editor.insulator', '<p>0 W</p>');
  if (b.type === 'TranslationalReference') return section('editor.controller.position', '<p>0 m</p>');
  if (b.type === 'RotationalReference') return section('editor.controller.angle', '<p>0 deg</p>');
  if (b.type === 'TranslationalFreeEnd') return section('editor.controller.force', '<p>0 N</p>');
  if (b.type === 'RotationalFreeEnd') return section('editor.controller.torque', '<p>0 N·m</p>');
  const entry = catalog.get(b.type)!;
  const parameterField = (p: typeof entry.parameters[number]) => {
    const value = b.parameters[p.name] ?? p.default;
    if (Array.isArray(value) || !activeParameter(b, p.name)) return '';
    const label = `${parameterLabel(b.type, p.name)} <span class="alias">(${p.name})</span>`;
    const choices = p.validation && ((b.type === 'GenericEngine' && engineChoices[p.validation])
      || (isGear(b.type) && gearChoices(b.type, p.validation)) || parameterChoices[p.validation]);
    if (choices) {
      const prefix = b.type === 'FrictionClutch' || p.validation === 'initialLock' ? 'editor.clutch.'
        : isGear(b.type) || isNonlinearMechanics(b.type) || b.type === 'VariableRatioTransmission' ? 'editor.mechanical.' : 'editor.power.';
      const options = choices.map((mode, i) =>
        `<option value="${p.validation === 'engineCycle' ? i + 1 : i}" data-i18n="${prefix}${mode}">${t(prefix + mode)}</option>`);
      return `<label>${label}<span class="input solver">
        <select data-param="${p.name}">${options.join('')}</select>${icon('down')}
      </span></label>`;
    }
    if (p.validation === 'phaseOrder') {
      const choices = ['123', '132', '213', '231', '312', '321'].map(order => {
        const phases = Array.from(order, n => 'abc'[Number(n) - 1]).join('');
        return `<option value="${order}">${order} · abc → ${phases}</option>`;
      });
      return `<label>${label}<span class="input solver">
        <select data-param="order">${choices.join('')}</select>${icon('down')}
      </span></label>`;
    }
    if (p.validation === 'control') {
      return `<label>${label}<span class="input solver">
        <select data-param="control">
          <option value="0" data-i18n="editor.switch.open">${t('editor.switch.open')}</option>
          <option value="1" data-i18n="editor.switch.closed">${t('editor.switch.closed')}</option>
        </select>${icon('down')}
      </span></label>`;
    }
    const field = quantity('param', p.name, label, value, p.unit, { displayUnit: p.displayUnit });
    return p.name === 'wallCompliance'
      ? field + `<p class="initial-note">${caption('editor.isothermal.wallHint')}</p>` : field;
  };
  const ratio = b.type === 'Comparator'
    ? quantity('param', 'k', parameterLabel(b.type, 'k') + ' (k)', dividerRatio(b.parameters), '', { readOnly: true })
    : '';
  const device = baseDevice(b.type);
  const powerNote = isRLC(b.type) ? (b.parameters.mode === 2 ? 'ratedHint' : 'valuesHint')
    : b.type === 'ThreePhaseVoltageSource' && b.parameters.steadyState ? 'steadyHint' : '';
  const power = powerNote ? `<p class="initial-note">${caption('editor.power.' + powerNote)}</p>` : '';
  const lock = b.type === 'FrictionClutch' && b.parameters.initialLocked
    ? `<p class="initial-note">${caption('editor.clutch.initialLockHint')}</p>` : '';
  const note = isGas(device) || isTwoPhaseFluid(device) || isThermalLiquid(device) || isTransistor(device) || isTransformer(device)
    || isGear(device) || isNonlinearMechanics(device) || device === 'VariableRatioTransmission'
    || ['ThreePhaseSensor', 'TemperatureSource', 'HeatFlowRateSource', 'ThermalMass', 'NonlinearInductor', 'DCDCConverter',
    'PulseGenerator', 'TriangleGenerator', 'BatteryCell', 'ZenerDiode', 'Thyristor', 'DCMotor', 'Mass', 'Inertia',
    'TranslationalInerter', 'RotationalInerter', 'FrictionClutch', 'TorqueConverter', 'ForceSource', 'TorqueSource',
    'TranslationalVelocitySource', 'AngularVelocitySource', 'ConstVolumeSource', 'SharpEdgedOrifice',
    'HydrodynamicRotor'].includes(device)
    ? `<p class="initial-note">${caption('editor.hint.' + device)}</p>` : '';
  const heatKey = device === 'Resistor' ? 'editor.hint.ResistorWithHeatTransfer'
    : device === 'Thyristor' ? 'editor.hint.thyristorHeat' : 'editor.hint.semiconductorHeat';
  const heat = hasHeatPort(b.type) ? `<p class="initial-note">${caption(heatKey)}</p>` : '';
  const pressure = b.type === 'TPReservoir' ? fluidPressureRange() : '';
  let propertyNote = '';
  if (isGas(b.type)) {
    propertyNote = gasPropertyNote();
  } else if (Object.values(entry.pinDomains).includes('isothermalLiquid')) {
    propertyNote = `<p class="initial-note">${caption('editor.isothermal.fromProject')}<br>
      <strong>${caption(isothermalLabel(model.isothermalLiquid.id))}</strong></p>`;
  } else if (model.usesLiquidProperty(b, 'viscosity')) {
    propertyNote = `<p class="initial-note">${caption('editor.liquid.pipeViscosity')} ${caption('editor.liquid.' + model.thermalLiquid.id)}</p>`;
  }
  const transfer = fluidTransferHint(b.type);
  const delay = transfer ? `<p class="initial-note">${caption(transfer)}</p>` : '';
  const table = b.type === 'BatteryCell' ? 'battery' : curveEditor(b);
  const action = table === 'battery' ? 'edit-battery-tables' : `edit-${table}-table`;
  const tables = table ? `<button class="secondary edit-tables" id="${action}" data-action="${action}"
    aria-haspopup="dialog" aria-controls="dialog">${icon(table === 'battery' ? 'grid' : 'chart')}${caption(`editor.${table}.edit`)}</button>` : '';
  if (b.type === 'GenericEngine') return engineFields(b, entry, parameterField, note);
  if (isGear(b.type)) return gearFields(entry, parameterField, tables, note);
  const fields = entry.parameters.map(parameterField).join('') + tables + delay + propertyNote + ratio + note + lock + heat + power + pressure;
  return (fields ? section('editor.parameters', fields) : '') + initialFields(b);
}

function sourceAlias(type: Kind) {
  if (type === 'ConstantVoltage') return 'v';
  if (type === 'ConstantCurrent') return 'i';
}

function controllerFields(b: Block) {
  if (b.type === 'PhasePermute') return '';
  const alias = sourceAlias(b.type);
  const entry = catalog.get(b.type)!;
  const phasor = (isThreePhasePower(b.type) || b.type === 'Ground' || b.type === 'ThreePhaseSensor'
    || b.type === 'ElectricalSensor') && phasorAnalysis();
  const outputs = signals(b.type);
  for (const [key, unit] of Object.entries(entry.measurements ?? {})) {
    const label = phasor && key === 'power' ? 'sensor.activePower' : signalLabel(b.type, key);
    outputs.push([key, label, unit]);
  }
  if (b.type === 'StepperMotor') {
    outputs.push(['va', 'va', 'V'], ['vb', 'vb', 'V'], ['Te', 'Te', 'N·m']);
  } else if (isThreePhaseMotor(b.type)) {
    // Derived measurements are readable but cannot be set as initial states.
    const voltageAxes = b.type === 'PMSM' ? ['vd', 'vq'] : ['vAlpha', 'vBeta'];
    const backEmf = b.type === 'BLDC' ? ['ea', 'eb', 'ec'] : [];
    for (const key of ['ia', 'ib', 'ic', 'va', 'vb', 'vc', ...voltageAxes, 'v0', 'Te', ...backEmf]) {
      outputs.push([key, key, key === 'Te' ? 'N·m' : key.startsWith('i') ? 'A' : 'V']);
    }
  }
  if (!entry.parameters.length && !outputs.length) return '';
  const hasUnit = (unit: string) => entry.parameters.some(p => p.unit === unit) || outputs.some(([, , u]) => u === unit);
  const readOnly = isSensor(b.type) || isMultibodyInterface(b.type)
    || b.type === 'TransmissionLine' || (isThreePhasePower(b.type)
      && (b.type !== 'ThreePhaseVoltageSource' || b.parameters.steadyState === 1))
    || (multibodyKinds.has(b.type) && b.type !== 'WorldForce' && b.type !== 'WorldTorque');
  const hint = alias === 'v' ? 'editor.controller.voltageHint' : alias === 'i' ? 'editor.controller.currentHint'
    : b.type === 'Body' || b.type === 'Spherical' ? 'editor.controller.quaternionHint'
    : b.type === 'ContactForce' ? 'editor.controller.contactHint'
    : b.type === 'IdealClosingSwitch' ? 'editor.controller.switchHint'
    : hasHeatPort(b.type) ? 'editor.controller.delayHint'
    : hasUnit('rad') ? 'editor.controller.angleHint' : '';
  const hints = [isSensor(b.type) ? 'editor.controller.sensor.readHint'
    : b.flipped ? 'editor.controller.flippedHint' : 'editor.controller.hint', hint];
  if (phasor) hints.push('editor.power.phasorRead');
  // In liquid valves timeConstant sets the spool dynamics and can be controlled.
  const transfer = entry.parameters.some(p => p.name === 'delaySteps');
  const readOnlyParameters = transfer ? ['delaySteps', 'timeConstant'] : ['steadyState'];
  if (b.type === 'FrictionClutch') readOnlyParameters.push('unidirectional', 'initialLocked');
  if (b.type === 'VariableRatioTransmission') readOnlyParameters.push('reverse', 'losses');
  if (b.type === 'NonlinearInductor' || b.type === 'NonlinearTransformer') readOnlyParameters.push('coreMode', 'L2');
  if (transfer && !hasHeatPort(b.type)) hints.push('editor.controller.driveDelayHint');
  if (b.type === 'GenericEngine') hints.push('editor.engine.speedHint');
  else if (hasUnit('rad/s')) hints.push('editor.controller.angularVelocityHint');
  function checkbox(mode: 'read' | 'write', key: string) {
    // Keep any bindings on inactive blocks removable, without allowing new ones.
    if (model.usesLiquidProperty(b, key) && !b.controller?.[mode]?.includes(key)) return '—';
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
        ${entry.parameters.filter(p => !Array.isArray(p.default))
          .filter(p => !isNonlinearMechanics(b.type) || p.name === 'preload')
          .filter(p => activeParameter(b, p.name) || b.controller?.read?.includes(p.name)
            || b.controller?.write?.includes(p.name))
          .map(p => row(p.name, parameterLabel(b.type, p.name),
            entry.writable ? entry.writable.includes(p.name)
              : b.type === 'FixedWingForce' ? p.name === 'incidence' : b.type === 'JetForce' ? ['area', 'intakeDrag'].includes(p.name)
              : !readOnly && !readOnlyParameters.includes(p.name))).join('')}
        ${outputs.map(([key, label]) => row(key, caption('editor.controller.' + label),
          key === alias)).join('')}
      </tbody>
    </table>
    <p class="initial-note">${hints.filter(Boolean).map(caption).join(' ')}</p>`);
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
  model.update(next, model.usesLiquidProperty(block, input.value));
}

function subsystemFields(block: Block) {
  const libraryName = block.library ? `
    <label>${caption('editor.subsystem.libraryName')}
      <span class="input"><input id="library-name" type="text" autocomplete="off" spellcheck="false"
        placeholder="./PWM_Low/diagram.json" value="${escape(block.library)}" title="${escape(block.library)}/diagram.json"></span>
    </label>
    <p class="initial-note">${caption('editor.subsystem.shared')}</p>` : '';
  return `<label>${caption('editor.subsystem.type')}
    <span class="input solver">
      <select id="subsystem-type">
        <option value="normal" data-i18n="editor.normal">${t('editor.normal')}</option>
        <option value="library" data-i18n="editor.library">${t('editor.library')}</option>
      </select>${icon('down')}
    </span>
  </label>${libraryName}`;
}

function details(b: Block) {
  if (b.diagram) {
    return `<button class="secondary open-subsystem" data-action="enter-subsystem">
      ${icon('blocks')}${caption('editor.enterSubsystem')}${icon('right')}</button>`;
  }
  if (b.type === 'Port') {
    const locked = b.domain && model.portConnected(b.id);
    return section('editor.port.domain', `<label><span class="input solver">
        <select data-port-domain ${locked ? 'disabled' : ''} aria-label="${t('editor.port.domain')}" data-i18n-aria-label="editor.port.domain">
          <option value="" data-i18n="editor.port.auto">${t('editor.port.auto')}</option>
          ${Object.entries(domainCategories).map(([value, category]) =>
            `<option value="${value}" data-i18n="editor.category.${category}">${t('editor.category.' + category)}</option>`).join('')}
        </select>${icon('down')}</span></label>
      <p class="initial-note">${caption(locked ? 'editor.port.locked' : 'editor.port.autoHint')}</p>`);
  }
  return blockFields(b) + controllerFields(b);
}

function fields(b: Block) {
  const entry = catalog.get(b.type)!;
  const links = connected(b);
  const comment = b.commented ? 'editor.commentHint' : model.insideComment ? 'editor.parentCommentHint' : '';
  const pinHint = isSensor(b.type) ? `<p class="initial-note">${caption(b.type === 'MultiBodySensor' ? 'editor.hint.multibodySensor' : 'editor.hint.sensor')}</p>`
    : isThreePhaseMotor(b.type) || b.type === 'StepperMotor' || isThreePhasePower(b.type) || b.type === 'TransmissionLine'
    || ['IdealOpAmp', 'Comparator', 'GroundedNeutral', 'PhasePermute', 'PhaseSplitter'].includes(b.type)
    ? `<p class="initial-note">${caption('editor.hint.' + b.type)}</p>` : '';
  return `<section>
    <div class="component" data-domain="${symbolDomain(b.type, b.domain) ?? ''}" title="${entry.modelicaClass}">
      <div>${preview(b)}</div>
      <strong>${caption('editor.block.' + b.type)}${alternateName(b.type)}</strong>
    </div>
    ${comment ? `<p class="comment-note">${caption(comment)}</p>` : ''}
    <label>${caption('editor.name')}<input id="block-name" type="text" autocomplete="off" spellcheck="false" value="${b.name}"></label>
    ${b.diagram ? subsystemFields(b) : ''}
    ${pinHint}
  </section>` + details(b)
    + section('editor.position', `<div class="position">
        <label><span class="input"><span>X</span><input type="number" step="any" data-pos="x" value="${b.x}"></span></label>
        <label><span class="input"><span>Y</span><input type="number" step="any" data-pos="y" value="${b.y}"></span></label>
      </div>
      <div class="rotation"><span>${caption('editor.rotation')}</span>
        <div><button data-action="rotate-left" title="${t('editor.rotateLeft')}" data-i18n-title="editor.rotateLeft">${icon('rotateLeft')}</button>
        <span>${b.rotation}°</span>
        <button data-action="rotate" title="${t('editor.rotate')}" data-i18n-title="editor.rotate">${icon('rotate')}</button></div>
      </div>`)
    + (links ? section('editor.terminals', links) : '')
    + `<a id="block-help" href="${escape(entry.helpPath)}" target="_blank" rel="noopener">${icon('book')}${caption('editor.blockHelp')}</a>`;
}

let inspectedBlock: string | undefined;

type PropertyField = HTMLInputElement | HTMLSelectElement;
let tabField: PropertyField | undefined;

function propertyFields() {
  return [...document.querySelectorAll<PropertyField>(
    '#inspector :is(input[type=text], input[type=number], select):enabled:not([readonly], details:not([open]) *)')];
}

function focusProperty(field?: PropertyField) {
  if (!field) return;
  field.focus();
  tabField = field;
  field.addEventListener('blur', () => { tabField = undefined; }, { once: true });
  if (field instanceof HTMLInputElement) field.select();
}

export function tabProperty(event: KeyboardEvent) {
  const start = event.target === $('#canvas') || (event.target === document.body && model.block);
  if (start) {
    if (event.shiftKey) return;
  } else if (event.target !== tabField) {
    // Outside a sequence started on the canvas, keep buttons and checkboxes in the tab order.
    return;
  }
  const fields = propertyFields();
  const index = fields.findIndex(field => field === event.target);
  const next = index + (event.shiftKey ? -1 : 1);
  if (!fields[next]) return; // Keep native navigation at the ends of the panel.
  event.preventDefault();
  if (start) setPanelVisible('properties', true);
  // Committing a library path can rebuild the inspector synchronously.
  fields[index]?.blur();
  focusProperty(fields[next].isConnected ? fields[next] : propertyFields()[next]);
}

function showError(input: HTMLInputElement, key: string) {
  input.dataset.error = key;
  const { minPressure, maxPressure } = model.twoPhaseFluid;
  const bounds = key === 'editor.invalid.concentration'
    ? concentrationBounds(input.dataset.setting!) : { min: minPressure, max: maxPressure };
  const param = input.dataset.param ?? input.closest('label')?.querySelector('[data-i18n]')?.textContent ?? '';
  input.setCustomValidity(t(key, { param, ...bounds }));
}

onLanguageChange(() => {
  // The selection count is interpolated and cannot use a static data-i18n label.
  if (model.selected.size > 1) renderInspector();
  void checkCppLibraries();
  for (const input of document.querySelectorAll<HTMLInputElement>('#inspector input[data-error]')) {
    if (input.validity.customError) showError(input, input.dataset.error!);
  }
});

export function renderInspector() {
  const el = $('#inspector');
  const wire = model.wire;
  const block = model.block;
  const count = model.selected.size;
  // A shape or mode change rebuilds the fields following the active selector.
  const focused = tabField && block && inspectedBlock === block.id ? propertyFields().indexOf(tabField) : -1;
  // Switching between fixed and variable steps also reorders the selectors.
  const setting = tabField?.dataset.setting;
  tabField = undefined;
  if (inspectedBlock !== block?.id || count > 1) {
    inspectedBlock = block?.id;
    el.scrollTop = 0;
  }
  if (model.closed) {
    el.replaceChildren();
  } else if (count > 1) {
    el.innerHTML = `<section>
      <h3>${t('editor.selectedBlocks', { count })}</h3>
      <button class="primary" data-action="group" aria-keyshortcuts="G" title="${t('editor.group')} (G)">
        ${icon('blocks')}${caption('editor.group')}</button>
      <p class="initial-note">${t('editor.selectionHint')}</p>
    </section>`;
  } else if (block) {
    el.innerHTML = fields(block);
    if (isTire(block.type)) previewTire(block);
    if (block.diagram) {
      const type = $<HTMLSelectElement>('#subsystem-type');
      type.value = block.library ? 'library' : 'normal';
      type.onchange = () => {
        const current = model.block;
        if (current?.id !== block.id) return;
        const name = validLibraryPath(current.name) ? current.name : current.name + '_';
        model.setLibrary(type.value === 'library' ? name : undefined);
      };
    }
    const port = el.querySelector<HTMLSelectElement>('[data-port-domain]');
    if (port) {
      port.value = block.domain ?? '';
      port.onchange = () => model.setPortDomain(port.value);
    }
    const shape = el.querySelector<HTMLSelectElement>('select[data-param=shape]');
    if (shape) {
      shape.value = String(block.parameters.shape);
      shape.onchange = () => {
        const current = model.block;
        if (current?.id !== block.id) return;
        const parameters = { ...current.parameters, shape: Number(shape.value), contactShape: 0 };
        recenter(parameters);
        const next = { ...current, parameters };
        delete next.mesh;
        model.update(next);
      };
    }
    for (const choice of el.querySelectorAll<HTMLSelectElement>('select[data-param]:not([data-param=shape])')) {
      const key = choice.dataset.param!;
      choice.value = String(block.parameters[key] ?? catalog.get(block.type)!.parameters.find(p => p.name === key)!.default);
      choice.onchange = () => {
        const current = model.block;
        if (current?.id === block.id) {
          if (key === 'steadyState' && choice.value === '1' && current.controller?.write?.length) {
            choice.value = '0';
            toast(t('editor.invalid.steadyWrite'), true);
            return;
          }
          const next = { ...current, parameters: { ...current.parameters, [key]: Number(choice.value) } };
          if (key === 'unidirectional' && !validClutchLimits(next.parameters)) {
            choice.value = String(current.parameters[key]);
            toast(t('editor.invalid.clutchLimits'), true);
            return;
          }
          if (isGear(current.type)) {
            try {
              if (current.type === 'GenericEngine') validateEngine(next.parameters);
              else validateGear(current.type, key, next.parameters);
            } catch (error) {
              if (!(error instanceof InputError)) throw error;
              choice.value = String(current.parameters[key]);
              toast(t(error.key), true);
              return;
            }
          }
          if (!smoothCurveAllowed(next)) {
            choice.value = String(current.parameters[key]);
            toast(t('editor.mechanical.smoothMinimum'), true);
            return;
          }
          if (current.type === 'GenericEngine' || ['mode', 'steadyState', 'coreMode', 'initialLocked', 'parameterization', 'losses', 'frictionModel',
              'backlash', 'dogModel', 'contactShape'].includes(key)) {
            model.update(next);
            return;
          }
          model.update(next, false);
          el.querySelector('.component > div')!.innerHTML = preview(next);
        }
      };
    }
  } else if (wire) {
    const inactive = model.insideComment || !activeConnections(model.diagram).includes(wire);
    el.innerHTML = section('editor.wire', `<div class="wire-info">${terminalName(wire.from)} ${icon('link')} ${terminalName(wire.to)}</div>
      ${inactive ? `<p class="comment-note">${caption('editor.wireCommentHint')}</p>` : ''}
      <button data-action="delete" class="secondary">${icon('trash')}${caption('editor.wire.remove')}</button>`);
  } else {
    el.innerHTML = simulationSettings()
      + `<div class="no-selection">${icon('pointer')}<p>${caption('editor.inspectHint')}</p></div>`;
    bindLiquids(el, renderInspector);
    $('#edit-gas').onclick = editGas;
    const fluid = el.querySelector<HTMLSelectElement>('[data-setting=two_phase_fluid]')!;
    fluid.value = model.twoPhaseFluid.id;
    fluid.onchange = () => model.setTwoPhaseFluid(fluid.value);
    const timeStepMode = el.querySelector<HTMLSelectElement>('[data-setting=time_step_mode]')!;
    timeStepMode.value = model.settings.domain_time_steps ? 'perDomain' : 'uniform';
    timeStepMode.onchange = () => {
      model.updateSettings({ domain_time_steps: timeStepMode.value === 'perDomain'
        ? Object.fromEntries(domains.map(key => [key, model.settings.time_step])) : undefined });
      renderInspector();
    };
    const mode = el.querySelector<HTMLSelectElement>('[data-setting=simulation_mode]')!;
    mode.value = model.settings.simulation_mode ?? 'normal';
    mode.setAttribute('aria-describedby', 'cpp-message');
    $('#cpp-warning button').onclick = checkCppLibraries;
    void checkCppLibraries();
    mode.onchange = () => {
      const value = simulationModes.find(option => option === mode.value);
      if (value) model.updateSettings({ simulation_mode: value });
      void checkCppLibraries();
    };
    const stepType = el.querySelector<HTMLSelectElement>('[data-setting=solver_type]')!;
    stepType.value = variableStep() ? 'variable' : 'fixed';
    stepType.onchange = () => {
      model.updateSettings(stepType.value === 'variable'
        ? { solver: 'rk45', ...adaptiveOptions() }
        : { solver: 'rk4' });
      renderInspector();
    };
    const solver = el.querySelector<HTMLSelectElement>('[data-setting=solver]')!;
    solver.value = model.settings.solver;
    solver.onchange = () => {
      const value = solver.value;
      if (value === 'euler' || value === 'rk4' || value === 'rk45' || value === 'radau') {
        model.updateSettings({ solver: value });
      }
    };
  }
  for (const input of el.querySelectorAll('input')) {
    if (input.readOnly) continue;
    if (input.type === 'color') {
      input.onchange = () => {
        const current = model.block;
        if (!current || current.id !== block?.id) return;
        const parameters = { ...current.parameters };
        channels.forEach((key, i) => { parameters[key] = parseInt(input.value.slice(1 + 2 * i, 3 + 2 * i), 16); });
        model.update({ ...current, parameters });
      };
      continue;
    }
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
        if (input.dataset.setting || input.dataset.domainStep) editSetting(input);
        else if (input.id === 'mesh-path' && current?.id === block?.id) {
          if (!validLibraryPath(input.value) || !/\.(obj|stl|fbx|glb)$/i.test(input.value)) {
            throw new InputError('editor.invalid.meshPath');
          }
          model.setMesh(input.value);
        } else if (input.id === 'library-name' && current?.id === block?.id) {
          // References store the folder. An explicit filename requests an existing definition.
          const folder = input.value.replace(/(?:^|[\\/])diagram\.json$/i, '');
          if (!validLibraryPath(folder)) throw new InputError('editor.invalid.libraryPath');
          model.setLibrary(folder, folder !== input.value);
          input.value = folder;
        } else if (current && current.id === block?.id) {
          const next = edited(current, input);
          const param = input.dataset.param;
          if (param && isTire(current.type)) previewTire(next);
          if (current.type === 'Comparator' && param) {
            const ratio = $<HTMLInputElement>('#inspector [data-param=k]');
            ratio.value = ratio.title = String(dividerRatio(next.parameters));
          }
          if (current.type === 'Body' && param && dimensions.includes(param)) {
            recenter(next.parameters);
            for (const key of center) {
              const field = $<HTMLInputElement>(`#inspector [data-param=${key}]`);
              field.defaultValue = field.value = String(next.parameters[key]);
              field.setCustomValidity('');
            }
          }
          if (param && channels.includes(param)) $<HTMLInputElement>('#body-color').value = hexColor(next.parameters);
          // Secondary current is an independent initial state only for positive leakage inductance.
          const stateChanged = current.type === 'NonlinearTransformer' && param === 'L2'
            && (current.parameters.L2 === 0) !== (next.parameters.L2 === 0);
          model.update(next, stateChanged);
        }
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
  if (setting) focusProperty(propertyFields().find(field => field.dataset.setting === setting));
  else if (focused >= 0) focusProperty(propertyFields()[focused]);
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

function editSetting(input: HTMLInputElement) {
  const key = input.dataset.setting;
  if (key?.startsWith('isothermal_liquid_') || key?.startsWith('thermal_liquid_')) {
    editLiquid(input);
    return;
  }
  if (key === 'output_interval' || key === 'max_step' || key === 'rtol' || key === 'atol' ||
      key === 'gravity' || key === 'end_time') {
    const value = input.valueAsNumber;
    if (!Number.isFinite(value)) throw new InputError('editor.invalid.number');
    if (key === 'gravity') {
      if (value < 0) throw new InputError('editor.invalid.gravity');
    } else if (key === 'end_time') {
      if (value < 0) throw new InputError('editor.invalid.endTime');
    } else if (key === 'output_interval') {
      if (value <= 0) throw new InputError('editor.invalid.outputInterval');
    } else if (value <= 0) throw new InputError('editor.invalid.solverOption');
    model.updateSettings({ [key]: value });
    return;
  }
  const base = $<HTMLInputElement>('[data-setting=time_step]');
  const control = $<HTMLInputElement>('[data-setting=controller_time_step]');
  const step = base.valueAsNumber;
  const automatic = (!control.value && !control.validity.badInput) ||
    (model.settings.controller_time_step === undefined && control.value === control.defaultValue);
  const period = automatic ? step : control.valueAsNumber;
  if (!Number.isFinite(step) || !Number.isFinite(period)) throw new InputError('editor.invalid.number');
  if (step <= 0) throw new InputError(variableStep() ? 'editor.invalid.basePeriod' : 'editor.invalid.timeStep');
  if (period <= 0 || !isMultiple(period, step)) {
    throw new InputError(variableStep() ? 'editor.invalid.controlSample' : 'editor.invalid.period');
  }
  const fields = document.querySelectorAll<HTMLInputElement>('#inspector [data-domain-step]');
  const domainSteps: Record<string, number> = {};
  for (const field of fields) {
    // Entries at the previous global step follow it. Keep longer periods in seconds.
    const followsBase = field.value === field.defaultValue && field.valueAsNumber === model.settings.time_step;
    const value = followsBase ? step : field.valueAsNumber;
    if (!Number.isFinite(value)) throw new InputError('editor.invalid.number');
    if (value <= 0 || !isMultiple(value, step)) throw new InputError('editor.invalid.domainStep');
    domainSteps[field.dataset.domainStep!] = value;
  }
  // Preserve the displayed maximum step and log interval if either defaults to the old base period.
  model.updateSettings({ ...(variableStep() ? adaptiveOptions() : {}),
    time_step: step, domain_time_steps: fields.length ? domainSteps : undefined,
    controller_time_step: automatic ? undefined : period });
  for (const field of fields) {
    field.defaultValue = field.value = String(domainSteps[field.dataset.domainStep!]);
    field.setCustomValidity('');
  }
  base.defaultValue = base.value;
  if (automatic) control.value = String(step);
  control.defaultValue = control.value;
  for (const field of [base, control]) field.setCustomValidity('');
}

function validateLiquid(type: Kind, parameters: Block['parameters'], initial: Record<string, number>) {
  const p = scalarParameters(parameters);
  if (isGas(type) && (initial.P <= 0 || initial.T <= 0 || (type === 'GasCompressor' && p.efficiency === 0))) {
    throw new InputError('editor.invalid.positive');
  }
  if (isTwoPhaseFluid(type)) {
    if (initial.M <= 0) throw new InputError('editor.invalid.positive');
    if (initial.h < 0 || initial.U < 0) throw new InputError('editor.invalid.nonnegative');
  }
  if (p.dp_crack >= p.dp_open || p.Dmin >= p.Dmax || p.rodDiameter >= p.boreDiameter
      || (type === 'SuddenExpansion' && p.D_a >= p.D_b)) {
    throw new InputError('editor.invalid.limits');
  }
  if ('volume' in initial && (initial.volume < 0 || initial.volume > p.Vmax)) {
    throw new InputError('editor.invalid.liquidVolume');
  }
  if (type === 'DoubleActingCylinder' && (initial.s < 0 || initial.s > p.strokeLength)) {
    throw new InputError('editor.invalid.liquidStroke');
  }
  if (type === 'CounterbalanceValve' && (initial.spool < 0 || initial.spool > 1)) {
    throw new InputError('editor.invalid.fraction');
  }
  if (Math.abs(initial.spool) > 1) throw new InputError('editor.invalid.signedFraction');
}

function edited(block: Block, input: HTMLInputElement): Block {
  if (input.id === 'block-name') {
    const name = input.value.trim();
    if (!/^[a-zA-Z_]\w*$/.test(name) || config.keywords.includes(name)) {
      throw new InputError('editor.invalid.name');
    }
    if (name !== block.name && model.names.has(name)) throw new InputError('editor.invalid.duplicate');
    input.value = name;
    return { ...block, name };
  }
  const value = input.valueAsNumber * Number(input.dataset.scale ?? 1);
  if (!Number.isFinite(value)) throw new InputError('editor.invalid.number');
  const { param, pos, initial } = input.dataset;
  if (pos) return { ...block, [pos]: value };
  const entry = catalog.get(block.type)!;
  if (initial) {
    if (initial === 'soc' && (value < 0 || value > 1)) throw new InputError('editor.invalid.fraction');
    if (initial === 'T' && value < 0 && (block.type === 'ThermalMass' || block.type === 'BatteryCell' || isLiquid(block.type))) {
      throw new InputError('editor.invalid.temperature');
    }
    const values = { ...model.initialValues(block), [initial]: value };
    if (isLiquid(block.type)) validateLiquid(block.type, block.parameters, values);
    return { ...block, initial: values };
  }
  const { validation: rule, unit, displayUnit } = entry.parameters.find(p => p.name === param)!;
  const device = baseDevice(block.type);
  if (device === 'Thyristor' && param === 'VTM' && value <= 0.7) throw new InputError('editor.invalid.thyristorOnVoltage');
  if (rule === 'rgb' && (!Number.isInteger(value) || value < 0 || value > 255)) throw new InputError('editor.invalid.rgb');
  if (rule === 'nonnegative' && value < 0) throw new InputError('editor.invalid.nonnegative');
  if (rule === 'nonpositive' && value > 0) throw new InputError('editor.invalid.nonpositive');
  if (rule === 'atLeastOne' && value < 1) throw new InputError('editor.invalid.atLeastOne');
  if (rule === 'positive' && value <= 0) throw new InputError('editor.invalid.positive');
  if (rule === 'twoPhasePressure' && (value < model.twoPhaseFluid.minPressure || value > model.twoPhaseFluid.maxPressure)) {
    throw new InputError('editor.invalid.twoPhasePressure');
  }
  if (rule === 'positiveInteger' && (!Number.isSafeInteger(value) || value <= 0)) {
    throw new InputError('editor.invalid.positiveInteger');
  }
  if (rule === 'nonnegativeInteger' && (!Number.isSafeInteger(value) || value < 0)) {
    throw new InputError('editor.invalid.nonnegativeInteger');
  }
  if (rule === 'lineSections' && (!Number.isInteger(value) || value < 1 || value > 32)) {
    throw new InputError('editor.invalid.lineSections');
  }
  if (rule === 'beamElements' && (!Number.isInteger(value) || value < 1 || value > 64)) {
    throw new InputError('editor.invalid.beamElements');
  }
  if (rule === 'epsilon' && (value < 0 || value > 1)) throw new InputError('editor.invalid.epsilon');
  if (rule === 'duty' && (value < 0 || value > 1)) throw new InputError('editor.invalid.duty');
  if (rule === 'fraction' && (value < 0 || value > 1)) throw new InputError('editor.invalid.fraction');
  if (device === 'VariableRatioTransmission' && param === 'efficiency' && !value) throw new InputError('editor.invalid.positive');
  if (rule === 'signedFraction' && Math.abs(value) > 1) throw new InputError('editor.invalid.signedFraction');
  if (param === 'lower' || param === 'upper') {
    // Compare the visible limits too: converting 1 rad to degrees and back
    // can otherwise make two identical entries look strictly ordered.
    const limits = scalarParameters(block.parameters);
    const lower = param === 'lower' ? value : limits.lower;
    const upper = param === 'upper' ? value : limits.upper;
    const shown = (limit: number) => displayQuantity(limit, unit, displayUnit).shown;
    if (lower >= upper || shown(lower) >= shown(upper)) throw new InputError('editor.invalid.limits');
  }
  if (rule === 'delaySteps' && (!Number.isSafeInteger(value) || value < 0)) throw new InputError('editor.invalid.delaySteps');
  const parameters = { ...block.parameters, [param!]: value };
  if (block.type === 'FlexibleBeam') {
    const { kappa1, kappa2, kappa3, length, elements, initialStraightA = 0, initialStraightB = 0 } = scalarParameters(parameters);
    const rotations = parameters.initialRotations as number[][] | undefined;
    if (rotations?.length) {
      if (param === 'elements') {
        parameters.initialRotations = resampleBeamRows(rotations, elements, 'rotation');
        const strains = parameters.initialStrains as number[][] | undefined;
        if (strains?.length) parameters.initialStrains = resampleBeamRows(strains, elements, 'strain');
      }
    } else if (initialStraightA + initialStraightB >= elements) {
      throw new InputError('editor.invalid.beamStraightCount');
    }
    if (Math.hypot(kappa1, kappa2, kappa3) * (length / elements) >= Math.PI) {
      throw new InputError('editor.invalid.beamCurvature');
    }
  }
  if (isTire(block.type) && ((param === 'slipMin' && value >= 0) || (param === 'slipMax' && value <= 0))) {
    throw new InputError('editor.invalid.tireSlipRange');
  }
  if (isTire(block.type) && parameters.muSliding > parameters.muStatic) {
    throw new InputError('editor.invalid.tireFriction');
  }
  if (block.type === 'GenericEngine') validateEngine(parameters);
  else if (isGear(block.type)) validateGear(block.type, param!, parameters);
  if (block.type === 'FrictionClutch' && !validClutchLimits(parameters)) {
    throw new InputError('editor.invalid.clutchLimits');
  }
  if (isLiquid(block.type)) validateLiquid(block.type, parameters, model.initialValues(block));
  if (isRLC(block.type)) {
    const { R, L, C, P, Q, mode } = parameters;
    if (mode === 2 ? !(P || Q) : !(R || L || C)) {
      throw new InputError(mode === 2 ? 'editor.invalid.emptyPower' : 'editor.invalid.emptyRLC');
    }
  }
  if ((block.type === 'TransmissionLine' || block.type === 'ThreePhaseTransmissionLine')
      && !(parameters.R || parameters.L)) throw new InputError('editor.invalid.emptyLine');
  if (block.type === 'TriangleGenerator' && parameters.Vmin >= parameters.Vmax) {
    throw new InputError('editor.invalid.voltageLimits');
  }
  if ((device === 'NonlinearInductor' || device === 'NonlinearTransformer')
      && !parameters.coreMode && parameters.Lsat > parameters.L) {
    throw new InputError('editor.invalid.saturatedInductance');
  }
  if (device === 'DCDCConverter') {
    const { ratedPower, efficiency, fixedLoss } = scalarParameters(parameters);
    if (efficiency === 0) throw new InputError('editor.invalid.positive');
    if (efficiency > ratedPower / (ratedPower + fixedLoss)) throw new InputError('editor.invalid.dcRatedLoss');
  }
  if (device === 'ZenerDiode') {
    const { VZ, IZ, ZZ, SZ, Tj, Goff } = scalarParameters(parameters);
    const voltage = VZ + SZ * (Tj - 298.15);
    if (!Number.isFinite(voltage) || voltage <= IZ * ZZ || IZ <= Goff * voltage) {
      throw new InputError('editor.invalid.zenerKnee');
    }
  }
  if (device === 'Thyristor' && parameters.vRef >= parameters.VGT) {
    throw new InputError('editor.invalid.thyristorGateVoltage');
  }
  if (block.type === 'Comparator') {
    const { Vns, Vref, Vps } = parameters;
    if (Vns >= Vps || Vref < Vns || Vref > Vps) throw new InputError('editor.invalid.comparatorVoltages');
  }
  return { ...block, parameters };
}
