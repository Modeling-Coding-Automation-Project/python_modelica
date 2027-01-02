export const $ = <T extends Element = HTMLElement>(selector: string) => document.querySelector<T>(selector)!;

const paths: Record<string, string> = {
  gas: 'M2 8h9a3 3 0 1 0-3-3M2 12h17a3 3 0 1 0-3-3M4 16h10a3 3 0 1 1-3 3',
  refresh: 'M21 10a9 9 0 1 0-2 8M21 4v6h-6',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  zoom: 'M17.5 10.5a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 5 5M7 10.5h7M10.5 7v7',
  stack: 'M3 4h18v6H3zM3 14h18v6H3z',
  side: 'M4 3h6v18H4zM14 3h6v18h-6z',
  overlay: 'M3 3v17h18M6 16l4-6 4 4 7-9M6 6l5 2 5 8 5-2',
  measure: 'M5 3v18M19 3v18M3 3h4M17 3h4M5 12h14M9 9l-3 3 3 3M15 9l3 3-3 3',
  wave: 'M2 12h4l4-9 4 18 4-9h4',
  camera: 'M3 6.5h4L9 4h6l2 2.5h4v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  editor: 'M3 4h7v6H3zM14 14h7v6h-7zM10 7h7v7M7 10v7h7',
  chart: 'M3 3v17h18M6 15l5-6 4 4 6-8',
  play: 'M6 4.5a1 1 0 0 1 1.5-.87l13 7.5a1 1 0 0 1 0 1.74l-13 7.5A1 1 0 0 1 6 19.5Z',
  down: 'M6 9l6 6 6-6',
  right: 'M9 6l6 6-6 6',
  up: 'M12 20V4m-7 7 7-7 7 7',
  sort: 'M8 20V4m-4 4 4-4 4 4M16 4v16m-4-4 4 4 4-4',
  x: 'M6 6l12 12M6 18 18 6',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 4.4 2.7c-1 .5-1.4 1-1.4 2.3m0 3h.01',
  book: 'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1ZM12 6v14',
  folder: 'M3 18.5V5q0-1.5 1.5-1.5H9l2.5 3H20q1.5 0 1.5 1.5v10.5q0 1.5-1.5 1.5H4.5Q3 20 3 18.5Zm0-8h18',
  library: 'M3 4v16M7 4v16M11 7v13M15 4l5 16',
  search: 'M17.5 10.5a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 5 5',
  thermometer: 'M8 13V5a3 3 0 0 1 6 0v8a5 5 0 1 1-6 0ZM11 8v9m6-11h3m-3 4h2',
  bolt: 'M14 2 3.8 14H11l-1 8 10.2-12H13Z',
  threePhase: 'M2 6q5 -6 10 0t10 0M2 12q5 -6 10 0t10 0M2 18q5 -6 10 0t10 0',
  liquid: 'M12 2C10 6 5 10 5 14.5a7 7 0 1 0 14 0C19 10 14 6 12 2ZM8.5 14.5A3.5 3.5 0 0 0 12 18',
  twoPhaseFluid: 'M3 6V19a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6M3 13q4-3 9 0t9 0M8 6a2 2 0 1 0 4 0a2 2 0 1 0-4 0M15 9a1 1 0 1 0 2 0a1 1 0 1 0-2 0M16 2v.4',
  thermalLiquid: 'M8 4C6 8 2 12 2 15a6 6 0 1 0 12 0C14 12 10 8 8 4ZM5 15q0 3 3 3M16 2q-2 2 0 4t0 4m5 -8q-2 2 0 4t0 4',
  translation: 'M3 12h18M8 7l-5 5 5 5M16 7l5 5-5 5',
  gear: 'M10 2h4l.6 2.8 2.2.9 2.4-1.4 2.5 3-1.6 2.1.5 2.1L23 13l-1 4-2.9.1-1.5 1.8.4 2.6-4 1.1-1.3-2.2h-2L9 22.5l-3.8-1.3.6-2.8L4.2 17H1.6L1 13l2.4-1.5.5-2.1-1.6-2.1 2.5-3 2.4 1.4 2.2-.9ZM8 12a4 4 0 1 0 8 0 4 4 0 1 0 -8 0',
  leftPanel: 'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2Zm4 0v16',
  chevronsLeft: 'M12 6l-6 6 6 6M19 6l-6 6 6 6',
  chevronsRight: 'M5 6l6 6-6 6M12 6l6 6-6 6',
  expandAll: 'M6 9l6-6 6 6M6 15l6 6 6-6',
  collapseAll: 'M6 4l6 6 6-6M6 20l6-6 6 6',
  sliders: 'M3 7h4m5 0h9M3 17h9m5 0h4M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Zm5 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z',
  pointer: 'M4 3l16 9-7.2 1.5L9 20Z',
  hand: 'M7.5 12V5a1.7 1.7 0 0 1 3.4 0v5-6.4a1.7 1.7 0 0 1 3.4 0V10 5a1.7 1.7 0 0 1 3.4 0v6-3a1.7 1.7 0 0 1 3.4 0v6.5A7.3 7.3 0 0 1 14 22a8 8 0 0 1-6.4-3.1L3 12.6c-1.4-2 1.1-4 2.7-2.5L7.5 12Z',
  wire: 'M2.5 4h5v5h-5zM16.5 15h5v5h-5zM7.5 6.5H12v11h4.5',
  undo: 'M9 4 3 10l6 6M3 10h11a7 7 0 0 1 7 7v2',
  redo: 'M15 4l6 6-6 6m6-6H10a7 7 0 0 0-7 7v2',
  rotate: 'M20 10a8.5 8.5 0 1 0 .1 5M20 4v6h-6',
  rotateLeft: 'M4 10a8.5 8.5 0 1 1-.1 5M4 4v6h6',
  flip: 'M12 2v3m0 5v4m0 5v3M8 5 2 19h6ZM16 5l6 14h-6Z',
  copy: 'M9 8h10q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2V10q0-2 2-2ZM4 16q-1 0-1-2V5q0-2 2-2h9q2 0 2 1',
  trash: 'M3 6h18M9 6V3h6v3M5 6l1 13q0 2 2 2h8q2 0 2-2l1-13M10 10v7m4-7v7',
  minus: 'M5 12h14',
  plus: 'M5 12h14M12 5v14',
  fit: 'M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5',
  box: 'M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5m-9 5v10',
  blocks: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM17.5 14v7M14 17.5h7',
  map: 'M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2zM9 3v16m6-14v16',
  grid: 'M3 3h18v18H3zM9 3v18m6-18v18M3 9h18M3 15h18',
  magnet: 'M4 13V3h5v10a3 3 0 0 0 6 0V3h5v10a8 8 0 0 1-16 0ZM4 8h5m6 0h5',
  link: 'M10 14l4-4m-2-3 2-2a4.95 4.95 0 0 1 7 7l-3 3a5 5 0 0 1-6 1M12 17l-2 2a4.95 4.95 0 0 1-7-7l3-3a5 5 0 0 1 6-1',
  check: 'M4 13l5 5L20 6',
};

