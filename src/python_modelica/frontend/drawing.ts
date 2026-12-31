import { commentedWire, terminalKey } from './connectivity.js';
import { gearPin, gearValue, isGear } from './gear-symbols.js';
import { t } from './i18n.js';
import { hasCrossPins, isCylinder, isLiquid, liquidPin } from './liquid-symbols.js';
import {
  Block, catalog, Diagram, displayQuantity, Domain, domain, Kind, labels, pinDomain, pins, Point,
  scalarParameters, symbolDomain, Terminal, Wire,
} from './model.js';
import {
  baseDevice, hasCornerPins, hasHeatPort, hasSplitFrame, heatDevices, isReference, isRLC, isThreePhaseMotor, largeSymbolCaption,
  isNonlinearMechanics, isSensor, isTransformer, isTransistor, multibodyKinds, shape, symbolRotation, symbolViewBox,
} from './symbols.js';
import { escape } from './ui.js';

export const gridStep = 10;

// Pin locations in the unrotated symbol, in diagram coordinates.
const offsets: Record<string, Point> = {
  p: { x: -60, y: 0 }, n: { x: 60, y: 0 }, out: { x: 60, y: 0 },
  p1: { x: -60, y: 60 }, n1: { x: -60, y: -60 },
  p2: { x: 60, y: 60 }, n2: { x: 60, y: -60 }, ct: { x: 60, y: 0 },
  ap: { x: -60, y: 60 }, an: { x: -60, y: 20 }, bp: { x: -60, y: -20 }, bn: { x: -60, y: -60 },
  abc: { x: -60, y: 0 }, a: { x: 60, y: 30 }, b: { x: 60, y: 0 }, c: { x: 60, y: -30 },
  ref: { x: 0, y: -60 }, heatPort: { x: 0, y: -60 },
  D: { x: 0, y: 60 }, G: { x: -60, y: 0 }, S: { x: 0, y: -60 },
  C: { x: 0, y: 60 }, E: { x: 0, y: -60 },
  A: { x: -60, y: 0 }, K: { x: 60, y: 0 },
  frame_a: { x: -60, y: 0 }, frame_b: { x: 60, y: 0 },
};

function pinOffset(type: Kind, pin: string): Point {
  if (isGear(type)) return gearPin(type, pin);
  if (isLiquid(type)) return liquidPin(type, pin);
  if (type === 'ThreePhaseVoltageSource') return { x: pin === 'abc' ? 60 : -60, y: 0 };
  if (type === 'TransmissionLine') return { x: offsets[pin].x, y: offsets[pin].y / 2 };
  if (type === 'StepperMotor' && (pin === 'R' || pin === 'C')) return { x: 60, y: pin === 'R' ? 30 : -30 };
  if (type === 'IdealOpAmp' && pin !== 'out') return { x: -60, y: pin === 'p' ? 20 : -20 };
  if (baseDevice(type) === 'Thyristor' && pin === 'G') return { x: 30, y: 60 };
  if (type === 'DCDCConverter' && pin === 'heatPort') return { x: 0, y: 60 };
  if (pin === 'heatPort' && hasHeatPort(type)) return heatDevices[type].port;
  if (!hasSplitFrame(type)) return offsets[pin];
  // The motor neutral sits between the two columns of terminals.
  if (isThreePhaseMotor(type) && pin === 'n') return { x: 0, y: -70 };
  const left = pin === 'p' || pin === 'n' || pin === 'abc' || pin === 'abc2' || pin === 'A' || pin === 'B';
  const upper = pin === 'p' || pin === 'A' || pin === 'flange' || pin === 'frame_b' || pin === 'abc' || pin === 'R';
  return { x: left ? -30 : 30, y: upper ? 70 : -70 };
}

function socket(type: Kind, kind: Domain | undefined, pin: string) {
  // The shaft names R and S also occur on unrelated devices. Use the usual
  // solid left / hollow right sockets while keeping the physical pin names.
  const style = isGear(type) ? (gearPin(type, pin).x < 0 ? 'p' : 'n') : type === 'Subsystem' ? 'p' : pin;
  const cls = `class="pin ${style}" data-domain="${kind ?? ''}"`;
  if (!kind || kind === 'multibody') return `<path ${cls} d="M0 -6L6 0 0 6 -6 0Z"/>`;
  if (kind === 'threePhase') return `<path ${cls} d="M-5 -5H5V5H-5ZM-5 -1.7H5M-5 1.7H5"/>`;
  if (kind === 'isothermalLiquid' || kind === 'thermalLiquid' || kind === 'twoPhaseFluid' || kind === 'gas') return `<path ${cls} d="M-2 -5H2L5 -2V2L2 5H-2L-5 2V-2Z"/>`;
  if (kind === 'translational') return `<path ${cls} d="M0 -6L6 5H-6Z"/>`;
  if (kind === 'rotational') return `<path ${cls} d="M-3 -5H3L6 0 3 5H-3L-6 0Z"/>`;
  return kind === 'thermal' ? `<circle ${cls} r="5"/>`
    : `<rect ${cls} x="-4" y="-4" width="8" height="8"/>`;
}

const subsystemMark = 'M-10-9h9v9h-9ZM1 0h9v9H1ZM-1-4H5V0';
const libraryMark = 'M-10-9h4V9h-4ZM-10-5h4M-4-6h4V9h-4ZM-4 5h4M1-8l4-1 5 17-4 1ZM5 5l4-1';

export function preview(item: Kind | Block) {
  const type = typeof item === 'string' ? item : item.type;
  const block = typeof item === 'string' ? undefined : item;
  const kind = symbolDomain(type, block?.domain);
  const angle = symbolRotation(type);
  const sockets = catalog.get(type)!.pins.map(pin => {
    const { x, y } = pinOffset(type, pin);
    return `<g transform="translate(${x} ${-y})">${socket(type, type === 'Port' ? kind : domain(type, pin), pin)}</g>`;
  }).join('');
  const image = block?.library ? `<path class="library-mark" transform="scale(3.4)" d="${libraryMark}"/>`
    : shape(type, angle, { mini: true, parameters: block && scalarParameters(block.parameters), flipped: block?.flipped });
  return `<svg class="preview${hasSplitFrame(type) || isLiquid(type) ? ' split-frame' : ''}${block?.flipped ? ' flipped' : ''}"
    data-domain="${kind ?? ''}" viewBox="${symbolViewBox(type)}" aria-hidden="true">
    <g transform="rotate(${-angle})">${image}${sockets}</g></svg>`;
}

function degrees(radians: number) {
  return Number(displayQuantity(radians, 'rad').shown.toPrecision(6));
}

function compactValue(value: number, unit: string) {
  if (Math.abs(value) >= 1e9) return `${+(value / 1e9).toPrecision(5)} G${unit}`;
  const exponent = Math.abs(value) >= 1e6 ? 6 : Math.abs(value) >= 1e3 ? 3 : 0;
  return `${+(value / 10 ** exponent).toPrecision(5)} ${exponent === 6 ? 'M' : exponent === 3 ? 'k' : ''}${unit}`;
}

