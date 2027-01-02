import { bindPorts, connectedTerminals, hierarchyLinks } from './connectivity.js';
import { t } from './i18n.js';
import { copyDiagram, libraryKey, linkDiagram, refreshReferences, syncLibraries } from './subsystem-libraries.js';
import type { WaveformSettings } from './results.js';
import type { CameraView, Vec } from './mechanism-scene.js';
import { $, toast } from './ui.js';
import { isLiquid, liquidDomain, type Kind } from './symbols.js';

export { labels, type Kind } from './symbols.js';

export type Tool = 'hand' | 'wire' | 'select';
export interface Point { x: number; y: number }
export type ParameterArray = number[] | number[][];
export interface Block extends Point {
  id: string;
  name: string;
  type: Kind;
  rotation: number;
  flipped?: boolean;
  commented?: boolean;
  parameters: Record<string, number | ParameterArray>;
  mesh?: string;
  visible?: boolean;
  initial?: Record<string, number>;
  controller?: { read?: string[]; write?: string[] };
  diagram?: Diagram;
  library?: string;
  width?: number;
  height?: number;
  domain?: Domain;
}
export interface Terminal { block: string; pin: string }
export const domainCategories = {
  electrical: 'Electrical', threePhase: 'ThreePhase', thermal: 'Thermal',
  translational: 'Translational', rotational: 'Rotational', multibody: 'MultiBody',
  isothermalLiquid: 'IsothermalLiquid', thermalLiquid: 'ThermalLiquid', twoPhaseFluid: 'TwoPhaseFluid', gas: 'Gas',
};
export type Domain = keyof typeof domainCategories;
export interface Wire { id: string; from: Terminal; to: Terminal; points?: Point[] }
export const simulationModes = ['normal', 'numba', 'cpp'] as const;
export interface Settings {
  time_step: number;
  domain_time_steps?: Partial<Record<Domain, number>>;
  end_time: number;
  simulation_mode?: typeof simulationModes[number];
  solver: 'rk4' | 'euler' | 'rk45' | 'radau';
  output_interval?: number;
  max_step?: number;
  rtol?: number;
  atol?: number;
  controller_time_step?: number;
  gravity?: number;
  isothermal_liquid?: { fluid: string } & Partial<IsothermalParameters>;
  thermal_liquid_fluid?: string;
  thermal_liquid_concentration?: number;
  thermal_liquid_basis?: 'mass' | 'volume';
  two_phase_fluid?: string;
  gas?: GasMixture;
}
export interface GasMixture {
  components: { name: string; fraction: number; R: number; cp: [number, number][] }[];
}
export interface GasProperties {
  R: number;
  cp: number;
  cv: number;
  gamma: number;
  density: number;
  h: number;
  u: number;
  reference_temperature: number;
  cp_table: [number, number][];
}
export interface LiquidPreset {
  id: string;
  source: string;
  maxFraction?: number;
  defaultFraction?: number;
  volume?: boolean;
  minVolumeFraction?: number;
  volumeSource?: string;
}
export interface IsothermalParameters {
  temperature?: number;
  concentration?: number;
  basis?: 'mass' | 'volume';
  density?: number;
  bulk_modulus?: number;
  kinematic_viscosity?: number;
  bulk_model: 'constant' | 'linear';
  bulk_gain: number;
  atmospheric_pressure: number;
  minimum_pressure: number;
  pressure_check: 'error' | 'warning' | 'none';
  air_fraction: number;
  polytropic_index: number;
  air_density: number;
  dissolution: boolean;
  critical_pressure: number;
}
export interface IsothermalProperties {
  minT: number | null;
  maxT: number | null;
  density: number;
  viscosity: number;
  kinematic_viscosity: number;
  bulk_modulus: number;
  reference_density: number;
  reference_bulk_modulus: number;
}
export interface LiquidProperties {
  minT: number;
  maxT: number;
  minPressure: number;
  maxPressure: number;
  density: number;
  specific_heat: number;
  viscosity: number;
  kinematic_viscosity: number;
  conductivity: number;
  expansion: number;
  bulk_modulus: number;
  internal_energy: number;
}
export interface TwoPhaseFluid {
  id: string;
  label: string;
  minPressure: number;
  maxPressure: number;
  pressure: number;
  h: number;
  U: number;
}
export interface Diagram {
  version: 1;
  blocks: Block[];
  connections: Wire[];
}
export interface RootDiagram extends Diagram {
  settings: Settings;
  controller_code?: string;
  camera?: CameraView;
  waveforms?: WaveformSettings;
}
export interface Component {
  type: Kind;
  prefix: string;
  modelicaClass: string;
  helpPath: string;
  pins: Terminal['pin'][];
  pinDomains: Record<string, Domain>;
  initial: Record<string, number>;
  measurements?: Record<string, string>;
  writable?: string[];
  parameters: { name: string; unit: string; displayUnit: string; label: string; default: number | ParameterArray;
    validation?: 'batteryTable' | 'coreTable' | 'coreMode' | 'positive' | 'positiveInteger' | 'nonnegative' | 'delaySteps' | 'epsilon' | 'control' | 'duty'
      | 'fraction' | 'signedFraction' | 'atLeastOne' | 'twoPhasePressure'
      | 'converterTable' | 'nonpositive' | 'directionality' | 'initialLock'
      | 'mechanicalTable' | 'parameterization' | 'symmetry' | 'interpolation' | 'extrapolation' | 'reverse' | 'losses'
      | 'gearLosses' | 'gearFriction' | 'gearInterpolation' | 'gearExtrapolation' | 'gearTable' | 'gearBacklash'
      | 'engineTable' | 'engineInput' | 'engineModel' | 'engineType' | 'engineSwitch' | 'engineFuel' | 'engineCycle'
      | 'driveLosses' | 'driveExtrapolation' | 'rackGeometry' | 'syncStop' | 'syncDog' | 'syncFriction'
      | 'beamElements' | 'beamRotations' | 'beamStrains' | 'nonnegativeInteger' | 'tensionOnly' | 'shape' | 'contactShape' | 'rgb'
      | 'phaseOrder' | 'loadMode' | 'rlcMode' | 'lineModel' | 'lineSections' | 'steadyState' }[];
}
export const config: {
  catalog: Component[];
  isothermalLiquidFluids: (LiquidPreset & { defaults: IsothermalParameters })[];
  thermalLiquidFluids: LiquidPreset[];
  twoPhaseFluids: TwoPhaseFluid[];
  gasDefaults: GasMixture;
  keywords: string[];
  examples: Record<string, { domain: Domain; diagram: RootDiagram; hasScreenshot: boolean }>;
  maxBytes: number;
  settings: Settings;
  desktop: boolean;
  initialProject: string | null;
  projectHome: string;
} = JSON.parse($('#config').textContent!);
export const catalog = new Map(config.catalog.map(c => [c.type, c]));
const liquids = new Map(config.thermalLiquidFluids.map(f => [f.id, f]));
const isothermalLiquids = new Map(config.isothermalLiquidFluids.map(f => [f.id, f]));
const fluids = new Map(config.twoPhaseFluids.map(f => [f.id, f]));
const emptyLevel = (): Diagram => ({ version: 1, blocks: [], connections: [] });
export const emptyDiagram = (): RootDiagram => ({ ...emptyLevel(), settings: config.settings });
export const same = (a: Terminal, b: Terminal) => a.block === b.block && a.pin === b.pin;
export const domain = (type: Kind, pin: Terminal['pin']) => catalog.get(type)!.pinDomains[pin];

