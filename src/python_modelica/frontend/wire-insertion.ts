import { commentedWire, terminalKey } from './connectivity.js';
import { subsystemLayout, terminal, terminalDirection, wireRoutes } from './drawing.js';
import { Block, Diagram, Domain, pinDomain, pins, Point, Terminal, uniqueId, Wire } from './model.js';

interface Pin {
  ref: Terminal;
  domain: Domain;
  at: Point;
  direction: Point;
}

export interface BlockDrop {
  block: Block;
  connections: Wire[];
  insertionPins?: [string, string];
}

function freePins(diagram: Diagram, block: Block) {
  const used = new Set<string>();
  for (const wire of diagram.connections) {
    for (const end of [wire.from, wire.to]) if (end.block === block.id) used.add(end.pin);
  }
  const exposed = block.diagram && subsystemLayout(block).ports;
  const free: Pin[] = [];
  for (const pin of pins(block)) {
    const port = exposed?.get(pin)?.port;
    if (used.has(pin) || port?.commented) continue;
    const domain = port ? port.domain : pinDomain(block, pin);
    if (!domain) continue;
    free.push({ ref: { block: block.id, pin }, domain, at: terminal(block, pin), direction: terminalDirection(block, pin) });
  }
  return free;
}

interface Hit {
  wire: Wire;
  position: number;
  first: Terminal;
  last: Terminal;
  before: Point[];
  after: Point[];
}

// A straight run may include intermediate waypoints without turning.
// Keep bends and taps on their original side, including automatically
// routed bends which were never stored in the source wire's points.
function hitsOnPath(wire: Wire, path: Point[], low: Pin, high: Pin, tolerance: number, hits: Hit[]) {
  const along = low.direction.x ? 'x' : 'y';
  const across = along === 'x' ? 'y' : 'x';
  for (let i = 0; i + 1 < path.length; i++) {
    const start = i, position = path[i][across];
    if (Math.abs(position - low.at[across]) > tolerance) continue;
    while (path[i + 1]?.[across] === position) i++;
    if (i === start) continue;
    const a = path[start][along], b = path[i][along];
    if (Math.max(a, b) <= low.at[along] || Math.min(a, b) >= high.at[along]) continue;
    // A bend or a branch inside the component would lose its connection.
    if (Math.min(a, b) > low.at[along] || Math.max(a, b) < high.at[along]) return false;
    const first = a < b ? low : high, last = a < b ? high : low;
    const sign = Math.sign(b - a);
    let left = start, right = i;
    while (left + 1 < i && sign * (path[left + 1][along] - first.at[along]) <= 0) left++;
    while (right - 1 > start && sign * (path[right - 1][along] - last.at[along]) >= 0) right--;
    hits.push({ wire, position, first: first.ref, last: last.ref,
      before: path.slice(1, left + 1), after: path.slice(right, -1) });
  }
  return true;
}

// A shared trunk is stored once per branch. Cut every copy and keep only
// one lead to their common terminal. Independent overlapping nets are ambiguous.
function splitWires(diagram: Diagram, hits: Hit[]) {
  const cuts = new Map<Wire, Wire[]>();
  const leads = new Map<string, number>();
  for (const { wire, position, first, last, before, after } of hits) {
    if (position !== hits[0].position || cuts.has(wire)) return;
    const parts: Wire[] = [];
    function add(end: Terminal, pin: Terminal, points: Point[], reverse: boolean) {
      const key = terminalKey(end) + ':' + pin.pin;
      const count = leads.get(key) ?? 0;
      leads.set(key, count + 1);
      if (count) return;
      const id = parts.length ? uniqueId() : wire.id;
      parts.push({ id, from: reverse ? pin : end, to: reverse ? end : pin, points });
    }
    add(wire.from, first, before, false);
    add(wire.to, last, after, true);
    cuts.set(wire, parts);
  }
  if (![...leads.values()].includes(hits.length)) return;
  return diagram.connections.flatMap(wire => cuts.get(wire) ?? wire);
}

// Work on the original diagram. Adding a block can itself change the
// automatic route of a wire leading to a subsystem Port.
export function wireInsertion(diagram: Diagram, block: Block, tolerance: number): BlockDrop | undefined {
  if (block.commented || !diagram.connections.length) return;
  const free = freePins(diagram, block);
  if (free.length < 2) return;
  const { blocks, route } = wireRoutes(diagram);
  let insertion: BlockDrop | undefined;
  for (const low of free) {
    const along = low.direction.x ? 'x' : 'y';
    const across = along === 'x' ? 'y' : 'x';
    if (low.direction[along] !== -1) continue;
    const high = free.find(p => p.domain === low.domain && p.direction[along] === 1 && p.at[across] === low.at[across]);
    if (!high) continue;
    const hits: Hit[] = [];
    for (const wire of diagram.connections) {
      if (wire.from.block === block.id || wire.to.block === block.id || commentedWire(wire, blocks)) continue;
      if (pinDomain(blocks.get(wire.from.block)!, wire.from.pin) !== low.domain) continue;
      if (!hitsOnPath(wire, route(wire), low, high, tolerance, hits)) return;
    }
    if (!hits.length) continue;
    // Don't guess between different pairs on a multi-domain block.
    if (insertion) return;
    const connections = splitWires(diagram, hits);
    if (!connections) return;
    const offset = hits[0].position - low.at[across];
    insertion = {
      block: { ...block, [across]: block[across] + offset }, connections,
      insertionPins: [low.ref.pin, high.ref.pin],
    };
  }
  return insertion;
}
