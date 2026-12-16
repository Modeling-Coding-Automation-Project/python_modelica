import { t } from './i18n.js';
import { Block, catalog, Diagram, domain, Kind, labels, Point, Terminal, Wire } from './model.js';
import { shape, symbolRotation, symbolViewBox } from './symbols.js';
import { escape } from './ui.js';

const offset = (pin: Terminal['pin']) => pin === 'heatPort' ? { x: 0, y: 60 }
  : { x: pin === 'p' ? -60 : 60, y: 0 };

function socket(type: Kind, pin: Terminal['pin']) {
  const cls = `class="pin ${pin}" data-domain="${domain(type, pin)}"`;
  return domain(type, pin) === 'thermal' ? `<circle ${cls} r="5"/>`
    : `<rect ${cls} x="-4" y="-4" width="8" height="8"/>`;
}

export function preview(type: Kind, closed = false) {
  const pins = catalog.get(type)!.pins.map(pin => {
    const { x, y } = offset(pin);
    return `<g transform="translate(${x} ${-y})">${socket(type, pin)}</g>`;
  }).join('');
  return `<svg class="preview" data-domain="${domain(type, 'p')}" viewBox="${symbolViewBox(type)}" aria-hidden="true">
    <g transform="rotate(${-symbolRotation(type)})">${shape(type, false, closed, true)}${pins}</g></svg>`;
}

function valueLabel(b: Block) {
  if (b.type === 'Ground') return '0 V';
  if (b.type === 'ThermalReference') return '0 K';
  if (b.type === 'PerfectInsulator') return '0 W';
  if (b.type === 'IdealDiode') return labels.IdealDiode;
  if (b.type === 'RadiativeHeatTransfer') return 'ε = ' + b.parameters.epsilon;
  if (b.type === 'IdealClosingSwitch') return t(b.parameters.control === 1 ? 'editor.switch.closed' : 'editor.switch.open');
  const params = catalog.get(b.type)!.parameters;
  const { name, unit } = b.type === 'Diode' ? params[1] : params[0];
  // Prefix the gram, not the kilogram (0.0001 kg = 100 mg).
  const grams = unit === 'kg' && b.parameters[name] < 1;
  const value = b.parameters[name] * (grams ? 1000 : 1);
  let power = 0;
  if (Math.abs(value) <= (grams ? 1 : 0.01) && Math.abs(value) >= 1e-12) {
    power = Math.floor(Math.log10(Math.abs(value)) / 3) * 3;
  }
  const prefixes: Record<number, string> = { '-12': 'p', '-9': 'n', '-6': 'µ', '-3': 'm', 0: '' };
  const shown = +(value / 10 ** power).toPrecision(6);
  const amplitude = `${shown} ${prefixes[power]}${grams ? 'g' : unit}`;
  if (b.type === 'SineVoltage' || b.type === 'SineCurrent') return `${amplitude} · ${b.parameters.f} Hz`;
  return name === 'Vt' ? 'Vt = ' + amplitude : amplitude;
}

// Diagram coordinates follow Modelica (positive Y up, positive rotation counterclockwise).
export function terminal(b: Block, pin: Terminal['pin']): Point {
  const { x, y } = offset(pin);
  const index = symbolRotation(b.type, b.rotation) / 90;
  return { x: b.x + [x, -y, -x, y][index], y: b.y + [y, x, -y, -x][index] };
}

function pinShape(b: Block, pin: Terminal['pin']) {
  const { x, y } = offset(pin);
  const kind = domain(b.type, pin);
  return `<g data-pin="${pin}" data-domain="${kind}" transform="translate(${x} ${-y})">
    <title>${b.name}.${pin} · ${t('editor.domain.' + kind)}</title>
    <circle class="target" r="13"/>${socket(b.type, pin)}
  </g>`;
}

const portSpacing = 21;
const portGap = 24;