// Symbols and scalar-only component formulas use the numeric part of the catalog.
export function scalarParameters(parameters: Block['parameters']): Record<string, number> {
  if (!Object.values(parameters).some(Array.isArray)) return parameters as Record<string, number>;
  return Object.fromEntries(Object.entries(parameters).filter((entry): entry is [string, number] =>
    typeof entry[1] === 'number'));
}

// Initial values follow the catalog's angle and angular velocity convention.
// Diagrams and controller signals keep their SI units.
export function propertyUnit(unit: string) {
  return unit === 'rad' ? 'deg' : unit === 'rad/s' ? 'deg/s' : unit;
}

export function displayQuantity(value: number, unit: string, displayUnit = propertyUnit(unit)) {
  const scale = displayUnit !== unit && displayUnit === propertyUnit(unit) ? Math.PI / 180 : 1;
  // Round only the converted display value, e.g. 29.999999999999996 → 30.
  const shown = scale === 1 ? value : Number((value / scale).toPrecision(15));
  return { scale, shown, displayUnit };
}

export function symbolDomain(type: Kind, portDomain?: Domain) {
  if (type === 'Port' || type === 'Subsystem') return portDomain;
  if (isLiquid(type)) return liquidDomain(type);
  return domain(type, catalog.get(type)!.pins[0]);
}

