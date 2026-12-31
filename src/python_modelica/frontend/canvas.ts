import { t } from './i18n.js';
import { Block, Diagram, Kind, model, pinDomain, Point, Terminal, Tool, Wire } from './model.js';
import { bounds, branchAt, Draft, draftPoints, draw, gridStep, resizeSubsystem, subsystemLayout, terminal, WireDrag, wireDrag } from './drawing.js';
import { largeSymbolCaption } from './symbols.js';
import { $ } from './ui.js';
import { BlockDrop, wireInsertion } from './wire-insertion.js';

const canvas = $<SVGSVGElement>('#canvas');
const minimap = $<SVGSVGElement>('#minimap');
const drawing = $('#drawing');
const grid = $('#grid');
const dots = $('#dots');
const workspace = $('#workspace');

interface SelectionBox extends Point {
  width: number;
  height: number;
  ids: Set<string>;
}

type SelectionDrag =
  | { kind: 'move'; start: Point; original: Block; detach: boolean; delta?: Point; drop?: BlockDrop; click?: 'toggle' | 'single' }
  | { kind: 'segment'; start: Point; diagram: Diagram; drag: WireDrag; preview?: Wire[] }
  | { kind: 'resize'; start: Point; original: Block; corner: string; preview?: Block }
  | { kind: 'marquee'; start: Point; additive: boolean; box?: SelectionBox };

type Gesture =
  | { kind: 'pan'; x: number; y: number; start: Point; right: boolean; moved: boolean }
  | SelectionDrag
  | { kind: 'connect'; start: Point };

export function coordinates() {
  const { width, height, left, top } = canvas.getBoundingClientRect();
  return { width, height, left, top };
}

export class Canvas {
  tool: Tool = 'select';
  snap = true;
  grid = true;
  private space: 'pressed' | 'pan' | null = null;
  zoom = 1;
  center: Point = { x: 0, y: 0 };
  private gesture: Gesture | null = null;
  private draft: Draft | null = null;

  constructor() {
    canvas.onpointerdown = e => this.down(e);
    canvas.onpointermove = e => this.move(e);
    canvas.onpointerup = e => this.up(e);
    canvas.onpointercancel = () => this.cancel();
    canvas.oncontextmenu = e => {
      e.preventDefault();
      if (e.button !== 2 || (this.gesture && this.gesture.kind !== 'pan')) this.cancel();
    };
    canvas.ondblclick = e => {
      if (!this.idle) return;
      const target = document.elementFromPoint(e.clientX, e.clientY);
      if (model.block?.diagram && target?.closest('.subsystem') && !target.closest('[data-pin], [data-resize]')) {
        this.openLevel([...model.trail, model.block]);
      }
    };
    canvas.addEventListener('wheel', e => {
      e.preventDefault();
      this.scale(this.zoom * Math.exp(-e.deltaY * 0.0015), this.toWorld(e));
    }, { passive: false });
    minimap.onpointerdown = e => {
      minimap.setPointerCapture(e.pointerId);
      this.navigate(e);
    };
    minimap.onpointermove = e => {
      if (minimap.hasPointerCapture(e.pointerId)) this.navigate(e);
    };
    new ResizeObserver(() => this.view()).observe(workspace);
  }

  private navigate(e: PointerEvent) {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(minimap.getScreenCTM()!.inverse());
    this.center = { x: p.x, y: -p.y };
    this.view();
  }

  get snapStep() {
    return this.snap ? gridStep : 1;
  }

  private snapValue(value: number) {
    return Math.round(value / this.snapStep) * this.snapStep;
  }

  private round(p: Point): Point {
    return { x: this.snapValue(p.x), y: this.snapValue(p.y) };
  }

  private toWorld(e: MouseEvent) {
    const { width, height, left, top } = coordinates();
    return {
      x: this.center.x + (e.clientX - left - width / 2) / this.zoom,
      y: this.center.y - (e.clientY - top - height / 2) / this.zoom,
    };
  }

  fit(initial = false) {
    const { x, y, width, height } = bounds(model.diagram);
    this.center = { x, y };
    this.zoom = model.diagram.blocks.length
      ? Math.max(0.01, Math.min(initial ? 1 : 2, (canvas.clientWidth - 44) / width, (canvas.clientHeight - 128) / height))
      : 1;
    this.view();
  }

  pressSpace() {
    if (this.space || this.gesture) return;
    this.space = 'pressed';
    this.updateTools();
  }

