// SVG uses positive Y downwards. Terminals, like other mechanical symbols,
// are in diagram coordinates with positive Y upwards.
function circle(x: number, y: number, r: number) {
  return `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`;
}

const shaft = 'M-60 0H-28';
const tire = circle(0, 0, 23) + circle(0, 0, 16) + circle(0, 0, 5)
  + 'M0 -16V-5M0 5V16M-16 0H-5M5 0H16M23 0H60M-32 25H32M-22 25l-6 6M-8 25l-6 6M6 25l-6 6M20 25l-6 6';
const axleTire = 'M-60 0H-23' + tire;
const hubTire = 'M-60 0H-38V25H-32' + tire + 'M-31 10A33 33 0 0 1 -3 -33M-13 -24L-3 -33L-16 -34';
const magicMark = 'M24 -14V-30L31 -20L38 -30V-14';
const fialaMark = 'M24 -14V-30H35M24 -22H32';
const brushMark = 'M24 -14V-30H30a4 4 0 0 1 0 8H24M30 -22a4 4 0 0 1 0 8H24';
const rotationalTires = {
  MagicFormulaTire: axleTire + magicMark,
  FialaTire: axleTire + fialaMark,
  BrushTire: axleTire + brushMark,
};
export const spatialTires = {
  MagicFormulaTire3D: hubTire + magicMark,
  FialaTire3D: hubTire + fialaMark,
  BrushTire3D: hubTire + brushMark,
};

export function isSpatialTire(type: string) {
  return Object.hasOwn(spatialTires, type);
}

export function isTire(type: string) {
  return Object.hasOwn(rotationalTires, type) || isSpatialTire(type);
}

const pair = shaft + circle(-16, 0, 12) + circle(-16, 0, 4) + circle(15, 0, 17) + circle(15, 0, 6)
  + 'M32 0H60M-16 -12V-17M-16 12V17M-24 -9l-4 -4M-8 9l4 4M-24 9l-4 4M-8 -9l4 -4'
  + 'M15 -17V-22M15 17V22M3 -12l-4 -4M27 12l4 4M3 12l-4 4M27 -12l4 -4M-4 0H-2';
const ring = circle(0, 0, 28) + 'M20 -20L30 -30H60M20 20L30 30H60';
const planets = circle(0, -17, 8) + circle(15, 9, 8) + circle(-15, 9, 8);
const pinions = circle(-7, -16, 6) + circle(7, -16, 6) + circle(-18, 2, 6)
  + circle(-10, 14, 6) + circle(10, 14, 6) + circle(18, 2, 6);
const differential = shaft + 'M-28 0L0 -28L28 0L0 28ZM-12 -8V8L-4 0ZM12 -8V8L4 0Z'
  + 'M-12 0H-28M12 0H28M0 -28V-12M0 28V12M-8 -12H8L0 -4ZM-8 12H8L0 4Z'
  + 'M15 -13L32 -30H60M15 13L32 30H60';

export const gearSymbols = {
  ...rotationalTires,
  GenericEngine: 'M-60 0H-23V-24H23V22L14 29H-14L-23 22V0M23 0H60'
    + 'M-10 -30V-24M10 -30V-24M-14 -30H14M-16 -24V-2H16V-24M-16 -15H16M-16 -10H16'
    + 'M-4 -2L4 13M3 -2L9 10' + circle(0, 17, 9) + circle(7, 13, 3),
  SimpleGear: pair,
  HelicalGear: 'M-60 0H-25V-15H-2V15H-25V0M60 0H25V-20H2V20H25V0'
    + 'M-25 6L-18 -15M-19 15L-9 -15M-10 15L-2 -9M2 -9L11 20M7 -20L19 20M15 -20L25 13',
  ForceActuatedFrictionClutch: 'M-60 0H-15V-22H-5V22H-15V0M60 0H15V-22H5V22H15V0'
    + 'M-30 16H-21L-26 11M-21 16L-26 21M30 16H21L26 11M21 16L26 21',
  SimpleGearWithVariableEfficiency: pair + 'M-31 27L30 -27L18 -26M30 -27L28 -15',
  WormGear: 'M-60 0H-34V-15H-24M-24 -23H24V-7H-24ZM-20 -7l8 -16M-9 -7l8 -16M2 -7l8 -16M13 -7l8 -16'
    + circle(0, 12, 16) + circle(0, 12, 5) + 'M16 12H34V0H60',
  CycloidalDrive: shaft + ring + circle(-3, 0, 21) + circle(-6, 0, 6)
    + circle(-3, -14, 3) + circle(-3, 14, 3) + circle(11, 0, 3) + circle(-17, 0, 3),
  HarmonicDrive: shaft + ring + 'M-27 0a27 14 0 1 0 54 0a27 14 0 1 0 -54 0'
    + 'M-20 0a20 8 0 1 0 40 0a20 8 0 1 0 -40 0' + circle(0, 0, 3),
  PlanetaryGear: shaft + ring + circle(0, 0, 8) + planets,
  CompoundPlanetaryGear: shaft + ring + circle(0, 0, 8) + planets
    + circle(0, -17, 3) + circle(15, 9, 3) + circle(-15, 9, 3),
  DoublePinionPlanetaryGear: shaft + ring + circle(0, 0, 8) + pinions,
  RavigneauxGear: 'M-60 -30H-30L-20 -20M-60 30H-30L-20 20' + ring + circle(0, 0, 9)
    + circle(0, 0, 4) + pinions,
  Differential: differential,
  LimitedSlipDifferential: differential + 'M-18 -13V13M-22 -9V9M18 -13V13M22 -9V9',
  Leadscrew: 'M-60 0H-32M-32 -8H32V8H-32ZM-30 8l8 -16M-19 8l8 -16M-8 8l8 -16M3 8l8 -16M14 8l8 -16M25 8l7 -14'
    + 'M-13 -8V-18H13V-8M-13 8V18H13V8M32 0H60M-10 -26H10l-5 -5M10 -26l-5 5',
  RackAndPinion: 'M-60 0H-24L-20 -4' + circle(-6, -4, 14) + circle(-6, -4, 5)
    + 'M-6 -18V-23M-6 10V15M-16 -14l-3 -3M4 6l3 3M-16 6l-3 3M4 -14l3 -3M8 -4H13'
    + 'M-32 15h5v-5h6v5h6v-5h6v5h6v-5h6v5h6v-5h6v5h6v-5h6v5h5v9h-64ZM32 20H38V0H60',
  Synchronizer: 'M-60 0H-21V-19H-14L-3 -10V10L-14 19H-21V0M60 0H21V-19H10L0 -11V11L10 19H21V0'
    + 'M0 -60V-27H-16V-22M0 -27H16V-22M-12 -15V15M9 -13V13',
};

