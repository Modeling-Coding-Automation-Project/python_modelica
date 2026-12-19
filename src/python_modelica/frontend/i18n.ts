// A host cookie shares the choice between editor, viewer and their Flask APIs,
// even when the two windows use different ports.
type Language = 'ja' | 'en';
type Messages = Record<string, Record<Language, string>>;
const catalog: Messages = JSON.parse(document.querySelector('#messages')!.textContent!);
let current: Language = document.documentElement.lang === 'en' ? 'en' : 'ja';
const listeners = new Set<() => void>();

export function language(): Language { return current; }
export function onLanguageChange(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function t(key: string, values: Record<string, string | number> = {}, locale = language()): string {
  const text = catalog[key][locale];
  return text.replace(/\{(\w+)\}/g, (_, name) => String(values[name]));
}

function apply(code: Language) {
  if (current === code) return;
  current = code;
  document.documentElement.lang = current;
  for (const option of document.querySelectorAll<HTMLElement>('[data-lang]')) {
    option.setAttribute('aria-checked', String(option.dataset.lang === current));
  }
  for (const attr of ['title', 'aria-label', 'placeholder', '']) {
    const binding = attr ? 'data-i18n-' + attr : 'data-i18n';
    for (const element of document.querySelectorAll('[' + binding + ']')) {
      const translated = t(element.getAttribute(binding)!);
      if (attr) element.setAttribute(attr, translated);
      else element.textContent = translated;
    }
  }
  for (const notify of listeners) notify();
}

for (const picker of document.querySelectorAll<HTMLElement>('.language')) {
  const toggle = picker.querySelector<HTMLButtonElement>('button[aria-controls]')!;
  const menu = picker.querySelector<HTMLElement>('[role=menu]')!;
  const choices = Array.from(menu.querySelectorAll<HTMLButtonElement>('[data-lang]'));

  function setOpen(open: boolean) {
    menu.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    if (open) menu.querySelector<HTMLButtonElement>('[aria-checked=true]')!.focus();
  }

  toggle.onclick = () => setOpen(menu.hidden);
  for (const option of choices) {
    option.onclick = () => {
      const code = option.dataset.lang as Language;
      document.cookie = 'pm_language=' + code + '; Path=/; Max-Age=31536000; SameSite=Strict';
      setOpen(false);
      toggle.focus();
      apply(code);
    };
  }
  document.addEventListener('pointerdown', event => {
    if (!menu.hidden && !picker.contains(event.target as Node)) setOpen(false);
  });
  picker.addEventListener('focusout', event => {
    if (event.relatedTarget && !picker.contains(event.relatedTarget as Node)) setOpen(false);
  });
  picker.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === ' ' || event.key === 'Enter') {
      event.stopPropagation();
      return;
    }
    if (event.key === 'Escape' && !menu.hidden) {
      setOpen(false);
      toggle.focus();
    } else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      if (menu.hidden) setOpen(true);
      const index = choices.indexOf(document.activeElement as HTMLButtonElement);
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? choices.length - 1
        : (index + (event.key === 'ArrowUp' ? -1 : 1) + choices.length) % choices.length;
      choices[next].focus();
    } else return;
    event.preventDefault();
    event.stopPropagation();
  });
}

// A change in the other window should not reload the page or discard edits.
function sync() {
  if (!document.querySelector('dialog[open]')) {
    apply(document.cookie.split('; ').includes('pm_language=en') ? 'en' : 'ja');
  }
}
window.addEventListener('focus', sync);
window.addEventListener('pageshow', sync);
document.addEventListener('visibilitychange', sync);
document.querySelector('dialog')?.addEventListener('close', sync);
if ('cookieStore' in window) {
  (window.cookieStore as EventTarget).addEventListener('change', sync);
}

// The browser's required-field message normally follows the OS language.
document.addEventListener('invalid', event => {
  const field = event.target;
  if (field instanceof HTMLInputElement && field.closest('dialog') && field.validity.valueMissing) {
    field.setCustomValidity(t('ui.required'));
    field.addEventListener('input', () => field.setCustomValidity(''), { once: true });
  }
}, true);