function valueLabel(b: { type: Kind; parameters: Record<string, number> }) {
  if (isSensor(b.type)) return '';
  if (b.type === 'Port' || b.type === 'Fixed' || b.type === 'PhaseSplitter' || b.type === 'PhasePermute') return '';
  if (b.type === 'Ground' || b.type === 'GroundedNeutral') return '0 V';
  if (isThreePhaseMotor(b.type)) return 'N = ' + b.parameters.N;
  if (b.type === 'StepperMotor') return degrees(b.parameters.stepAngle) + ' deg';
  if (b.type === 'Transformer') return 'n = ' + b.parameters.n;
  if (b.type === 'DCDCConverter') return compactValue(b.parameters.Vout, 'V');
  if (b.type === 'NonlinearTransformer') return 'N₁:N₂ = ' + b.parameters.N1 + ':' + b.parameters.N2;
  if (b.type === 'NonlinearInductor') return 'N = ' + b.parameters.N;
  if (b.type === 'ThreePhaseVoltageSource') return compactValue(b.parameters.V, 'V');
  if (b.type === 'TransmissionLine' || b.type === 'ThreePhaseTransmissionLine') {
    const { R, L, length, tap = 1 } = b.parameters;
    if (tap !== 1) return 'n = ' + +tap.toPrecision(4);
    return R ? compactValue(R * length, 'Ω') : compactValue(L * length * 1000, 'mH');
  }
  if (isRLC(b.type)) {
    const { mode, P, Q } = b.parameters;
    if (mode === 2) return P ? compactValue(P, 'W') : compactValue(Q, 'var');
    if (!b.parameters.L && !b.parameters.C) return compactValue(b.parameters.R, 'Ω');
    return ['R', 'L', 'C'].filter(key => b.parameters[key]).join(mode === 1 ? ' ∥ ' : ' – ');
  }
  if (b.type === 'ThermalReference') return '0 K';
  if (b.type === 'TranslationalReference') return '0 m';
  if (b.type === 'RotationalReference') return '0 deg';
  if (b.type === 'TranslationalFreeEnd') return '0 N';
  if (b.type === 'RotationalFreeEnd') return '0 N·m';
  if (b.type === 'FrictionClutch') return 'tK = ' + compactValue(b.parameters.tK, 'N·m');
  if (b.type === 'TorqueConverter') return '× ' + b.parameters.capacityScale;
  if (b.type === 'VariableRatioTransmission') return 'ratio = ' + b.parameters.ratio;
  if (isGear(b.type)) return gearValue(b.type, b.parameters);
  if (isNonlinearMechanics(b.type)) {
    return t(b.parameters.parameterization ? 'editor.mechanical.lookup' : 'editor.mechanical.polynomial');
  }
  if (b.type === 'PerfectInsulator') return '0 W';
  if (b.type === 'IdealDiode' || b.type === 'IdealOpAmp') return labels[b.type];
  if (b.type === 'RadiativeHeatTransfer') return 'ε = ' + b.parameters.epsilon;
  if (b.type === 'Body') return b.parameters.m + ' kg';
  if (b.type === 'FlexibleBeam') return 'L = ' + b.parameters.length + ' m';
  if (b.type === 'IntakeDrag') {
    const { windX, windY, windZ } = b.parameters;
    return t('editor.mb.windShort') + ' [' + [windX, windY, windZ].join(', ') + '] m/s';
  }
  if (b.type === 'FixedWingForce') return 'S = ' + b.parameters.S + ' m²';
  if (b.type === 'ContactForce') return 'k = ' + b.parameters.k + ' N/m';
  if (b.type === 'MagicFormulaTire3D') return 'r = ' + b.parameters.radius + ' m';
  if (b.type === 'FixedRotation') return degrees(b.parameters.angle) + ' deg';
  if (b.type === 'FixedTranslation' || b.type === 'Spherical') {
    const { offset_x, offset_y, offset_z } = b.parameters;
    return '[' + [offset_x, offset_y, offset_z].join(', ') + '] m';
  }
  if (b.type === 'WorldForce' || b.type === 'WorldTorque' || 'nx' in b.parameters) {
    const key = b.type === 'WorldForce' ? 'f' : b.type === 'WorldTorque' ? 't' : 'n';
    const xyz = ['x', 'y', 'z'].map(axis => b.parameters[key + axis]);
    const unit = key === 'f' ? ' N' : key === 't' ? ' N·m' : '';
    return (key === 'n' ? 'n = ' : '') + '[' + xyz.join(', ') + ']' + unit;
  }
  if (b.type === 'IdealClosingSwitch') return t(b.parameters.control === 1 ? 'editor.switch.closed' : 'editor.switch.open');
  const params = catalog.get(b.type)!.parameters;
  if (isLiquid(b.type)) {
    if (!params.length) return labels[b.type];
    const p = b.parameters;
    if (b.type === 'TLReservoir' || b.type === 'GasReservoir') return compactValue(p.pressure, 'Pa') + ' · ' + +p.temperature.toPrecision(6) + ' K';
    if (b.type === 'TLPump') return compactValue(p.pressureRise, 'Pa');
    if (b.type === 'TLResistance' || b.type === 'TLMechanicalValve') return compactValue(p.R, 'Pa·s/m³');
    if (b.type === 'TPResistance') return compactValue(p.R, 'Pa·s/kg');
    if (b.type === 'TPTurbine' || b.type === 'GasCompressor' || b.type === 'GasTurbine') return 'η = ' + +(p.efficiency * 100).toPrecision(5) + '%';
    if (b.type === 'TPMassFlowSource' || b.type === 'GasMassFlowSource') return +p.massFlowRate.toPrecision(5) + ' kg/s';
    if ('control' in p) return 'u = ' + p.control;
    if ('opening' in p && (p.opening < 1 || b.type === 'TLValve' || b.type === 'TPValve')) return +(p.opening * 100).toPrecision(5) + '%';
    if ('dp_crack' in p) return compactValue(p.dp_crack, 'Pa');
    if ('pressure' in p) return compactValue(p.pressure, 'Pa');
    if ('Dmax' in p || 'Dconst' in p) return compactValue((p.Dmax ?? p.Dconst) * 1e6, 'cm³/rev');
    if ('boreDiameter' in p) return 'Ø' + +(p.boreDiameter * 1000).toPrecision(5) + ' mm';
    if ('D' in p || 'D_a' in p) return 'Ø' + +((p.D ?? p.D_a) * 1000).toPrecision(5) + ' mm';
    if (params[0].unit === 'm³/s') return +(p[params[0].name] * 60000).toPrecision(5) + ' L/min';
    if (params[0].unit === 'm³') return +(p[params[0].name] * 1000).toPrecision(5) + ' L';
    if (params[0].unit === 'm²') return +(p[params[0].name] * 10000).toPrecision(5) + ' cm²';
  }
  const device = baseDevice(b.type);
  const { name, unit, displayUnit } = device === 'Diode' ? params[1] : params[0];
  if (b.type === 'RotationalHardStop') {
    return `${degrees(b.parameters.lower)} … ${degrees(b.parameters.upper)} deg`;
  }
  if (b.type === 'TranslationalHardStop') {
    return `${b.parameters.lower} … ${b.parameters.upper} ${unit}`;
  }
  if (b.type === 'TriangleGenerator') {
    return `${b.parameters.Vmin} … ${b.parameters.Vmax} ${unit} · ${b.parameters.f} Hz`;
  }
  if (displayUnit !== unit) {
    const { shown } = displayQuantity(b.parameters[name], unit, displayUnit);
    return `${+shown.toPrecision(6)} ${displayUnit}`;
  }
  // Prefix the gram, not the kilogram (0.0001 kg = 100 mg).
  const grams = unit.startsWith('kg') && b.parameters[name] < 1;
  const value = b.parameters[name] * (grams ? 1000 : 1);
  let power = 0;
  if (Math.abs(value) <= (grams ? 1 : 0.01) && Math.abs(value) >= 1e-12) {
    power = Math.floor(Math.log10(Math.abs(value)) / 3) * 3;
  }
  const prefixes: Record<number, string> = { '-12': 'p', '-9': 'n', '-6': 'µ', '-3': 'm', 0: '' };
  const shown = +(value / 10 ** power).toPrecision(6);
  const amplitude = `${shown} ${prefixes[power]}${grams ? unit.slice(1) : unit}`;
  if (b.type === 'SineVoltage' || b.type === 'SineCurrent') return `${amplitude} · ${b.parameters.f} Hz`;
  if (b.type === 'PulseGenerator') {
    return `${amplitude} · ${b.parameters.f} Hz · ${+(100 * b.parameters.duty).toPrecision(6)}%`;
  }
  if (device === 'ZenerDiode') return 'VZ = ' + amplitude;
  if (isTransistor(device)) return 'Vth = ' + amplitude;
  if (device === 'Thyristor') return 'VDRM = ' + amplitude;
  if (b.type === 'Comparator') return 'Vref = ' + amplitude;
  if (b.type === 'DCMotor') return 'R = ' + amplitude;
  return name === 'Vt' ? 'Vt = ' + amplitude : amplitude;
}