  releaseSpace(fit: boolean) {
    if (!this.space) return;
    if (fit && this.space === 'pressed') this.fit();
    this.space = null;
    this.updateTools();
  }

  get idle() {
    return this.tool === 'select' && !this.gesture && !this.draft && !this.space;
  }

  openLevel(trail: Block[], select?: string) {
    this.cancel();
    model.navigate(trail, select);
    this.fit(true);
    canvas.focus();
  }

  reveal(block: Block, path = model.trail) {
    if (path.at(-1)?.id !== model.trail.at(-1)?.id) this.openLevel(path);
    this.center = { x: block.x, y: block.y };
    this.cancel();
    model.select(block.id);
    canvas.focus();
  }

  scale(target: number, anchor = this.center) {
    const scale = Math.max(0.05, Math.min(5, target));
    this.center = {
      x: anchor.x + (this.center.x - anchor.x) * this.zoom / scale,
      y: anchor.y + (this.center.y - anchor.y) * this.zoom / scale,
    };
    this.zoom = scale;
    this.view();
  }

  private view() {
    const width = canvas.clientWidth / this.zoom, height = canvas.clientHeight / this.zoom;
    const x = this.center.x - width / 2, y = -this.center.y - height / 2;
    drawing.setAttribute('transform', `scale(${this.zoom}) translate(${-x} ${-y})`);
    drawing.style.setProperty('--handle-scale', String(1 / Math.max(this.zoom, .3)));
    const unit = 20 * this.zoom * (this.zoom < .25 ? 5 : this.zoom < .6 ? 2 : 1);
    dots.setAttribute('width', String(unit));
    dots.setAttribute('height', String(unit));
    dots.setAttribute('x', String((-x * this.zoom - 1.2) % unit));
    dots.setAttribute('y', String((-y * this.zoom - 1.2) % unit));
    grid.style.display = this.grid ? '' : 'none';
    $('#scale').textContent = `${Math.round(this.zoom * 100)}%`;
    const frame = minimap.querySelector('rect.frame');
    if (frame) {
      for (const [k, v] of Object.entries({ x, y, width, height })) frame.setAttribute(k, String(v));
    }
  }

  render(libraryPreview?: BlockDrop) {
    const g = this.gesture;
    const drop = libraryPreview ?? (g?.kind === 'move' ? g.drop : undefined);
    const diagram = drop ? model.previewDrop(drop.block, drop.connections)
      : g?.kind === 'move' && g.delta ? model.previewMove(g.delta)
      : g?.kind === 'segment' && g.preview ? { ...g.diagram, connections: g.preview }
      : g?.kind === 'resize' && g.preview ? model.previewUpdate(g.preview) : model.diagram;
    const box = g?.kind === 'marquee' ? g.box : undefined;
    const selected = drop ? new Set([drop.block.id]) : box?.ids ?? model.selected;
    drawing.innerHTML = draw(diagram, selected, this.draft)
      + (box ? `<rect class="selection-box" x="${box.x}" y="${box.y}" width="${box.width}" height="${box.height}"/>` : '');
    if (drop?.insertionPins) {
      const block = drawing.querySelector(`.block[data-id="${CSS.escape(drop.block.id)}"]`)!;
      for (const pin of drop.insertionPins) {
        block.querySelector(`[data-pin="${CSS.escape(pin)}"]`)?.classList.add('insertion-target');
      }
    }
    if (!this.gesture && !libraryPreview) {
      const boundsAll = bounds(diagram);
      const { x, y } = boundsAll;
      const w = Math.max(880, boundsAll.width * 1.45), h = Math.max(560, boundsAll.height * 1.25);
      minimap.setAttribute('viewBox', `${x - w / 2} ${-y - h / 2} ${w} ${h}`);
      minimap.innerHTML = `<rect class="frame" rx="9"/>${draw(diagram, null, null, true)}`;
      this.view();
    }
    this.updateTools();
  }

  updateTools() {
    const tool = this.space ? 'hand' : this.draft ? 'wire' : this.tool;
    workspace.dataset.tool = tool;
    canvas.dataset.resizing = this.gesture?.kind === 'resize' ? this.gesture.corner : '';
    canvas.dataset.wireAxis = this.gesture?.kind === 'segment' ? this.gesture.drag.axis : '';
    workspace.classList.toggle('panning', this.gesture?.kind === 'pan');
    workspace.classList.toggle('selecting', this.gesture?.kind === 'marquee' && !!this.gesture.box);
    for (const id of ['select', 'hand', 'wire', 'grid', 'snap']) {
      const active = id === 'grid' ? this.grid : id === 'snap' ? this.snap : id === tool;
      $(`[data-action="${id}"]`).setAttribute('aria-pressed', String(active));
    }
    const hint = $('#hint');
    hint.hidden = tool !== 'wire' || model.closed;
    const start = this.draft?.from;
    const block = model.diagram.blocks.find(b => b.id === start?.block);
    const target = start && block ? pinDomain(block, start.pin) : undefined;
    workspace.dataset.connecting = target ?? (start ? 'auto' : '');
    hint.textContent = target ? t('editor.hint.connect', { domain: t('editor.domain.' + target) })
      : t(start ? 'editor.port.autoHint' : 'editor.hint.wire');
  }

