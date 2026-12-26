import type { Canvas } from './canvas.js';
import { preview } from './drawing.js';
import { language, t } from './i18n.js';
import { catalog, displayQuantity, labels, model, walk } from './model.js';
import { setPanelVisible, smallScreen } from './panels.js';
import { $, escape } from './ui.js';

export class BlockSearch {
  private readonly pane = $('#block-search');
  private readonly query = $<HTMLInputElement>('#block-query');
  private readonly results = $('#block-results');
  private readonly sort = $('#block-sort');
  private order: 'ascending' | 'descending' | 'none' = 'none';

  constructor(view: Canvas) {
    $('#close-block-search').onclick = () => this.close();
    this.query.oninput = () => {
      this.results.scrollTop = 0;
      this.refresh();
    };
    this.query.onkeydown = e => {
      if (e.key === 'Enter' && !e.isComposing && !e.ctrlKey && !e.metaKey) {
        this.results.querySelector('button')?.click();
      }
    };
    this.sort.onclick = () => {
      this.order = this.order === 'ascending' ? 'descending' : 'ascending';
      this.results.scrollTop = 0;
      this.refresh();
    };
    // Blurring the inspector rebuilds the list. Keep the clicked row alive
    // until we have its ID, then commit the edit before changing selection.
    this.results.onmousedown = e => {
      if ((e.target as Element).closest('button')) e.preventDefault();
    };
    this.results.onclick = e => {
      const id = (e.target as Element).closest<HTMLElement>('[data-block-id]')?.dataset.blockId;
      if (!id) return;
      document.querySelector<HTMLInputElement>('#inspector input:focus')?.blur();
      for (const { block, path } of walk(model.root)) {
        if (block.id === id) { view.reveal(block, path); break; }
      }
    };
  }

  get visible() { return !this.pane.hidden; }

  open() {
    if (smallScreen.matches) {
      setPanelVisible('library', false);
      setPanelVisible('properties', false);
    }
    this.pane.hidden = false;
    this.refresh();
    this.query.select();
  }

  close() {
    this.pane.hidden = true;
    this.query.value = '';
    this.order = 'none';
    this.results.replaceChildren();
    $('#canvas').focus();
  }

  refresh() {
    if (!this.visible) return;
    if (model.closed) return this.close();
    const query = this.query.value.trim().toLowerCase();
    const rows = [];
    let total = 0;
    for (const { block, qualifiedName, path } of walk(model.root)) {
      total++;
      const name = query.includes('.') ? qualifiedName : block.name;
      let match = name.toLowerCase().includes(query);
      const params = (catalog.get(block.type)?.parameters ?? []).map(({ name, unit, displayUnit, default: fallback }) => {
        if (model.usesLiquidProperty(block, name)) return '';
        const value = block.parameters[name] ?? fallback;
        if (Array.isArray(value)) {
          if (!match && JSON.stringify(value).includes(query)) match = true;
          const dimensions = Array.isArray(value[0]) ? value.length + ' × ' + value[0].length : value.length;
          return `<span>${name} [${dimensions}] ${displayUnit}</span>`;
        }
        const { shown } = displayQuantity(value, unit, displayUnit);
        if (String(value).includes(query) || String(shown).includes(query)) match = true;
        return `<span>${name} = ${shown} ${displayUnit}</span>`;
      });
      const commented = block.commented || path.some(b => b.commented);
      if (match) rows.push({ block, type: labels[block.type], params, qualifiedName, commented });
    }
    if (this.order !== 'none') {
      const direction = this.order === 'ascending' ? 1 : -1;
      const collator = new Intl.Collator(language());
      rows.sort((a, b) => direction * collator.compare(a.type, b.type));
    }
    this.sort.dataset.order = this.order;
    this.sort.title = t(this.order === 'ascending' ? 'editor.sortDescending' : 'editor.sortAscending');
    this.sort.setAttribute('aria-label', this.sort.title);
    $('#block-matches').textContent = `${rows.length} / ${total}`;
    this.results.innerHTML = rows.map(({ block, type, params, qualifiedName, commented }) =>
      `<button data-block-id="${escape(block.id)}" aria-pressed="${model.selected.has(block.id)}"${commented ? ' class="commented"' : ''}>
        <strong>${preview(block)}<span>${escape(block.name)}
          ${qualifiedName !== block.name ? `<small>${escape(qualifiedName)}</small>` : ''}</span></strong>
        <span>${type}</span><span class="find-params">${params.join('') || '—'}</span>
      </button>`).join('') ||
      `<p class="muted">${t(total ? 'editor.library.noResults' : 'editor.findEmpty')}</p>`;
  }
}
