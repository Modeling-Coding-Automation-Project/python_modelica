import { onLanguageChange, t } from './i18n.js';
import { darkMarkers, lightMarkers } from './mechanism-render.js';
import type { Body, Joint, MarkerPose, Pose, Scene, Source } from './mechanism-scene.js';
import { SubsystemNode, subsystemTree } from './subsystem-tree.js';
import { $, escape, icon } from './ui.js';

type Part = Body | Joint | Source;

const pane = $('#parts');
const list = $('#part-list');
const toggle = $('#toggle-parts');
const expandAll = $<HTMLButtonElement>('#expand-parts');
const collapseAll = $<HTMLButtonElement>('#collapse-parts');

function expand(value: boolean) {
  pane.hidden = !value;
  toggle.setAttribute('aria-expanded', String(value));
}
toggle.onclick = () => expand(pane.hidden);
expand(!matchMedia('(max-width: 640px)').matches);

function setAllExpanded(expanded: boolean) {
  for (const branch of list.querySelectorAll('details')) branch.open = expanded;
  list.scrollTop = 0;
}
expandAll.onclick = () => setAllExpanded(true);
collapseAll.onclick = () => setAllExpanded(false);

const format = (n: number) => Math.abs(n) >= 1e5 || (n !== 0 && Math.abs(n) < 0.0001)
  ? n.toExponential(3) : n.toFixed(4);

function symbol(part: Part) {
  if ('vector' in part) {
    const glyph = part.type === 'WorldTorque' ? 'rotate' : 'up';
    const color = `light-dark(${lightMarkers[part.type]}, ${darkMarkers[part.type]})`;
    return `<i class="source-symbol" style="color:${color}">${icon(glyph)}</i>`;
  }
  return 'color' in part
    ? `<i class="swatch" style="background:rgb(${part.color.join(',')})"></i>`
    : '<i class="joint-symbol"></i>';
}

function label(key: string) {
  return `<span data-i18n="${key}">${t(key)}</span>`;
}

function row(part: Part) {
  const name = escape(part.name);
  const local = name.slice(name.lastIndexOf('.') + 1);
  const type = 'shape' in part ? (part.shape === 'beam' ? 'editor.block.FlexibleBeam' : 'editor.mb.' + part.shape)
    : 'editor.block.' + part.type;
  return `<div class="part-row">
    <input type="checkbox" value="${name}" aria-label="${name}">
    <button class="part-name" title="${name}">${symbol(part)}<span>${local}</span><small>${label(type)}</small></button>
  </div>`;
}

function branches(node: SubsystemNode<Part>, collapsed: Set<string>): string {
  return Array.from(node.children, ([name, child]) => {
    const path = escape(child.path);
    return `<details class="part-subsystem" data-path="${path}" ${collapsed.has(child.path) ? '' : 'open'}>
      <summary title="${path}">${icon('down')}<input type="checkbox" value="${path}" aria-label="${path}">
        ${icon('folder')}<strong>${escape(name)}</strong><small></small></summary>
      <div class="part-children">${child.items.map(row).join('')}${branches(child, collapsed)}</div>
    </details>`;
  }).join('');
}

function details(part: Part, current: boolean) {
  const name = escape(part.name);
  const description = 'size' in part && part.shape !== 'beam'
    ? part.size.map(n => part.shape === 'import' ? +n.toPrecision(5) : n).join(' × ') + ' m' : 'frame_b';
  const source = 'vector' in part;
  const quantity = source ? (part.type === 'WorldTorque' ? 'mechanism.torque' : 'mechanism.force') : 'mechanism.quaternion';
  return `<article class="part-pose" ${current ? 'id="pose" aria-current="true"' : ''}>
    <div>${symbol(part)}<strong title="${name}">${name.replaceAll('.', '.<wbr>')}</strong><span class="dimensions">${description}</span></div>
    <div>${label(source ? 'mechanism.applicationPoint' : 'mechanism.position')}<small>XYZ</small></div>
    <output class="position"></output>
    <div>${label(quantity)}<small>${source ? 'XYZ' : 'WXYZ'}</small></div>
    <output class="${source ? 'vector' : 'quaternion'}"></output>
  </article>`;
}

// Keep the most recently activated part last in the set. This preserves the
// previous focus target when the user unchecks the current part.
export class PartsPane {
  readonly checked = new Set<string>();
  active = '';
  private items = new Map<string, Part>();
  private groups = new Map<HTMLInputElement, string[]>();
  private outputs = new Map<string, { position: HTMLElement; value: HTMLElement }>();

