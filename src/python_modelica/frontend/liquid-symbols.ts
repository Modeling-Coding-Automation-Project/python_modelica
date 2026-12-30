// Path coordinates use SVG (+Y down), terminal offsets use diagram Y (+Y up).
const inlet = 'M-60 0H-25';
const outlet = 'M25 0H60';
const circle = 'M-25 0a25 25 0 1 0 50 0a25 25 0 1 0 -50 0';
const variable = 'M-27 29L27 -29M15 -27L27 -29L26 -17';
export const pressureMark = 'M-7 13V-13H2a8 8 0 0 1 0 16H-7';
const flow = 'M-14 0H14L4 -9M14 0L4 9';
const tank = 'M-60 0H-9M-29 26H0V-26H-29';
const laminar = 'M-60 0H-30M30 0H60M-30 -10H30V10H-30ZM-30 0H30';
const check = 'M-60 0H-21M-21 -14L-7 0L-21 14M-7 0a9 9 0 1 0 18 0a9 9 0 1 0 -18 0M11 0H60';
const valve = 'M-60 0H-19V-19H19V19H-19V0M19 0H60' + flow;
const spring = 'M19 11l4 -7 7 14 7 -14 7 14 4 -7';
const pilot = 'M0 -60V-19';
const pump = 'M0 -60V-25M0 25V60' + circle;
const pumpArrow = 'M-8 -12L0 -24L8 -12Z';
const motorArrow = 'M-8 -21L0 -9L8 -21Z';
const throttle = inlet + outlet + 'M-25 -15L25 15V-15L-25 15Z';
const compensator = 'M-43 -11V-32H-22M-29 -39L-22 -32L-29 -25';
const piston = 'M-40 -20H40V20H-40ZM-4 -20V20H4V-20Z';
const chambers = 'M-30 60V20M30 60V20';

// ISO-style three-position symbols. Draw the neutral flow paths in the
// middle square, and the two commanded positions on either side.
const housing = 'M-48 -16H48V16H-48ZM-16 -16V16M16 -16V16';
const straight = 'M-40 13V-13l-4 6m4 -6 4 6M-24 -13V13l-4 -6m4 6 4 -6';
const crossed = 'M23 13L41 -13l-8 4m8 -4 -1 8M23 -13L41 13l-8 -4m8 4 -1 -8';
const spool = housing + straight + crossed;
const closed = 'M-9 -16V-6m-5 0h10M9 -16V-6m-5 0h10M-9 16V6m-5 0h10M9 16V6m-5 0h10';
const open = 'M-9 -16V16M9 -16V16M-9 0H9';
const tandem = 'M-9 -16V-7m-5 0h10M9 -16V-7m-5 0h10M-9 16V4H9V16';
const work = 'M-30 -70V-36L-9 -16M30 -70V-36L9 -16';
const fourPorts = work + 'M-30 70V36L-9 16M30 70V36L9 16';
const four = spool + fourPorts;
const regenerative = 'M-40 13V-13l-4 6m4 -6 4 6M-40 0H-24V-13l-4 6m4 -6 4 6M-24 16V7m-5 0h10';
// P1, P2, T2 and T1 terminate separately at the centre square.
const six = 'M-69 -23H69V23H-69ZM-23 -23V23M23 -23V23' +
  'M-30 -70V-44L-9 -23M30 -70V-44L9 -23M-60 80V51L-17 23M60 80V51L17 23' +
  'M-20 80V51L-6 23M20 80V51L6 23M-9 -23V-12m-5 0h10M9 -23V-12m-5 0h10';
const openSix = 'M-17 23V12m-4 0h8M6 23V12m-4 0h8M-6 23V1H17V23' +
  'M-63 20L-55 -20l-5 6m5 -6 3 7M-37 -20L-40 20l-4 -6m4 6 4 -6' +
  'M29 20L55 -20l-7 4m7 -4 -1 8M37 -20L52 20l-6 -4m6 4 2 -7' +
  'M-52 23V12m-4 0h8M-29 23V12m-4 0h8M40 23V12m-4 0h8M63 23V12m-4 0h8';
