import { t } from './i18n.js';

export const labels = {
  get ConstantVoltage() { return t('editor.block.ConstantVoltage'); },
  get ConstantCurrent() { return t('editor.block.ConstantCurrent'); },
  get SineVoltage() { return t('editor.block.SineVoltage'); },
  get PulseGenerator() { return t('editor.block.PulseGenerator'); },
  get TriangleGenerator() { return t('editor.block.TriangleGenerator'); },
  get IdealOpAmp() { return t('editor.block.IdealOpAmp'); },
  get Comparator() { return t('editor.block.Comparator'); },
  get MOSFET() { return t('editor.block.MOSFET'); },
  get MOSFETWithHeat() { return t('editor.block.MOSFETWithHeat'); },
  get IGBT() { return t('editor.block.IGBT'); },
  get IGBTWithHeat() { return t('editor.block.IGBTWithHeat'); },
  get Thyristor() { return t('editor.block.Thyristor'); },
  get ThyristorWithHeat() { return t('editor.block.ThyristorWithHeat'); },
  get DCMotor() { return t('editor.block.DCMotor'); },
  get StepperMotor() { return t('editor.block.StepperMotor'); },
  get PMSM() { return t('editor.block.PMSM'); },
  get BLDC() { return t('editor.block.BLDC'); },
  get InductionMotor() { return t('editor.block.InductionMotor'); },
  get GroundedNeutral() { return t('editor.block.GroundedNeutral'); },
  get PhasePermute() { return t('editor.block.PhasePermute'); },
  get PhaseSplitter() { return t('editor.block.PhaseSplitter'); },
  get DeltaConnectedLoad() { return t('editor.block.DeltaConnectedLoad'); },
  get WyeConnectedLoad() { return t('editor.block.WyeConnectedLoad'); },
  get ThreePhaseRLC() { return t('editor.block.ThreePhaseRLC'); },
  get ThreePhaseTransmissionLine() { return t('editor.block.ThreePhaseTransmissionLine'); },
  get ThreePhaseVoltageSource() { return t('editor.block.ThreePhaseVoltageSource'); },
  get SineCurrent() { return t('editor.block.SineCurrent'); },
  get IdealDiode() { return t('editor.block.IdealDiode'); },
  get IdealClosingSwitch() { return t('editor.block.IdealClosingSwitch'); },
  get Resistor() { return t('editor.block.Resistor'); },
  get Capacitor() { return t('editor.block.Capacitor'); },
  get Inductor() { return t('editor.block.Inductor'); },
  get Transformer() { return t('editor.block.Transformer'); },
  get TransmissionLine() { return t('editor.block.TransmissionLine'); },
  get Diode() { return t('editor.block.Diode'); },
  get DiodeWithHeat() { return t('editor.block.DiodeWithHeat'); },
  get ZenerDiode() { return t('editor.block.ZenerDiode'); },
  get ZenerDiodeWithHeat() { return t('editor.block.ZenerDiodeWithHeat'); },
  get Ground() { return t('editor.block.Ground'); },
  get ResistorWithHeatTransfer() { return t('editor.block.ResistorWithHeatTransfer'); },
  get TemperatureSource() { return t('editor.block.TemperatureSource'); },
  get HeatFlowRateSource() { return t('editor.block.HeatFlowRateSource'); },
  get ConductiveHeatTransfer() { return t('editor.block.ConductiveHeatTransfer'); },
  get ConvectiveHeatTransfer() { return t('editor.block.ConvectiveHeatTransfer'); },
  get RadiativeHeatTransfer() { return t('editor.block.RadiativeHeatTransfer'); },
  get PerfectInsulator() { return t('editor.block.PerfectInsulator'); },
  get ThermalMass() { return t('editor.block.ThermalMass'); },
  get ThermalResistance() { return t('editor.block.ThermalResistance'); },
  get ThermalReference() { return t('editor.block.ThermalReference'); },
  get Mass() { return t('editor.block.Mass'); },
  get TranslationalSpring() { return t('editor.block.TranslationalSpring'); },
  get TranslationalDamper() { return t('editor.block.TranslationalDamper'); },
  get TranslationalInerter() { return t('editor.block.TranslationalInerter'); },
  get TranslationalReference() { return t('editor.block.TranslationalReference'); },
  get TranslationalFreeEnd() { return t('editor.block.TranslationalFreeEnd'); },
  get TranslationalHardStop() { return t('editor.block.TranslationalHardStop'); },
  get TranslationalFriction() { return t('editor.block.TranslationalFriction'); },
  get ForceSource() { return t('editor.block.ForceSource'); },
  get TranslationalVelocitySource() { return t('editor.block.TranslationalVelocitySource'); },
  get TranslationalMultibodyInterface() { return t('editor.block.TranslationalMultibodyInterface'); },
  get Inertia() { return t('editor.block.Inertia'); },
  get RotationalSpring() { return t('editor.block.RotationalSpring'); },
  get RotationalDamper() { return t('editor.block.RotationalDamper'); },
  get RotationalInerter() { return t('editor.block.RotationalInerter'); },
  get RotationalReference() { return t('editor.block.RotationalReference'); },
  get RotationalFreeEnd() { return t('editor.block.RotationalFreeEnd'); },
  get RotationalHardStop() { return t('editor.block.RotationalHardStop'); },
  get RotationalFriction() { return t('editor.block.RotationalFriction'); },
  get TorqueSource() { return t('editor.block.TorqueSource'); },
  get AngularVelocitySource() { return t('editor.block.AngularVelocitySource'); },
  get RotationalMultibodyInterface() { return t('editor.block.RotationalMultibodyInterface'); },
  get WorldForce() { return t('editor.block.WorldForce'); },
  get WorldTorque() { return t('editor.block.WorldTorque'); },
  get PropellerForce() { return t('editor.block.PropellerForce'); },
  get Prismatic() { return t('editor.block.Prismatic'); },
  get Revolute() { return t('editor.block.Revolute'); },
  get Cylindrical() { return t('editor.block.Cylindrical'); },
  get Universal() { return t('editor.block.Universal'); },
  get Planar() { return t('editor.block.Planar'); },
  get Spherical() { return t('editor.block.Spherical'); },
  get FixedTranslation() { return t('editor.block.FixedTranslation'); },
  get FixedRotation() { return t('editor.block.FixedRotation'); },
  get ContactForce() { return t('editor.block.ContactForce'); },
  get Body() { return t('editor.block.Body'); },
  get Fixed() { return t('editor.block.Fixed'); },
  get Port() { return t('editor.block.Port'); },
  get Subsystem() { return t('editor.block.Subsystem'); },
};
export type Kind = keyof typeof labels;

