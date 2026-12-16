import { bounds, draw } from './drawing.js';
import { onLanguageChange, t } from './i18n.js';
import { config, Diagram, Domain } from './model.js';
import { $, dialog, icon, modal } from './ui.js';

function thumbnail(name: string) {
  const example = config.examples[name].diagram;
  const { x, y, width, height } = bounds(example);
  const key = 'editor.example.' + name;
  return `<button type="button" class="example-card" data-example="${name}">
    <svg aria-hidden="true" viewBox="${x - width / 2} ${-y - height / 2} ${width} ${height}">
      ${draw(example, null, null, true)}
    </svg>
    <strong data-i18n="${key}">${t(key)}</strong>
  </button>`;
}

function arrow(direction: 'previous' | 'next', domain: Domain) {
  const key = 'editor.example.' + direction;
  return `<button type="button" class="example-nav" data-slide="${direction}" hidden
    aria-controls="examples-${domain}" aria-label="${t(key)}" data-i18n-aria-label="${key}">
    ${icon('right')}</button>`;
}

function section(domain: Domain, symbol: string, label: string) {
  const names = Object.keys(config.examples).filter(name => config.examples[name].domain === domain);
  if (!names.length) return '';
  return `<section class="${domain}-examples" aria-labelledby="heading-${domain}">
    <h3 id="heading-${domain}">${icon(symbol)}<span data-i18n="${label}">${t(label)}</span></h3>
    <div class="example-row">
      ${arrow('previous', domain)}
      <div class="example-strip" id="examples-${domain}">${names.map(thumbnail).join('')}</div>
      ${arrow('next', domain)}
    </div>
  </section>`;
}

function setupRow(row: HTMLElement) {
  const strip = row.querySelector<HTMLElement>('.example-strip')!;
  const [previous, next] = row.querySelectorAll<HTMLButtonElement>('.example-nav');
  const cards = strip.querySelectorAll<HTMLButtonElement>('.example-card');
  if (cards.length < 2) return;

  function updateArrows() {
    previous.disabled = strip.scrollLeft <= 1;
    next.disabled = strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 1;
  }
  function fit() {
    const style = getComputedStyle(strip);
    const width = parseFloat(style.getPropertyValue('--card-width'));
    const gap = parseFloat(style.columnGap);
    const slots = Math.max(1, Math.floor((row.clientWidth + gap) / (width + gap)));
    previous.hidden = next.hidden = cards.length <= slots;
    strip.style.setProperty('--slots', String(Math.min(slots, cards.length)));
    updateArrows();
  }
  const step = () => cards[1].offsetLeft - cards[0].offsetLeft;
  previous.onclick = () => strip.scrollBy({ left: -step() });
  next.onclick = () => strip.scrollBy({ left: step() });
  strip.onscroll = updateArrows;
  fit();
  const observer = new ResizeObserver(fit);
  observer.observe(row);
  dialog.addEventListener('close', () => observer.disconnect(), { once: true });
}

export function openExamples(insert: (diagram: Diagram) => void) {
  modal(t('editor.example.title'), `<div id="examples">
    ${section('electrical', 'bolt', 'editor.category.Electrical')}
    ${section('thermal', 'thermometer', 'editor.category.Thermal')}
  </div>`);
  for (const row of dialog.querySelectorAll<HTMLElement>('.example-row')) setupRow(row);
  for (const card of dialog.querySelectorAll<HTMLButtonElement>('[data-example]')) {
    card.onclick = () => {
      dialog.close();
      insert(config.examples[card.dataset.example!].diagram);
    };
  }
}

onLanguageChange(() => {
  if (dialog.querySelector('#examples')) $('#dialog-title').textContent = t('editor.example.title');
});
