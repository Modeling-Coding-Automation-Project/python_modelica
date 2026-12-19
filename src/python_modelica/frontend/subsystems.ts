import { terminalKey } from './connectivity.js';
import { subsystemLayout, terminal, terminalDirection } from './drawing.js';
import { Block, model, nextName, pinDomain, pins, Terminal, uniqueId, Wire } from './model.js';

export function groupSelection() {
  const selected = model.selectedBlocks;
  if (selected.length < 2) return;
  const childNames = new Set(selected.map(b => b.name));
  const id = uniqueId();
  const internal: Wire[] = [], external: Wire[] = [];
  const connected = new Set<string>(), crossing = new Set<string>();
  for (const wire of model.diagram.connections) {
    const a = model.selected.has(wire.from.block), b = model.selected.has(wire.to.block);
    if (a && b) {
      internal.push(wire);
      connected.add(terminalKey(wire.from));
      connected.add(terminalKey(wire.to));
    } else {
      external.push(wire);
      if (a || b) crossing.add(terminalKey(a ? wire.from : wire.to));
    }
  }

  const left = Math.min(...selected.map(b => b.x)), right = Math.max(...selected.map(b => b.x));
  const bottom = Math.min(...selected.map(b => b.y)), top = Math.max(...selected.map(b => b.y));
  const x = (left + right) / 2, y = (bottom + top) / 2;
  // Keep new Ports outside nested subsystems even after manual resizing.
  const halfWidth = (b: Block) => b.diagram ? subsystemLayout(b).width / 2 + 20 : 60;
  const portLeft = Math.min(...selected.map(b => b.x - halfWidth(b))) - 160;
  const portRight = Math.max(...selected.map(b => b.x + halfWidth(b))) + 160;
  const occupied: number[][] = [[], []];
  const children: Block[] = [], ports: Block[] = [];
  const exposed = new Map<string, string>();
  const bridges: Wire[] = [];
  const retained: Block[] = [];
  const mirrors = new Map<string, string>();

  for (const block of selected) {
    if (block.type === 'Port') {
      // A selected interface already exposes its pin. Retain the original
      // interface one level up so even Ctrl+A never disconnects its parent.
      retained.push(block);
      const mirror = { ...block, id: uniqueId() };
      mirrors.set(block.id, mirror.id);
      bridges.push({ id: uniqueId(), from: { block: block.id, pin: 'p' }, to: { block: id, pin: mirror.id } });
      children.push(mirror);
      continue;
    }
    for (const pin of pins(block)) {
      const from = { block: block.id, pin };
      const k = terminalKey(from);
      if (connected.has(k) && !crossing.has(k)) continue;
      const at = terminal(block, pin);
      const direction = terminalDirection(block, pin);
      const onLeft = direction.x < 0 || (!direction.x && at.x < x);
      const rows = occupied[onLeft ? 0 : 1];
      let row = at.y + direction.y * 80;
      const step = row > y ? 100 : -100;
      while (rows.some(other => Math.abs(row - other) < 100)) row += step;
      rows.push(row);
      const port: Block = {
        id: uniqueId(), type: 'Port', name: nextName('Port', childNames), parameters: {}, domain: pinDomain(block, pin),
        x: onLeft ? portLeft : portRight, y: row, rotation: onLeft ? 180 : 0,
      };
      ports.push(port);
      exposed.set(k, port.id);
      internal.push({ id: uniqueId(), from, to: { block: port.id, pin: 'p' } });
    }
    children.push(block);
  }
  const inner = (t: Terminal) => mirrors.has(t.block) ? { ...t, block: mirrors.get(t.block)! } : t;
  const outer = (t: Terminal) => {
    const pin = exposed.get(terminalKey(t));
    return pin ? { block: id, pin } : t;
  };
  const subsystem: Block = {
    id, type: 'Subsystem', name: nextName('Subsystem', model.names), parameters: {}, x, y, rotation: 0,
    diagram: { version: 1, blocks: [...children, ...ports],
      connections: internal.map(w => ({ ...w, from: inner(w.from), to: inner(w.to) })) },
  };
  const connections = external.map(w => {
    const from = outer(w.from), to = outer(w.to);
    if (from === w.from && to === w.to) return w;
    const wire: Wire = { id: w.id, from, to };
    if (w.points?.length) {
      // Keep the external bends, moving the old lead just clear of the box.
      // If the new pin faces away from the other end, route around it afresh.
      const [port, target] = from.block === id ? [from, to] : [to, from];
      const at = terminal(subsystem, port.pin);
      const side = Math.sign(at.x - x);
      const other = terminal(model.diagram.blocks.find(b => b.id === target.block)!, target.pin);
      if (side * (other.x - at.x) > 30) {
        wire.points = w.points.map(p => side * (p.x - at.x) >= 30 ? p : { x: at.x + side * 30, y: p.y });
      }
    }
    return wire;
  });
  model.replaceSelection(subsystem, [...connections, ...bridges], retained);
}