// Each thermal variant reuses the electrical symbol. The port coordinates
// follow the diagram (+Y up), while the lead is drawn in SVG (+Y down).
const diodeHeat = { port: { x: 0, y: 60 }, lead: 'M0 -11V-60M-6 -37l6 -8 6 8' } as const;
export const heatDevices = {
  ResistorWithHeatTransfer: { base: 'Resistor', port: { x: 0, y: 60 }, lead: 'M0 -14V-60M-6 -37l6 -8 6 8' },
  DiodeWithHeat: { base: 'Diode', ...diodeHeat },
  ZenerDiodeWithHeat: { base: 'ZenerDiode', ...diodeHeat },
  MOSFETWithHeat: { base: 'MOSFET', port: { x: 60, y: 0 }, lead: 'M0 0H60M37 -6l8 6 -8 6' },
  IGBTWithHeat: { base: 'IGBT', port: { x: 60, y: 0 }, lead: 'M19 0H60M37 -6l8 6 -8 6' },
  ThyristorWithHeat: { base: 'Thyristor', port: { x: 0, y: -60 }, lead: 'M0 11V60M-6 37l6 8 6 -8' },
} as const;

export function hasHeatPort(type: Kind): type is keyof typeof heatDevices {
  return type in heatDevices;
}

export function baseDevice(type: Kind) {
  return hasHeatPort(type) ? heatDevices[type].base : type;
}

export function parameterKey(type: Kind, name: string) {
  const source = hasHeatPort(type) && (name === 'tau' || name === 'delaySteps')
    ? 'ResistorWithHeatTransfer' : baseDevice(type);
  return `editor.parameter.${source}.${name}`;
}