export function pins(block: Block): string[] {
  return block.diagram ? block.diagram.blocks.filter(b => b.type === 'Port').map(b => b.id)
    : catalog.get(block.type)!.pins;
}

export function pinDomain(block: Block, pin: string): Domain | undefined {
  if (block.diagram) return block.diagram.blocks.find(b => b.id === pin)?.domain;
  return block.type === 'Port' ? block.domain : domain(block.type, pin);
}

export function* walk(diagram: Diagram, path: Block[] = [], prefix = ''):
    Generator<{ block: Block; path: Block[]; qualifiedName: string }> {
  for (const block of diagram.blocks) {
    const qualifiedName = prefix + block.name;
    yield { block, path, qualifiedName };
    if (block.diagram) yield* walk(block.diagram, [...path, block], qualifiedName + '.');
  }
}

export function uniqueId() {
  return Array.from(crypto.getRandomValues(new Uint32Array(3)), n => n.toString(16)).join('-');
}

function translation(delta: Point) {
  return <T extends Point>(p: T) => ({ ...p, x: p.x + delta.x, y: p.y + delta.y });
}

export function nextName(source: string, names: Set<string>) {
  const digits = source.match(/\d+$/)?.[0] ?? '';
  const prefix = source.slice(0, source.length - digits.length);
  // Names can contain more digits than a JS number can increment exactly.
  let index = BigInt(digits || '0');
  let name: string;
  do {
    name = prefix + (++index).toString().padStart(digits.length, '0');
  } while (names.has(name));
  names.add(name);
  return name;
}

function fluidState(type: Kind) {
  if (type === 'TPChamber') return 'h';
  if (type === 'TPReceiverAccumulator') return 'U';
}

function changeFluid(block: Block, from: TwoPhaseFluid, to: TwoPhaseFluid): Block {
  if (block.diagram) {
    const blocks = block.diagram.blocks.map(child => changeFluid(child, from, to));
    return { ...block, diagram: { ...block.diagram, blocks } };
  }
  if (block.type === 'TPReservoir') {
    const parameters = { ...block.parameters };
    if (parameters.pressure === from.pressure) parameters.pressure = to.pressure;
    if (parameters.specificEnthalpy === from.h) parameters.specificEnthalpy = to.h;
    return { ...block, parameters };
  }
  const key = fluidState(block.type);
  if (key && (block.initial?.[key] ?? from[key]) === from[key]) {
    return { ...block, initial: { ...catalog.get(block.type)!.initial, ...block.initial, [key]: to[key] } };
  }
  return block;
}

class Model {
  root = emptyDiagram();
  // A saved view stays independent of model edits and undo history.
  camera?: CameraView;
  waveforms?: WaveformSettings;
  exampleNavball?: boolean;
  get document(): RootDiagram {
    return { ...this.root, camera: this.camera, waveforms: this.root.waveforms ?? this.waveforms };
  }
  trail: Block[] = [];
  get diagram() { return this.trail.at(-1)?.diagram ?? this.root; }
  get parent() { return this.trail.at(-2)?.diagram ?? this.root; }
  fetchLibrary!: (path: string, name: string) => Promise<Diagram | null>;
  fetchMesh!: (path: string, file: string) => Promise<{ size: Vec; centerOffset: Vec } | null>;
  fetchExampleMeshes!: (path: string, example: string) => Promise<Record<string, string>>;
  fetchLiquidProperties!: (temperature: number) => Promise<LiquidProperties>;
  fetchGasProperties!: (mixture: GasMixture, temperature: number, pressure: number) => Promise<GasProperties>;
  fetchIsothermalProperties!: (pressure: number) => Promise<IsothermalProperties>;
  pendingReference?: Promise<boolean>;

