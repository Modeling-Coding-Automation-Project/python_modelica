// SVG uses positive Y downwards. Terminals, like other mechanical symbols,
// are in diagram coordinates with positive Y upwards.
function circle(x: number, y: number, r: number) {
  return `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`;
}

const shaft = 'M-60 0H-28';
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
  SimpleGear: pair,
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
};

type Gear = keyof typeof gearSymbols;

export function isGear(type: string): type is Gear {
  return Object.hasOwn(gearSymbols, type);
}

export function gearPin(type: Gear, pin: string) {
  if (pin === 'SL' || pin === 'SS') return { x: -60, y: pin === 'SL' ? 30 : -30 };
  if (pin === 'B' || pin === 'W' || pin === 'D' || pin === 'S') return { x: -60, y: 0 };
  if (pin === 'G' || type === 'SimpleGear' || type === 'SimpleGearWithVariableEfficiency') return { x: 60, y: 0 };
  // On the harmonic drive C is the circular spline; on planetary sets C is the carrier.
  const upper = pin === 'S1' || pin === 'F' || (pin === 'C' && type !== 'HarmonicDrive');
  return { x: 60, y: upper ? 30 : -30 };
}

export function gearValue(type: Gear, p: Record<string, number>) {
  if (type === 'CycloidalDrive' || type === 'HarmonicDrive') return `N = ${p.teeth} / ${p.ringTeeth}`;
  if (type === 'RavigneauxGear') return `R/SL = ${p.largeRatio} · R/SS = ${p.smallRatio}`;
  if (type === 'CompoundPlanetaryGear') return `R/P₂ = ${p.ratio} · P₁/S = ${p.planetRatio}`;
  if (type === 'DoublePinionPlanetaryGear') return `R/S = ${p.ratio} · Po/Pi = ${p.planetRatio}`;
  if (type === 'PlanetaryGear') return 'R/S = ' + p.ratio;
  return 'ratio = ' + p.ratio;
}
