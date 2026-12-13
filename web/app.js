import { html, render, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { PreviewPane } from './preview-pane.js';
import { ApiAccess } from './api-access.js';
import { Displays } from './displays.js';
import { SlotPlan } from './plan-editor.js';
import { DayTypes } from './daytypes.js';
import { Templates } from './templates.js';
import { Start } from './start.js';
import { People } from './people.js';
import { Settings } from './settings.js';
import { loadMenu, visibleGroups, resolve, route } from './menu.js';
import { SignIn, Offline, setupFromLink, watchUnauthorized } from './signin.js';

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
function forget(key) {
  try { localStorage.removeItem(key); } catch (_) { /* nothing was kept */ }
}
// A setup link in the address is taken before anything else reads the hash (signin.js).
const linking = setupFromLink();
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
  if (group.id === 'plan' && page.id === 'slot-plan') return html`<${SlotPlan} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'plan' && page.id === 'day-types') return html`<${DayTypes} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'look' && page.id === 'templates') return html`<${Templates} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'setup' && page.id === 'people') return html`<${People} token=${token} canEdit=${role === 'admin'} selfId=${personId} />`;
  if (group.id === 'setup' && page.id === 'start') return html`<${Start} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'setup' && page.id === 'displays') return html`<${Displays} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'setup' && page.id === 'api-access') return html`<${ApiAccess} token=${token} me=${name} />`;
  return html`<section aria-label=${page.label}><h2>${page.label}</h2><p class="placeholder">Not built yet.</p></section>`;
}

function App() {
  const [token, setToken] = useState(() => linking ? '' : read(tokenKey));
  const [problem, setProblem] = useState('');       // '' | 'revoked' | a sentence for the sign-in screen
  const [unreachable, setUnreachable] = useState(false);
  const [working, setWorking] = useState(!!linking);  // a setup link is being redeemed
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
        if (response.status === 401) { signOut('revoked'); return; }
        if (!response.ok) { setState('offline'); return; }  // a server answer is not "out of reach"
        const data = await response.json();
        setVersion(data.version); setState('synced'); setError(''); setUnreachable(false);
      } catch (_) {
        if (!controller.signal.aborted) { setState('offline'); setUnreachable(true); }
      }
    }
    const offline = () => { setState('offline'); setUnreachable(true); };
    sync();
    window.addEventListener('online', sync);
    window.addEventListener('offline', offline);
    return () => { controller.abort(); window.removeEventListener('online', sync); window.removeEventListener('offline', offline); };
  }, [token, retry]);

  useEffect(() => {
    if (!linking) return;
    linking.then(result => {
      const kept = read(tokenKey);  // a device that is already signed in stays signed in when its link fails
      if (result.token) {
        setToken(result.token);
        try { history.replaceState(null, '', '#/setup/start'); setHash('#/setup/start'); } catch (_) { /* stays on the first screen */ }  // a new device starts at Getting started
      }
      else if (kept) { setToken(kept); setNotice(result.error); }
      else setProblem(result.error);
      setWorking(false);
    });
  }, []);
  const latest = useRef(token);
  latest.current = token;
  // a late 401 for a token that was already replaced must not end the new session
  useEffect(() => watchUnauthorized(sent => { if (sent === `Bearer ${latest.current}`) signOut('revoked'); }), []);
  useEffect(() => {
    const change = () => { if (location.hash.startsWith('#setup=')) { location.reload(); return; } setHash(location.hash); };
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
      .then(async response => {
        // 403 is also the home-network rule: only the display-token answer ends the session
        if (response.status === 403 && current && /display token/i.test(await response.clone().text())) signOut('revoked');
        return response.ok ? response.json() : null;
      })
      .then(me => { if (me && current) { setRole(me.role); setName(me.name); setPersonId(me.person_id ?? null); } }).catch(() => {});
    return () => { current = false; };
  }, [token]);

  function signOut(why = '') {
    forget(tokenKey); setToken(''); setVersion('—'); setRole(''); setName(''); setPersonId(null);
    setProblem(why); setUnreachable(false);
  }
  function enter(value) {
    const stored = save(tokenKey, value);
    setToken(value); setProblem(''); setError('');
    setNotice(stored ? '' : 'Browser storage is unavailable; the token lasts for this session.');
  }
  function chooseTheme(event) {
    const value = event.target.value;
    setTheme(value);
    document.documentElement.classList.remove('tw-light', 'tw-dark');
    if (value !== 'system') document.documentElement.classList.add('tw-' + value);
    if (!save(themeKey, value)) setNotice('Browser storage is unavailable; the theme lasts for this session.');
  }
  if (working) return html`<div class="wb"><main class="ad-solo"><p class="muted" role="status">Signing in</p></main></div>`;
  if (!token) return html`<${SignIn} problem=${problem} onToken=${enter} />`;
  if (unreachable) return html`<${Offline} onRetry=${() => setRetry(n => n + 1)} />`;
  return html`<main>
    <h1>Wandbild</h1>
    ${error && html`<p class="error" role="alert">${error}</p>`}
    ${menuError && token && html`<p class="error" role="alert">${menuError} <button onClick=${() => setMenuTry(n => n + 1)}>Try again</button>
      <button onClick=${() => signOut()}>Sign out</button></p>`}
    ${notice && html`<p class="notice" role="status">${notice}</p>`}
    ${html`
      ${groups.length ? html`<${Menu} groups=${visibleGroups(groups, role)} hash=${hash} name=${name} role=${role}
        onSignOut=${() => signOut()} />` : null}
      <p class="sync" data-state=${state} role="status">${state}</p>
      ${groups.length ? html`<${Page} groups=${visibleGroups(groups, role)} hash=${hash} token=${token} name=${name} role=${role} personId=${personId}
        version=${version} theme=${theme} chooseTheme=${chooseTheme} retry=${() => setRetry(n => n + 1)} />` : null}
    `}
  </main>`;
}
render(html`<${App} />`, document.getElementById('app'));
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
