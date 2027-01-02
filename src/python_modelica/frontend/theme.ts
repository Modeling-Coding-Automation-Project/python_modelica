// Preferences are shared across the editor and both viewers on different ports.
type Theme = 'light' | 'dark';
const root = document.documentElement;
const listeners = new Set<() => void>();

export function isDark() { return root.dataset.theme === 'dark'; }

export function onThemeChange(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function apply(theme: Theme) {
  if (root.dataset.theme === theme) return;
  root.dataset.theme = theme;
  for (const notify of listeners) notify();
}

export function setTheme(theme: Theme) {
  document.cookie = 'pm_theme=' + theme + '; Path=/; Max-Age=31536000; SameSite=Strict';
  apply(theme);
}

function sync() {
  apply(document.cookie.split('; ').includes('pm_theme=dark') ? 'dark' : 'light');
}

window.addEventListener('pageshow', sync);
window.addEventListener('focus', sync);
document.addEventListener('visibilitychange', sync);
if ('cookieStore' in window) {
  (window.cookieStore as EventTarget).addEventListener('change', sync);
}
// A viewer on another port can miss the change event and stay unfocused.
// Recheck the shared cookie locally. apply() only redraws on a change.
setInterval(sync, 1000);