const sensedSix = 'M-17 23V12m-4 0h8M17 23V12m-4 0h8M-6 23V5H6V23' +
  'M-52 20V-20l-4 6m4 -6 4 6M-40 -20V20l-4 -6m4 6 4 -6' +
  'M40 20L55 -20l-6 5m6 -5 1 8M37 -20L52 20l-6 -5m6 5 1 -8' +
  'M-63 23V0H-29V23M29 23V0H63V23M-80 0H-69';
const section = spool + work + 'M-90 -30H-50M50 -30H90M-90 0H-48M48 0H90M-90 30H90';
const sensing = 'M-80 0H-48';
const loadLines = 'M-90 -60H-50M50 -60H90M-90 -20H-48V-16M48 -16V-20H90M-90 20H-48V16M48 16V20H90M-90 60H90';

const thermalLiquidSymbols = {
  TLReservoir: inlet + 'M-25 -22V22H25V-22M-18 -4q9 -8 18 0t18 0M-18 7q9 -8 18 0t18 0',
  TLFlowSource: inlet + circle + outlet + flow,
  TLPump: inlet + circle + outlet + 'M7 -10L24 0L7 10ZM-22 30L-12 22M22 30L12 22M-22 30H22',
  TLResistance: 'M-60 0H-30M30 0H60M-30 -15L-12 -6H12L30 -15V15L12 6H-12L-30 15Z',
  TLValve: throttle + 'M0 0V-21M-12 -21H12',
  TLMechanicalValve: throttle,
  TLHydraulicMotor: pump + motorArrow,
  TLPipe: 'M-60 0H-31M31 0H60M-31 -11H31V11H-31ZM-23 -16V16M23 -16V16M-14 0H14',
  TLChamber: inlet + outlet + 'M-25 -24H25V24H-25ZM-18 -9q9 -7 18 0t18 0M-12 7H12M-8 14H8',
};

export function isThermalLiquid(type: string): type is keyof typeof thermalLiquidSymbols {
  return Object.hasOwn(thermalLiquidSymbols, type);
}

const bubbles = 'M-12 -9a3 3 0 1 0 6 0a3 3 0 1 0 -6 0M6 -14a4 4 0 1 0 8 0a4 4 0 1 0 -8 0';
const surface = 'M-18 2q9 -7 18 0t18 0';
const twoPhaseSymbols = {
  TPReservoir: inlet + 'M-25 -22V22H25V-22' + surface + bubbles,
  TPMassFlowSource: thermalLiquidSymbols.TLFlowSource,
  TPResistance: thermalLiquidSymbols.TLResistance,
  TPValve: thermalLiquidSymbols.TLValve,
  TPTurbine: 'M0 -60V-25M-16 -25H16L34 25H-34ZM0 25V60M-10 -14L-15 14M0 -14V14M10 -14L15 14',
  TPChamber: inlet + outlet + 'M-25 -24H25V24H-25ZM-13 14l4 -5 6 10 6 -10 6 10 4 -5' + surface + bubbles,
  TPReceiverAccumulator: 'M-60 -20H-25M-60 20H-25M25 -20H60M25 20H60' +
    'M-25 -20a25 12 0 1 1 50 0V20a25 12 0 1 1 -50 0ZM-14 13H14M-8 20H8' + surface + bubbles,
};

export function isTwoPhaseFluid(type: string): type is keyof typeof twoPhaseSymbols {
  return Object.hasOwn(twoPhaseSymbols, type);
}

const gasSymbols = {
  GasReservoir: inlet + 'M-25 -23H25V23H-25ZM-15 -3H0a6 6 0 1 0-6 -6M-15 5H9a5 5 0 1 1-5 5',
  GasMassFlowSource: thermalLiquidSymbols.TLFlowSource,
  GasOrifice: 'M-60 0H-6M6 0H60M-15 -19L-6 -7L-15 7M15 -19L6 -7L15 7M0 -12V-25M-10 -25H10',
  GasChamber: inlet + outlet + 'M-25 -23H25V23H-25Z' + bubbles + 'M-5 10a4 4 0 1 0 8 0a4 4 0 1 0 -8 0',
  GasCompressor: inlet + outlet + 'M-25 -29L25 -12V12L-25 29ZM-12 -15V15M0 -11V11M12 -7V7',
  GasTurbine: inlet + outlet + 'M-25 -12L25 -29V29L-25 12ZM-12 -7V7M0 -11V11M12 -15V15',
  GasCombustor: inlet + outlet + 'M-25 -22H25V22H-25ZM-2 14C-25 6 -5 -4 -7 -15Q6 -10 3 -1L10 -6Q20 8 -2 14Z',
  GasNozzle: 'M-60 0H-25M25 0H60M-25 -23L15 -8H25V8H15L-25 23ZM-14 0H7L0 -6M7 0L0 6',
};