function labelPosition(b: Block, label: string, value: string) {
  const reference = b.type === 'Ground' || b.type === 'ThermalReference';
  if (b.type === 'ResistorWithHeatTransfer') {
    // Keep the captions opposite the thermal terminal at any rotation.
    if (b.rotation % 180 === 0) {
      const left = b.rotation === 0;
      return { anchor: left ? 'end' : 'start', dx: left ? -26 : 26, nameY: -4, valueY: 18 };
    }
    const nameY = b.rotation === 90 ? 35 : -48;
    return { anchor: 'middle', dx: 0, nameY, valueY: nameY + 21 };
  }
  if (b.rotation % 180 !== 0) {
    const left = reference ? b.rotation === 270 : b.type === 'ConstantVoltage' || b.type === 'SineVoltage';
    const gap = reference ? 8 : 43;
    return { anchor: left ? 'end' : 'start', dx: left ? -gap : gap, nameY: -4, valueY: 18 };
  }
  // Wide centred captions need a separate row beyond the outermost indicator.
  const rows = Math.ceil(Math.max(b.controller?.read?.length ?? 0, b.controller?.write?.length ?? 0) / 2);
  const extent = portGap + (rows - 1) * portSpacing + 9;
  const wide = rows && label.length > 5;
  if (reference) {
    const nameY = b.rotation === 0 ? (wide ? extent + 20 : 18) : (wide ? -extent - 9 : -31);
    return { anchor: 'middle', dx: 0, nameY, valueY: nameY + 22 };
  }
  const dy = ['Resistor', 'Inductor', 'Diode', 'IdealDiode'].includes(b.type) ? 31 : 40;
  return { anchor: 'middle', dx: 0, nameY: wide ? -extent - 9 : -dy,
    valueY: rows && value.length > 11 ? extent + 20 : dy + 9 };
}

function controllerPorts(b: Block, sideLabels: boolean) {
  const ports = b.controller;
  if (!ports) return '';
  // Leave the centre free for the electrical terminals and the component labels.
  const gap = sideLabels ? 35 : portGap;
  const edge = sideLabels && b.type !== 'Ground' && b.type !== 'ThermalReference' ? 23 : 48;
  return (['write', 'read'] as const).map(mode => {
    const keys = ports[mode] ?? [];
    const above = Math.ceil(keys.length / 2);
    return keys.map((key, i) => {
      const width = 22 + key.length * 7.5;
      const x = mode === 'read' ? edge : -edge - width;
      const y = i < above ? -gap - portSpacing * (above - i - 1) : gap + portSpacing * (i - above);
      return `<g class="controller-port ${mode}" data-signal="${key}" transform="translate(${x} ${y})">
        <title>${b.name}.${key} · ${t('editor.port.' + mode)}</title>
        <rect y="-9" width="${width}" height="18" rx="5"/>
        <text x="${(width - 9) / 2}" y="4" text-anchor="middle">${key}</text>
        <path d="M${width - 10} -4l6 4-6 4Z"/>
      </g>`;
    }).join('');
  }).join('');
}

function blockShape(b: Block, active: boolean, mini: boolean) {
  const angle = symbolRotation(b.type, b.rotation);
  const vertical = angle % 180 !== 0;
  const [x, y, width, height] = b.type === 'ResistorWithHeatTransfer' ? [-76, -76, 152, 152]
    : vertical ? [-44, -76, 88, 152] : [-76, -56, 152, 112];
  const name = escape(b.name);
  const label = name.length > 17 ? name.slice(0, 15) + '…' : name;
  const value = valueLabel(b);
  const { anchor, dx, nameY, valueY } = labelPosition(b, label, value);
  return `<g transform="translate(${b.x} ${-b.y})" class="block" data-id="${escape(b.id)}" data-domain="${domain(b.type, 'p')}">
    <title>${name} · ${labels[b.type]}</title>
    ${mini ? '' : `<rect class="body${active ? ' selected' : ''}" x="${x}" y="${y}" width="${width}" height="${height}" rx="6"/>
      <text text-anchor="${anchor}" x="${dx}" y="${nameY}" class="block-name">${label}</text>`}
    ${!mini || b.type === 'Ground' ? `<text text-anchor="${anchor}" class="block-value"
      transform="translate(${dx} ${valueY}) scale(${mini ? 2.5 : 1})">${value}</text>` : ''}
    <g transform="rotate(${-angle})">
      ${shape(b.type, vertical, b.parameters.control === 1)}
      ${mini ? '' : catalog.get(b.type)!.pins.map(pin => pinShape(b, pin)).join('')}
    </g>
    ${mini ? '' : controllerPorts(b, anchor !== 'middle')}
  </g>`;
}