export function isMultibodyInterface(type: Kind) {
  return type === 'TranslationalMultibodyInterface' || type === 'RotationalMultibodyInterface' || type === 'PropellerForce';
}

const motorM = 'M-10 5V-15L0 0L10 -15V5';
const motorSine = 'M-11 13q5 -7 11 0t11 0';
const threePhaseMarks = {
  PMSM: motorM + motorSine,
  BLDC: motorM + 'M-13 13l2 4h9l4 -8h9l2 4',
  InductionMotor: 'M-13 -15V5M-5 5V-15L4 0L13 -15V5' + motorSine,
};

export function isThreePhaseMotor(type: Kind): type is keyof typeof threePhaseMarks {
  return type in threePhaseMarks;
}

export function isRLC(type: Kind) {
  return type === 'DeltaConnectedLoad' || type === 'WyeConnectedLoad' || type === 'ThreePhaseRLC';
}

export function isThreePhasePower(type: Kind) {
  return isRLC(type) || type === 'ThreePhaseVoltageSource' || type === 'ThreePhaseTransmissionLine';
}

// Controller and waveform labels distinguish line-to-line voltages and line ends.
export function signalLabel(type: Kind, key: string) {
  if (type === 'DeltaConnectedLoad' && /^v[abc]$/.test(key)) return 'delta_' + key;
  if (type === 'TransmissionLine' || (type === 'ThreePhaseTransmissionLine' && !key.endsWith('2'))) {
    return 'line_' + key;
  }
  return key;
}

export function hasSplitFrame(type: Kind) {
  return type === 'DCMotor' || isThreePhaseMotor(type) || isMultibodyInterface(type);
}

// These symbols use the same square footprint with horizontal leads at the corners.
export function hasCornerPins(type: Kind) {
  return type === 'Transformer' || type === 'StepperMotor';
}

// Large symbols keep both captions clear of the leads.
export function largeSymbolCaption(type: Kind, angle: number) {
  if (hasCornerPins(type)) return angle % 180 ? 'side' : 'center';
  if (hasSplitFrame(type)) return angle % 180 ? 'center' : 'side';
}

export const multibodyKinds = new Set<Kind>([
  'WorldForce', 'WorldTorque', 'Prismatic', 'Revolute', 'Cylindrical', 'Universal', 'Planar', 'Spherical',
  'FixedTranslation', 'FixedRotation', 'Body', 'Fixed', 'ContactForce',
]);

// Keep both names searchable regardless of the current display language.
export function blockNames(type: Kind) {
  const key = 'editor.block.' + type;
  const ja = t(key, {}, 'ja');
  const alias = type === 'ThreePhaseVoltageSource' ? ' Three-Phase Voltage Source' : '';
  return ja + ' ' + t(key, {}, 'en') + (ja.includes(' ') ? ' ' + ja.replaceAll(' ', '') : '') + alias;
}