  private resolveReference<T>(request: Promise<T>, apply: (source: T) => boolean) {
    const before = this.root;
    const pending: Promise<boolean> = request.then(source =>
      this.pendingReference === pending && this.root === before && apply(source)
    ).catch(error => {
      if (this.pendingReference === pending && this.root === before) {
        toast((error as Error).message, true);
        this.onChange();
      }
      return false;
    }).finally(() => {
      if (this.pendingReference === pending) this.pendingReference = undefined;
    });
    this.pendingReference = pending;
    return pending;
  }

  setMesh(mesh: string) {
    const block = this.block;
    if (block?.type !== 'Body') return;
    // Keep the file's own frame origin and the user's center of mass. Only
    // the dimensions come from the mesh, possibly at the first project save.
    const before = this.root, parent = this.diagram, trail = this.trail;
    this.resolveReference(this.fetchMesh(this.path ?? '', mesh), data => {
      const parameters = { ...block.parameters };
      if (data) [parameters.lengthX, parameters.lengthY, parameters.lengthZ] = data.size;
      const blocks = parent.blocks.map(b => b.id === block.id ? { ...b, mesh, parameters } : b);
      this.commitRoot(this.withLevel({ ...parent, blocks }, trail));
      return this.root !== before;
    });
  }

  setLibrary(name?: string, requireExisting = false) {
    const block = this.block;
    if (!block?.diagram || block.library === name) return;
    // Blurring the input can also select a different block before lookup completes.
    const before = this.root, parent = this.diagram, trail = this.trail;
    this.pendingReference = undefined;
    const apply = (source?: Diagram | null) => {
      // An omitted source keeps the current diagram. Null means the lookup failed.
      if (requireExisting && name && source === null) {
        toast(t('editor.subsystem.missing', { name }), true);
        this.onChange();
        return false;
      }
      const next = { ...block };
      if (source) {
        const diagram = linkDiagram(block, source, parent);
        if (!diagram || !refreshReferences(diagram, this.root)) {
          toast(t('editor.subsystem.ports'), true);
          this.onChange();
          return false;
        }
        next.diagram = diagram;
      }
      if (name) next.library = name;
      else delete next.library;
      const blocks = parent.blocks.map(b => b.id === block.id ? next : b);
      this.commitRoot(this.withLevel({ ...parent, blocks }, trail));
      return this.root !== before;
    };
    const key = libraryKey(name);
    if (!name || key === libraryKey(block.library)) return apply();
    const current = [...walk(this.root)].find(item => libraryKey(item.block.library) === key);
    if (current || !this.path) return apply(current?.block.diagram ?? null);

    // Look up the typed path even if the file was added after opening the project.
    // A new folder starts with a copy of the current diagram.
    this.resolveReference(this.fetchLibrary(this.path, name), apply);
  }

  get names() { return new Set(this.diagram.blocks.map(b => b.name)); }
  // A selection contains either blocks or a single wire, never both.
  selected: ReadonlySet<string> = new Set();
  name = '';
  path: string | null = null;
  revision = '';
  closed = false;
  past: RootDiagram[] = [];
  future: RootDiagram[] = [];
  saved = JSON.stringify(this.root);
  onChange: (refreshFields?: boolean) => void = () => {};

  get title() { return this.name || (this.closed ? t('editor.closed') : t('editor.untitled')); }
  get dirty() { return this.saved !== JSON.stringify(this.root); }
  get selectedBlocks() { return this.diagram.blocks.filter(b => this.selected.has(b.id)); }
  get selectionCommented() {
    const blocks = this.selectedBlocks;
    return blocks.length > 0 && blocks.every(b => b.commented);
  }
  get insideComment() { return this.trail.some(b => b.commented); }
  get block() { return this.selected.size === 1 ? this.diagram.blocks.find(b => this.selected.has(b.id)) : undefined; }
  get wire() { return this.selected.size === 1 ? this.diagram.connections.find(w => this.selected.has(w.id)) : undefined; }
  get settings() { return this.root.settings; }
  get isothermalConfig() { return this.settings.isothermal_liquid ?? { fluid: 'Water' }; }
  get isothermalLiquid() { return isothermalLiquids.get(this.isothermalConfig.fluid)!; }
  get isothermalParameters() {
    return { ...this.isothermalLiquid.defaults, ...this.isothermalConfig };
  }
  get thermalLiquid() { return liquids.get(this.settings.thermal_liquid_fluid ?? 'ConstantWater')!; }
  get liquidConcentration() { return this.settings.thermal_liquid_concentration ?? this.thermalLiquid.defaultFraction; }
  get liquidBasis() { return this.settings.thermal_liquid_basis ?? 'mass'; }
  get twoPhaseFluid() { return fluids.get(this.settings.two_phase_fluid ?? 'Water')!; }
  get gas() { return this.settings.gas ?? config.gasDefaults; }

