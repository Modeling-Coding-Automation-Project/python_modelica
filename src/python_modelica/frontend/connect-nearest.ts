import { terminalKey } from './connectivity.js';
import { subsystemLayout, terminal, terminalDirection } from './drawing.js';
import { t } from './i18n.js';
import { Domain, model, pinDomain, pins, Point, Terminal, uniqueId } from './model.js';
import { toast } from './ui.js';

interface Port extends Point { ref: Terminal; domain?: Domain; vertical: boolean }
interface Group { inputs: Port[]; outputs: Port[] }
interface Pair { from: Port; to: Port }
interface Assignment { pairs: Pair[]; score: number }

function freePorts() {
  const occupied = new Set<string>();
  for (const { from, to } of model.diagram.connections) {
    occupied.add(terminalKey(from));
    occupied.add(terminalKey(to));
  }
  const active = model.diagram.blocks.filter(b => !b.commented);
  const selected = active.filter(b => model.selected.has(b.id));
  const groups = new Map<Domain | undefined, Group>();
  for (const block of selected.length > 1 ? selected : active) {
    const exposed = block.diagram && subsystemLayout(block).ports;
    for (const pin of pins(block)) {
      const ref = { block: block.id, pin };
      const port = exposed?.get(pin)?.port;
      if (occupied.has(terminalKey(ref)) || port?.commented) continue;
      const domain = port ? port.domain : pinDomain(block, pin);
      if (!groups.has(domain)) groups.set(domain, { inputs: [], outputs: [] });
      const { inputs, outputs } = groups.get(domain)!;
      // Physical pins have no signal direction. Use the displayed lead after
      // rotation and reflection, without changing the sign of any variable.
      const dir = terminalDirection(block, pin);
      const side = dir.x < 0 || dir.y > 0 ? inputs : outputs;
      side.push({ ref, domain, vertical: !!dir.y, ...terminal(block, pin) });
    }
  }
  const domains = [...groups.values()];
  // A fresh subsystem Port can take its domain from either side. Consider
  // such candidates together so a Port cannot be claimed by two domains.
  return groups.has(undefined) ? [{
    inputs: domains.flatMap(g => g.inputs), outputs: domains.flatMap(g => g.outputs),
  }] : domains;
}

// A circuit can run across the top and return along the bottom, e.g. a
// vertical supply and load. Also try reversing the roles of vertical leads
// on the left, keeping only the better assignment for the whole group.
function layouts(group: Group) {
  const all = [...group.inputs, ...group.outputs];
  const left = all.reduce((x, p) => Math.min(x, p.x), Infinity);
  const right = all.reduce((x, p) => Math.max(x, p.x), -Infinity);
  const reverse = (p: Port) => p.vertical && p.x < (left + right) / 2;
  if (!all.some(reverse)) return [group];
  const inputs: Port[] = [], outputs: Port[] = [];
  for (const p of group.inputs) (reverse(p) ? outputs : inputs).push(p);
  for (const p of group.outputs) (reverse(p) ? inputs : outputs).push(p);
  return [group, { inputs, outputs }];
}

// Rectangular Hungarian algorithm. Each row augments the assignment by one
// column, possibly rerouting several earlier rows. Index 0 starts the path.
function assign(cost: Float64Array[], deadline: number) {
  const n = cost.length, m = cost[0].length;
  const rowPrice = new Float64Array(n + 1), colPrice = new Float64Array(m + 1);
  const owner = new Int32Array(m + 1), previous = new Int32Array(m + 1);
  const slack = new Float64Array(m + 1), visited = new Uint8Array(m + 1);
  for (let row = 1; row <= n; row++) {
    if (performance.now() >= deadline) return null;
    owner[0] = row;
    slack.fill(Infinity);
    visited.fill(0);
    let col = 0;
    do {
      visited[col] = 1;
      const i = owner[col];
      let delta = Infinity, next = 0;
      for (let j = 1; j <= m; j++) {
        if (visited[j]) continue;
        const reduced = cost[i - 1][j - 1] - rowPrice[i] - colPrice[j];
        if (reduced < slack[j]) {
          slack[j] = reduced;
          previous[j] = col;
        }
        if (slack[j] < delta) {
          delta = slack[j];
          next = j;
        }
      }
      for (let j = 0; j <= m; j++) {
        if (visited[j]) {
          rowPrice[owner[j]] += delta;
          colPrice[j] -= delta;
        } else slack[j] -= delta;
      }
      col = next;
    } while (owner[col]);
    do {
      owner[col] = owner[previous[col]];
      col = previous[col];
    } while (col);
  }
  return owner;
}

