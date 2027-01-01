import { t } from './i18n.js';
import { quaternionKeys } from './attitude-math.js';
import type { Arrangement, Style } from './charts.js';
import {
  baseDevice, isSensor, isThermalLiquid, isThreePhaseMotor, isThreePhasePower, isTransformer, isTransistor,
  isGas, isGear, isTire, isTwoPhaseFluid, Kind, parameterKey, signalLabel,
} from './symbols.js';

// Group variables by SI unit because their symbols can overlap (e.g. v).
// Keep controller parameters separate even if both symbol and unit match.
export const quantities = {
  V: { domain: 'electrical', filter: 'v', label: 'viewer.voltage' },
  A: { domain: 'electrical', filter: 'i', label: 'viewer.current' },
  var: { domain: 'electrical', filter: 'reactivePower', label: 'editor.controller.sensor.reactivePower' },
  VA: { domain: 'electrical', filter: 'apparentPower', label: 'editor.controller.sensor.apparentPower' },
  Wb: { domain: 'electrical', filter: 'flux', label: 'viewer.fluxLinkage' },
  K: { domain: 'thermal', filter: 'T', label: 'viewer.temperature', relative: 'viewer.temperatureDifference' },
  W: { domain: 'thermal', filter: 'Q_flow', label: 'viewer.heatFlow' },
  'W/K': { domain: 'thermal', filter: 'entropyFlow', label: 'editor.controller.sensor.entropyFlow' },
  Pa: { domain: 'isothermalLiquid', filter: 'pressure', label: 'viewer.pressure' },
  'm³/s': { domain: 'isothermalLiquid', filter: 'volumeFlow', label: 'viewer.volumeFlow' },
  'm³': { domain: 'isothermalLiquid', filter: 'volume', label: 'viewer.volume' },
  'kg/s': { domain: 'twoPhaseFluid', filter: 'massFlow', label: 'viewer.massFlow' },
  'J/kg': { domain: 'twoPhaseFluid', filter: 'specificEnergy', label: 'viewer.specificEnergy' },
  kg: { domain: 'twoPhaseFluid', filter: 'mass', label: 'editor.controller.M' },
  J: { domain: 'twoPhaseFluid', filter: 'energy', label: 'editor.controller.U' },
  m: { domain: 'translational', filter: 's', label: 'editor.controller.position',
    relative: 'editor.controller.relativePosition' },
  'm/s': { domain: 'translational', filter: 'velocity', label: 'editor.controller.velocity',
    relative: 'editor.controller.relativeVelocity' },
  N: { domain: 'translational', filter: 'f', label: 'editor.controller.force' },
  rad: { domain: 'rotational', filter: 'phi', label: 'editor.controller.angle',
    relative: 'editor.controller.relativeAngle' },
  'rad/s': { domain: 'rotational', filter: 'w', label: 'editor.controller.angularVelocity',
    relative: 'editor.controller.relativeAngularVelocity' },
  'N·m': { domain: 'rotational', filter: 'tau', label: 'editor.controller.torque' },
  '': { domain: 'multibody', filter: 'quaternion', label: 'editor.controller.quaternion' },
} as const;

// The three-phase sensor's active power and other sensors' transmitted
// power use W, like heat flow. Keep P, Q and S together in plots and filters.
const { V, A, ...otherUnits } = quantities;
export const waveformGroups = {
  V, A, activePower: { filter: 'activePower', label: 'editor.controller.sensor.activePower' },
  ...otherUnits, power: { filter: 'power', label: 'viewer.power' },
  lossPower: { filter: 'lossPower', label: 'editor.controller.lossPower' },
  controllerLog: { filter: 'controllerLog', label: 'viewer.controllerLog' },
};

export type Signal = {
  key: string;
  block: string;
  phasor?: { amplitude: number; phase: number; rms: number };
  constant?: number;
  components?: Record<typeof quaternionKeys[number], string>;
  difference?: boolean;
  internal?: boolean;
} & (
  { type: Kind; parameter?: false; quantity: string; unit: keyof typeof quantities } |
  { type: Kind; parameter: true; quantity: string; unit: string } |
  { type: 'ControllerLog'; parameter?: false; quantity: string; unit: '' }
);

// One logical signal can own four independently styled scalar traces.
export function traces(signal: Signal): Signal[] {
  const { components } = signal;
  if (!components) return [signal];
  return quaternionKeys.map(quantity => ({ ...signal, key: components[quantity], quantity }));
}