  usesLiquidProperty(block: Block, key: string) {
    return key === 'viscosity' && block.type === 'TLPipe' && this.thermalLiquid.id !== 'ConstantWater';
  }

  initialValues(block: Block) {
    const initial = { ...catalog.get(block.type)!.initial, ...block.initial };
    const key = fluidState(block.type);
    if (key && block.initial?.[key] === undefined) initial[key] = this.twoPhaseFluid[key];
    return initial;
  }

  fixedBody(fixed: Block) {
    const pins = connectedTerminals(hierarchyLinks(this.root), { block: fixed.id, pin: 'frame_b' });
    const ids = new Set(pins.map(pin => pin.block));
    // Shared frames use the first Body in model order, regardless of wire order.
    return [...walk(this.root)].find(({ block }) => block.type === 'Body' && ids.has(block.id));
  }

  navigate(trail: Block[], selected?: string) {
    this.trail = trail;
    this.selected = new Set(selected ? [selected] : []);
    this.onChange();
  }

  markSaved({ camera, waveforms, ...diagram }: RootDiagram, revision: string, submitted?: RootDiagram) {
    this.camera = camera;
    this.waveforms = waveforms;
    this.exampleNavball = undefined;
    this.revision = revision;
    this.saved = JSON.stringify(diagram);
    // A save can fill in measured mesh dimensions. Never replace newer edits.
    if (this.root === submitted && this.dirty) this.replace(diagram);
    return diagram;
  }

  load(diagram: RootDiagram, name: string, path: string | null = null, revision = '') {
    this.path = path;
    this.name = name;
    this.root = this.markSaved(diagram, revision);
    this.trail = [];
    this.selected = new Set();
    this.past = [];
    this.future = [];
    this.closed = !name;
    this.onChange();
  }

  insertExample(name: string) {
    const { camera, ...example } = structuredClone(config.examples[name].diagram);
    const meshes = [...walk(example)].filter(({ block }) => block.mesh);
    const insert = (paths: Record<string, string>) => {
      for (const { block } of meshes) {
        if (block.mesh) block.mesh = paths[block.mesh] ?? block.mesh;
      }
      this.closed = false;
      this.trail = [];
      this.selected = new Set();
      this.exampleNavball = camera?.navball;
      if (camera?.navball !== undefined) {
        // Preserve the user's viewpoint when opening an example in an existing project.
        this.camera = { ...(this.camera ?? camera), navball: camera.navball };
      } else if (!this.path && !this.camera) this.camera = camera;
      // The example has its own library port IDs, even when the previous
      // diagram used the same libraries. Do not sync against that diagram.
      this.replaceWithHistory(example);
      return true;
    };
    if (this.path && meshes.length) return this.resolveReference(this.fetchExampleMeshes(this.path, name), insert);
    insert({});
    // An unsaved example has no local name conflicts. Prepare the bundled
    // files without making insertion or the next edit wait for the server.
    if (meshes.length) void this.fetchExampleMeshes('', name).catch(() => {});
    return true;
  }

  select(id: string) {
    if (id ? this.selected.size === 1 && this.selected.has(id) : !this.selected.size) return;
    this.selected = new Set(id ? [id] : []);
    this.onChange();
  }

  toggleBlock(id: string) {
    const ids = new Set(this.selectedBlocks.map(b => b.id));
    if (!ids.delete(id)) ids.add(id);
    this.selectBlocks(ids);
  }

  selectBlocks(ids: ReadonlySet<string>) {
    this.selected = ids;
    this.onChange();
  }

