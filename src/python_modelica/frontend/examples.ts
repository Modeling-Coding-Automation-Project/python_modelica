import { bounds, draw } from './drawing.js';
import { onLanguageChange, t } from './i18n.js';
import { config, Diagram, Domain, domainCategories } from './model.js';
import { $, dialog, escape, icon, modal } from './ui.js';

function diagramThumbnail(diagram: Diagram) {
  const { x, y, width, height } = bounds(diagram);
  return `<svg aria-hidden="true" viewBox="${x - width / 2} ${-y - height / 2} ${width} ${height}">
    ${draw(diagram, null, null, true)}
  </svg>`;
}

function thumbnail(name: string) {
  const { diagram, hasScreenshot } = config.examples[name];
  const preview = hasScreenshot
    ? `<img src="/static/examples/${name}.png" alt="" draggable="false">`
    : diagramThumbnail(diagram);
  const key = 'editor.example.' + name;
  const title = escape(t(key));
  return `<button type="button" class="example-card" data-example="${name}" title="${title}" data-i18n-title="${key}">
    ${preview}
    <strong data-i18n="${key}">${title}</strong>
  </button>`;
}

function arrow(direction: 'previous' | 'next', domain: Domain) {
  const key = 'editor.example.' + direction;
  return `<button type="button" class="example-nav" data-slide="${direction}" hidden
    aria-controls="examples-${domain}" aria-label="${t(key)}" data-i18n-aria-label="${key}">
    ${icon('right')}</button>`;
}

const icons: Record<Domain, string> = {
  electrical: 'bolt', threePhase: 'threePhase', thermal: 'thermometer', translational: 'translation',
  rotational: 'rotate', multibody: 'box', isothermalLiquid: 'liquid', thermalLiquid: 'thermalLiquid',
  twoPhaseFluid: 'twoPhaseFluid', gas: 'gas',
};

// Follow the library's package order. Mechanics has one row per motion domain.
const domains = Object.keys(domainCategories) as Domain[];
const libraryOrder = [...new Set(config.catalog.map(({ modelicaClass }) => {
  const [, family, category] = modelicaClass.split('.');
  return family === 'Mechanics' ? category : family;
}))];
domains.sort((a, b) => libraryOrder.indexOf(domainCategories[a]) - libraryOrder.indexOf(domainCategories[b]));

function section(domain: Domain) {
  const names = Object.keys(config.examples).filter(name => config.examples[name].domain === domain);
  if (!names.length) return '';
  const label = 'editor.category.' + domainCategories[domain];
  return `<section class="${domain}-examples" aria-labelledby="heading-${domain}">
    <h3 id="heading-${domain}">${icon(icons[domain])}<span data-i18n="${label}">${t(label)}</span></h3>
    <div class="example-row">
      ${arrow('previous', domain)}
      <div class="example-strip" id="examples-${domain}">${names.map(thumbnail).join('')}</div>
      ${arrow('next', domain)}
    </div>
  </section>`;
}

function searchText(value: string) {
  return value.normalize('NFKC').toLowerCase().replaceAll('–', '-');
}

function setupRow(section: HTMLElement) {
  const row = section.querySelector<HTMLElement>('.example-row')!;
  const strip = row.querySelector<HTMLElement>('.example-strip')!;
  const [previous, next] = row.querySelectorAll<HTMLButtonElement>('.example-nav');
  const cards = [...strip.querySelectorAll<HTMLButtonElement>('.example-card')];
  let visible = cards;
  let step = 0;

  function updateArrows() {
    previous.disabled = strip.scrollLeft <= 1;
    next.disabled = strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 1;
  }
  function fit() {
    if (section.hidden || cards.length < 2) return;
    const style = getComputedStyle(strip);
    const width = parseFloat(style.getPropertyValue('--card-width'));
    const gap = parseFloat(style.columnGap);
    const slots = Math.max(1, Math.floor((row.clientWidth + gap) / (width + gap)));
    previous.hidden = next.hidden = visible.length <= slots;
    strip.style.setProperty('--slots', String(Math.min(slots, visible.length)));
    // Keep every card reachable on narrow rows. Native scrolling clamps the last move at either end.
    step = next.hidden ? 0 : visible[Math.min(4, slots)].offsetLeft - visible[0].offsetLeft;
    updateArrows();
  }
  previous.onclick = () => strip.scrollBy({ left: -step });
  next.onclick = () => strip.scrollBy({ left: step });
  strip.onscroll = updateArrows;
  if (cards.length > 1) {
    const observer = new ResizeObserver(fit);
    observer.observe(row);
    dialog.addEventListener('close', () => observer.disconnect(), { once: true });
  }
  return (query: string) => {
    // Stop any in-flight slide before hiding its target, or the browser may
    // snap back to that card when the filter is cleared.
    strip.scrollTo({ left: 0, behavior: 'instant' });
    visible = cards.filter(card => {
      const title = card.querySelector('strong')!.textContent!;
      card.hidden = !searchText(title).includes(query);
      return !card.hidden;
    });
    section.hidden = visible.length === 0;
    fit();
    if (!section.hidden) strip.scrollTo({ left: 0, behavior: 'instant' });
  };
}

export function openExamples(insert: (name: string) => void) {
  const search = $<HTMLInputElement>('#example-search');
  search.value = '';
  modal(t('editor.example.title'), `<div id="examples">
    ${domains.map(section).join('')}
    <p role="status" hidden data-i18n="editor.example.noResults">${t('editor.example.noResults')}</p>
  </div>`);
  const gallery = $('#examples');
  const empty = gallery.querySelector<HTMLElement>('[role=status]')!;
  const filters = [...gallery.querySelectorAll<HTMLElement>('section')].map(setupRow);
  function filterExamples() {
    const query = searchText(search.value.trim());
    for (const filter of filters) filter(query);
    empty.hidden = !!gallery.querySelector('section:not([hidden])');
    dialog.scrollTop = 0;
  }
  filterExamples();
  search.addEventListener('input', filterExamples);
  const unsubscribe = onLanguageChange(() => {
    $('#dialog-title').textContent = t('editor.example.title');
    filterExamples();
  });
  dialog.addEventListener('close', () => {
    search.removeEventListener('input', filterExamples);
    unsubscribe();
  }, { once: true });
  for (const card of gallery.querySelectorAll<HTMLButtonElement>('[data-example]')) {
    card.onclick = () => {
      dialog.close();
      insert(card.dataset.example!);
    };
  }
}