const source = 'M-60 0H-27M27 0H60M-27 0a27 27 0 1 0 54 0a27 27 0 1 0 -54 0';
const loadBox = 'M-60 0H-27M-27 -24H27V24H-27Z';
const powerMarks: Partial<Record<Kind, string>> = {
  DeltaConnectedLoad: 'M0 -16L17 13H-17Z',
  WyeConnectedLoad: 'M-15 -14L0 0L15 -14M0 0V16',
  ThreePhaseVoltageSource: 'M-15 -10q7.5 -10 15 0t15 0M-15 0q7.5 -10 15 0t15 0M-15 10q7.5 -10 15 0t15 0',
};
const voltageSource = source + 'M-48 -14h12m-6-6v12';
const sine = 'M-19 0C-14 -19 -5 -19 0 0S14 19 19 0';
const ground = 'M-60 0H-30M-30-36V36M-18-24V24M-6-12V12';
// Positive current enters p (on the left before rotation) and exits n.
const current = source + 'M0 -27V27M35 -7L50 0L35 7';
const resistor = 'M-60 0h24M-36-14h72v28h-72ZM36 0h24';
const diode = 'M-60 0H-17M-17-21 17 0-17 21ZM17-21V21M17 0H60';
const amplifier = 'M-30 -32V32L30 0ZM30 0H60';
const transfer = 'M-60 0H-34M34 0H60M-34 -22V22M34 -22V22';
const shaft = 'M-60 0H-34M34 0H60';
const support = 'M-60 0H-26M-26 -29V29M-26 -28l14 10m-14 2 14 10m-14 2 14 10m-14 2 14 10m-14 2 14 10';
const wheel = 'M-19 0a19 19 0 1 0 38 0a19 19 0 1 0 -38 0M-7 0a7 7 0 1 0 14 0a7 7 0 1 0 -14 0';
const rotation = 'M-14 -2a14 14 0 1 1 8 15M-22 -9l8 9 8 -9';
// Each domain occupies one column with a lead above and below the enclosure.
const leftFrame = 'M-30 -70V-40M-30 70V40M0 -40H-60V40H0';
const rightFrame = 'M30 -70V-40M30 70V40M0 -40H60V40H0';
const motor = leftFrame + 'M-26 0a26 26 0 1 0 52 0a26 26 0 1 0 -52 0';
const stepperWinding = 'h36v2' + 'a8 6 0 0 1 0 12'.repeat(3) + 'v2h-36';
const rotationalDrive = leftFrame + 'M-45 0a15 15 0 1 1 9 14M-52 -7L-45 1L-38 -7';
const interfaceRight = rightFrame + 'Z' +
  'M30 -20L48 -10V10L30 20L12 10V-10ZM12 -10L30 0L48 -10M30 0V20';
const propellerRight = rightFrame + 'ZM25 0a5 5 0 1 0 10 0a5 5 0 1 0 -10 0' +
  'M34 -3C40 -11 56 -12 54 -4Q52 -1 35 1M31 5C35 14 27 29 21 23Q20 20 27 4M25 -2C16 -3 7 -17 15 -19Q18 -19 29 -5';
