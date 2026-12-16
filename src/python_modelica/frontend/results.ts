import type { Kind } from './symbols.js';

const quantityKeys = {
  v: 'viewer.voltage', i: 'viewer.current', T: 'viewer.temperature', Q_flow: 'viewer.heatFlow',
};

export interface Signal {
  key: string;
  block: string;
  type: Kind;
  quantity: keyof typeof quantityKeys;
  unit: 'V' | 'A' | 'K' | 'W';
  difference?: boolean;
}

export const nameOf = (s: Signal) => s.block + '.' + s.quantity;
export const quantityKey = (s: Signal) => s.difference ? 'viewer.temperatureDifference' : quantityKeys[s.quantity];
export const isFlow = (s: Signal) => s.quantity === 'i' || s.quantity === 'Q_flow';

export interface Project { path: string; revision: string; stale: boolean }
export interface Result extends Project {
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
