import type { Scene, VectorTracks } from './mechanism-scene.js';

export class PlaybackChanged extends Error {}

// A contact-heavy recording can produce several MiB of JSON. Keep completed
// chunks when a forwarded connection closes, including on a short HTTP 200.
export async function fetchVectors({ path, revision }: Scene, signal: AbortSignal): Promise<VectorTracks> {
  const query = new URLSearchParams({ path, revision });
  let bytes: Uint8Array | undefined;
  let offset = 0, retries = 0;
  while (!bytes || offset < bytes.length) {
    query.set('offset', String(offset));
    try {
      const response = await fetch('/api/mechanism/vectors?' + query, { signal });
      if (response.status === 409) throw new PlaybackChanged();
      if (!response.ok) {
        const message = 'HTTP ' + response.status;
        if ([408, 502, 503, 504].includes(response.status)) throw new TypeError(message);
        throw new Error(message);
      }
      // The previous server version ignores offset and returns complete JSON.
      if (!offset && !response.headers.has('X-Vector-Bytes')) return await response.json();
      const total = Number(response.headers.get('X-Vector-Bytes'));
      const size = Number(response.headers.get('X-Chunk-Bytes'));
      const part = await response.arrayBuffer();
      if (!Number.isSafeInteger(total) || total <= 0 || !Number.isSafeInteger(size) || size <= 0 ||
          (bytes && bytes.length !== total) || part.byteLength !== Math.min(size, total - offset)) {
        throw new TypeError('Incomplete vector data at byte ' + offset);
      }
      bytes ??= new Uint8Array(total);
      bytes.set(new Uint8Array(part), offset);
      offset += part.byteLength;
      retries = 0;
    } catch (error) {
      if (signal.aborted || retries >= 2 || !(error instanceof TypeError || error instanceof SyntaxError)) throw error;
      retries++;
    }
  }
  // A boundary can fall inside a number or a UTF-8 sequence.
  return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
}

const littleEndian = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;

// Each row contains time, seven values per body/joint/source, each source's
// XYZ vector and, when requested, XYZ velocity in the same order as poses.
// Extra section poses of flexible beams follow the rigid-body layout.
export class Playback {
  private readonly chunks = new Map<number, Float64Array>();
  private readonly width: number;
  private readonly velocity: boolean;
  private readonly sections: number;
  private count = 0;
  private chunkSize = 0;

  constructor(private readonly scene: Scene) {
    const sources = scene.sources?.length ?? 0;
    const parts = scene.bodies.length + (scene.joints?.length ?? 0) + sources;
    this.velocity = scene.bodies[0]?.velocity !== undefined;
    this.sections = scene.bodies.reduce((sum, body) => sum + (body.sections?.length ?? 0), 0);
    this.width = 1 + (this.velocity ? 10 : 7) * parts + 3 * sources + 7 * this.sections;
  }

  private async read(offset: number, signal: AbortSignal) {
    const { path, revision } = this.scene;
    const query = new URLSearchParams({ path, revision, offset: String(offset) });
    if (this.velocity) query.set('velocity', '1');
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
    const velocities = this.velocity ? poses.map((): number[] => []) : [];
    const sectionFrames = Array.from({ length: this.sections }, (): number[] => []);
    for (let offset = 0; offset < this.count; offset += this.chunkSize) {
      const values = this.chunks.get(offset)!;
      for (let i = 0; i < values.length;) {
        time.push(values[i++]);
        for (const pose of poses) {
          for (let j = 0; j < 7; j++) pose.push(values[i++]);
        }
        for (const vector of sourceVectors) vector.push(values[i++], values[i++], values[i++]);
        for (const velocity of velocities) velocity.push(values[i++], values[i++], values[i++]);
        for (const section of sectionFrames) {
          for (let j = 0; j < 7; j++) section.push(values[i++]);
        }
      }
    }
    return { time, frames: poses.slice(0, bodies), jointFrames: poses.slice(bodies, bodies + joints),
      sourceFrames: poses.slice(bodies + joints), sourceVectors, velocities, sectionFrames };
  }
}