// Diagram coordinates have positive Y up and positive rotation counterclockwise.
function rotate({ x, y }: Point, angle: number): Point {
  const i = angle / 90;
  return { x: [x, -y, -x, y][i], y: [y, x, -y, -x][i] };
}

// Reflect in the diagram's vertical axis through the block centre, after rotation.
function reflect(block: Block, point: Point): Point {
  return block.flipped ? { x: -point.x, y: point.y } : point;
}

const mirror = (block: Block) => block.flipped ? 'scale(-1 1) ' : '';

interface Layout {
  width: number;
  height: number;
  minWidth: number;
  minHeight: number;
  hasTop: boolean;
  markY: number;
  ports: Map<string, { port: Block; at: Point; direction: Point }>;
}
const layouts = new WeakMap<Block, Layout>();
const leadLength = 20;

// A Port points into the inner diagram, so the outer lead faces the opposite
// way. Rotate both the side and its ordering with the parent subsystem.
export function subsystemLayout(block: Block): Layout {
  const cached = layouts.get(block);
  if (cached) return cached;
  const sides: Block[][] = [[], [], [], []]; // right, top, left, bottom
  for (const child of block.diagram!.blocks) {
    if (child.type !== 'Port') continue;
    const angle = child.flipped ? 180 - child.rotation : child.rotation;
    sides[((angle + block.rotation + 360) % 360) / 90].push(child);
  }
  const [right, top, left, bottom] = sides;
  const rows = Math.max(left.length, right.length);
  const columns = Math.max(top.length, bottom.length);
  // Leave room for labels at the corners. A top connection moves the title
  // inside the box, away from its incoming wire.
  const insetTop = top.length ? 50 : 0, insetBottom = bottom.length ? 30 : 0;
  const reserved = insetTop + insetBottom;
  const minWidth = Math.max(120, columns * 70);
  const minHeight = Math.max(60, reserved + Math.max(rows, 1) * 30);
  const vertical = block.rotation % 180 !== 0;
  const width = Math.max(minWidth, (vertical ? block.height : block.width) ?? Math.max(160, columns * 80));
  const height = Math.max(minHeight, (vertical ? block.width : block.height)
    ?? Math.max(columns ? 120 : 80, reserved + rows * 40));
  const ports: Layout['ports'] = new Map();
  for (const [side, children] of sides.entries()) {
    const direction = rotate({ x: 1, y: 0 }, side * 90);
    const order = (child: Block) => {
      const point = rotate(child, block.rotation);
      return direction.x ? -point.y : point.x;
    };
    children.sort((a, b) => order(a) - order(b)).forEach((port, i) => {
      const fraction = (i + 0.5) / children.length;
      const at = direction.x
        ? { x: direction.x * (width / 2 + leadLength), y: height / 2 - insetTop - fraction * (height - reserved) }
        : { x: (fraction - 0.5) * width, y: direction.y * (height / 2 + leadLength) };
      ports.set(port.id, { port, at: reflect(block, at), direction: reflect(block, direction) });
    });
  }
  // Centre the symbol between the title and any top/bottom port labels.
  const markY = (insetTop - insetBottom) / 2;
  const layout = { width, height, minWidth, minHeight, hasTop: !!top.length, markY, ports };
  layouts.set(block, layout);
  return layout;
}

// Dimensions are stored in the block's unrotated coordinates. Moving half
// the actual change in each axis keeps the opposite corner fixed at the limit.
export function resizeSubsystem(block: Block, corner: string, delta: Point): Block {
  const box = subsystemLayout(block);
  const sx = corner.endsWith('e') ? 1 : -1, sy = corner.startsWith('n') ? 1 : -1;
  const width = Math.max(box.minWidth, box.width + sx * delta.x);
  const height = Math.max(box.minHeight, box.height + sy * delta.y);
  if (width === box.width && height === box.height) return block;
  const x = block.x + sx * (width - box.width) / 2;
  const y = block.y + sy * (height - box.height) / 2;
  const vertical = block.rotation % 180 !== 0;
  return { ...block, x, y, width: vertical ? height : width, height: vertical ? width : height };
}

export function terminal(b: Block, pin: string): Point {
  const at = b.type === 'Subsystem' ? subsystemLayout(b).ports.get(pin)!.at
    : reflect(b, rotate(pinOffset(b.type, pin), symbolRotation(b.type, b.rotation)));
  return { x: b.x + at.x, y: b.y + at.y };
}

// Corner leads follow the symbol rotation. An extra pin on an axis follows that axis.
const horizontalPin = (b: Block, at: Point) => b.type === 'Subsystem'
  ? Math.abs(at.x - b.x) > subsystemLayout(b).width / 2
  : hasCornerPins(b.type) && at.x !== b.x && at.y !== b.y ? b.rotation % 180 === 0
  : Math.abs(at.x - b.x) > Math.abs(at.y - b.y);

export function terminalDirection(b: Block, pin: string): Point {
  const at = terminal(b, pin);
  return horizontalPin(b, at) ? { x: Math.sign(at.x - b.x), y: 0 } : { x: 0, y: Math.sign(at.y - b.y) };
}