  cancel(tool: Tool = 'select') {
    this.draft = null;
    this.gesture = null;
    this.tool = tool;
    this.render();
  }

  nudge(delta: Point) {
    if (!this.gesture && !this.draft) model.moveSelected(delta);
  }

  private vacant(base: Point, type: Kind, group?: { width: number; height: number }, rotation = 0) {
    // Test the entire group's footprint, leaving room for labels and controller signals.
    const signals = model.diagram.blocks.some(b => b.controller);
    const footprint = (kind: Kind, angle: number) => {
      // Side captions shift the centre of the occupied space to the right.
      const caption = largeSymbolCaption(kind, angle);
      // The converter caption can be on either side, opposite the heat lead.
      if (kind === 'DCDCConverter' && caption === 'side') return { width: 320, height: 200, shift: 0 };
      if (caption === 'side') return { width: 270, height: 200, shift: 60 };
      if (signals || caption) return { width: 240, height: 200, shift: 0 };
      return { width: 160, height: 150, shift: 0 };
    };
    const { width, height, shift } = group
      ? { width: Math.ceil(group.width / 10) * 10, height: Math.ceil(group.height / 10) * 10, shift: 0 }
      : footprint(type, rotation);
    const offset = (n: number) => Math.ceil(n / 2) * (n % 2 ? -1 : 1);
    const columns = 1 + 2 * Math.max(0, Math.floor((canvas.clientWidth / this.zoom - width) / (2 * width)));
    let next = base;
    for (let i = 1; i <= 4 * model.diagram.blocks.length; i++) {
      if (!model.diagram.blocks.some(b => {
        const box = b.diagram ? subsystemLayout(b) : null;
        const other = box ? { width: box.width + 80, height: box.height + 80, shift: 0 } : footprint(b.type, b.rotation);
        return Math.abs(b.x + other.shift - next.x - shift) < (width + other.width) / 2 - 10
          && Math.abs(b.y - next.y) < (height + other.height) / 2 - 20;
      })) break;
      next = { x: base.x + offset(i % columns) * width, y: base.y + offset(Math.floor(i / columns)) * height };
    }
    if ((Math.abs(next.x - this.center.x) + width / 2) * this.zoom > canvas.clientWidth / 2 ||
        (Math.abs(next.y - this.center.y) + height / 2) * this.zoom > canvas.clientHeight / 2) this.center = next;
    return next;
  }

  private dropPreview(block: Block, detach = false): BlockDrop | undefined {
    const current = model.diagram;
    // Free the dragged block's terminals before checking for a new connection.
    // Keep the saved wiring untouched until the pointer is released.
    const diagram = detach ? { ...current, connections: current.connections.filter(
      w => w.from.block !== block.id && w.to.block !== block.id) } : current;
    if (!model.insideComment) {
      // Automatic bends can fall halfway between adjacent snap positions.
      const insertion = wireInsertion(diagram, block, this.snapStep / 2);
      if (insertion) return insertion;
    }
    if (detach) return { block, connections: diagram.connections };
  }

  previewPlacement(type: Kind, e: PointerEvent) {
    if (!model.diagram.connections.length) return false;
    const block = model.createBlock(type, this.round(this.toWorld(e)));
    const insertion = block && this.dropPreview(block);
    if (insertion) this.render(insertion);
    return !!insertion;
  }

  place(type: Kind, e?: PointerEvent) {
    this.cancel();
    const block = model.createBlock(type, e ? this.round(this.toWorld(e)) : this.vacant(this.round(this.center), type));
    if (!block) return;
    const insertion = e && this.dropPreview(block);
    model.dropBlock(insertion?.block ?? block, insertion?.connections);
    canvas.focus();
  }