function elbow(a: Point, b: Point, horizontal: boolean): Point {
  return horizontal ? { x: b.x, y: a.y } : { x: a.x, y: b.y };
}

// A destination pin fixes the direction of its lead. A junction only fixes
// the axis of approach, so enter from the side facing the starting pin.
type Axis = 'x' | 'y';
function autoRoute(a: Point, b: Point, from: Block, to: Block | Axis | null) {
  const horizontal = a.y === from.y;
  if (!to) return [a, elbow(a, b, horizontal), b];
  const targetHorizontal = typeof to === 'string' ? to === 'x' : b.y === to.y;
  const axis = horizontal ? 'x' : 'y';
  const cross = horizontal ? 'y' : 'x';
  const dirA = Math.sign(a[axis] - from[axis]);
  const direction = (dim: Axis) => typeof to === 'string'
    ? Math.sign(a[dim] - b[dim]) || -dirA : Math.sign(b[dim] - to[dim]);
  const start = { ...a, [axis]: a[axis] + dirA * 30 };
  if (horizontal !== targetHorizontal) {
    const dirB = direction(cross);
    if (dirA * (b[axis] - a[axis]) >= 0 && dirB * (a[cross] - b[cross]) >= 0) {
      return [a, elbow(a, b, horizontal), b];
    }
    const end = { ...b, [cross]: b[cross] + dirB * 30 };
    return [a, start, elbow(start, end, !horizontal), end, b];
  }
  const dirB = direction(axis);
  if (dirA === dirB && Math.abs(a[cross] - b[cross]) >= 60) {
    const outside = dirA * (Math.max(dirA * a[axis], dirA * b[axis]) + 30);
    return [a, { ...a, [axis]: outside }, { ...b, [axis]: outside }, b];
  }
  if (dirA === dirB || dirA * (b[axis] - a[axis]) < 0) {
    const end = { ...b, [axis]: b[axis] + dirB * 30 };
    const lane = Math.abs(a[cross] - b[cross]) > 120
      ? (a[cross] + b[cross]) / 2 : Math.max(a[cross], b[cross]) + 70;
    return [a, start, { ...start, [cross]: lane }, { ...end, [cross]: lane }, end, b];
  }
  if (a[cross] === b[cross]) return [a, b];
  const mid = (a[axis] + b[axis]) / 2;
  return [a, { ...a, [axis]: mid }, { ...b, [axis]: mid }, b];
}

export interface Draft { from: Terminal; cursor: Point; points: Point[] }

function distinct(p: Point, i: number, path: Point[]) {
  return !i || p.x !== path[i - 1].x || p.y !== path[i - 1].y;
}

// Old diagrams can contain a detour to a previous pin position. Remove
// retraced segments, keeping intermediate points on straight runs for taps.
function cleanPath(points: Point[]) {
  const path: Point[] = [];
  for (const p of points) {
    while (path.length >= 2) {
      const a = path.at(-2)!, b = path.at(-1)!;
      const reversed = (a.x === b.x && b.x === p.x && (b.y - a.y) * (p.y - b.y) < 0)
        || (a.y === b.y && b.y === p.y && (b.x - a.x) * (p.x - b.x) < 0);
      if (!reversed) break;
      path.pop();
    }
    const last = path.at(-1);
    if (!last || p.x !== last.x || p.y !== last.y) path.push(p);
  }
  return path;
}

