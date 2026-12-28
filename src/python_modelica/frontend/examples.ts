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

const icons: Record<Domain, string> = {
  electrical: 'bolt', threePhase: 'threePhase', thermal: 'thermometer', translational: 'translation',
  rotational: 'rotate', multibody: 'box', isothermalLiquid: 'liquid', thermalLiquid: 'thermalLiquid',
  twoPhaseFluid: 'twoPhaseFluid', gas: 'gas',
};

// Follow the library's package order. Mechanics has a tab for each motion domain.
const domains = Object.keys(domainCategories) as Domain[];
const libraryOrder = [...new Set(config.catalog.map(({ modelicaClass }) => {
  const [, family, category] = modelicaClass.split('.');
  return family === 'Mechanics' ? category : family;
}))];
domains.sort((a, b) => libraryOrder.indexOf(domainCategories[a]) - libraryOrder.indexOf(domainCategories[b]));

function domainLabel(domain: Domain) {
  const key = 'editor.category.' + domainCategories[domain];
  return `${icon(icons[domain])}<span data-i18n="${key}">${t(key)}</span>`;
}

function searchText(value: string) {
  return value.normalize('NFKC').toLowerCase().replaceAll('–', '-');
}

export function openExamples(insert: (name: string) => void) {
  const search = $<HTMLInputElement>('#example-search');
  search.value = '';
  const groups = domains.map(domain => ({
    domain, names: Object.keys(config.examples).filter(name => config.examples[name].domain === domain),
  })).filter(group => group.names.length);
  modal(t('editor.example.title'), `<div id="examples">
    <div id="example-tabs" role="tablist" aria-label="${t('editor.example.domains')}"
         data-i18n-aria-label="editor.example.domains">
      ${groups.map(({ domain }) => `
        <button type="button" role="tab" id="example-tab-${domain}" data-domain="${domain}"
                aria-controls="examples-${domain}">${domainLabel(domain)}</button>`).join('')}
    </div>
    <div id="example-panels">
      ${groups.map(({ domain, names }) => `
        <section id="examples-${domain}" class="${domain}-examples">
          <h3 id="heading-${domain}">${domainLabel(domain)}</h3>
          <div class="example-grid">${names.map(thumbnail).join('')}</div>
        </section>`).join('')}
      <p role="status" hidden data-i18n="editor.example.noResults">${t('editor.example.noResults')}</p>
    </div>
  </div>`);

  const tablist = $('#example-tabs');
  const panels = $('#example-panels');
  const empty = panels.querySelector<HTMLElement>('[role=status]')!;
  const tabs = groups.map(({ domain }) => {
    const tab = $<HTMLButtonElement>('#example-tab-' + domain);
    const section = $('#examples-' + domain);
    const heading = section.querySelector('h3')!;
    const cards = [...section.querySelectorAll<HTMLButtonElement>('[data-example]')];
    return { tab, section, heading, cards };
  });
  let selected = 0;

  function filterExamples() {
    const query = searchText(search.value.trim());
    // A title search spans domains. Reuse the cards, labelling each group
    // with its own heading until the user returns to the selected tab.
    tablist.hidden = !!query;
    for (const [index, { tab, section, heading, cards }] of tabs.entries()) {
      const active = index === selected;
      tab.tabIndex = active ? 0 : -1;
      tab.setAttribute('aria-selected', String(active));
      heading.hidden = !query;
      section.setAttribute('role', query ? 'region' : 'tabpanel');
      section.setAttribute('aria-labelledby', query ? heading.id : tab.id);
      for (const card of cards) {
        card.hidden = !!query && !searchText(card.title).includes(query);
      }
      section.hidden = query ? cards.every(card => card.hidden) : !active;
    }
    empty.hidden = tabs.some(({ section }) => !section.hidden);
    panels.scrollTop = 0;
  }

  function select(index: number) {
    selected = index;
    filterExamples();
    tabs[index].tab.focus();
  }

  for (const [index, { tab, cards }] of tabs.entries()) {
    tab.onclick = () => select(index);
    tab.onkeydown = event => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      let next: number;
      switch (event.key) {
        case 'ArrowRight': next = (index + 1) % tabs.length; break;
        case 'ArrowLeft': next = (index + tabs.length - 1) % tabs.length; break;
        case 'Home': next = 0; break;
        case 'End': next = tabs.length - 1; break;
        default: return;
      }
      event.preventDefault();
      select(next);
    };
    for (const card of cards) {
      card.onclick = () => {
        dialog.close();
        insert(card.dataset.example!);
      };
    }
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
}
