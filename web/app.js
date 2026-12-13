import { html, render, useState, useEffect } from './vendor/htm-preact-3.1.1.module.js';
import { PreviewPane } from './preview-pane.js';
import { ApiAccess } from './api-access.js';
import { People } from './people.js';
import { Settings } from './settings.js';
import { loadMenu, visibleGroups, resolve, route } from './menu.js';

const tokenKey = 'wandbild-token';
const themeKey = 'wandbild-theme';
// ?at=2026-12-09T19:00 shows the preview as at another time (the pane never writes).
const previewAt = new URLSearchParams(location.search).get('at') || '';
function read(key, fallback = '') {
  try { return localStorage.getItem(key) || fallback; } catch (_) { return fallback; }
}
function save(key, value) {
  try { localStorage.setItem(key, value); return true; } catch (_) { return false; }
}
function Menu({ groups, hash, name, role, onSignOut }) {
  const { group, page } = resolve(groups, hash);
  return html`<header class="ad-top wb">
    <nav class="ad-groups" aria-label="Sections">${groups.map(item => html`<a class="ad-link" href=${route(item, item.pages[0])}
      aria-current=${item === group ? 'true' : undefined}>${item.label}</a>`)}</nav>
    <span class="ad-logo"><img class="on-light" src="/design/logo/lockup.svg" alt="Wandbild" /><img class="on-dark" src="/design/logo/lockup-on-dark.svg" alt="Wandbild" /></span>
    <button class="ad-acct" onClick=${onSignOut}>${name ? name + ' · ' : ''}${role === 'family' ? 'Family · ' : ''}Sign out</button>
  </header>
  <nav class="ad-sub wb" aria-label=${group.label}>${group.pages.map(item => html`<a class="ad-link" href=${route(group, item)}
    aria-current=${item === page ? 'page' : undefined}>${item.label}</a>`)}</nav>`;
}

// A page with no screen yet shows a placeholder; Preview and Settings are the screens that exist.
function Page({ groups, hash, token, name, role, personId, version, theme, chooseTheme, retry }) {
  const { group, page } = resolve(groups, hash);
  if (group.id === 'plan' && page.id === 'preview') {
    return html`<section aria-label=${page.label}><${PreviewPane} token=${token} at=${previewAt} />
      <p>Version ${version}</p><button onClick=${retry}>Sync now</button></section>`;
  }
  if (group.id === 'setup' && page.id === 'settings') {
    return html`<${Settings} token=${token} canEdit=${role === 'admin'}><section aria-label="Appearance"><h2>Appearance</h2>
      <label for="theme">Theme </label><select id="theme" value=${theme} onChange=${chooseTheme}>
        <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
      </select></section><//>`;
  }
  if (group.id === 'setup' && page.id === 'people') return html`<${People} token=${token} canEdit=${role === 'admin'} selfId=${personId} />`;
  if (group.id === 'setup' && page.id === 'api-access') return html`<${ApiAccess} token=${token} me=${name} />`;
  return html`<section aria-label=${page.label}><h2>${page.label}</h2><p class="placeholder">Not built yet.</p></section>`;
}

function App() {
  const [token, setToken] = useState(() => read(tokenKey));
  const [entry, setEntry] = useState('');
  const [groups, setGroups] = useState([]);
  const [role, setRole] = useState('');
  const [personId, setPersonId] = useState(null);
  const [name, setName] = useState('');
  const [hash, setHash] = useState(location.hash);
  const [menuError, setMenuError] = useState('');
  const [menuTry, setMenuTry] = useState(0);
  const [theme, setTheme] = useState(() => read(themeKey, 'system'));
  const [state, setState] = useState('offline');
  const [version, setVersion] = useState('—');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');  // storage warnings: a sync result must not clear them
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    async function sync() {
      setState('syncing');
      try {
        const response = await fetch('/api/v1/health', {
          headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', signal: controller.signal,
        });
        if (response.status === 401) {
          save(tokenKey, ''); setToken(''); setError('Token rejected. Enter a valid token.');
          setState('offline'); return;
        }
        if (!response.ok) throw new Error('Health check failed');
        const data = await response.json();
        setVersion(data.version); setState('synced'); setError('');
      } catch (_) {
        if (!controller.signal.aborted) { setState('offline'); setError('Cannot reach the server. Try again when connected.'); }
      }
    }
    const offline = () => setState('offline');
    sync();
    window.addEventListener('online', sync);
    window.addEventListener('offline', offline);
    return () => { controller.abort(); window.removeEventListener('online', sync); window.removeEventListener('offline', offline); };
  }, [token, retry]);

  useEffect(() => {
    const change = () => setHash(location.hash);
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  useEffect(() => {
    loadMenu().then(found => { setGroups(found); setMenuError(''); })
      .catch(() => setMenuError('The menu could not be loaded.'));
  }, [menuTry]);
  useEffect(() => {
    setRole(''); setName('');
    if (!token) return;
    let current = true;  // an answer for an earlier token must not set the role of this one
    fetch('/api/v1/me', { headers: { Authorization: `Bearer ${token}` }, cache: 'no-store' })
      .then(response => response.ok ? response.json() : null)
      .then(me => { if (me && current) { setRole(me.role); setName(me.name); setPersonId(me.person_id ?? null); } }).catch(() => {});
    return () => { current = false; };
  }, [token]);

  function enter(event) {
    event.preventDefault();
    if (!entry.trim()) return;
    const value = entry.trim();
    const stored = save(tokenKey, value);
    setToken(value); setEntry('');
    setError('');
    setNotice(stored ? '' : 'Browser storage is unavailable; the token lasts for this session.');
  }
  function chooseTheme(event) {
    const value = event.target.value;
    setTheme(value);
    document.documentElement.classList.remove('tw-light', 'tw-dark');
    if (value !== 'system') document.documentElement.classList.add('tw-' + value);
    if (!save(themeKey, value)) setNotice('Browser storage is unavailable; the theme lasts for this session.');
  }
  return html`<main>
    <h1>Wandbild</h1>
    ${error && html`<p class="error" role="alert">${error}</p>`}
    ${menuError && token && html`<p class="error" role="alert">${menuError} <button onClick=${() => setMenuTry(n => n + 1)}>Try again</button>
      <button onClick=${() => { save(tokenKey, ''); setToken(''); setVersion('—'); }}>Sign out</button></p>`}
    ${notice && html`<p class="notice" role="status">${notice}</p>`}
    ${!token ? html`<form onSubmit=${enter}>
      <label for="token">Bearer token</label>
      <input id="token" type="password" autoComplete="off" required value=${entry} onInput=${e => setEntry(e.target.value)} />
      <button type="submit">Continue</button>
    </form>` : html`
      ${groups.length ? html`<${Menu} groups=${visibleGroups(groups, role)} hash=${hash} name=${name} role=${role}
        onSignOut=${() => { save(tokenKey, ''); setToken(''); setVersion('—'); setRole(''); setName(''); }} />` : null}
      <p class="sync" data-state=${state} role="status">${state}</p>
      ${groups.length ? html`<${Page} groups=${visibleGroups(groups, role)} hash=${hash} token=${token} name=${name} role=${role} personId=${personId}
        version=${version} theme=${theme} chooseTheme=${chooseTheme} retry=${() => setRetry(n => n + 1)} />` : null}
    `}
  </main>`;
}
render(html`<${App} />`, document.getElementById('app'));
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