function pinShape(b: Block, pin: string, { x, y } = pinOffset(b.type, pin), name = pin) {
  const kind = pinDomain(b, pin);
  const label = kind ? t('editor.domain.' + kind) : labels.Port;
  const pinLabel = (at: string, text: string) =>
    `<text class="pin-label" transform="translate(${at}) rotate(${b.rotation}) ${mirror(b)}">${text}</text>`;
  const title = `${escape(b.name)}.${escape(name)} · ${label}`;
  const device = baseDevice(b.type);
  let designation = '';
  if (isSensor(b.type)) {
    designation = pinLabel(pin === 'ref' ? '16 -18' : `${-Math.sign(x) * 12} -11`, pin);
  } else if (isGear(b.type)) {
    designation = pinLabel(x === 0 ? `14 ${Math.sign(y) * 14}` : `${-Math.sign(x) * 13} ${y > 0 ? 12 : -12}`, pin);
  } else if (b.type === 'FrictionClutch' || b.type === 'TorqueConverter'
      || b.type === 'VariableRatioTransmission' || isNonlinearMechanics(b.type)) {
    const [p, n] = b.type === 'TorqueConverter' ? ['I', 'T'] : isNonlinearMechanics(b.type) ? ['R', 'C'] : ['B', 'F'];
    designation = pinLabel(`${-Math.sign(x) * 13} -11`, pin === 'p' ? p : n);
  } else if (isLiquid(b.type) && pins(b).length > 1 && pin !== 'heatPort') {
    const horizontal = Math.abs(x) > Math.abs(y);
    const at = horizontal ? `${-Math.sign(x) * (pin.length > 2 ? 21 : 13)} -11`
      : `${x > 0 ? 12 : -12} ${Math.sign(y) * 13}`;
    designation = pinLabel(at, pin);
  } else if (isTransformer(b.type) || b.type === 'TransmissionLine' || (b.type === 'DCDCConverter' && pin !== 'heatPort')) {
    designation = pinLabel(`${-Math.sign(x) * 13} ${y > 0 ? 14 : -14}`, pin);
  } else if (b.type === 'ThreePhaseVoltageSource' || b.type === 'WyeConnectedLoad') {
    designation = pinLabel(`${-Math.sign(x) * 14} -12`, pin === 'abc' ? '~' : 'n');
  } else if (b.type === 'ThreePhaseTransmissionLine' || b.type === 'ThreePhaseRLC') {
    designation = pinLabel(`${-Math.sign(x) * 11} -13`, pin === 'abc' ? '~1' : '~2');
  } else if (b.type === 'StepperMotor') {
    const names: Record<string, string> = { ap: 'A+', an: 'A−', bp: 'B+', bn: 'B−', R: 'R', C: 'C' };
    designation = pinLabel(x < 0 ? `15 ${pin.endsWith('p') ? 10 : -10}` : `-12 ${Math.sign(y) * 12}`, names[pin]);
  } else if (isThreePhaseMotor(b.type)) {
    const names: Record<string, string> = { abc: '~1', abc2: '~2', R: 'R', C: 'C', n: 'n' };
    designation = pinLabel(`${x < 0 ? -14 : 13} ${Math.sign(y) * 14}`, names[pin]);
  } else if (b.type === 'PhaseSplitter') {
    designation = pin === 'abc' ? pinLabel('15 -12', '~') : pinLabel(b.rotation === 180 ? '-15 -11' : '-15 11', pin);
  } else if (b.type === 'PhasePermute') {
    const dy = b.rotation % 180 ? -19 : -13;
    designation = pinLabel(`${-Math.sign(x) * 15} ${dy}`, pin === 'abc' ? '~123' : '~' + b.parameters.order);
  } else if (hasSplitFrame(b.type)) {
    const names: Record<string, string> = b.type === 'DCMotor'
      ? { p: '+', n: '−', flange: 'F', support: 'S' }
      : { p: 'p', n: 'n', A: 'A', B: 'B', frame_b: 'B', frame_a: 'A' };
    designation = pinLabel(`${-Math.sign(x) * 13} ${Math.sign(y) * 13}`, names[pin]);
  } else if (b.type === 'FlexibleBeam' || b.type === 'ContactForce' || b.type === 'MagicFormulaTire3D') {
    designation = pin === 'frame_a' ? pinLabel('15 10', 'A') : pinLabel('-15 -10', 'B');
  } else if (b.type === 'Comparator' && pin === 'ref') {
    designation = pinLabel('16 -18', pin);
  } else if (device === 'Thyristor' && pin !== 'heatPort') {
    designation = pinLabel(pin === 'G' ? '-11 16' : `${-Math.sign(x) * 16} -11`, pin);
  } else if (isTransistor(device) && pin !== 'heatPort') {
    const gate = device === 'IGBT' ? '10 -11' : '14 -11';
    designation = pinLabel(pin === 'G' ? gate : '11 ' + y / 3, pin);
  }
  return `<g data-pin="${escape(pin)}" data-domain="${kind ?? ''}" transform="translate(${x} ${-y})">
    <title>${title}</title>${designation}
    <circle class="target" r="13"/>${socket(b.type, kind, pin)}
  </g>`;
}

const portSpacing = 21;
const portGap = (b: Block) => b.type === 'TransmissionLine' || isGear(b.type) ? 50
  : b.type === 'ThreePhaseTransmissionLine' ? 35 : b.type === 'IdealOpAmp' ? 44 : 24;
const sidePins: Partial<Record<Kind, string>> = {
  Synchronizer: 'S', HelicalGear: 'P', ForceActuatedFrictionClutch: 'P',
  BatteryCell: 'heatPort', DCDCConverter: 'heatPort',
  ResistorWithHeatTransfer: 'heatPort', DiodeWithHeat: 'heatPort', ZenerDiodeWithHeat: 'heatPort',
  MOSFET: 'G', PChannelMOSFET: 'G', NChannelJFET: 'G', PChannelJFET: 'G', IGBT: 'G', Thyristor: 'G', Comparator: 'ref',
  TLChamber: 'heatPort', TPChamber: 'heatPort', TPReceiverAccumulator: 'heatPort',
  GasChamber: 'heatPort', GasCombustor: 'fuel',
  ShuttleValve: 'C', NJunction: 'C', CounterbalanceValve: 'LS', PostPCValve: 'LS',
};

// With both a gate and a heat port all four sides carry wires.
function hasGateAndHeat(type: Kind) {
  return hasHeatPort(type) && catalog.get(type)!.pins.includes('G');
}