// Array indices are the Body.shape values in diagram.json.
export const bodyShapes = [
  { label: 'editor.mb.box', size: 'editor.mb.size',
    path: 'M-60 0H-27M0 -29L27 -15V15L0 29L-27 15V-15ZM-27 -15L0 -1L27 -15M0 -1V29' },
  { label: 'editor.mb.cylinder', size: 'editor.mb.cylinderSize',
    path: 'M-60 0H-24M-24 -17a24 9 0 1 0 48 0a24 9 0 1 0 -48 0V17a24 9 0 0 0 48 0V-17' },
  { label: 'editor.mb.sphere', size: 'editor.mb.sphereSize', hint: 'editor.mb.sphereHint',
    path: 'M-60 0H-27a27 27 0 1 0 54 0a27 27 0 1 0 -54 0M-27 0a27 9 0 0 0 54 0M0 -27a11 27 0 0 1 0 54' },
  { label: 'editor.mb.import', size: 'editor.mb.meshSize', imported: true,
    path: 'M-60 0H-27M-27 12V-11L-5 -29L25 -17L29 10L2 28ZM-27 -11L0 0L25 -17M-5 -29L0 0L2 28M-27 12L0 0L29 10' },
];
const symbols: Record<ReturnType<typeof baseDevice>, string> = {
  ConstantVoltage: 'M-60 0H-6M-6-30V30M6-16V16M6 0H60M-32-16h12m-6-6v12',
  ConstantCurrent: current,
  SineVoltage: voltageSource + sine,
  PulseGenerator: voltageSource,
  TriangleGenerator: voltageSource,
  IdealOpAmp: amplifier + 'M-60 -20H-30M-60 20H-30M-24 -16H-14M-19 -21V-11',
  Comparator: amplifier + 'M-60 0H-30M-20 8H-8V-8H4M0 16V60',
  MOSFET: 'M0 -60V-19H-20M0 60V0H-20M-10 -5L-20 0L-10 5M0 19H-20' +
    'M-20 -24V-14M-20 -5V5M-20 14V24M-29 -21V21M-60 0H-29',
  IGBT: 'M-41 0a30 30 0 1 0 60 0a30 30 0 1 0 -60 0M-60 0H-29M-29 -15V15M-20 -18V18' +
    'M0 -60V-22L-20 -5M-20 5L0 22V60M-14 17L-2 20L-7 9',
  Thyristor: diode + 'M17 -11L30 -24V-60',
  DCMotor: motor,
  StepperMotor: 'M-60 -60' + stepperWinding + 'M-60 20' + stepperWinding +
    'M-14 0a23 23 0 1 0 46 0a23 23 0 1 0 -46 0',
  PMSM: motor,
  BLDC: motor,
  InductionMotor: motor,
  GroundedNeutral: ground,
  PhasePermute: loadBox + 'M27 0H60',
  PhaseSplitter: 'M-60 0H20M-22 0L20 -30M-22 0L20 30',
  DeltaConnectedLoad: loadBox,
  WyeConnectedLoad: loadBox,
  ThreePhaseRLC: 'M-60 0H-38M-38 -20H38V20H-38ZM38 0H60M-32 0h5v-7h14V7h-14V0M-13 0h6' +
    'a5 7 0 0 1 10 0a5 7 0 0 1 10 0H19M19 -10V10M26 -10V10M26 0H32',
  ThreePhaseTransmissionLine: loadBox + 'M27 0H60',
  ThreePhaseVoltageSource: 'M60 0H27a27 27 0 1 0 -54 0a27 27 0 1 0 54 0',
  SineCurrent: current + sine,
  IdealClosingSwitch: 'M-60 0H-28a4 4 0 1 0 8 0a4 4 0 1 0 -8 0M60 0H28a4 4 0 1 0 -8 0a4 4 0 1 0 8 0',
  Resistor: resistor,
  Capacitor: 'M-60 0H-7M-7-26V26M7-26V26M7 0H60',
  Inductor: 'M-60 0H-40a10 11 0 0 1 20 0a10 11 0 0 1 20 0a10 11 0 0 1 20 0a10 11 0 0 1 20 0H60',
  Transformer: 'M-60 -60H-24V-48' + 'a13 12 0 0 1 0 24'.repeat(4) + 'V60H-60' +
    'M60 -60H24V-48' + 'a13 12 0 0 0 0 24'.repeat(4) + 'V60H60M24 0H60M-4 -48V48M4 -48V48',
  TransmissionLine: 'M-60 -30H-18V-16' + 'a6 7 0 0 1 12 0'.repeat(3) +
    'V-30H60M-60 30H60M30 -30V-4M22 -4H38M22 4H38M30 4V30',
  Diode: diode,
  ZenerDiode: diode + 'M17 -21l11 -6M17 21l-11 6',
  IdealDiode: diode,
  Ground: ground,
  TemperatureSource: source + 'M-5 4V-12a5 5 0 0 1 10 0V4a8 8 0 1 1 -10 0M0 -4V11M9 -11h6M9 -5h4M-47 -14h12m-6 -6v12M36 -14h12',
  HeatFlowRateSource: source + 'M-17 0H17M4 -12L17 0 4 12',
  ConductiveHeatTransfer: transfer + 'M-22 -22V22M-10 -22V22M2 -22V22M14 -22V22M26 -22V22',
  ConvectiveHeatTransfer: transfer + 'M-21 -12q9 -8 21 0t21 0M-21 0q9 -8 21 0t21 0M-21 12q9 -8 21 0t21 0',
  RadiativeHeatTransfer: transfer + 'M-23 0H-9M-23 0l12 -12M-23 0l12 12M0 -11Q9 0 0 11M12 -19Q27 0 12 19',
  PerfectInsulator: 'M-60 0H-15M-15 -26H15V26H-15ZM-15 -11L0 -26M-15 4L15 -26M-15 19L15 -11M-7 26L15 4M8 26L15 19',
  ThermalMass: 'M-60 0H-27M-27 -19H17V25H-27ZM-27 -19l11 -9H28V16L17 25M17 -19l11 -9M3 -6a11 11 0 1 0 0 17',
  ThermalResistance: 'M-60 0H-40L-32 -16-16 16 0 -16 16 16 32 -16 40 0H60',
  ThermalReference: 'M-60 0H-31M-31 -24V24L-4 0Z',
  Mass: shaft + 'M-34 -24H34V11H-34ZM-24 18a6 6 0 1 0 12 0a6 6 0 1 0 -12 0M12 18a6 6 0 1 0 12 0a6 6 0 1 0 -12 0M-39 25H39',
  TranslationalSpring: 'M-60 0H-40L-32 -18-16 18 0 -18 16 18 32 -18 40 0H60',
  TranslationalDamper: shaft + 'M24 -19H-34V19H24M6 -14V14M6 0H34',
  TranslationalInerter: shaft + 'M-34 0V-22H19M-19 22H34V0' + wheel,
  TranslationalReference: support,
  TranslationalFreeEnd: 'M-60 0H-15M-15 0a15 15 0 1 0 30 0a15 15 0 1 0 -30 0',
  TranslationalHardStop: 'M-60 0H0M0 -17V17M-25 -17V-26H25V26H-25V17M25 0H60',
  TranslationalFriction: 'M-60 0H-28V-21H19V0M29 0H60M29 0V21H-18V0H29M-28 0H-18M-15 -15l8 9M0 -15l8 9',
  ForceSource: source + 'M16 0H-16L-5 -11M-16 0L-5 11',
  TranslationalVelocitySource: source + 'M-11 -7L0 15 11 -7M-11 -15H11L6 -20',
  TranslationalMultibodyInterface: leftFrame + 'M-48 0H-12M-22 -10L-12 0L-22 10M-38 -10L-48 0L-38 10',
  Inertia: 'M-60 0H-23M23 0H60M-23 0a8 25 0 0 1 8 -25H15a8 25 0 1 1 0 50H-15a8 25 0 0 1 -8 -25M15 -25a8 25 0 1 0 0 50',
  RotationalSpring: 'M-60 0H-41C-37 -26 -13 -26 -18 0S-34 26 -29 0S-3 -26 -8 0S-24 26 -19 0S7 -26 2 0S-14 26 -9 0S17 -26 12 0S-4 26 1 0S27 -26 22 0S6 26 11 0S37 -26 32 0H60',
  RotationalDamper: 'M-60 0H-25M25 0H60M-25 0a25 25 0 1 0 50 0a25 25 0 1 0 -50 0M-9 0a9 9 0 1 0 18 0a9 9 0 1 0 -18 0M-25 0H-13M6 -6L16 -16M-6 6L-16 16',
  RotationalInerter: shaft + 'M-34 -21V21M34 -21V21M-34 0H-19M19 0H34' + wheel,
  RotationalReference: support + 'M-43 -18a7 18 0 1 0 0 36a7 18 0 1 0 0 -36',
  RotationalFreeEnd: 'M-60 0H-19' + wheel,
  RotationalHardStop: 'M-60 0H-25M25 0H60M-18 -18a25 25 0 1 0 36 0M-18 -18l9 9m27 -9-9 9M0 -24V6M-6 0H6',
  RotationalFriction: 'M-60 0H-18M18 0H60M-18 -23H-4V23H-18ZM4 -23H18V23H4ZM-18 -10l14 -10m-14 26 14 -10m-14 26 14 -10',
  TorqueSource: source + rotation,
  RotationalMultibodyInterface: rotationalDrive,
  PropellerForce: rotationalDrive,
  WorldForce: 'M-29 -25H28V25H-29ZM28 0H60M-17 0H16L5 -11M16 0L5 11',
  WorldTorque: 'M-29 -25H28V25H-29ZM28 0H60' + rotation,
  Prismatic: 'M-60 0H-34V-13H0V13H-34V0M0 -6H33V6H0M33 0H60M-14 -23H28M-8 -29L-14 -23L-8 -17M22 -29L28 -23L22 -17',
  Revolute: 'M-60 0H-18M18 0H60M-18 0a18 18 0 1 0 36 0a18 18 0 1 0 -36 0M-6 0a6 6 0 1 0 12 0a6 6 0 1 0 -12 0M-23 15A28 28 0 0 1 19 -20L7 -19M19 -20L17 -31',
  Cylindrical: 'M-60 0H-33V-14H1V14H-33V0M1 -6H34V6H1M34 0H60M-27 -25H6M-21 -31L-27 -25L-21 -19M0 -31L6 -25L0 -19M17 -16a8 16 0 1 1 -6 27l-2 10m2 -10 10 4',
  Universal: 'M-60 0H-33Q-32 -22 -14 -22H0V-10H-15V10H0V22H-14Q-32 22 -33 0M60 0H33L17 -24H6L15 -6H0V6H15L6 24H17L33 0M0 -10V10M-15 0H0',
  Planar: 'M-60 0H-30L-39 17H21L39 -17H-21L-30 0M29 0H60M-18 0H18M11 -6L18 0L11 6M-13 24L12 -24L3 -20M12 -24L14 -15',
  Spherical: 'M-60 0H-20M-20 0a20 20 0 1 0 40 0a20 20 0 1 0 -40 0M-20 0a20 7 0 1 0 40 0a20 7 0 1 0 -40 0M0 -20a7 20 0 1 0 0 40a7 20 0 1 0 0 -40M0 -28a28 28 0 0 1 0 56M28 0H60',
  FixedTranslation: 'M-60 0H-35V17H-24M-24 4V25M-24 17H-11M24 -17V-30M24 -17H35V0H60M-24 17L24 -17L11 -17M24 -17L19 -5',
  FixedRotation: 'M-60 0H-32V19H0V-24M0 19L31 -12H40V0H60M0 -12A31 31 0 0 1 22 -3L12 -2M22 -3L20 -13',
  ContactForce: 'M-60 0H-37V-23H-24V23H-37V0M60 0H37V-23H24V23H37V0M-24 0H24M-14 -9L-24 0L-14 9M14 -9L24 0L14 9',
  Body: bodyShapes[0].path,
  Fixed: 'M0 -30V30M0 -12L-30 -30M0 0L-30 -18M0 12L-30 -6M0 24L-30 6M0 0H60',
  AngularVelocitySource: source + 'M-17 -9C-22 13 -5 21 0 5C5 21 22 13 17 -9M0 5V-5',
  Port: 'M-60 0H-34L-17 -17H32V17H-17L-34 0M-14 0a5 5 0 1 0 10 0a5 5 0 1 0 -10 0M-4 0H8M8 0a5 5 0 1 0 10 0a5 5 0 1 0 -10 0',
  Subsystem: 'M-60 0H-42V-30H42V30H-42V0M42 0H60M-26 -12H-8V6H-26ZM8 -6H26V12H8ZM-8 -3H0V3H8',
};

