import type { Scene } from './mechanism-scene.js';

export class PlaybackChanged extends Error {}

const littleEndian = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;

// Each row contains time, seven values per body/joint/source and the XYZ
// vector of each source. Keep complete chunks until this revision is ready.
export class Playback {
  private readonly chunks = new Map<number, Float64Array>();
  private readonly width: number;
  private count = 0;
  private chunkSize = 0;

  constructor(private readonly scene: Scene) {
    this.width = 1 + 7 * (scene.bodies.length + (scene.joints?.length ?? 0)) + 10 * (scene.sources?.length ?? 0);
  }

  private async read(offset: number, signal: AbortSignal) {
    const { path, revision } = this.scene;
    const query = new URLSearchParams({ path, revision, offset: String(offset) });
    for (let attempt = 0; ; attempt++) {
      try {
        const response = await fetch('/api/mechanism/playback?' + query, { signal });
        if (response.status === 409) throw new PlaybackChanged();
        if (!response.ok) throw new Error((await response.json()).error);
        const count = Number(response.headers.get('X-Playback-Samples'));
        const size = Number(response.headers.get('X-Chunk-Samples'));
        if (!Number.isSafeInteger(count) || count <= 0 || !Number.isSafeInteger(size) || size <= 0 ||
            (offset && (count !== this.count || size !== this.chunkSize))) throw new TypeError();
        const buffer = await response.arrayBuffer();
        if (buffer.byteLength !== Math.min(size, count - offset) * this.width * 8) throw new TypeError();
        const values = new Float64Array(buffer);
        if (!littleEndian) {
          const view = new DataView(buffer);
          for (let i = 0; i < values.length; i++) values[i] = view.getFloat64(i * 8, true);
        }
        this.count = count;
        this.chunkSize = size;
        this.chunks.set(offset, values);
        return;
      } catch (error) {
        if (signal.aborted || attempt || !(error instanceof TypeError)) throw error;
      }
    }
  }

  async download(signal: AbortSignal) {
    if (!this.chunks.has(0)) await this.read(0, signal);
    let next = this.chunkSize;
    const worker = async () => {
      while (next < this.count) {
        const offset = next;
        next += this.chunkSize;
        if (!this.chunks.has(offset)) await this.read(offset, signal);
      }
    };
    const workers = await Promise.allSettled([worker(), worker(), worker()]);
    for (const result of workers) if (result.status === 'rejected') throw result.reason;
    signal.throwIfAborted();

    const bodies = this.scene.bodies.length;
    const joints = this.scene.joints?.length ?? 0;
    const sources = this.scene.sources?.length ?? 0;
    const time: number[] = [];
    const poses = Array.from({ length: bodies + joints + sources }, (): number[] => []);
    const sourceVectors = Array.from({ length: sources }, (): number[] => []);
    for (let offset = 0; offset < this.count; offset += this.chunkSize) {
      const values = this.chunks.get(offset)!;
      for (let i = 0; i < values.length;) {
        time.push(values[i++]);
        for (const pose of poses) {
          for (let j = 0; j < 7; j++) pose.push(values[i++]);
        }
        for (const vector of sourceVectors) vector.push(values[i++], values[i++], values[i++]);
      }
    }
    return { time, frames: poses.slice(0, bodies), jointFrames: poses.slice(bodies, bodies + joints),
      sourceFrames: poses.slice(bodies + joints), sourceVectors };
  }
}