function match({ inputs, outputs }: Group, deadline: number): Assignment | null {
  const pairs: Pair[] = [];
  let score = 0;
  if (!inputs.length || !outputs.length) return { pairs, score };
  const rowsAreInputs = inputs.length <= outputs.length;
  const [rows, cols] = rowsAreInputs ? [inputs, outputs] : [outputs, inputs];
  // connect_nearest_ports_tshintaiCustomTab.m uses screen Y (down).
  // Our drawing Y points up, so the bottom row has the smallest Y.
  const bottom = (ports: Port[]) => ports.reduce((low, p) => Math.min(low, p.y), Infinity);
  const bottomIn = bottom(inputs), bottomOut = bottom(outputs);
  let largest = 0;
  const cost = rows.map(row => Float64Array.from(cols, col => {
    const input = rowsAreInputs ? row : col, output = rowsAreInputs ? col : row;
    if (input.ref.block === output.ref.block ||
        (input.domain && output.domain && input.domain !== output.domain)) return Infinity;
    const dx = input.x - output.x;
    const backwards = dx < 0 && input.y !== bottomIn && output.y !== bottomOut;
    const distance = Math.abs(dx) + 100 * Math.abs(input.y - output.y);
    const weight = distance + (backwards ? 100 * Math.abs(dx) : 0);
    largest = Math.max(largest, weight);
    return weight;
  }));
  // A forbidden edge costs more than all valid edges combined. Discard it
  // afterwards, maximizing pair count without ever shorting a component.
  const forbidden = (largest + 1) * (rows.length + 1);
  if (!Number.isFinite(forbidden)) return null;
  for (const row of cost) {
    for (let j = 0; j < row.length; j++) if (row[j] === Infinity) row[j] = forbidden;
  }
  const owner = assign(cost, deadline);
  if (!owner) return null;
  for (let j = 1; j < owner.length; j++) {
    const i = owner[j] - 1;
    if (i < 0 || cost[i][j - 1] === forbidden) continue;
    const a = rows[i], b = cols[j - 1];
    score += cost[i][j - 1];
    pairs.push(rowsAreInputs ? { from: b, to: a } : { from: a, to: b });
  }
  return { pairs, score };
}

export function connectNearest() {
  const deadline = performance.now() + 750;
  const groups = freePorts().map(layouts);
  // Bound the O(min(n,m)^2 * max(n,m)) search before allocating matrices.
  // Keep a wall-clock guard for slower hosts. Never commit a partial result.
  const work = groups.flat().reduce((sum, { inputs, outputs }) =>
    sum + inputs.length * outputs.length * Math.min(inputs.length, outputs.length), 0);
  if (work > 40_000_000) return toast(t('editor.wire.tooMany'), true);
  const wires = [...model.diagram.connections];
  const bindings: { port: Terminal; domain: Domain }[] = [];
  for (const alternatives of groups) {
    let best: Assignment = { pairs: [], score: 0 };
    for (const group of alternatives) {
      const result = match(group, deadline);
      if (!result) return toast(t('editor.wire.tooMany'), true);
      if (result.pairs.length > best.pairs.length ||
          (result.pairs.length === best.pairs.length && result.score < best.score)) best = result;
    }
    for (const { from, to } of best.pairs) {
      const domain = from.domain ?? to.domain;
      if (domain && (!from.domain || !to.domain)) bindings.push({ port: from.domain ? to.ref : from.ref, domain });
      wires.push({ id: uniqueId(), from: from.ref, to: to.ref });
    }
  }
  if (wires.length === model.diagram.connections.length) return toast(t('editor.wire.noPairs'));
  model.commitWires(wires, bindings);
}