  private replace(root: RootDiagram, refreshFields = true) {
    // An example preset follows insertion and undo/redo until the project
    // has a saved view. Never restore an old preset over that view.
    if (root.waveforms && this.path && this.waveforms) {
      const { waveforms, ...diagram } = root;
      this.root = diagram;
    } else this.root = root;
    // An undo can remove the subsystem that was open.
    const trail = this.trail;
    this.trail = [];
    for (const { id } of trail) {
      const block = this.diagram.blocks.find(b => b.id === id);
      if (!block?.diagram) break;
      this.trail.push(block);
    }
    if (this.selected.size && !this.wire) {
      this.selected = new Set(this.selectedBlocks.map(b => b.id));
    }
    this.onChange(refreshFields);
  }

  private commitRoot(root: RootDiagram, refreshFields = true) {
    const synced = syncLibraries(this.root, root);
    if (!synced) {
      toast(t('editor.subsystem.invalid'), true);
      this.onChange();
      return;
    }
    this.replaceWithHistory(synced, refreshFields);
  }

  private replaceWithHistory(root: RootDiagram, refreshFields = true) {
    this.past.push(this.root);
    if (this.past.length > 100) this.past.shift();
    this.future = [];
    this.replace(root, refreshFields);
  }

  private withLevel(diagram: Diagram, trail = this.trail): RootDiagram {
    // Copy only the edited branch. Each history entry is a complete project.
    for (let i = trail.length - 1; i >= 0; i--) {
      const parent = trail[i - 1]?.diagram ?? this.root;
      const subsystem = { ...trail[i], diagram };
      const exposed = new Set(pins(subsystem));
      const valid = (t: Terminal) => t.block !== subsystem.id || exposed.has(t.pin);
      diagram = {
        ...parent, blocks: parent.blocks.map(b => b.id === subsystem.id ? subsystem : b),
        connections: parent.connections.filter(w => valid(w.from) && valid(w.to)),
      };
    }
    return { ...this.root, blocks: diagram.blocks, connections: diagram.connections };
  }

  private commit(diagram: Diagram, refreshFields = true) {
    this.commitRoot(this.withLevel(diagram), refreshFields);
  }

  history(undo: boolean) {
    const next = (undo ? this.past : this.future).pop();
    if (!next) return;
    (undo ? this.future : this.past).push(this.root);
    this.replace(next);
  }

  previewUpdate(block: Block): Diagram {
    const blocks = this.diagram.blocks.map(b => b.id === block.id ? block : b);
    return { ...this.diagram, blocks };
  }

  update(block: Block, refreshFields = true) {
    this.commit(this.previewUpdate(block), refreshFields);
  }

  flipSelected() {
    if (!this.selected.size || this.wire) return;
    const blocks = this.diagram.blocks.map(b => {
      if (!this.selected.has(b.id)) return b;
      const next = { ...b };
      if (b.flipped) delete next.flipped;
      else next.flipped = true;
      return next;
    });
    this.commit({ ...this.diagram, blocks });
  }

  toggleComment() {
    if (!this.selected.size || this.wire) return;
    // A mixed selection is commented together; the next toggle enables all.
    const commented = !this.selectionCommented;
    const blocks = this.diagram.blocks.map(b => this.selected.has(b.id) ? { ...b, commented } : b);
    this.commit({ ...this.diagram, blocks });
  }

  portConnected(id: string) {
    const parent = this.trail.at(-1);
    return this.diagram.connections.some(w => w.from.block === id || w.to.block === id)
      || !!parent && this.parent.connections.some(w =>
        [w.from, w.to].some(pin => pin.block === parent.id && pin.pin === id));
  }

  setPortDomain(value: string) {
    const port = this.block;
    if (port?.type !== 'Port' || (port.domain && this.portConnected(port.id))) return;
    const domain = Object.hasOwn(domainCategories, value) ? value as Domain : undefined;
    if (!port.domain && domain) {
      this.commitRoot(bindPorts(this.root, { block: port.id, pin: 'p' }, domain));
      return;
    }
    const next = { ...port };
    if (domain) next.domain = domain;
    else delete next.domain;
    this.update(next);
  }

  replaceSelection(subsystem: Block, connections: Wire[], retained: Block[]) {
    const blocks = this.diagram.blocks.filter(b => !this.selected.has(b.id));
    this.selected = new Set([subsystem.id]);
    this.commit({ ...this.diagram, blocks: [...blocks, ...retained, subsystem], connections });
  }