export function icon(name: string): string {
  return `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`;
}

document.querySelectorAll<HTMLElement>('[data-icon]').forEach(el => el.innerHTML = icon(el.dataset.icon!));

export function escape(text: string): string {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

export function setupFileMenu() {
  const toggle = $('#file-menu-button');
  const menu = $('#file-actions');
  function show(open: boolean) {
    menu.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
  }
  toggle.onclick = () => show(menu.hidden);
  toggle.onkeydown = menu.onkeydown = event => {
    if (event.key === 'Escape' && !menu.hidden) {
      show(false);
      toggle.focus();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      show(true);
      const items = Array.from(menu.querySelectorAll<HTMLButtonElement>('button:enabled:not([hidden])'));
      if (event.key === 'ArrowUp') items.reverse();
      const index = items.findIndex(item => item === document.activeElement);
      (items[index + 1] ?? items[0])?.focus();
    } else return;
    event.preventDefault();
    event.stopPropagation();
  };
  for (const type of ['pointerdown', 'focusin']) {
    document.addEventListener(type, e => {
      if (!toggle.contains(e.target as Node) && !menu.contains(e.target as Node)) show(false);
    });
  }
  return () => show(false);
}

let timer = 0;
export function toast(message: string, error = false) {
  const node = $('#toast');
  node.textContent = message;
  node.classList.toggle('error', error);
  node.hidden = false;
  clearTimeout(timer);
  timer = window.setTimeout(() => node.hidden = true, error ? 5000 : 2400);
}

export const dialog = $<HTMLDialogElement>('#dialog');

export function modal(title: string, body: string) {
  $('#dialog h2').textContent = title;
  $('#dialog-body').innerHTML = body;
  $('#cancel-x').onclick = () => dialog.close();
  dialog.showModal();
}