type GasForce = 'JetForce' | 'IntakeDrag';

export function isGasForce(type: string): type is GasForce {
  return type === 'JetForce' || type === 'IntakeDrag';
}

export function isGas(type: string): type is keyof typeof gasSymbols | GasForce {
  return isGasForce(type) || Object.hasOwn(gasSymbols, type);
}

export function liquidDomain(type: LiquidKind) {
  if (isGas(type)) return 'gas';
  if (isTwoPhaseFluid(type)) return 'twoPhaseFluid';
  return isThermalLiquid(type) ? 'thermalLiquid' : 'isothermalLiquid';
}

export const liquidSymbols = {
  ...thermalLiquidSymbols,
  ...twoPhaseSymbols,
  ...gasSymbols,
  ConstPressureSource: inlet + circle,
  ConstVolumeSource: inlet + circle + outlet + 'M14 0H-14l9 -9m-9 9 9 9',
  GenericPressureLoss: inlet + outlet + 'M-25 -19H25V19H-25ZM-17 -12L-6 -3L4 3L16 12M7 12H16V3',
  LaminarRestriction: laminar,
  SharpEdgedOrifice: 'M-60 0H-5M5 0H60M-15 -17L0 -5L15 -17M-15 17L0 5L15 17',
  SuddenExpansion: 'M-60 0H-39M-39 -9H-10V-20H39V20H-10V9H-39ZM39 0H60',
  WallFriction: laminar + 'M-30 -17l10 -7m5 7 10 -7m5 7 10 -7m5 7 10 -7M-30 24l10 -7m5 7 10 -7m5 7 10 -7m5 7 10 -7',
  LineNoVolume: 'M-60 0H-34M-34 -9H34V9H-34ZM34 0H60',
  Line: 'M-60 0H-39M-39 -9H-15M-39 9H-15M-39 -9V9M15 -9H39V9H15M39 0H60M-18 0a18 18 0 1 0 36 0a18 18 0 1 0 -36 0',
  NJunction: 'M-60 0H60M0 -60V0M-4 0a4 4 0 1 0 8 0a4 4 0 1 0 -8 0',
  VolumeClosed: inlet + circle,
  VolumeOpen: 'M-60 0H-27V24H27V-17M-20 3q10 -7 20 0t20 0',
  OpenTank: tank,
  Tank: tank + 'M-15 19V-19',
  CircuitTank: 'M-60 0H-31V21H31V0H60M-31 0V-20M31 0V-20M-23 -5H23M-14 4H14',
  Accumulator: 'M-60 0H-32a16 19 0 0 1 16 -19H16a16 19 0 0 1 0 38H-16a16 19 0 0 1 -16 -19M0 -19V19M0 0L16 -19M0 0L16 19',
  AirChamber: piston + 'M-30 -11L-14 10M-14 -11L-30 10',
  FluidPower2MechTrans: piston + 'M-30 60V20',
  DoubleActingCylinder: piston + chambers,
  CylinderCushion: piston + chambers + 'M-32 -10H-4M4 -10H32M-32 10H-4M4 10H32',
  MechanicalPumpLosses: circle + 'M-12 -13L12 13M-12 13L12 -13',
  FluidPower2MechRotConst: pump + pumpArrow + 'M-8 10L0 22L8 10Z',
  HydrodynamicRotor: pump + 'M-6 0a6 6 0 1 0 12 0a6 6 0 1 0 -12 0' +
    'M6 0Q15 0 18 10M3 5Q7 13 0 21M-3 5Q-7 13 -18 10' +
    'M-6 0Q-15 0 -18 -10M-3 -5Q-7 -13 0 -21M3 -5Q7 -13 18 -10',
  ConstantDisplacementPump: pump + pumpArrow,
  PCLSPumpSignalControlled: pump + pumpArrow + variable + compensator,
  PCLSPump: pump + pumpArrow + variable + compensator + 'M-60 -30H-43',
  HydraulicMotor: pump + motorArrow,
  HydraulicDiscBrake: 'M0 -60V-36H-30V-11H-18V-25H-30M0 -36H25V0M18 -18H25' +
    'M-18 -28H-10V-8H-18ZM10 -28H18V-8H10Z',
  CheckValve: check,
  ReliefValve: valve + spring + 'M-34 0V-29H0V-19',
  Anticavitation_ReliefValve: valve + spring + 'M-34 0V-30H-7M34 0V-30H11M11 -40L1 -30L11 -20M-10 -30a6 6 0 1 0 12 0a6 6 0 1 0 -12 0',
  OpenCircuit: 'M-60 0H-19M-19 -17V17M60 0H19M19 -17V17',
  ShuttleValve: 'M-60 0H-27V-16H27V16H-27V0M27 0H60M0 -60V-16M-24 0a12 12 0 1 0 24 0a12 12 0 1 0 -24 0',
  PostPCValve: valve + pilot + spring + 'M34 0V-29H9V-19',
  CounterbalanceValve: valve + pilot + spring + 'M-34 0V29H0V19M-6 -29L0 -21L6 -29',
  V4_3CC: four + closed,
  V4_3CCRegenerative: fourPorts + housing + regenerative + crossed + closed,
  V4_3CCLSHydAntiCavitation: four + closed + sensing,
  V4_3OC: four + open,
  V4_3OCFloat: four + 'M-9 -16V-5H9V-16M-9 16V5H9V16',
  V4_3Float: four + 'M-9 -16V-3H9V-16M9 -3V16M-9 16V7m-5 0h10',
  V4_3OCTandem: four + tandem,
  V6_3OC: six + openSix,
  V6_3CCLS: six + sensedSix,
  SV6_3CCParallel: spool + work + closed + loadLines,
  SV6_3OCParallel: section + tandem + 'M-50 -30H50M-9 16V30M9 16V30',
  SV6_3OCSeries: section + tandem + 'M-50 -30L-38 -16M50 -30V0M9 16V23H60V0',
  SV6_3OCTandem: section + tandem + 'M-50 -30L-38 -16M50 -30V0M9 16V30',
};
export type LiquidKind = keyof typeof liquidSymbols;