const waypointKey = (p: Point, pin: Terminal) => `${p.x},${p.y}:${pin.block}.${pin.pin}`;

// A branch shares a waypoint and a terminal with the wire it joins.
// A user bend or a crossing of separate nets does not have this constraint.
function sharedWaypoints(wires: Wire[]) {
  const owner = new Map<string, Wire>();
  const shared = new Set<string>();
  for (const w of wires) {
    for (const point of w.points ?? []) {
      for (const pin of [w.from, w.to]) {
        const key = waypointKey(point, pin);
        if (owner.has(key) && owner.get(key) !== w) shared.add(key);
        owner.set(key, w);
      }
    }
  }
  return shared;
}

function lead(pin: Point, block: Block, anchor: Point, next?: Point) {
  const horizontal = pin.y === block.y;
  const axis = horizontal ? 'x' : 'y';
  const ahead = (anchor[axis] - pin[axis]) * (pin[axis] - block[axis]) >= 0;
  if (ahead && (pin.x === anchor.x || pin.y === anchor.y)) return [pin, anchor];
  const approach = next?.y === anchor.y ? 'y' : next?.x === anchor.x ? 'x' : ahead ? null : axis;
  return autoRoute(pin, anchor, block, approach);
}

function wirePath(w: Wire, from: Block, to: Block, shared: Set<string>) {
  const a = terminal(from, w.from.pin), b = terminal(to, w.to.pin);
  const points = w.points ?? [];
  if (!points.length) return cleanPath(autoRoute(a, b, from, to));
  const first = points[0], last = points.at(-1)!;
  const path = lead(a, from, first, shared.has(waypointKey(first, w.to)) ? points[1] ?? b : undefined);
  for (let i = 1; i < points.length; i++) {
    path.push(elbow(points[i - 1], points[i], a.y === from.y), points[i]);
  }
  const end = lead(b, to, last, shared.has(waypointKey(last, w.from)) ? points.at(-2) ?? a : undefined);
  return cleanPath([...path, ...end.reverse()]);
}

// Project onto the actual routed segment before snapping along that segment.
// Both paths keep the junction as a waypoint. The branch follows the shorter
// side of the existing wire to a real pin, so the saved graph stays pin-to-pin.
export function branchAt(diagram: Diagram, wire: Wire, draft: Draft, cursor: Point, snapped: Point) {
  const block = (pin: Terminal) => diagram.blocks.find(b => b.id === pin.block)!;
  const path = wirePath(wire, block(wire.from), block(wire.to), sharedWaypoints(diagram.connections));
  if (path.length < 2) return;
  const clamp = (n: number, a: number, b: number) => Math.min(Math.max(a, b), Math.max(Math.min(a, b), n));
  const distance = (a: Point, b: Point) => Math.hypot(b.x - a.x, b.y - a.y);
  let best = Infinity, segment = 1, length = 0, along = 0;
  let at = snapped;
  for (let i = 1; i < path.length; i++) {
    const a = path[i - 1], b = path[i];
    const project = (p: Point) => ({ x: clamp(p.x, a.x, b.x), y: clamp(p.y, a.y, b.y) });
    const gap = distance(cursor, project(cursor));
    if (gap < best) {
      best = gap;
      segment = i;
      at = project(snapped);
      along = length + distance(a, at);
    }
    length += distance(a, b);
  }
  const first = along <= length / 2;
  const before = path.slice(1, segment), after = path.slice(segment, -1);
  const parent = { ...wire, points: [...before, at, ...after].filter(distinct) };
  const to = first ? wire.from : wire.to;

  // Keep user clicks and the shared run. Automatic elbows are display geometry.
  const tail = first ? before.reverse() : after;
  const points = [...draft.points, at, ...tail].filter(distinct);
  const from = block(draft.from);
  const next = points[draft.points.length + 1] ?? terminal(block(to), to.pin);
  const approach = draft.points.length ? draftPoints(diagram, { ...draft, cursor: at })
    : line(cleanPath(lead(terminal(from, draft.from.pin), from, at, next)));
  return { parent, to, points, at, approach };
}

