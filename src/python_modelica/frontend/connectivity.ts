import type { Terminal, Wire } from './model.js';

const key = (t: Terminal) => `${t.block}.${t.pin}`;

// Follow wires in either direction, without crossing between pins of a component.
export function connectedTerminals(wires: Wire[], start: Terminal): Terminal[] {
  const neighbors = new Map<string, Terminal[]>();
  function link(a: Terminal, b: Terminal) {
    const id = key(a);
    if (!neighbors.has(id)) neighbors.set(id, []);
    neighbors.get(id)!.push(b);
  }
  for (const { from, to } of wires) {
    link(from, to);
    link(to, from);
  }

  const seen = new Set([key(start)]);
  const queue = [start];
  for (const pin of queue) {
    for (const next of neighbors.get(key(pin)) ?? []) {
      if (seen.has(key(next))) continue;
      seen.add(key(next));
      queue.push(next);
    }
  }
  return queue.slice(1);
}