function labelPosition(b: Block, label: string, value: string) {
  const caption = largeSymbolCaption(b.type, b.rotation);
  if (isLiquid(b.type) && caption) {
    if (hasCrossPins(b.type)) return { anchor: 'start', dx: 41, nameY: 38, valueY: 59 };
    // Keep the caption clear of the rod, work ports and optional pilot line.
    const section = b.type.startsWith('SV6_');
    const direction = isCylinder(b.type) || section ? terminalDirection(b, 'A')
      : reflect(b, rotate({ x: -1, y: 0 }, b.rotation));
    if (direction.x) {
      const left = direction.x > 0;
      return { anchor: left ? 'end' : 'start', dx: left ? -80 : 80, nameY: -4, valueY: 18 };
    }
    const spacing = b.type === 'SV6_3CCParallel' ? 62 : section ? 46 : 38;
    const nameY = direction.y > 0 ? spacing + 23 : -spacing - 27;
    return { anchor: 'middle', dx: 0, nameY, valueY: nameY + 21 };
  }
  if (caption && !sidePins[b.type]) {
    if (caption === 'center') return { anchor: 'middle', dx: 0, nameY: -72, valueY: 82 };
    // Captions stay in the same column when two adjacent blocks face each other.
    return { anchor: 'start', dx: 72, nameY: -4, valueY: 18 };
  }
  if (hasGateAndHeat(b.type)) {
    const gate = terminalDirection(b, 'G');
    const left = gate.x > 0;
    // A vertical transistor gate leaves the main pin labels on the heat
    // side. The thyristor's gate and main labels occupy the same side.
    const below = b.type === 'ThyristorWithHeat' ? gate.y > 0 : gate.y < 0;
    const nameY = below ? 24 : -36;
    return { anchor: left ? 'end' : 'start', dx: left ? -36 : 36, nameY, valueY: nameY + 21 };
  }
  const reference = isReference(b.type);
  const sidePin = isSensor(b.type) ? 'ref' : sidePins[b.type];
  if (sidePin) {
    // Keep captions opposite the extra terminal as the component rotates.
    const side = terminalDirection(b, sidePin);
    const gap = b.type === 'DCDCConverter' ? 72
      : b.type === 'CounterbalanceValve' ? 51 : b.type === 'Comparator' ? 42 : b.type === 'ZenerDiodeWithHeat' ? 40
      : b.type === 'TPReceiverAccumulator' ? 44 : b.type === 'GasCombustor' ? 35
      : isSensor(b.type) || isGear(b.type) || b.type === 'Thyristor' || b.type === 'DiodeWithHeat'
        || (sidePin === 'heatPort' && isLiquid(b.type)) ? 34
      : b.type === 'IGBT' ? 30 : 26;
    if (side.x) {
      const left = side.x > 0;
      return { anchor: left ? 'end' : 'start', dx: left ? -gap : gap, nameY: -4, valueY: 18 };
    }
    const nameY = side.y > 0 ? gap + 9 : -gap - 22;
    return { anchor: 'middle', dx: 0, nameY, valueY: nameY + 21 };
  }
  if (b.rotation % 180 !== 0) {
    // Keep the inverting input side clear for feedback around a vertical op amp.
    const defaultLeft = reference ? b.rotation === 270 : b.type === 'IdealOpAmp' ? b.rotation === 90
      : ['ConstantVoltage', 'SineVoltage', 'PulseGenerator', 'TriangleGenerator'].includes(b.type);
    const left = b.flipped ? !defaultLeft : defaultLeft;
    const gap = reference ? 8 : 43;
    return { anchor: left ? 'end' : 'start', dx: left ? -gap : gap, nameY: -4, valueY: 18 };
  }
  // Wide centred captions need a separate row beyond the outermost indicator.
  const rows = Math.ceil(Math.max(b.controller?.read?.length ?? 0, b.controller?.write?.length ?? 0) / 2);
  const extent = portGap(b) + (rows - 1) * portSpacing + 9;
  const wide = rows && label.length > (b.type === 'IdealOpAmp' ? 7 : 5);
  if (reference) {
    const below = isLiquid(b.type) ? 25 : 18;
    const nameY = b.rotation === 0 ? (wide ? extent + 20 : below) : (wide ? -extent - 9 : -31);
    return { anchor: 'middle', dx: 0, nameY, valueY: nameY + 22 };
  }
  const dy = b.type === 'Anticavitation_ReliefValve' ? 54
    : ['Resistor', 'Inductor', 'Diode', 'IdealDiode', 'Port'].includes(b.type) ? 31 : 40;
  return { anchor: 'middle', dx: 0, nameY: wide ? -Math.max(dy, extent + 9) : -dy,
    valueY: rows && value.length > 11 ? extent + 20 : dy + 9 };
}

function controllerPorts(b: Block, sideLabels: boolean) {
  const ports = b.controller;
  if (!ports) return '';
  // Leave the centre free for the terminals and the component labels.
  const largeLiquid = isLiquid(b.type) && largeSymbolCaption(b.type, b.rotation);
  const gap = largeLiquid ? 79 : hasGateAndHeat(b.type) ? 62
    : hasCornerPins(b.type) ? (sideLabels ? 35 : 79)
    : b.type === 'Thyristor' && sideLabels ? 48 // The horizontal gate wire is 30 units off-centre.
    : hasSplitFrame(b.type) ? (sideLabels ? 40 : 51) : sideLabels ? 35 : portGap(b);
  const edge = largeLiquid ? 96 : isLiquid(b.type) ? 66
    : hasCornerPins(b.type) || isGear(b.type) || b.type === 'Thyristor' || hasGateAndHeat(b.type) ? 76
    : b.type === 'TransmissionLine' && sideLabels ? 48
    : hasSplitFrame(b.type) ? (sideLabels ? 72 : 83)
    : b.type === 'IdealOpAmp' || b.type === 'Comparator' || isSensor(b.type) ? 55
    : sideLabels && !isReference(b.type) && b.type !== 'IGBT' ? 23 : 48;
  return (['write', 'read'] as const).map(mode => {
    const keys = ports[mode] ?? [];
    const above = Math.ceil(keys.length / 2);
    return keys.map((key, i) => {
      const width = 22 + key.length * 7.5;
      const x = mode === 'read' ? edge : -edge - width;
      const y = i < above ? -gap - portSpacing * (above - i - 1) : gap + portSpacing * (i - above);
      return `<g class="controller-port ${mode}" data-signal="${key}" transform="${mirror(b)}translate(${x} ${y})">
        <title>${b.name}.${key} · ${t('editor.port.' + mode)}</title>
        <rect y="-9" width="${width}" height="18" rx="5"/>
        <text transform="translate(${(width - 9) / 2} 4) ${mirror(b)}" text-anchor="middle">${key}</text>
        <path d="M${width - 10} -4l6 4-6 4Z"/>
      </g>`;
    }).join('');
  }).join('');
}

function resizeHandles(width: number, height: number) {
  return ['nw', 'ne', 'sw', 'se'].map(corner => {
    const x = (corner.endsWith('e') ? width : -width) / 2;
    const y = (corner.startsWith('n') ? -height : height) / 2;
    return `<g data-resize="${corner}" transform="translate(${x} ${y})">
      <rect class="target" x="-10" y="-10" width="20" height="20"/>
      <rect class="resize-handle" x="-5" y="-5" width="10" height="10" rx="2"/>
    </g>`;
  }).join('');
}

function subsystemShape(b: Block, active: boolean, mini: boolean, handles: boolean) {
  const { width, height, ports, hasTop, markY } = subsystemLayout(b);
  const nameLimit = Math.min(15, Math.floor((width - 12) / 10));
  const name = b.name.length > nameLimit ? b.name.slice(0, nameLimit - 1) + '…' : b.name;
  const connectors = Array.from(ports.values(), ({ port, at, direction }) => {
    const { x, y } = at;
    const dx = direction.x * leadLength, dy = direction.y * leadLength;
    const margin = Math.abs(-y - markY) < 18 ? 22 : 14;
    const labelLimit = direction.x ? Math.min(8, Math.floor((width / 2 - margin) / 7.5)) : 8;
    const label = port.name.length > labelLimit ? port.name.slice(0, labelLimit - 1) + '…' : port.name;
    const anchor = direction.y ? 'middle' : x < 0 ? 'start' : 'end';
    const line = `<path class="symbol" d="M${x} ${-y}l${-dx} ${dy}"/>`;
    return `<g data-domain="${port.domain ?? ''}"${port.commented ? ' class="commented"' : ''}>${line}
      ${mini ? '' : `<text class="port-label" x="${x - dx * 1.5}" y="${-y + dy * 1.9 + 4}" text-anchor="${anchor}"
        aria-label="${escape(port.name)}">${escape(label)}</text>${pinShape(b, port.id, at, port.name)}`}
    </g>`;
  }).join('');
  return `<g transform="translate(${b.x} ${-b.y})" class="block subsystem${b.commented ? ' commented' : ''}" data-id="${escape(b.id)}">
    <title>${escape(b.name)} · ${labels.Subsystem}${b.library ? ' · ' + t('editor.library') + ' · ' + escape(b.library) : ''}</title>
    <rect class="subsystem-box" x="${-width / 2}" y="${-height / 2}" width="${width}" height="${height}" rx="8"/>
    ${mini ? '' : `
      <path class="${b.library ? 'library-mark' : 'subsystem-mark'}" transform="${mirror(b)}translate(0 ${markY})"
            d="${b.library ? libraryMark : subsystemMark}"/>
      <rect class="body${active ? ' selected' : ''}" x="${-width / 2 - 5}" y="${-height / 2 - 5}"
            width="${width + 10}" height="${height + 10}" rx="10"/>
      <text class="block-name" text-anchor="middle" y="${-height / 2 + (hasTop ? 44 : -16)}">${escape(name)}</text>`}
    ${connectors}
    ${handles ? resizeHandles(width, height) : ''}
  </g>`;
}