export const nameOf = (s: Signal) => s.block + '.' + s.quantity;
export const withUnit = (label: string, unit: string) => unit ? label + ' [' + unit + ']' : label;
export function hasNamedSignals(s: Signal) {
  if (s.type === 'ControllerLog') return false;
  return s.internal || isSensor(s.type) || isGear(s.type) || isTransformer(s.type) || isTransistor(s.type) || baseDevice(s.type) === 'Thyristor'
    || s.type === 'FlexibleBeam' || s.type === 'ContactForce' || s.type === 'FixedWingForce'
    || s.type === 'MagicFormulaTire3D' || s.type === 'DCDCConverter'
    || (!s.parameter && quantities[s.unit].domain === 'isothermalLiquid')
    || isGas(s.type) || isThermalLiquid(s.type) || isTwoPhaseFluid(s.type) || s.type === 'PropellerForce'
    || s.type === 'StepperMotor' || isThreePhaseMotor(s.type) || s.type === 'TransmissionLine' || isThreePhasePower(s.type);
}
function quantityKey(s: Signal, relative: boolean | undefined) {
  if (s.type === 'ControllerLog') return waveformGroups.controllerLog.label;
  if (s.parameter) return parameterKey(s.type, s.quantity);
  if (s.constant !== undefined && isPower(s) && s.quantity !== 'lossPower') return 'editor.controller.sensor.activePower';
  if (isSensor(s.type) || isTire(s.type) || s.type === 'JetForce' || s.type === 'GenericEngine') return 'editor.controller.' + signalLabel(s.type, s.quantity);
  // T denotes thrust at a propeller, temperature at a thermal port or in a pipe.
  // TA, TB etc. identify specific fluid ports, with their own translations.
  if (hasNamedSignals(s) && !(s.quantity === 'T' && s.unit === 'K')
    && !['v', 'i', 's', 'f', 'phi', 'w', 'tau', 'Q_flow'].includes(s.quantity)) {
    return 'editor.controller.' + signalLabel(s.type, s.quantity);
  }
  const q = quantities[s.unit];
  return relative && 'relative' in q ? q.relative : q.label;
}
export function quantityLabel(s: Signal, locale?: 'ja' | 'en', relative = s.difference) {
  if (s.internal && (s.type === 'TransmissionLine' || s.type === 'ThreePhaseTransmissionLine')) {
    const line = /^([iv])Line([abc]?)_(\d+)$/.exec(s.quantity);
    if (line) {
      const [, symbol, phase, index] = line;
      // Section j spans nodes j and j+1, starting from the sending end.
      const current = symbol === 'i';
      const key = phase ? (current ? 'viewer.phaseLineCurrent' : 'viewer.phaseLineVoltage')
        : (current ? 'viewer.lineCurrent' : 'viewer.lineVoltage');
      return t(key, { phase, index: current ? Number(index) + 1 : index }, locale);
    }
  }
  if (s.internal && s.type === 'DeltaConnectedLoad' && /^i(ab|bc|ca)$/.test(s.quantity)) {
    return t('viewer.deltaCurrent', { start: s.quantity[1], end: s.quantity[2] }, locale);
  }
  return t(quantityKey(s, relative), {}, locale);
}
// P denotes pressure on a fluid port and generated power on an engine.
export const powerGroup = (s: Signal) => s.type === 'GenericEngine' && s.quantity === 'P' ? 'power' : s.quantity;
export const isPower = (s: Signal) => !s.parameter && s.unit === 'W' && ['power', 'activePower', 'lossPower'].includes(powerGroup(s));
export const isEnthalpyFlow = (s: Signal) => !s.parameter && s.unit === 'W' && (s.quantity === 'H' || s.quantity === 'Hfuel' || /^H[AB][LV]?$/.test(s.quantity));
export const isQuality = (s: Signal) => !s.parameter && s.type !== 'ControllerLog' && (isTwoPhaseFluid(s.type) || s.type === 'TwoPhaseFluidSensor') && s.quantity.startsWith('x');
export const isFlow = (s: Signal) => !s.parameter && ['A', 'W', 'm³/s', 'kg/s', 'N', 'N·m'].includes(s.unit);