export function isLiquid(type: string): type is LiquidKind {
  return Object.hasOwn(liquidSymbols, type);
}

export function hasRotaryShaft(type: LiquidKind) {
  return type === 'ConstantDisplacementPump' || type === 'PCLSPump' || type === 'PCLSPumpSignalControlled'
    || type === 'HydraulicMotor' || type === 'TLHydraulicMotor' || type === 'FluidPower2MechRotConst'
    || type === 'HydrodynamicRotor' || type === 'HydraulicDiscBrake' || type === 'TPTurbine';
}

export function hasCrossPins(type: LiquidKind) {
  return hasRotaryShaft(type) || type === 'TLMechanicalValve' || type === 'GasCompressor' || type === 'GasTurbine'
    || type === 'GasNozzle';
}

export function isCylinder(type: LiquidKind) {
  return type === 'FluidPower2MechTrans' || type === 'DoubleActingCylinder' || type === 'CylinderCushion';
}

export function hasFluidHeatPort(type: LiquidKind) {
  return type === 'GasChamber' || type === 'TLChamber' || type === 'TPChamber' || type === 'TPReceiverAccumulator';
}

export function auxiliaryLeads(type: LiquidKind, cls: string) {
  if (type === 'GasNozzle') {
    return `<path${cls} data-domain="translational" stroke="var(--wire)" d="M0 -60V-13.625M0 13.625V60"/>`;
  }
  if (type === 'GasCompressor' || type === 'GasTurbine') {
    return `<path${cls} data-domain="rotational" stroke="var(--wire)" d="M0 -60V-20.5M0 20.5V60"/>`;
  }
  if (type === 'GasCombustor') {
    return `<path${cls} data-domain="thermalLiquid" stroke="var(--wire)" d="M0 22V60"/>`;
  }
  if (hasFluidHeatPort(type)) {
    const base = type === 'TPReceiverAccumulator' ? 32 : type === 'GasChamber' ? 23 : 24;
    return `<path${cls} data-domain="thermal" stroke="var(--wire)" d="M0 ${base}V60"/>`;
  }
  if (hasRotaryShaft(type) || type === 'MechanicalPumpLosses') {
    // The brake shaft ends at the disc between the pads. Its support attaches to the caliper.
    const shaft = type === 'HydraulicDiscBrake' ? 'M-60 0H-4M-4 -28H4V28H-4Z' : inlet;
    return `<path${cls} data-domain="rotational" stroke="var(--wire)" d="${shaft + outlet}"/>`;
  }
  if (type === 'TLMechanicalValve') {
    return `<path${cls} data-domain="translational" stroke="var(--wire)" d="M0 -60V0M-12 21H12M0 21V60"/>`;
  }
  if (isCylinder(type) || type === 'AirChamber') {
    return `<path${cls} data-domain="translational" stroke="var(--wire)" d="M-60 0H-40M4 0H60"/>`;
  }
  return '';
}

