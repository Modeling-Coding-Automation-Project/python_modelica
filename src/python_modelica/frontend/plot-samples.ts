/** Keep the full arrays for measurements. Limit Plotly/SVG work to visible detail. */
const GROUPS = 2048;
const FULL_RESOLUTION = 200_000;

export class PlotSamples {
  private readonly groups: { start: number; end: number; min: number; max: number; points: number[] }[] = [];

  constructor(private readonly x: Float64Array, private readonly y: Float64Array, readonly stepped = false) {
    if (x.length <= FULL_RESOLUTION) return;
    const size = Math.ceil(x.length / GROUPS);
    for (let start = 0; start < x.length; start += size) {
      this.groups.push(this.summarize(start, Math.min(start + size, x.length)));
    }
  }

  // Keep extrema of both axes, even for an XY trace that doubles back.
  // Sort by sample index to preserve the direction of the curve and narrow spikes.
  private summarize(start: number, end: number) {
    const { x, y } = this;
    let left = start, right = start, bottom = start, top = start;
    let firstChange = end, lastChange = start;
    for (let i = start + 1; i < end; i++) {
      if (x[i] < x[left]) left = i;
      if (x[i] > x[right]) right = i;
      if (y[i] < y[bottom]) bottom = i;
      if (y[i] > y[top]) top = i;
      if (this.stepped && y[i] !== y[i - 1]) {
        if (firstChange === end) firstChange = i;
        lastChange = i;
      }
    }
    // Preserve both edges of a short pulse, including the return to the initial value.
    const indices = new Set([start, left, right, bottom, top, end - 1]);
    if (firstChange < end) indices.add(firstChange).add(lastChange);
    const points = [...indices].sort((a, b) => a - b);
    return { start, end, min: x[left], max: x[right], points };
  }

  get reduced() { return this.groups.length > 0; }

  view(range?: [number, number]) {
    if (!this.reduced) return { x: this.x, y: this.y };
    const visible = (group: typeof this.groups[number]) =>
      range && group.max >= range[0] && group.min <= range[1];
    const visibleCount = range ? this.groups.filter(visible).length : this.groups.length;
    const step = Math.ceil(this.groups[0].end * visibleCount / GROUPS);
    const indices: number[] = [];
    for (const group of this.groups) {
      // Outside the viewport keep the overview so fit/reset still sees the full bounds.
      if (!visible(group) || step >= group.end - group.start) {
        indices.push(...group.points);
      } else if (step <= 4) {
        for (let i = group.start; i < group.end; i++) indices.push(i);
      } else {
        for (let i = group.start; i < group.end; i += step) {
          indices.push(...this.summarize(i, Math.min(i + step, group.end)).points);
        }
      }
    }
    return { x: Float64Array.from(indices, i => this.x[i]), y: Float64Array.from(indices, i => this.y[i]) };
  }
}