  constructor(private changed: () => void, focus: () => void) {
    list.onchange = event => {
      const box = event.target;
      if (!(box instanceof HTMLInputElement)) return;
      const members = this.groups.get(box);
      if (!members) return this.select(box.value, box.checked);
      // Apply one change for the whole branch, including collapsed descendants.
      for (const name of members) {
        if (box.checked) this.checked.add(name);
        else this.checked.delete(name);
      }
      this.refresh();
      this.changed();
    };
    list.onclick = event => {
      if (!(event.target instanceof Element)) return;
      const button = event.target.closest('.part-name');
      if (button) this.select(button.parentElement!.querySelector('input')!.value);
    };
    list.ondblclick = event => {
      if (event.target instanceof Element && event.target.closest('.part-name')) focus();
    };
    onLanguageChange(() => this.count());
  }

  load(scene: Scene, keep: boolean) {
    const { bodies, joints = [], sources = [] } = scene;
    const retained = keep ? [...this.checked] : [];
    this.checked.clear();
    // Details are shown in reverse selection order. Put new bodies below any
    // existing selection, leaving previously hidden bodies unchecked on save.
    for (const body of [...bodies].reverse()) {
      if (body.visible === false) continue;
      const previous = this.items.get(body.name);
      if (!keep || !previous || !('shape' in previous)) this.checked.add(body.name);
    }
    this.items = new Map([...bodies, ...joints, ...sources].map(item => [item.name, item]));
    for (const name of retained) {
      if (this.items.has(name)) this.checked.add(name);
    }
    const followed = scene.camera?.followPosition?.name ?? scene.camera?.followRotation?.name;
    if (!keep && followed && this.items.has(followed)) {
      // A saved joint, source or initially hidden body must also be selectable.
      this.checked.delete(followed);
      this.checked.add(followed);
    }
    const group = (container: HTMLElement, items: Part[]) => {
      container.parentElement!.hidden = !items.length;
      container.innerHTML = items.map(row).join('');
    };
    const root = subsystemTree(this.items.values(), part => part.name);
    group($('#body-list'), root.items.filter(part => 'shape' in part));
    group($('#joint-list'), root.items.filter(part => 'type' in part && !('vector' in part)));
    group($('#source-list'), root.items.filter(part => 'vector' in part));
    const collapsed = new Set<string>();
    if (keep) {
      for (const branch of list.querySelectorAll<HTMLDetailsElement>('details:not([open])')) {
        collapsed.add(branch.dataset.path!);
      }
    }
    $('#subsystem-list').innerHTML = branches(root, collapsed);
    expandAll.disabled = collapseAll.disabled = !root.children.size;
    this.groups.clear();
    for (const branch of list.querySelectorAll('details')) {
      const box = branch.querySelector<HTMLInputElement>('summary input')!;
      const members = branch.querySelectorAll<HTMLInputElement>('.part-row input');
      this.groups.set(box, Array.from(members, member => member.value).reverse());
    }
    $('#poses').hidden = !this.items.size;
    this.refresh();
  }

  select(name: string, checked = true) {
    this.checked.delete(name);
    if (checked) this.checked.add(name);
    this.refresh();
    if (checked) {
      // Picking in the viewport also reveals the part in a folded tree.
      const button = list.querySelector('[aria-current=true]');
      let branch = button?.closest('details');
      while (branch) {
        branch.open = true;
        branch = branch.parentElement!.closest('details');
      }
      button?.scrollIntoView({ block: 'nearest' });
    }
    this.changed();
  }

  private count() {
    $('#part-count').textContent = t('mechanism.selected', { count: this.checked.size, total: this.items.size });
  }

  private refresh() {
    const names = Array.from(this.checked).reverse();
    this.active = names[0] ?? '';
    this.count();
    for (const box of list.querySelectorAll<HTMLInputElement>('.part-row input')) {
      box.checked = this.checked.has(box.value);
      box.parentElement!.querySelector('button')!.setAttribute('aria-current', String(box.value === this.active));
    }
    for (const [box, members] of this.groups) {
      const count = members.filter(name => this.checked.has(name)).length;
      box.checked = count === members.length;
      box.indeterminate = count > 0 && !box.checked;
      box.parentElement!.querySelector('small')!.textContent = count + ' / ' + members.length;
    }
    $('#choose-part').hidden = Boolean(names.length);
    const container = $('#part-details');
    container.innerHTML = names.map((name, i) => details(this.items.get(name)!, i === 0)).join('');
    container.scrollTop = 0;
    this.outputs.clear();
    names.forEach((name, i) => {
      const card = container.children[i];
      this.outputs.set(name, {
        position: card.querySelector('.position')!,
        value: card.querySelector('.quaternion, .vector')!,
      });
    });
  }

  update(poses: (Pose | MarkerPose)[]) {
    for (const pose of poses) {
      const fields = this.outputs.get(pose.name);
      if (!fields) continue;
      fields.position.textContent = pose.position.map(format).join(', ') + ' m';
      fields.value.textContent = 'vector' in pose
        ? pose.vector.map(format).join(', ') + (pose.type === 'WorldTorque' ? ' N·m' : ' N')
        : pose.quaternion.map(format).join(', ');
    }
  }
}