function line(points: Point[]) {
  return points.map(p => `${p.x},${-p.y}`).join(' ');
}

// Follow the common run from a shared terminal. After a move the split can
// lie inside a segment of one wire, even when only the other wire turns.
function splitPoint(a: Point[], b: Point[]) {
  let point = a[0], i = 1, j = 1;
  while (i < a.length && j < b.length) {
    const dx = a[i].x - point.x, dy = a[i].y - point.y;
    const ex = b[j].x - point.x, ey = b[j].y - point.y;
    if (Math.sign(dx) !== Math.sign(ex) || Math.sign(dy) !== Math.sign(ey)) {
      return point === a[0] ? undefined : point;
    }
    const left = Math.abs(dx) + Math.abs(dy), right = Math.abs(ex) + Math.abs(ey);
    point = left <= right ? a[i] : b[j];
    if (left <= right) i++;
    if (right <= left) j++;
  }
}

export function draftPoints(diagram: Diagram, draft: Draft) {
  const from = diagram.blocks.find(b => b.id === draft.from.block);
  if (!from) return '';
  const path = [terminal(from, draft.from.pin)];
  for (const p of [...draft.points, draft.cursor]) {
    path.push(elbow(path.at(-1)!, p, path[0].y === from.y), p);
  }
  return line(cleanPath(path));
}

export function draw(diagram: Diagram, selected: ReadonlySet<string> | null, draft: Draft | null = null, mini = false) {
  const index = new Map(diagram.blocks.map(b => [b.id, b]));
  const shared = sharedWaypoints(diagram.connections);
  const pathsByPin = new Map<string, Point[][]>();
  const junctions = new Map<string, string>();
  const wires = diagram.connections.map(w => {
    const from = index.get(w.from.block)!;
    const to = index.get(w.to.block)!;
    const kind = domain(from.type, w.from.pin);
    const path = wirePath(w, from, to, shared);
    for (const pin of [w.from, w.to]) {
      const key = `${pin.block}.${pin.pin}`;
      const paths = pathsByPin.get(key) ?? [];
      const outward = pin === w.from ? path : [...path].reverse();
      for (const other of paths) {
        const split = splitPoint(outward, other);
        if (!split) continue;
        const { x, y } = split;
        junctions.set(`${x},${y}`, `<circle class="junction" data-domain="${kind}" cx="${x}" cy="${-y}" r="4"/>`);
      }
      paths.push(outward);
      pathsByPin.set(key, paths);
    }
    const points = line(path);
    return `<g data-id="${escape(w.id)}" data-domain="${kind}" class="wire${selected?.has(w.id) ? ' selected' : ''}">
      <polyline class="hit" points="${points}"/><polyline points="${points}"/>
    </g>`;
  });
  wires.push(...junctions.values());
  if (draft) {
    const from = index.get(draft.from.block);
    if (from) wires.push(`<g data-domain="${domain(from.type, draft.from.pin)}">
      <polyline class="draft" points="${draftPoints(diagram, draft)}"/>
      <circle class="branch-target" r="5" visibility="hidden"/>
    </g>`);
  }
  return wires.join('') + diagram.blocks.map(b => blockShape(b, !!selected?.has(b.id), mini)).join('');
}

export function bounds(diagram: Diagram) {
  const points: Point[] = [...diagram.blocks, ...diagram.connections.flatMap(w => w.points ?? [])];
  if (!points.length) return { x: 0, y: 0, width: 660, height: 460 };
  let left = points[0].x, right = left, top = points[0].y, bottom = top;
  for (const { x, y } of points) {
    left = Math.min(left, x);
    right = Math.max(right, x);
    top = Math.max(top, y);
    bottom = Math.min(bottom, y);
  }
  const margin = diagram.blocks.some(b => b.controller) ? 240 : 200;
  return { x: (left + right) / 2, y: (top + bottom) / 2, width: right - left + margin, height: top - bottom + 200 };
}
