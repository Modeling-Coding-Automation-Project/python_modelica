import { connectedTerminals } from './connectivity.js';
import { t } from './i18n.js';
import { $, toast } from './ui.js';
import type { Kind } from './symbols.js';

export { labels, type Kind } from './symbols.js';

export type Tool = 'hand' | 'wire' | 'select';
export interface Point { x: number; y: number }
export interface Block extends Point {
  id: string;
  name: string;
  type: Kind;
  rotation: number;
  parameters: Record<string, number>;
  initial?: Record<string, number>;
  controller?: { read?: string[]; write?: string[] };
}
export interface Terminal { block: string; pin: 'p' | 'n' | 'heatPort' }
export type Domain = 'electrical' | 'thermal';
export interface Wire { id: string; from: Terminal; to: Terminal; points?: Point[] }
export interface Settings {
  time_step: number;
  end_time: number;
  solver: 'rk4' | 'euler';
  controller_time_step?: number;
}
export interface Diagram {
  version: 1;
  blocks: Block[];
  connections: Wire[];
  settings?: Settings;
  controller_code?: string;
}
export interface Component {
  type: Kind;
  prefix: string;
  modelicaClass: string;
  pins: Terminal['pin'][];
  pinDomains: Record<string, Domain>;
  initial: Record<string, number>;
  parameters: { name: string; unit: string; displayUnit: string; label: string; default: number;
    validation?: 'positive' | 'nonnegative' | 'delaySteps' | 'epsilon' | 'control' }[];
}
export const config: {
  catalog: Component[];
  keywords: string[];
  examples: Record<string, { domain: Domain; diagram: Diagram }>;
  maxBytes: number;
  settings: Settings;
  viewerPort: number;
  desktop: boolean;
} = JSON.parse($('#config').textContent!);
export const catalog = new Map(config.catalog.map(c => [c.type, c]));
export const emptyDiagram = (): Diagram => ({ version: 1, blocks: [], connections: [], settings: config.settings });
export const same = (a: Terminal, b: Terminal) => a.block === b.block && a.pin === b.pin;
export const domain = (type: Kind, pin: Terminal['pin']) => catalog.get(type)!.pinDomains[pin];

function uniqueId() {
  return Array.from(crypto.getRandomValues(new Uint32Array(3)), n => n.toString(16)).join('-');
}

function translation(delta: Point) {
  return <T extends Point>(p: T) => ({ ...p, x: p.x + delta.x, y: p.y + delta.y });
}

function nextName(source: string, names: Set<string>) {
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

class Model {
  diagram = emptyDiagram();
  // A selection contains either blocks or a single wire, never both.
  selected: ReadonlySet<string> = new Set();
  name = '';
  path: string | null = null;
  revision = '';
  closed = false;
  past: Diagram[] = [];
  future: Diagram[] = [];
  saved = JSON.stringify(this.diagram);
  onChange: (refreshFields?: boolean) => void = () => {};

  get title() { return this.name || (this.closed ? t('editor.closed') : t('editor.untitled')); }
  get dirty() { return this.saved !== JSON.stringify(this.diagram); }
  get selectedBlocks() { return this.diagram.blocks.filter(b => this.selected.has(b.id)); }
  get block() { return this.selected.size === 1 ? this.diagram.blocks.find(b => this.selected.has(b.id)) : undefined; }
  get wire() { return this.selected.size === 1 ? this.diagram.connections.find(w => this.selected.has(w.id)) : undefined; }
  get settings() { return this.diagram.settings ?? config.settings; }

  load(diagram: Diagram, name: string, path: string | null = null, revision = '') {
    this.path = path;
    this.name = name;
    this.revision = revision;
    this.diagram = { ...diagram, settings: diagram.settings ?? config.settings };
    this.selected = new Set();
    this.past = [];
    this.future = [];
    this.closed = !name;
    this.saved = JSON.stringify(this.diagram);
    this.onChange();
  }

  insertExample(diagram: Diagram) {
    this.closed = false;
    this.selected = new Set();
    this.commit(structuredClone(diagram));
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

  private replace(diagram: Diagram, refreshFields = true) {
    this.diagram = diagram;
    if (this.selected.size && !this.wire) {
      this.selected = new Set(this.selectedBlocks.map(b => b.id));
    }
    this.onChange(refreshFields);
  }

  private commit(diagram: Diagram, refreshFields = true) {
    this.past.push(this.diagram);
    if (this.past.length > 100) this.past.shift();
    this.future = [];
    this.replace(diagram, refreshFields);
  }

  history(undo: boolean) {
    const next = (undo ? this.past : this.future).pop();
    if (!next) return;
    (undo ? this.future : this.past).push(this.diagram);
    this.replace(next);
  }

  update(block: Block, refreshFields = true) {
    const blocks = this.diagram.blocks.map(b => b.id === block.id ? block : b);
    this.commit({ ...this.diagram, blocks }, refreshFields);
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

  updateSettings(change: Partial<Settings>) {
    const settings = { ...this.settings, ...change };
    if (settings.controller_time_step === undefined) delete settings.controller_time_step;
    this.commit({ ...this.diagram, settings }, false);
  }

  add(type: Kind, position: Point) {
    if (this.closed) return;
    const component = catalog.get(type)!;
    const names = new Set(this.diagram.blocks.map(b => b.name));
    const block = {
      ...position, type, id: uniqueId(), name: nextName(component.prefix, names), rotation: 0,
      parameters: Object.fromEntries(component.parameters.map(p => [p.name, p.default])),
    };
    this.selected = new Set([block.id]);
    this.commit({ ...this.diagram, blocks: [...this.diagram.blocks, block] });
  }

  copy(): Diagram {
    const connections = this.diagram.connections.filter(w =>
      this.selected.has(w.from.block) && this.selected.has(w.to.block));
    return { version: 1, blocks: this.selectedBlocks, connections };
  }

  paste(source: Diagram, delta: Point) {
    if (this.closed || !source.blocks.length) return;
    const translate = translation(delta);
    const names = new Set(this.diagram.blocks.map(b => b.name));
    const ids = new Map(source.blocks.map(b => [b.id, uniqueId()]));
    const blocks = structuredClone(source.blocks).map(b => ({
      ...translate(b), id: ids.get(b.id)!, name: nextName(b.name, names),
    }));
    const remap = (pin: Terminal) => ({ ...pin, block: ids.get(pin.block)! });
    const connections = source.connections.map(w => ({
      id: uniqueId(), from: remap(w.from), to: remap(w.to), points: w.points?.map(translate),
    }));
    this.selected = new Set(ids.values());
    this.commit({
      ...this.diagram,
      blocks: [...this.diagram.blocks, ...blocks],
      connections: [...this.diagram.connections, ...connections],
    });
  }

  connect(from: Terminal, to: Terminal, points: Point[], parent?: Wire) {
    if (!parent && same(from, to)) return;
    const pinDomain = (pin: Terminal) => domain(this.diagram.blocks.find(b => b.id === pin.block)!.type, pin.pin);
    if (pinDomain(from) !== pinDomain(to)) {
      toast(t('editor.wire.incompatible'), true);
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
    this.commit({ ...this.diagram, connections: [...connections, wire] });
  }

  remove() {
    if (this.selected.size !== 1) return;
    const [id] = this.selected;
    this.commit({
      ...this.diagram,
      blocks: this.diagram.blocks.filter(b => b.id !== id),
      connections: this.diagram.connections.filter(w =>
        w.id !== id && w.from.block !== id && w.to.block !== id),
    });
  }
}

export const model = new Model();