function blockShape(b: Block, selected: ReadonlySet<string> | null, mini: boolean) {
  const active = !!selected?.has(b.id);
  if (b.type === 'Subsystem') return subsystemShape(b, active, mini, active && selected?.size === 1);
  const angle = symbolRotation(b.type, b.rotation);
  const vertical = angle % 180 !== 0;
  const [x, y, width, height] = isLiquid(b.type) && largeSymbolCaption(b.type, b.rotation) ? [-96, -96, 192, 192]
    : b.type === 'DCDCConverter' && !vertical ? [-76, angle === 0 ? -76 : -110, 152, 186]
    : hasSplitFrame(b.type) ? (vertical ? [-86, -94, 172, 188] : [-66, -86, 132, 172])
    : hasCornerPins(b.type) ? (vertical ? [-76, -76, 152, 152] : [-76, -94, 152, 188])
    : sidePins[b.type] || isSensor(b.type) || hasHeatPort(b.type) ? [-76, -76, 152, 152]
    : vertical ? [-44, -76, 88, 152] : b.type === 'Port' ? [-76, -52, 152, 84] : [-76, -56, 152, 112];
  const name = escape(b.name);
  // Keep the number visible even for names like FixedTranslation12.
  const longFrameName = (multibodyKinds.has(b.type) || isLiquid(b.type) || isGear(b.type)) && name.length > 13;
  const label = longFrameName ? (name.length > 21 ? name.slice(0, 15) + '…' + name.slice(-5) : name)
    : name.length > 17 ? name.slice(0, 15) + '…' : name;
  const fit = longFrameName ? 'textLength="140" lengthAdjust="spacingAndGlyphs"' : '';
  const parameters = scalarParameters(b.parameters);
  const value = valueLabel({ type: b.type, parameters });
  const { anchor, dx, nameY, valueY } = labelPosition(b, label, value);
  return `<g transform="translate(${b.x} ${-b.y})" class="block${b.type === 'Port' ? ' port' : ''}${b.commented ? ' commented' : ''}"
    data-id="${escape(b.id)}" data-domain="${symbolDomain(b.type, b.domain) ?? ''}">
    <title>${name} · ${labels[b.type]}</title>
    ${mini ? '' : `<rect class="body${active ? ' selected' : ''}" x="${x}" y="${y}" width="${width}" height="${height}" rx="6"/>
      <text text-anchor="${anchor}" x="${dx}" y="${nameY}" class="block-name" ${fit}>${label}</text>`}
    ${value && (!mini || b.type === 'Ground' || b.type === 'GroundedNeutral') ? `<text text-anchor="${anchor}" class="block-value"
      transform="translate(${dx} ${valueY}) scale(${mini ? 2.5 : 1})">${value}</text>` : ''}
    <g transform="${mirror(b)}rotate(${-angle})">
      ${shape(b.type, angle, { parameters, flipped: b.flipped })}
      ${mini ? '' : pins(b).map(pin => pinShape(b, pin)).join('')}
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
// A wire reaching around a subsystem must clear its full variable-size box.
function clearBox(block: Block, axis: Axis, position: number, side: number, origin?: number) {
  const box = subsystemLayout(block);
  const half = (axis === 'x' ? box.width : box.height) / 2;
  if (origin !== undefined) {
    // If the gap is narrow, turn before the near edge instead of crossing the box.
    const gap = side * (block[axis] - origin) - half;
    if (gap > 20) return origin + side * Math.min(30, gap / 2);
  }
  return side * Math.max(side * position, side * block[axis] + half + 40);
}

function autoRoute(a: Point, b: Point, from: Block, to: Block | Axis | null) {
  const horizontal = horizontalPin(from, a);
  if (!to) return [a, elbow(a, b, horizontal), b];
  const targetHorizontal = typeof to === 'string' ? to === 'x' : horizontalPin(to, b);
  const axis = horizontal ? 'x' : 'y';
  const cross = horizontal ? 'y' : 'x';
  const dirA = Math.sign(a[axis] - from[axis]);
  const direction = (dim: Axis) => typeof to === 'string'
    ? Math.sign(a[dim] - b[dim]) || -dirA : Math.sign(b[dim] - to[dim]);
  const start = { ...a, [axis]: a[axis] + dirA * 30 };
  const behindA = from.type === 'Subsystem' && dirA * (b[axis] - a[axis]) < 0;
  if (horizontal !== targetHorizontal) {
    const dirB = direction(cross);
    if (dirA * (b[axis] - a[axis]) >= 0 && dirB * (a[cross] - b[cross]) >= 0) {
      return [a, elbow(a, b, horizontal), b];
    }
    const end = { ...b, [cross]: b[cross] + dirB * 30 };
    if (behindA) end[cross] = clearBox(from, cross, end[cross], dirB, b[cross]);
    if (typeof to !== 'string' && to.type === 'Subsystem' && dirB * (a[cross] - b[cross]) < 0) {
      start[axis] = clearBox(to, axis, start[axis], dirA, a[axis]);
    }
    return [a, start, elbow(start, end, !horizontal), end, b];
  }
  const dirB = direction(axis);
  const behindB = typeof to !== 'string' && to.type === 'Subsystem' && dirB * (a[axis] - b[axis]) < 0;
  if (dirA === dirB && !behindA && !behindB && Math.abs(a[cross] - b[cross]) >= 60) {
    const outside = dirA * (Math.max(dirA * a[axis], dirA * b[axis]) + 30);
    return [a, { ...a, [axis]: outside }, { ...b, [axis]: outside }, b];
  }
  if (dirA === dirB || dirA * (b[axis] - a[axis]) < 0) {
    const end = { ...b, [axis]: b[axis] + dirB * 30 };
    let lane = Math.abs(a[cross] - b[cross]) > 120
      ? (a[cross] + b[cross]) / 2 : Math.max(a[cross], b[cross]) + 70;
    // Route an op amp's feedback loop around its connected input, clear of the other input.
    if (to === from && from.type === 'IdealOpAmp') {
      const input = a[cross] === from[cross] ? b : a;
      lane = input[cross] + Math.sign(input[cross] - from[cross]) * 70;
    }
    if (behindA) lane = clearBox(from, cross, lane, Math.sign(b[cross] - from[cross]) || 1);
    if (behindB) lane = clearBox(to, cross, lane, Math.sign(a[cross] - to[cross]) || 1);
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

// Moving a pin can cause a wire to double back. Remove retraced segments,
// keeping intermediate points on straight runs for taps.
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

const waypointKey = (p: Point, pin: Terminal) => `${p.x},${p.y}:${terminalKey(pin)}`;

// A branch shares a waypoint and a terminal with the wire it joins. Keep
// the index so we can distinguish a tap on a straight run from a corner.
function waypointOwners(wires: Wire[]) {
  const owners = new Map<string, { wire: Wire; index: number }[]>();
  for (const wire of wires) {
    if (!wire.points) continue;
    for (const [index, point] of wire.points.entries()) {
      for (const pin of [wire.from, wire.to]) {
        const key = waypointKey(point, pin);
        if (!owners.has(key)) owners.set(key, []);
        owners.get(key)!.push({ wire, index });
      }
    }
  }
  return owners;
}

// A pin can fall between grid lines, e.g. after resizing a subsystem.
// Align only on the perpendicular segment in front of the pin, never past a bend.
function alignedTap(pin: Point, block: Block, at: Point, a: Point, b: Point, tolerance: number) {
  const horizontal = horizontalPin(block, pin);
  const axis = horizontal ? 'x' : 'y';
  const cross = horizontal ? 'y' : 'x';
  if (a[axis] !== b[axis] || (a[axis] - pin[axis]) * (pin[axis] - block[axis]) <= 0
      || Math.abs(at[cross] - pin[cross]) > tolerance
      || (pin[cross] - a[cross]) * (pin[cross] - b[cross]) > 0) return;
  return elbow(pin, a, horizontal);
}

function lead(pin: Point, block: Block, anchor: Point, next?: Point) {
  const horizontal = horizontalPin(block, pin);
  const axis = horizontal ? 'x' : 'y';
  const ahead = (anchor[axis] - pin[axis]) * (pin[axis] - block[axis]) >= 0;
  if (ahead && (pin.x === anchor.x || pin.y === anchor.y)) return [pin, anchor];
  const approach = next?.y === anchor.y ? 'y' : next?.x === anchor.x ? 'x' : ahead ? null : axis;
  return autoRoute(pin, anchor, block, approach);
}

// An inner pin may face another block between it and its boundary Port.
// Take opposing leads on opposite sides so they don't look like one net.
function portRoute(a: Point, b: Point, blocks: Block[]) {
  const sign = Math.sign(b.x - a.x);
  const blocked = blocks.some(other => (other.x - a.x) * sign > 0 && (b.x - other.x) * sign > 0
    && Math.abs(other.y - a.y) < 55);
  if (!blocked) return;
  const start = { x: a.x + sign * 15, y: a.y };
  if (Math.abs(b.y - a.y) > 75) return [a, start, { x: start.x, y: b.y }, b];
  const lane = a.y + sign * 90;
  const end = { x: b.x - sign * 30, y: b.y };
  return [a, start, { x: start.x, y: lane }, { x: end.x, y: lane }, end, b];
}

// A resize or a change of side can put a saved bend or segment inside the
// box. Leave the saved route intact so shrinking the box restores it.
function crossesSubsystem(path: Point[], block: Block) {
  if (!block.diagram) return false;
  const { width, height } = subsystemLayout(block);
  const left = block.x - width / 2, right = block.x + width / 2;
  const bottom = block.y - height / 2, top = block.y + height / 2;
  for (let i = 1; i < path.length; i++) {
    const a = path[i - 1], b = path[i];
    if (Math.min(a.x, b.x) < right && Math.max(a.x, b.x) > left &&
        Math.min(a.y, b.y) < top && Math.max(a.y, b.y) > bottom) return true;
  }
  return false;
}

function wirePath(w: Wire, index: Map<string, Block>, owners: ReturnType<typeof waypointOwners>, blocks: Block[]) {
  const from = index.get(w.from.block)!, to = index.get(w.to.block)!;
  const a = terminal(from, w.from.pin), b = terminal(to, w.to.pin);
  const points = w.points ?? [];
  if (!points.length) {
    if ((from.type === 'Port' || to.type === 'Port') && horizontalPin(from, a) && horizontalPin(to, b)
        && (a.x - from.x) * (b.x - a.x) > 0 && (b.x - to.x) * (a.x - b.x) > 0) {
      const route = to.type === 'Port' ? portRoute(a, b, blocks) : portRoute(b, a, blocks)?.reverse();
      if (route) return route;
    }
    return cleanPath(autoRoute(a, b, from, to));
  }
  function endLead(pin: Point, block: Block, anchor: Point, next: Point, common: Terminal) {
    const peers = owners.get(waypointKey(anchor, common));
    if (!peers?.some(peer => peer.wire !== w)) return lead(pin, block, anchor);
    // Older diagrams snapped both copies of the tap to the grid. Keep the
    // saved run intact and let the visible split slide along it to the pin.
    const axis = horizontalPin(block, pin) ? 'x' : 'y';
    const cross = axis === 'x' ? 'y' : 'x';
    if (next[axis] === anchor[axis] && anchor[cross] % gridStep === 0 && pin[cross] !== anchor[cross]) {
      for (const { wire, index: i } of peers) {
        if (wire === w) continue;
        const prev = wire.points![i - 1] ?? terminal(index.get(wire.from.block)!, wire.from.pin);
        if (prev[axis] !== anchor[axis]) continue;
        const following = wire.points![i + 1] ?? terminal(index.get(wire.to.block)!, wire.to.pin);
        const tap = alignedTap(pin, block, anchor, prev, following, gridStep / 2);
        if (tap) return [pin, tap, anchor];
      }
    }
    return lead(pin, block, anchor, next);
  }
  const path = endLead(a, from, points[0], points[1] ?? b, w.to);
  for (let i = 1; i < points.length; i++) {
    path.push(elbow(points[i - 1], points[i], horizontalPin(from, a)), points[i]);
  }
  const end = endLead(b, to, points.at(-1)!, points.at(-2) ?? a, w.from);
  const route = cleanPath([...path, ...end.reverse()]);
  if (crossesSubsystem(route, from) || crossesSubsystem(route, to)) return cleanPath(autoRoute(a, b, from, to));
  return route;
}

// Hit tests and edits must use the same bends as the rendered polylines.
export function wireRoutes(diagram: Diagram) {
  const blocks = new Map(diagram.blocks.map(b => [b.id, b]));
  const owners = waypointOwners(diagram.connections);
  const route = (w: Wire) => wirePath(w, blocks, owners, diagram.blocks);
  return { blocks, route };
}

// Hit-test the displayed route, including automatic bends missing from the JSON.
function projectToWire(path: Point[], cursor: Point, snap?: (a: Point, b: Point) => Point) {
  const clamp = (n: number, a: number, b: number) => Math.min(Math.max(a, b), Math.max(Math.min(a, b), n));
  const distance = (a: Point, b: Point) => Math.hypot(b.x - a.x, b.y - a.y);
  let best = Infinity, segment = 1, length = 0, along = 0;
  let at = cursor;
  for (let i = 1; i < path.length; i++) {
    const a = path[i - 1], b = path[i];
    const project = (p: Point) => ({ x: clamp(p.x, a.x, b.x), y: clamp(p.y, a.y, b.y) });
    const gap = distance(cursor, project(cursor));
    if (gap < best) {
      best = gap;
      segment = i;
      at = project(snap?.(a, b) ?? cursor);
      along = length + distance(a, at);
    }
    length += distance(a, b);
  }
  return { segment, at, first: along <= length / 2 };
}

// Both paths keep the junction as a waypoint. The branch follows the shorter
// side of the existing wire to a real pin, so the saved graph stays pin-to-pin.
export function branchAt(diagram: Diagram, wire: Wire, draft: Draft, cursor: Point, snapped: Point, tolerance: number) {
  const { blocks, route } = wireRoutes(diagram);
  const block = (pin: Terminal) => blocks.get(pin.block)!;
  const path = route(wire);
  if (path.length < 2) return;
  const from = block(draft.from);
  const pin = terminal(from, draft.from.pin);
  const { segment, at, first } = projectToWire(path, cursor, (a, b) =>
    draft.points.length ? snapped : alignedTap(pin, from, snapped, a, b, tolerance) ?? snapped);
  const before = path.slice(1, segment), after = path.slice(segment, -1);
  const parent = { ...wire, points: [...before, at, ...after].filter(distinct) };
  const to = first ? wire.from : wire.to;

  // Keep user clicks and the shared run. Automatic elbows are display geometry.
  const tail = first ? before.reverse() : after;
  const points = [...draft.points, at, ...tail].filter(distinct);
  const next = points[draft.points.length + 1] ?? terminal(block(to), to.pin);
  const approach = draft.points.length ? draftPoints(diagram, { ...draft, cursor: at })
    : line(cleanPath(lead(pin, from, at, next)));
  return { parent, to, points, at, approach };
}

export interface WireDrag {
  axis: Axis;
  origin: number;
  preview(position: number): Wire[];
}

// A branch is stored as two pin-to-pin paths with a common run. Move all
// copies of that run together. A crossing on another net has no shared pin.
export function wireDrag(diagram: Diagram, selected: Wire, cursor: Point): WireDrag | undefined {
  const { blocks, route } = wireRoutes(diagram);
  const path = route(selected);
  if (path.length < 2) return;
  const { segment, at } = projectToWire(path, cursor);
  const axis = path[segment - 1].x === path[segment].x ? 'x' : 'y';
  const along = axis === 'x' ? 'y' : 'x';
  const origin = at[axis];

  // Include collinear waypoints up to the next actual bend, and any tap on
  // the run. At a fixed pin, only wires leaving in the same direction overlap.
  type Run = { wire: Wire; points: Point[]; start: number; end: number; keys: string[] };
  const links = new Map<string, Run[]>();
  const moving = new Set<Run>();
  for (const wire of diagram.connections) {
    const points = wire === selected ? path : route(wire);
    for (let i = 0; i < points.length; i++) {
      if (points[i][axis] !== origin) continue;
      const start = i;
      while (points[i + 1]?.[axis] === origin) i++;
      if (start === i && (i === 0 || i === points.length - 1)) continue;
      const run: Run = { wire, points, start, end: i, keys: [] };
      if (wire === selected && start < segment && segment <= i) moving.add(run);
      for (let j = start; j <= i; j++) {
        const point = points[j];
        const pin = j === 0 ? wire.from : j === points.length - 1 ? wire.to : null;
        if (pin) {
          const next = points[j === 0 ? 1 : j - 1];
          run.keys.push(terminalKey(pin) + ':' + Math.sign(next[along] - point[along]));
        } else {
          run.keys.push(waypointKey(point, wire.from), waypointKey(point, wire.to));
        }
      }
      for (const key of run.keys) {
        if (!links.has(key)) links.set(key, []);
        links.get(key)!.push(run);
      }
    }
  }
  // Set iteration visits newly discovered branches. Expand each key only once.
  for (const run of moving) {
    for (const key of run.keys) {
      for (const other of links.get(key) ?? []) moving.add(other);
      links.delete(key);
    }
  }

  // Rebuild from the pointer-down geometry for every preview. Keep the
  // terminals fixed, inserting perpendicular legs when an end segment moves.
  function preview(position: number) {
    const routes = new Map<Wire, Point[]>();
    for (const { wire, points, start, end } of moving) {
      if (!routes.has(wire)) routes.set(wire, points.slice());
      const next = routes.get(wire)!;
      for (let i = start; i <= end; i++) next[i] = { ...points[i], [axis]: position };
    }
    return diagram.connections.map(wire => {
      const points = routes.get(wire);
      if (!points) return wire;
      const a = terminal(blocks.get(wire.from.block)!, wire.from.pin);
      const b = terminal(blocks.get(wire.to.block)!, wire.to.pin);
      return { ...wire, points: cleanPath([a, ...points, b]).slice(1, -1) };
    });
  }
  return { axis, origin, preview };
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
    path.push(elbow(path.at(-1)!, p, horizontalPin(from, path[0])), p);
  }
  return line(cleanPath(path));
}

export function draw(diagram: Diagram, selected: ReadonlySet<string> | null, draft: Draft | null = null, mini = false) {
  const { blocks: index, route } = wireRoutes(diagram);
  const pathsByPin = new Map<string, Point[][]>();
  const junctions = new Map<string, string>();
  const wires = diagram.connections.map(w => {
    const from = index.get(w.from.block)!;
    const kind = pinDomain(from, w.from.pin) ?? '';
    const commented = commentedWire(w, index);
    const path = route(w);
    for (const pin of commented ? [] : [w.from, w.to]) {
      const key = terminalKey(pin);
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
    return `<g data-id="${escape(w.id)}" data-domain="${kind}" class="wire${selected?.has(w.id) ? ' selected' : ''}${commented ? ' commented' : ''}">
      <polyline class="hit" points="${points}"/><polyline points="${points}"/>
    </g>`;
  });
  wires.push(...junctions.values());
  if (draft) {
    const from = index.get(draft.from.block);
    if (from) wires.push(`<g data-domain="${pinDomain(from, draft.from.pin) ?? ''}">
      <polyline class="draft" points="${draftPoints(diagram, draft)}"/>
      <circle class="branch-target" r="5" visibility="hidden"/>
    </g>`);
  }
  return wires.join('') + diagram.blocks.map(b => blockShape(b, selected, mini)).join('');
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
  for (const block of diagram.blocks) {
    const caption = largeSymbolCaption(block.type, block.rotation);
    if (caption) {
      // Include side captions and the first bend beyond the vertical leads.
      if (caption === 'side' && (isLiquid(block.type) || sidePins[block.type])) {
        const { dx } = labelPosition(block, block.name, '');
        if (dx < 0) left = Math.min(left, block.x + dx - 160 + margin / 2);
        else right = Math.max(right, block.x + dx + 160 - margin / 2);
      } else if (caption === 'side') right = Math.max(right, block.x + 200 - margin / 2);
      top = Math.max(top, block.y + 20);
      bottom = Math.min(bottom, block.y - 20);
    }
    if (block.type !== 'Subsystem') continue;
    const { width, height } = subsystemLayout(block);
    const dx = width / 2 + 40 - margin / 2, dy = height / 2 + 40 - 100;
    left = Math.min(left, block.x - dx);
    right = Math.max(right, block.x + dx);
    top = Math.max(top, block.y + dy);
    bottom = Math.min(bottom, block.y - dy);
  }
  return { x: (left + right) / 2, y: (top + bottom) / 2, width: right - left + margin, height: top - bottom + 200 };
}