  paste(source: Diagram, keepNames = false) {
    this.cancel();
    const group = source.blocks.length > 1 || source.blocks[0].diagram ? bounds(source) : undefined;
    if (group) {
      this.zoom = Math.max(0.01, Math.min(this.zoom, canvas.clientWidth / group.width, canvas.clientHeight / group.height));
    }
    const origin = group ?? source.blocks[0];
    const first = source.blocks[0];
    const next = this.vacant(group ?? this.round(origin), first.type, group, first.rotation);
    model.paste(source, { x: next.x - origin.x, y: next.y - origin.y }, keepNames);
    canvas.focus();
  }

  private pinAt(element: Element | null): Terminal | null {
    const pin = element?.closest<SVGGElement>('#drawing [data-pin]');
    if (pin) return { block: pin.closest<SVGGElement>('[data-id]')!.dataset.id!, pin: pin.dataset.pin as Terminal['pin'] };
    return null;
  }

  private branch(element: Element | null, pos: Point) {
    const id = element?.closest<SVGGElement>('#drawing .wire')?.dataset.id;
    if (!id || !this.draft) return;
    const wire = model.diagram.connections.find(w => w.id === id);
    if (wire) return branchAt(model.diagram, wire, this.draft, pos, this.round(pos), this.snapStep / 2);
  }

  private down(e: PointerEvent) {
    if (model.closed || !e.isPrimary || e.button > 2) return;
    const start = this.toWorld(e);
    const id = (e.target as Element).closest<SVGGElement>('[data-id]')?.dataset.id;
    const corner = (e.target as Element).closest<SVGGElement>('[data-resize]')?.dataset.resize;
    const pin = this.pinAt(e.target as Element);
    // Flush the inspector before selection or a drag can replace the current block.
    if (document.activeElement instanceof HTMLInputElement) document.activeElement.blur();
    canvas.setPointerCapture(e.pointerId);
    if (e.button === 1 || e.button === 2 || this.space || this.tool === 'hand') {
      // Releasing Space after panning must not undo the new viewport.
      if (this.space) this.space = 'pan';
      this.gesture = { kind: 'pan', x: e.clientX, y: e.clientY, start: this.center, right: e.button === 2, moved: false };
      this.updateTools();
    } else if (this.draft) {
      if (!this.finish(e.target as Element, start)) {
        this.draft.points.push(this.round(start));
        this.render();
      }
    } else if (pin && !(this.tool === 'select' && e.shiftKey)) {
      model.select('');
      this.gesture = { kind: 'connect', start };
      this.draft = { from: pin, points: [], cursor: terminal(model.diagram.blocks.find(b => b.id === pin.block)!, pin.pin) };
      this.render();
    } else if (this.tool === 'select') {
      const original = model.diagram.blocks.find(b => b.id === id);
      if (corner && original?.diagram) {
        this.gesture = { kind: 'resize', start, original, corner };
        this.updateTools();
      } else if (original) {
        const selected = model.selected.has(original.id);
        if (!selected) {
          if (e.shiftKey) model.toggleBlock(original.id);
          else model.select(original.id);
        }
        // Shift-click toggles selection. Shift-drag detaches only the grabbed block.
        const click = selected ? (e.shiftKey ? 'toggle' : 'single') : undefined;
        this.gesture = { kind: 'move', start, original, click, detach: e.shiftKey };
      } else if (id) {
        model.select(id);
        const drag = model.wire && wireDrag(model.diagram, model.wire, start);
        if (drag) {
          this.gesture = { kind: 'segment', start, diagram: model.diagram, drag };
          this.updateTools();
        }
      } else {
        this.gesture = { kind: 'marquee', start, additive: e.shiftKey };
      }
    }
  }