  // Drag previews and committed moves use the same translation from the saved positions.
  previewMove(delta: Point): Diagram {
    if ((!delta.x && !delta.y) || !this.selected.size || this.wire) return this.diagram;
    const translate = translation(delta);
    const blocks = this.diagram.blocks.map(b => this.selected.has(b.id) ? translate(b) : b);
    const connections = this.diagram.connections.map(w =>
      w.points?.length && this.selected.has(w.from.block) && this.selected.has(w.to.block)
        ? { ...w, points: w.points.map(translate) } : w);
    return { ...this.diagram, blocks, connections };
  }

  moveSelected(delta: Point) {
    const next = this.previewMove(delta);
    if (next !== this.diagram) this.commit(next);
  }

  commitWires(connections: Wire[], bindings: { port: Terminal; domain: Domain }[] = []) {
    let root = this.withLevel({ ...this.diagram, connections });
    for (const { port, domain } of bindings) {
      // A previous pair may already have bound this Port through another level.
      const level = this.trail.reduce<Diagram>((parent, b) =>
        parent.blocks.find(child => child.id === b.id)!.diagram!, root);
      const current = pinDomain(level.blocks.find(b => b.id === port.block)!, port.pin);
      if (current && current !== domain) {
        toast(t('editor.wire.incompatible', { from: t('editor.domain.' + current), to: t('editor.domain.' + domain) }), true);
        return;
      }
      if (!current) root = bindPorts(root, port, domain);
    }
    this.commitRoot(root);
  }

  updateSettings(change: Partial<Settings>) {
    const settings = { ...this.settings, ...change };
    if (settings.controller_time_step === undefined) delete settings.controller_time_step;
    if (settings.domain_time_steps === undefined) delete settings.domain_time_steps;
    this.commitRoot({ ...this.root, settings }, false);
  }

  setIsothermalLiquid(id: string) {
    if (id === this.isothermalLiquid.id) return;
    const settings = { ...this.settings, isothermal_liquid: { fluid: id } };
    this.commitRoot({ ...this.root, settings });
  }

  setGas(gas: GasMixture) {
    if (JSON.stringify(gas) === JSON.stringify(this.gas)) return;
    this.commitRoot({ ...this.root, settings: { ...this.settings, gas } });
  }

  setThermalLiquid(id: string) {
    const fluid = liquids.get(id)!;
    if (fluid === this.thermalLiquid) return;
    if (id !== 'ConstantWater') {
      for (const { block, path, qualifiedName } of walk(this.root)) {
        if (block.type !== 'TLPipe' || block.commented || path.some(b => b.commented)) continue;
        if (block.controller?.read?.includes('viscosity') || block.controller?.write?.includes('viscosity')) {
          toast(t('editor.invalid.pipeViscosity', { name: qualifiedName }), true);
          this.onChange();
          return;
        }
      }
    }
    const settings = { ...this.settings, thermal_liquid_fluid: id };
    delete settings.thermal_liquid_concentration;
    delete settings.thermal_liquid_basis;
    if (fluid.defaultFraction !== undefined) settings.thermal_liquid_concentration = fluid.defaultFraction;
    if (fluid.volume) settings.thermal_liquid_basis = 'mass';
    this.commitRoot({ ...this.root, settings });
  }

  setTwoPhaseFluid(id: string) {
    const from = this.twoPhaseFluid;
    const to = fluids.get(id)!;
    if (from === to) return;
    // A fluid change and its defaults are one project-wide edit. Never silently
    // clamp a custom pressure, including in nested subsystems and libraries.
    for (const { block, path, qualifiedName } of walk(this.root)) {
      if (block.type !== 'TPReservoir' || block.commented || path.some(b => b.commented)) continue;
      const { pressure } = scalarParameters(block.parameters);
      if (pressure !== from.pressure && (pressure < to.minPressure || pressure > to.maxPressure)) {
        toast(t('editor.invalid.twoPhaseChange', {
          name: qualifiedName, pressure, min: to.minPressure, max: to.maxPressure,
        }), true);
        this.onChange();
        return;
      }
    }
    const blocks = this.root.blocks.map(block => changeFluid(block, from, to));
    this.commitRoot({ ...this.root, blocks, settings: { ...this.settings, two_phase_fluid: id } });
  }