export function isReference(type: Kind) {
  return type === 'Ground' || type === 'GroundedNeutral' || type === 'ThermalReference'
    || type === 'TranslationalReference' || type === 'RotationalReference';
}

// Reference pins and the heated resistor's p pin face up at 0°.
export function symbolRotation(type: Kind, angle = 0) {
  return isReference(type) || type === 'ResistorWithHeatTransfer' ? (angle + 270) % 360 : angle;
}

export function symbolViewBox(type: Kind) {
  if (hasSplitFrame(type)) return '-66 -80 132 160';
  if (hasCornerPins(type)) return '-66 -66 132 132';
  if (type === 'ResistorWithHeatTransfer') return '-40 -68 132 136';
  if (type === 'DiodeWithHeat' || type === 'ZenerDiodeWithHeat' || type === 'Thyristor') return '-66 -68 132 104';
  if (hasHeatPort(type)) return '-66 -68 132 136';
  if (type === 'Comparator') return '-66 -36 132 104';
  if (type === 'MOSFET' || type === 'IGBT') return '-86 -68 132 136';
  return isReference(type) ? '-66 -68 132 72' : '-66 -36 132 72';
}

export function symbol(type: Kind, vertical = false, closed = false) {
  const path = symbols[baseDevice(type)];
  if (type === 'IdealClosingSwitch') return path + (closed ? 'M-20 0H20' : 'M-21 -2L24 -25');
  if (type === 'IdealOpAmp') return path + (vertical ? 'M-19 11V21' : 'M-24 16H-14');
  if (type === 'ConstantVoltage') return path + (vertical ? 'M26-22v12' : 'M20-16h12');
  const minus = vertical ? 'M42 -20v12' : 'M36 -14h12';
  if (type === 'SineVoltage') return path + minus;
  if (type === 'PulseGenerator') return path + minus + (vertical
    ? 'M10 18V9H-10V-9H10V-18'
    : 'M-18 10H-9V-10H9V10H18');
  if (type === 'TriangleGenerator') return path + minus + (vertical
    ? 'M0 -20L12 -10L-12 10L0 20'
    : 'M-20 0L-10 -12L10 12L20 0');
  return path;
}

