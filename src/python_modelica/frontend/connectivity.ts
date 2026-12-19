import type { Block, Diagram, Domain, RootDiagram, Terminal, Wire } from './model.js';

export const terminalKey = (t: Terminal) => JSON.stringify([t.block, t.pin]);

// The wire stays editable even when the simulation omits one of its endpoints.
export function commentedWire(wire: Wire, blocks: Map<string, Block>) {
  function inactive(t: Terminal) {
    const b = blocks.get(t.block)!;
    return b.commented || b.diagram?.blocks.some(port => port.id === t.pin && port.commented);
  }
  return inactive(wire.from) || inactive(wire.to);
}

export function activeConnections(diagram: Diagram) {
  const blocks = new Map(diagram.blocks.map(b => [b.id, b]));
  return diagram.connections.filter(w => !commentedWire(w, blocks));
}

// Follow wires in either direction, without crossing between pins of a component.
export function connectedTerminals(wires: Pick<Wire, 'from' | 'to'>[], start: Terminal): Terminal[] {
  const neighbors = new Map<string, Terminal[]>();
  function link(a: Terminal, b: Terminal) {
    const id = terminalKey(a);
    if (!neighbors.has(id)) neighbors.set(id, []);
    neighbors.get(id)!.push(b);
  }
  for (const { from, to } of wires) {
    link(from, to);
    link(to, from);
  }

  const seen = new Set([terminalKey(start)]);
  const queue = [start];
  for (const pin of queue) {
    for (const next of neighbors.get(terminalKey(pin)) ?? []) {
      if (seen.has(terminalKey(next))) continue;
      seen.add(terminalKey(next));
      queue.push(next);
    }
  }
  return queue.slice(1);
}

// A subsystem pin and its internal Port belong to the same physical node.
export function hierarchyLinks(root: Diagram, mode: 'active' | 'unassigned' = 'active') {
  const links: Pick<Wire, 'from' | 'to'>[] = [];
  function collect(level: Diagram) {
    // Binding domains is an editing operation and must cover saved wires too.
    links.push(...(mode === 'active' ? activeConnections(level) : level.connections));
    for (const block of level.blocks) {
      if (!block.diagram || (mode === 'active' && block.commented)) continue;
      for (const port of block.diagram.blocks) {
        if (port.type === 'Port' && (mode === 'active' ? !port.commented : !port.domain)) {
          links.push({ from: { block: block.id, pin: port.id }, to: { block: port.id, pin: 'p' } });
        }
      }
      collect(block.diagram);
    }
  }
  collect(root);
  return links;
}

// A chain of unassigned Ports can cross multiple subsystem boundaries.
// Its first typed connection determines the domain of every Port in the chain.
export function bindPorts(root: RootDiagram, start: Terminal, domain: Domain): RootDiagram {
  const links = hierarchyLinks(root, 'unassigned');
  const ids = new Set([start, ...connectedTerminals(links, start)].map(t => t.block));
  function bind<T extends Diagram>(level: T): T {
    const blocks = level.blocks.map(b => {
      if (b.diagram) return { ...b, diagram: bind(b.diagram) };
      if (b.type === 'Port' && !b.domain && ids.has(b.id)) return { ...b, domain };
      return b;
    });
    return { ...level, blocks };
  }
  return bind(root);
}