  createBlock(type: Kind, position: Point): Block | undefined {
    if (this.closed || (type === 'Port' && !this.trail.length)) return;
    const component = catalog.get(type)!;
    const names = this.names;
    const block = {
      ...position, type, id: uniqueId(), name: nextName(component.prefix, names), rotation: 0,
      parameters: Object.fromEntries(component.parameters.map(p => [p.name, p.default])),
      ...(type === 'Subsystem' ? { diagram: emptyLevel() } : {}),
    };
    return this.twoPhaseFluid.id === 'Water' ? block : changeFluid(block, fluids.get('Water')!, this.twoPhaseFluid);
  }

  previewDrop(block: Block, connections = this.diagram.connections): Diagram {
    const blocks = this.diagram.blocks.some(b => b.id === block.id)
      ? this.previewUpdate(block).blocks : [...this.diagram.blocks, block];
    return { ...this.diagram, blocks, connections };
  }

  // The move (or library placement) and any wire splits share one history entry.
  dropBlock(block: Block, connections?: Wire[]) {
    this.selected = new Set([block.id]);
    this.commit(this.previewDrop(block, connections));
  }

  copy(): Diagram {
    const connections = this.diagram.connections.filter(w =>
      this.selected.has(w.from.block) && this.selected.has(w.to.block));
    return { version: 1, blocks: this.selectedBlocks, connections };
  }

  paste(source: Diagram, delta: Point, keepNames: boolean) {
    if (this.closed || !source.blocks.length || (!this.trail.length && source.blocks.some(b => b.type === 'Port'))) return;
    const translate = translation(delta);
    const copy = copyDiagram(source);
    if (!refreshReferences(copy, this.root)) {
      toast(t('editor.subsystem.ports'), true);
      return;
    }
    // Reserve non-conflicting names before numbering any collisions in a cut group.
    const existing = this.names;
    const names = keepNames ? new Set([...existing, ...copy.blocks.map(b => b.name)]) : existing;
    const blocks = copy.blocks.map(b => ({
      ...translate(b), name: keepNames && !existing.has(b.name) ? b.name : nextName(b.name, names),
    }));
    const connections = copy.connections.map(w => ({ ...w, points: w.points?.map(translate) }));
    this.selected = new Set(blocks.map(b => b.id));
    this.commit({
      ...this.diagram,
      blocks: [...this.diagram.blocks, ...blocks],
      connections: [...this.diagram.connections, ...connections],
    });
  }

  connect(from: Terminal, to: Terminal, points: Point[], parent?: Wire) {
    if (!parent && same(from, to)) return;
    const resolve = (t: Terminal) => pinDomain(this.diagram.blocks.find(b => b.id === t.block)!, t.pin);
    const a = resolve(from), b = resolve(to);
    const domain = a ?? b;
    if (a && b && a !== b) {
      toast(t('editor.wire.incompatible', { from: t('editor.domain.' + a), to: t('editor.domain.' + b) }), true);
      return;
    }
    const wires = this.diagram.connections;
    const duplicate = parent
      ? same(from, to) || connectedTerminals(wires, from).some(pin => same(pin, to))
      : wires.some(w => (same(w.from, from) && same(w.to, to)) || (same(w.to, from) && same(w.from, to)));
    if (duplicate) {
      toast(t('editor.wire.duplicate'), true);
      return;
    }
    const wire = { id: uniqueId(), from, to, points };
    this.selected = new Set([wire.id]);
    // Anchor the shared bend and add the branch in a single undoable edit.
    const connections = parent ? wires.map(w => w.id === parent.id ? parent : w) : wires;
    const root = this.withLevel({ ...this.diagram, connections: [...connections, wire] });
    this.commitRoot(domain && (!a || !b) ? bindPorts(root, a ? to : from, domain) : root);
  }

  remove() {
    const ids = this.selected;
    if (!ids.size) return;
    this.commit({
      ...this.diagram,
      blocks: this.diagram.blocks.filter(b => !ids.has(b.id)),
      connections: this.diagram.connections.filter(w =>
        !ids.has(w.id) && !ids.has(w.from.block) && !ids.has(w.to.block)),
    });
  }
}

export const model = new Model();