export function shape(type: Kind, angle: number, { mini, parameters, flipped }: {
  mini?: boolean; parameters?: Record<string, number>; flipped?: boolean;
}) {
  const cls = mini ? '' : ' class="symbol"';
  let path = type === 'Body' ? bodyShapes[parameters?.shape ?? 0].path
    : symbol(type, angle % 180 !== 0, parameters?.control === 1);
  if (type === 'TransmissionLine' && parameters?.model !== 1) path += 'M-30 -30V-4M-38 -4H-22M-38 4H-22M-30 4V30';
  const body = `<path${cls} d="${path}"/>`;
  if (type === 'Transformer') {
    return body + '<g fill="var(--wire)" stroke="none"><circle cx="-31" cy="-36" r="4"/><circle cx="31" cy="-36" r="4"/></g>';
  }
  if (hasHeatPort(type)) return body + `<path class="heat-lead" d="${heatDevices[type].lead}"/>`;
  const powerMark = type === 'ThreePhaseTransmissionLine'
    ? (parameters?.model === 1 ? 'M-10 -14V14H12' : 'M-18 -12H18M-11 -12V14M11 -12V14')
    : powerMarks[type];
  if (powerMark) {
    const neutral = type === 'ThreePhaseVoltageSource' ? 'M-27 0H-60' : type === 'WyeConnectedLoad' ? 'M27 0H60' : '';
    return body + `<path${cls} transform="rotate(${angle})${flipped ? ' scale(-1 1)' : ''}" d="${powerMark}"/>`
      + (neutral ? `<path${cls} data-domain="electrical" stroke="var(--wire)" d="${neutral}"/>` : '');
  }
  if (type === 'PhaseSplitter') {
    return body + `<path${cls} data-domain="electrical" stroke="var(--wire)" d="M20 -30H60M20 0H60M20 30H60"/>`;
  }
  if (type === 'PhasePermute') {
    const lines = Array.from(String(parameters?.order ?? 231), (phase, i) => {
      const from = (Number(phase) - 2) * 14, to = (i - 1) * 14;
      return `M-20 ${from}H-14L14 ${to}H20`;
    }).join('');
    return body + `<path${cls} d="${lines}"/>`;
  }
  if (isMultibodyInterface(type)) {
    const right = type === 'PropellerForce' ? propellerRight : interfaceRight;
    return body + `<path${cls} data-domain="multibody" stroke="var(--wire)" d="${right}"/>`;
  }
  if (type === 'StepperMotor') {
    const mark = 'M-9 4V-13L0 0L9 -13V4M-10 14H-3V11H4V8H10';
    return body + `<path${cls} transform="translate(9 0) rotate(${angle})${flipped ? ' scale(-1 1)' : ''}" d="${mark}"/>
      <path${cls} data-domain="rotational" stroke="var(--wire)" d="M25 -16L39 -30H60M25 16L39 30H60"/>`;
  }
  if (type === 'DCMotor' || isThreePhaseMotor(type)) {
    // Keep the letters upright as the housing rotates or flips.
    const mark = type === 'DCMotor' ? 'M-11 12V-12L0 5L11 -12V12' : threePhaseMarks[type];
    const neutral = isThreePhaseMotor(type) ? `<path${cls} data-domain="electrical" stroke="var(--wire)" d="M0 40V70"/>` : '';
    return body + neutral + `<path${cls} transform="rotate(${angle})${flipped ? ' scale(-1 1)' : ''}" d="${mark}"/>
      <path${cls} data-domain="rotational" stroke="var(--wire)" d="${rightFrame}"/>`;
  }
  return body;
}