export function liquidPin(type: LiquidKind, pin: string) {
  if (pin === 'heatPort' || pin === 'fuel') return { x: 0, y: -60 };
  if (isGas(type) && (pin === 'p' || pin === 'n')) return { x: 0, y: pin === 'p' ? -60 : 60 };
  if (type === 'TLMechanicalValve' && (pin === 'p' || pin === 'n')) return { x: 0, y: pin === 'p' ? 60 : -60 };
  if (type === 'TPReceiverAccumulator') {
    return { x: pin.startsWith('A') ? -60 : 60, y: pin.endsWith('V') ? 20 : -20 };
  }
  if (hasRotaryShaft(type)) {
    if (pin === 'LS') return { x: -60, y: 30 };
    if (pin === 'A' || pin === 'B') return { x: 0, y: pin === 'A' ? 60 : -60 };
  }
  if (isCylinder(type) || type === 'AirChamber') {
    if (pin === 'A' || pin === 'B') return { x: pin === 'A' ? -30 : 30, y: -60 };
    return { x: pin === 'p' ? 60 : -60, y: 0 };
  }
  if (type.startsWith('SV6_')) {
    if (pin === 'A' || pin === 'B') return { x: pin === 'A' ? -30 : 30, y: 70 };
    const lines = type === 'SV6_3CCParallel' ? ['LS', 'P1', 'T2', 'LS1'] : ['P1', 'P2', 'T2'];
    const index = lines.indexOf(pin.replace(/in|out/, ''));
    return { x: pin.includes('in') ? -90 : 90, y: ((lines.length - 1) / 2 - index) * (lines.length === 4 ? 40 : 30) };
  }
  if (type.startsWith('V4_') || type.startsWith('V6_')) {
    if (pin === 'LS') return { x: -80, y: 0 };
    if (pin === 'A' || pin === 'B') return { x: pin === 'A' ? -30 : 30, y: 70 };
    if (type.startsWith('V4_')) return { x: pin === 'P' ? -30 : 30, y: -70 };
    return { x: -60 + 40 * ['P1', 'P2', 'T2', 'T1'].indexOf(pin), y: -80 };
  }
  if (pin === 'C' || pin === 'LS') return { x: 0, y: 60 };
  return { x: pin === 'A' || pin === 'p' ? -60 : 60, y: 0 };
}

export function liquidViewBox(type: LiquidKind) {
  if (hasFluidHeatPort(type) || type === 'GasCombustor') return '-66 -38 132 104';
  if (type.startsWith('SV6_')) return '-96 -78 192 144';
  if (type.startsWith('V6_') || type.startsWith('V4_')) return '-87 -78 174 166';
  if (hasCrossPins(type)) return '-66 -66 132 132';
  if (isCylinder(type)) return '-66 -34 132 100';
  if (['ShuttleValve', 'NJunction', 'CounterbalanceValve', 'PostPCValve'].includes(type)) return '-66 -66 132 112';
  if (type === 'Tank' || type === 'OpenTank') return '-66 -68 132 72';
  if (type === 'Anticavitation_ReliefValve') return '-66 -44 132 68';
  return '-66 -36 132 72';
}