type Gear = keyof typeof gearSymbols;

export function isGear(type: string): type is Gear {
  return Object.hasOwn(gearSymbols, type);
}

export function hasThrustPort(type: string) {
  return type === 'HelicalGear' || type === 'ForceActuatedFrictionClutch';
}

export function gearPin(type: Gear, pin: string) {
  if (hasThrustPort(type)) {
    if (pin === 'P') return { x: 0, y: -60 };
    return { x: pin === 'B' ? -60 : 60, y: 0 };
  }
  if (isTire(type)) return { x: pin === 'A' ? -60 : 60, y: 0 };
  if (type === 'Synchronizer') {
    if (pin === 'S') return { x: 0, y: 60 };
    return { x: pin === 'R' ? -60 : 60, y: 0 };
  }
  if (type === 'Leadscrew' || type === 'RackAndPinion') return { x: pin === 'S' || pin === 'P' ? -60 : 60, y: 0 };
  if (pin === 'SL' || pin === 'SS') return { x: -60, y: pin === 'SL' ? 30 : -30 };
  if (pin === 'B' || pin === 'W' || pin === 'D' || pin === 'S') return { x: -60, y: 0 };
  if (pin === 'G' || type === 'GenericEngine' || type === 'SimpleGear' || type === 'SimpleGearWithVariableEfficiency') return { x: 60, y: 0 };
  // On the harmonic drive C is the circular spline; on planetary sets C is the carrier.
  const upper = pin === 'S1' || pin === 'F' || (pin === 'C' && type !== 'HarmonicDrive');
  return { x: 60, y: upper ? 30 : -30 };
}

export function gearValue(type: Gear, p: Record<string, number>) {
  if (type === 'HelicalGear') return `β = ${+(p.helixAngle * 180 / Math.PI).toPrecision(5)}°`;
  if (type === 'ForceActuatedFrictionClutch') return `μ = ${p.friction} · μₛ = ${p.staticFriction}`;
  if (isTire(type)) return `r = ${p.radius} m`;
  if (type === 'GenericEngine') {
    const command = p.inputMode ? p.torqueCommand + ' N·m' : +(100 * p.throttle).toPrecision(5) + '%';
    return p.model ? command : +(p.maxPower / 1000).toPrecision(5) + ' kW · ' + command;
  }
  if (type === 'Leadscrew') return `L = ${+(p.lead * 1000).toPrecision(5)} mm/rev`;
  if (type === 'RackAndPinion') {
    const radius = p.parameterization ? p.teeth * p.pitch / (2 * Math.PI) : p.radius;
    return `r = ${+radius.toPrecision(5)} m`;
  }
  if (type === 'Synchronizer') return `Fₚ = ${p.peakForce} N`;
  if (type === 'CycloidalDrive' || type === 'HarmonicDrive') return `N = ${p.teeth} / ${p.ringTeeth}`;
  if (type === 'RavigneauxGear') return `R/SL = ${p.largeRatio} · R/SS = ${p.smallRatio}`;
  if (type === 'CompoundPlanetaryGear') return `R/P₂ = ${p.ratio} · P₁/S = ${p.planetRatio}`;
  if (type === 'DoublePinionPlanetaryGear') return `R/S = ${p.ratio} · Po/Pi = ${p.planetRatio}`;
  if (type === 'PlanetaryGear') return 'R/S = ' + p.ratio;
  return 'ratio = ' + p.ratio;
}