  private drag(g: SelectionDrag, pos: Point, shift = false) {
    const dx = pos.x - g.start.x, dy = pos.y - g.start.y;
    const nearStart = Math.hypot(dx, dy) * this.zoom < 3;
    if (g.kind === 'segment') {
      const { axis, origin, preview } = g.drag;
      const delta = pos[axis] - g.start[axis];
      const position = this.snapValue(origin + delta);
      g.preview = Math.abs(delta) * this.zoom < 3 || position === origin ? undefined : preview(position);
    } else if (g.kind === 'resize') {
      if (!g.preview && nearStart) return;
      g.preview = resizeSubsystem(g.original, g.corner, this.round({ x: dx, y: dy }));
    } else if (g.kind === 'move') {
      if (!g.delta && nearStart) return;
      g.drop = undefined;
      g.detach ||= shift;
      if (model.selected.size > 1 && !g.detach) {
        // Snap only the displacement, preserving offsets for blocks placed off the grid.
        g.delta = this.round({ x: dx, y: dy });
      } else {
        const p = this.round({ x: g.original.x + dx, y: g.original.y + dy });
        g.delta = { x: p.x - g.original.x, y: p.y - g.original.y };
        if ((g.delta.x || g.delta.y) && model.selected.has(g.original.id) && model.diagram.blocks.includes(g.original)) {
          g.drop = this.dropPreview({ ...g.original, ...p }, g.detach);
        }
      }
    } else {
      if (!g.box && nearStart) return;
      const left = Math.min(g.start.x, pos.x), right = Math.max(g.start.x, pos.x);
      const bottom = Math.min(g.start.y, pos.y), top = Math.max(g.start.y, pos.y);
      const ids = new Set<string>();
      for (const b of model.diagram.blocks) {
        const inside = b.x >= left && b.x <= right && b.y >= bottom && b.y <= top;
        if (inside || (g.additive && model.selected.has(b.id))) ids.add(b.id);
      }
      g.box = { x: left, y: -top, width: right - left, height: top - bottom, ids };
    }
  }

  private move(e: PointerEvent) {
    if (!e.isPrimary) return;
    const pos = this.toWorld(e);
    $('#coordinates').textContent = `X: ${Math.round(pos.x)}   Y: ${Math.round(pos.y)}`;
    const g = this.gesture;
    if (g?.kind === 'pan') {
      if (Math.hypot(e.clientX - g.x, e.clientY - g.y) >= 3) g.moved = true;
      this.center = {
        x: g.start.x - (e.clientX - g.x) / this.zoom,
        y: g.start.y + (e.clientY - g.y) / this.zoom,
      };
      this.view();
    } else if (g && g.kind !== 'connect') {
      this.drag(g, pos, e.shiftKey);
      this.render();
    } else if (this.draft) {
      this.draft.cursor = this.round(pos);
      // Pointer capture makes the canvas the event target throughout a drag.
      const element = document.elementFromPoint(e.clientX, e.clientY);
      const branch = this.branch(element, pos);
      const wireDomain = element?.closest<SVGGElement>('.wire')?.dataset.domain;
      const preview = branch && (!wireDomain || workspace.dataset.connecting === 'auto'
        || wireDomain === workspace.dataset.connecting)
        ? branch : undefined;
      drawing.querySelector('.draft')?.setAttribute('points', preview?.approach ?? draftPoints(model.diagram, this.draft));
      const dot = drawing.querySelector('.branch-target');
      dot?.setAttribute('visibility', preview ? 'visible' : 'hidden');
      if (preview) dot?.setAttribute('transform', `translate(${preview.at.x} ${-preview.at.y})`);
    }
  }

  private up(e: PointerEvent) {
    if (!e.isPrimary) return;
    const g = this.gesture;
    this.gesture = null;
    if (g?.kind === 'pan' && g.right && !g.moved) {
      this.cancel();
      return;
    } else if (g?.kind === 'move') {
      this.drag(g, this.toWorld(e));
      if (g.drop) {
        model.dropBlock(g.drop.block, g.drop.connections);
      } else if (g.delta) {
        if (g.delta.x || g.delta.y) model.moveSelected(g.delta);
        else this.render();
      } else if (g.click === 'toggle') model.toggleBlock(g.original.id);
      else if (g.click === 'single') model.select(g.original.id);
    } else if (g?.kind === 'segment') {
      this.drag(g, this.toWorld(e));
      if (g.preview && model.diagram === g.diagram) model.commitWires(g.preview);
      else this.render();
    } else if (g?.kind === 'resize') {
      this.drag(g, this.toWorld(e));
      if (g.preview && g.preview !== g.original && model.block === g.original) model.update(g.preview);
      else this.render();
    } else if (g?.kind === 'marquee') {
      this.drag(g, this.toWorld(e));
      if (g.box) model.selectBlocks(g.box.ids);
      else if (!g.additive) model.select('');
    } else if (g?.kind === 'connect') {
      const end = this.toWorld(e);
      if (Math.hypot(end.x - g.start.x, end.y - g.start.y) * this.zoom > 5) {
        this.finish(document.elementFromPoint(e.clientX, e.clientY), end);
      }
    }
    this.updateTools();
  }

  private finish(element: Element | null, pos: Point) {
    const branch = this.branch(element, pos);
    const to = branch?.to ?? this.pinAt(element);
    if (!to) return false;
    const { from, points } = this.draft!;
    this.cancel();
    model.connect(from, to, branch?.points ?? points, branch?.parent);
    return true;
  }
}