export interface Project { path: string; revision: string; stale: boolean }
export interface WaveformSettings {
  active: number;
  phasors: boolean;
  sheets: {
    index: number;
    name?: string;
    layout: Arrangement;
    x: string;
    selected: { key: string; traces: (Style & { key: string })[] }[];
  }[];
}
export interface Result extends Project {
  waveforms?: WaveformSettings | null;
  frequency?: number;
  samples: number;
  chunkSamples: number;
  start: number;
  end: number;
  signals: Signal[];
}

// Keep message keys until display, so a pending request can span a language change.
export class WaveformError extends Error {}
export class ResultChanged extends WaveformError {}

const littleEndian = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;

async function fetchChunk(info: Result, key: string, offset: number, count: number, signal: AbortSignal) {
  const { path, revision } = info;
  const query = new URLSearchParams({ path, revision, key, offset: String(offset), count: String(count) });
  // A failed response never overwrites samples already received.
  for (let attempt = 0; ; attempt++) {
    try {
      const response = await fetch('/api/results/series?' + query, { signal });
      if (response.status === 409) throw new ResultChanged('viewer.changed');
      if (!response.ok) throw Error((await response.json()).error);
      const buffer = await response.arrayBuffer();
      if (buffer.byteLength !== count * Float64Array.BYTES_PER_ELEMENT) {
        if (attempt === 0) continue;
        throw new WaveformError('viewer.truncated');
      }
      if (littleEndian) return new Float64Array(buffer);
      const view = new DataView(buffer);
      return Float64Array.from({ length: count }, (_, i) => view.getFloat64(i * 8, true));
    } catch (error) {
      if (signal.aborted || attempt > 0 || !(error instanceof TypeError)) throw error;
    }
  }
}

interface Column {
  values: Float64Array;
  received: number;
  controller: AbortController;
  pending?: Promise<void>;
}

// The cache and in-flight requests belong to exactly one project revision.
export class Waveforms {
  private readonly columns = new Map<string, Column>();
  private progress?: () => void;

  constructor(readonly info: Result) {}

  get(key: string) {
    const column = this.columns.get(key);
    if (column?.received === this.info.samples) return column.values;
  }

  cancelExcept(keys?: Set<string>) {
    this.progress = undefined;
    // Keep completed columns for reuse, but bound the memory of inactive curves.
    let bytes = 0;
    for (const [key, column] of this.columns) {
      if (keys?.has(key)) continue;
      if (column.received < this.info.samples || bytes + column.values.byteLength > 128 * 1024 * 1024) {
        column.controller.abort();
        this.columns.delete(key);
      } else bytes += column.values.byteLength;
    }
  }

  private async receive(key: string, column: Column) {
    const { samples, chunkSamples } = this.info;
    if (!Number.isSafeInteger(chunkSamples) || chunkSamples < 1) throw new WaveformError('viewer.invalidChunk');
    const { signal } = column.controller;
    while (column.received < samples) {
      const count = Math.min(chunkSamples, samples - column.received);
      const part = await fetchChunk(this.info, key, column.received, count, signal);
      signal.throwIfAborted();
      column.values.set(part, column.received);
      column.received += count;
      this.progress?.();
    }
  }

  load(keys: Set<string>, onProgress: (percent: number) => void) {
    this.cancelExcept(keys);
    const missing = [...keys].filter(key => !this.get(key));
    if (!missing.length) return;

    const progress = this.progress = () => {
      if (this.info.samples <= this.info.chunkSamples) return;
      const received = missing.reduce((n, key) => n + (this.columns.get(key)?.received ?? 0), 0);
      onProgress(Math.floor(100 * received / (missing.length * this.info.samples)));
    };
    // Share active transfers when the selection changes. Limit parallel work even
    // for "select all" so large compressed NPZ members are not all expanded at once.
    const queue = missing.values();
    const worker = async () => {
      while (this.progress === progress) {
        const { value: key, done } = queue.next();
        if (done) return;
        let column = this.columns.get(key);
        if (!column) {
          column = { values: new Float64Array(this.info.samples), received: 0, controller: new AbortController() };
          this.columns.set(key, column);
        }
        const current = column;
        current.pending ??= this.receive(key, current).finally(() => current.pending = undefined);
        await current.pending;
      }
    };
    return Promise.all([worker(), worker()]).finally(() => {
      if (this.progress === progress) this.progress = undefined;
    });
  }
}
