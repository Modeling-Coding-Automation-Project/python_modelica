import { t } from './i18n.js';
import { toast } from './ui.js';

// Each screen is served on its own port. Keep links usable as ordinary URLs
// and let the desktop host handle its own three top-level windows.
type Screen = 'editor' | 'viewer' | 'mechanism';
const shortcuts = new Map<string, Screen>([['E', 'editor'], ['R', 'viewer'], ['T', 'mechanism']]);
type Peer = { tab: Window; name: string; ancestor?: boolean };

export function navigation(select?: (path: string) => void) {
  const { screen, ports, desktop }: { screen: Screen; ports: Record<Screen, number>; desktop: boolean } =
    JSON.parse(document.querySelector('#navigation')!.textContent!);
  const links = new Map<Screen, HTMLAnchorElement>();
  const origins = new Map<string, Screen>();
  for (const [key, target] of shortcuts) {
    if (target === screen) continue;
    const url = new URL('/', location.href);
    url.port = String(ports[target]);
    origins.set(url.origin, target);
    const link = document.querySelector<HTMLAnchorElement>('#' + target + '-link')!;
    link.href = url.href;
    link.setAttribute('aria-keyshortcuts', `Control+${key} Control+Alt+${key}`);
    links.set(target, link);
  }

  window.addEventListener('keydown', event => {
    if (event.isComposing || event.shiftKey || !event.ctrlKey || event.metaKey) return;
    const target = shortcuts.get(event.key.toUpperCase());
    if (!target) return;
    event.preventDefault();
    event.stopPropagation();
    if (!event.repeat) links.get(target)?.click();
  }, true);

  if (!desktop) connectTabs(links, origins, select);
  return (path?: string | null) => {
    for (const [target, link] of links) {
      if (target !== 'editor') link.search = path ? '?' + new URLSearchParams({ path }) : '';
    }
  };
}

function connectTabs(links: Map<Screen, HTMLAnchorElement>, origins: Map<string, Screen>,
                     select?: (path: string) => void) {
  // Targeting a named tab can change its window.opener. Keep the original
  // parent for the lifetime of this document, even after visiting a child.
  const parentOrigin = document.referrer ? new URL(document.referrer).origin : '';
  const opener: Window | null = origins.has(parentOrigin) ? window.opener : null;
  const peers = new Map<Screen, Peer>();
  const tabName = () => 'pm-' + crypto.getRandomValues(new Uint32Array(4)).join('-');
  const validName = (name: string) => /^pm-(\d+-){3}\d+$/.test(name);
  if (!validName(window.name)) window.name = tabName();
  const hello = { type: 'pm-hello', name: window.name };
  if (opener) {
    const register = () => opener.postMessage(hello, parentOrigin);
    register();
    // Reconnect if the opener was refreshed while this tab was hidden.
    window.addEventListener('focus', register);
  }

  const blocked = () => toast(t('ui.popupBlocked'), true);
  function activate(target: Screen, path: string) {
    const peer = peers.get(target);
    if (!peer || peer.tab.closed) return false;
    if (path && target !== 'editor') {
      peer.tab.postMessage({ type: 'pm-project', path }, links.get(target)!.origin);
    }
    // Targeting an opener by name also works in browsers which ignore
    // opener.focus(). An empty URL leaves the live document intact.
    if (peer.ancestor && opener?.opener && !opener.opener.closed) {
      // In a chain A → B → C, targeting B by name from C would replace
      // B's opener and break its link back to A. Let A focus B instead.
      peer.tab.postMessage({ type: 'pm-raise' }, parentOrigin);
    } else if (peer.tab === opener && opener === window.opener) {
      const parent = window.open('', peer.name);
      if (parent === peer.tab) parent.focus();
      else blocked();
    } else peer.tab.focus();
    return true;
  }

  window.addEventListener('message', event => {
    const from = origins.get(event.origin);
    if (!from || !event.source || !event.data) return;
    const peer = peers.get(from);
    const { type, name, target, path } = event.data;
    if (type === 'pm-hello' && validName(name)) {
      peers.set(from, { tab: event.source as Window, name });
      event.source.postMessage({ type: 'pm-parent', name: window.name, ancestor: !!opener && !opener.closed },
        { targetOrigin: event.origin });
    } else if (type === 'pm-parent' && event.source === opener && validName(name)) {
      peers.set(from, { tab: opener, name, ancestor: event.data.ancestor });
    } else if (peer?.tab === event.source) {
      if (type === 'pm-raise') opener?.postMessage({ type: 'pm-focus' }, parentOrigin);
      if (type === 'pm-focus') peer.tab.focus();
      if (type === 'pm-project' && typeof path === 'string' && path) select?.(path);
      if (type === 'pm-switch' && typeof path === 'string' && links.has(target) && target !== from) {
        event.ports[0]?.postMessage(activate(target, path));
      }
    }
  });

  for (const [target, link] of links) {
    link.onclick = event => {
      if (event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return;
      event.preventDefault();
      const path = new URL(link.href).searchParams.get('path') ?? '';
      if (activate(target, path)) return;
      const open = () => {
        const name = tabName();
        const tab = window.open(link.href, name);
        if (tab) peers.set(target, { tab, name });
        else blocked();
      };
      // Cross-origin siblings cannot target one another by name. Ask the
      // common tab to activate its existing window before opening a new one.
      for (const [other, peer] of peers) {
        if (other === target || peer.tab.closed) continue;
        const { port1, port2 } = new MessageChannel();
        const timer = setTimeout(() => { port1.close(); open(); }, 500);
        port1.onmessage = reply => {
          clearTimeout(timer);
          port1.close();
          if (!reply.data) open();
        };
        peer.tab.postMessage({ type: 'pm-switch', target, path }, links.get(other)!.origin, [port2]);
        return;
      }
      open();
    };
  }
}
