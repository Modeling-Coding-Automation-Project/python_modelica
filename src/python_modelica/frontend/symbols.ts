import { t } from './i18n.js';

export const labels = {
  get ConstantVoltage() { return t('editor.block.ConstantVoltage'); },
  get ConstantCurrent() { return t('editor.block.ConstantCurrent'); },
  get SineVoltage() { return t('editor.block.SineVoltage'); },
  get SineCurrent() { return t('editor.block.SineCurrent'); },
  get IdealDiode() { return t('editor.block.IdealDiode'); },
  get IdealClosingSwitch() { return t('editor.block.IdealClosingSwitch'); },
  get Resistor() { return t('editor.block.Resistor'); },
  get Capacitor() { return t('editor.block.Capacitor'); },
  get Inductor() { return t('editor.block.Inductor'); },
  get Diode() { return t('editor.block.Diode'); },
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
};
export type Kind = keyof typeof labels;

// Keep both names searchable regardless of the current display language.
export function blockNames(type: Kind) {
  const key = 'editor.block.' + type;
  return t(key, {}, 'ja') + ' ' + t(key, {}, 'en');
}

const source = 'M-60 0H-27M27 0H60M-27 0a27 27 0 1 0 54 0a27 27 0 1 0 -54 0';
const sine = 'M-19 0C-14 -19 -5 -19 0 0S14 19 19 0';
// Positive current enters p (on the left before rotation) and exits n.
const current = source + 'M0 -27V27M35 -7L50 0L35 7';
const resistor = 'M-60 0h24M-36-14h72v28h-72ZM36 0h24';
const diode = 'M-60 0H-17M-17-21 17 0-17 21ZM17-21V21M17 0H60';
const heatLead = 'M0 -14V-60M-6 -37l6 -8 6 8';
const transfer = 'M-60 0H-34M34 0H60M-34 -22V22M34 -22V22';
const symbols: Record<Kind, string> = {
  ConstantVoltage: 'M-60 0H-6M-6-30V30M6-16V16M6 0H60M-32-16h12m-6-6v12',
  ConstantCurrent: current,
  SineVoltage: source + sine + 'M-48 -14h12m-6-6v12',
  SineCurrent: current + sine,
  IdealClosingSwitch: 'M-60 0H-28a4 4 0 1 0 8 0a4 4 0 1 0 -8 0M60 0H28a4 4 0 1 0 -8 0a4 4 0 1 0 8 0',
  Resistor: resistor,
  ResistorWithHeatTransfer: resistor,
  Capacitor: 'M-60 0H-7M-7-26V26M7-26V26M7 0H60',
  Inductor: 'M-60 0H-40a10 11 0 0 1 20 0a10 11 0 0 1 20 0a10 11 0 0 1 20 0a10 11 0 0 1 20 0H60',
  Diode: diode,
  IdealDiode: diode,
  Ground: 'M-60 0H-30M-30-36V36M-18-24V24M-6-12V12',
  TemperatureSource: source + 'M-5 4V-12a5 5 0 0 1 10 0V4a8 8 0 1 1 -10 0M0 -4V11M9 -11h6M9 -5h4M-47 -14h12m-6 -6v12M36 -14h12',
  HeatFlowRateSource: source + 'M-17 0H17M4 -12L17 0 4 12',
  ConductiveHeatTransfer: transfer + 'M-22 -22V22M-10 -22V22M2 -22V22M14 -22V22M26 -22V22',
  ConvectiveHeatTransfer: transfer + 'M-21 -12q9 -8 21 0t21 0M-21 0q9 -8 21 0t21 0M-21 12q9 -8 21 0t21 0',
  RadiativeHeatTransfer: transfer + 'M-23 0H-9M-23 0l12 -12M-23 0l12 12M0 -11Q9 0 0 11M12 -19Q27 0 12 19',
  PerfectInsulator: 'M-60 0H-15M-15 -26H15V26H-15ZM-15 -11L0 -26M-15 4L15 -26M-15 19L15 -11M-7 26L15 4M8 26L15 19',
  ThermalMass: 'M-60 0H-27M-27 -19H17V25H-27ZM-27 -19l11 -9H28V16L17 25M17 -19l11 -9M3 -6a11 11 0 1 0 0 17',
  ThermalResistance: 'M-60 0H-40L-32 -16-16 16 0 -16 16 16 32 -16 40 0H60',
  ThermalReference: 'M-60 0H-31M-31 -24V24L-4 0Z',
};

// Draw reference pins and the mixed resistor's p pin facing up at 0°.
export function symbolRotation(type: Kind, angle = 0) {
  return type === 'Ground' || type === 'ThermalReference' || type === 'ResistorWithHeatTransfer'
    ? (angle + 270) % 360 : angle;
}

export function symbolViewBox(type: Kind) {
  if (type === 'ResistorWithHeatTransfer') return '-40 -68 132 136';
  return type === 'Ground' || type === 'ThermalReference' ? '-66 -68 132 72' : '-66 -36 132 72';
}

export function symbol(type: Kind, vertical = false, closed = false) {
  const path = symbols[type];
  if (type === 'IdealClosingSwitch') return path + (closed ? 'M-20 0H20' : 'M-21 -2L24 -25');
  if (type === 'ConstantVoltage') return path + (vertical ? 'M26-22v12' : 'M20-16h12');
  if (type === 'SineVoltage') return path + (vertical ? 'M42 -20v12' : 'M36 -14h12');
  return path;
}

export function shape(type: Kind, vertical = false, closed = false, mini = false) {
  const heat = type === 'ResistorWithHeatTransfer' ? `<path class="heat-lead" d="${heatLead}"/>` : '';
  return `<path${mini ? '' : ' class="symbol"'} d="${symbol(type, vertical, closed)}"/>${heat}`;
}
