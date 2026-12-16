import { html, render, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { PreviewPane } from './preview-pane.js';
import { ApiAccess } from './api-access.js';
import { Displays } from './displays.js';
import { SlotPlan } from './plan-editor.js';
import { DayTypes } from './daytypes.js';
import { Templates } from './templates.js';
import { Plugins } from './plugins.js';
import { Start } from './start.js';
import { People } from './people.js';
import { Tags } from './tags.js';
import { Selection } from './selection.js';
import { ArtSettings } from './art-settings.js';
import { Vault } from './vault.js';
import { Review } from './review.js';
import { Import } from './import.js';
import { Picture } from './picture.js';
import { Settings } from './settings.js';
import { loadMenu, visibleGroups, resolve, route } from './menu.js';
import { SignIn, Offline, setupFromLink, watchUnauthorized } from './signin.js';

const tokenKey = 'wandbild-token';
const themeKey = 'wandbild-theme';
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
  const [open, setOpen] = useState(false);  // the account panel of the phone header (frame 78)
  useEffect(() => setOpen(false), [hash]);
  useEffect(() => {
    if (!open) return;
    const close = event => { if (event.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [open]);
  return html`<div class="wb"><header class="ad-top slim">
    <span class="ad-mark"><img class="on-light" src="/design/logo/mark.svg" alt="Wandbild" /><img class="on-dark" src="/design/logo/mark-on-dark.svg" alt="Wandbild" /></span>
    <nav class="ad-groups" aria-label="Sections">${groups.map(item => html`<a class="ad-link" href=${route(item, item.pages[0])}
      aria-current=${item === group ? 'true' : undefined}>${item.label}</a>`)}</nav>
    <span class="ad-logo"><img class="on-light" src="/design/logo/lockup.svg" alt="Wandbild" /><img class="on-dark" src="/design/logo/lockup-on-dark.svg" alt="Wandbild" /></span>
    <button class="ad-acct" onClick=${onSignOut}>${name ? name + ' · ' : ''}${role === 'family' ? 'Family · ' : ''}Sign out</button>
    <button class="ad-me" aria-label=${name ? `Account: ${name}` : 'Account'} aria-expanded=${open ? 'true' : 'false'} aria-controls="account-panel"
      onClick=${() => setOpen(!open)}><span>${name ? name.trim().charAt(0).toUpperCase() : '·'}</span></button>
    ${open && html`<div class="ad-mepanel" id="account-panel">${name && html`<b>${name}</b>`}${role && html`<span class="muted">${role === 'family' ? 'Family' : 'Admin'}</span>`}
      <button class="btn" onClick=${onSignOut}>Sign out</button></div>`}
  </header>
  <nav class="ad-sub" aria-label=${group.label}>${group.pages.map(item => html`<a class="ad-link" href=${route(group, item)}
    aria-current=${item === page ? 'page' : undefined}>${item.label}</a>`)}</nav></div>`;
}

const ART_SCREENS = { import: Import, selection: Selection };
const LOOK_SCREENS = { 'art-settings': ArtSettings };  // keyed so the precache check does not read the page id as an import statement

// A page with no screen yet shows a placeholder; Preview and Settings are the screens that exist.
function Page({ groups, hash, token, name, role, personId, version, theme, chooseTheme, retry }) {
  const { group, page } = resolve(groups, hash);
  if (group.id === 'plan' && page.id === 'preview') {
    return html`<section aria-label=${page.label}><${PreviewPane} token=${token} hash=${hash} />
      <button onClick=${retry}>Sync now</button></section>`;
  }
  if (group.id === 'setup' && page.id === 'settings') {
    return html`<${Settings} token=${token} canEdit=${role === 'admin'}><section aria-label="Appearance"><h2>Appearance</h2>
      <label for="theme">Theme </label><select id="theme" value=${theme} onChange=${chooseTheme}>
        <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
      </select></section><//>`;
  }
  if (group.id === 'plan' && page.id === 'slot-plan') return html`<div class="wb"><div class="ad-main"><${SlotPlan} token=${token} canEdit=${role === 'admin'} /></div></div>`;  // design's rules are scoped to .wb
  if (group.id === 'plan' && page.id === 'day-types') return html`<div class="wb"><div class="ad-main"><${DayTypes} token=${token} canEdit=${role === 'admin'} /></div></div>`;  // design's rules are scoped to .wb
  const third = String(hash || '').replace(/^#\/?/, '').split('/')[2] || '';  // #/art/selection/<display id>: that display is shown first (the Display page's buttons)
  if (group.id === 'look' && page.id in LOOK_SCREENS) { const Screen = LOOK_SCREENS[page.id]; return html`<${Screen} key=${third} token=${token} canEdit=${role === 'admin'} first=${/^\d{1,10}$/.test(third) ? third : ''} />`; }
  if (group.id === 'data' && page.id === 'plug-ins') return html`<${Plugins} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'look' && page.id === 'templates') return html`<${Templates} token=${token} canEdit=${role === 'admin'} />`;
  const picture = String(hash || '').replace(/^#\/?/, '').split('/')[2];  // #/art/vault/<picture id>: one picture's page
  if (group.id === 'art' && page.id === 'vault' && picture) return html`<${Picture} token=${token} id=${(() => { try { return decodeURIComponent(picture); } catch (_) { return picture; } })()} canEdit=${role === 'admin'} />`;
  if (group.id === 'art' && page.id in ART_SCREENS) { const Screen = ART_SCREENS[page.id]; return html`<${Screen} key=${third} token=${token} canEdit=${role === 'admin'} first=${/^\d{1,10}$/.test(third) ? third : ''} />`; }
  if (group.id === 'art' && page.id === 'review') return html`<${Review} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'art' && page.id === 'vault') return html`<${Vault} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'art' && page.id === 'tags') return html`<${Tags} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'setup' && page.id === 'people') return html`<${People} token=${token} canEdit=${role === 'admin'} selfId=${personId} />`;
  if (group.id === 'setup' && page.id === 'start') return html`<${Start} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'setup' && page.id === 'displays') return html`<${Displays} token=${token} canEdit=${role === 'admin'} />`;
  if (group.id === 'setup' && page.id === 'api-access') return html`<${ApiAccess} token=${token} me=${name} />`;
  return html`<section aria-label=${page.label}><div class="ad-h"><h1>${page.label}</h1></div><p class="placeholder">Not built yet.</p></section>`;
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
  const [serverError, setServerError] = useState(false);  // the server answers, but with an error (frame 79)
  const [version, setVersion] = useState('—');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');  // storage warnings: a sync result must not clear them
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    async function sync() {
      try {
        const response = await fetch('/api/v1/health', {
          headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', signal: controller.signal,
        });
        if (response.status === 401) { signOut('revoked'); return; }
        if (!response.ok) { setServerError(true); setUnreachable(false); return; }  // a server answer is not "out of reach"
        const data = await response.json();
        setVersion(data.version); setServerError(false); setError(''); setUnreachable(false);
      } catch (_) {
        if (!controller.signal.aborted) setUnreachable(true);
      }
    }
    const offline = () => setUnreachable(true);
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
    setProblem(why); setUnreachable(false); setServerError(false);
  }
  function enter(value) {
    const stored = save(tokenKey, value);
    setToken(value); setProblem(''); setError(''); setServerError(false);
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
    ${error && html`<p class="error" role="alert">${error}</p>`}
    ${menuError && token && html`<p class="error" role="alert">${menuError} <button onClick=${() => setMenuTry(n => n + 1)}>Try again</button>
      <button onClick=${() => signOut()}>Sign out</button></p>`}
    ${notice && html`<p class="notice" role="status">${notice}</p>`}
    ${html`
      ${groups.length ? html`<${Menu} groups=${visibleGroups(groups, role)} hash=${hash} name=${name} role=${role}
        onSignOut=${() => signOut()} />` : null}
      <div class="app-page">
      ${serverError && html`<div class="note err" role="status"><p><b>Wandbild answers with an error.</b></p><p class="muted">What you see here may be old.</p>
        <button class="btn sm" onClick=${() => setRetry(n => n + 1)}>Try again</button></div>`}
      ${groups.length ? html`<${Page} groups=${visibleGroups(groups, role)} hash=${hash} token=${token} name=${name} role=${role} personId=${personId}
        version=${version} theme=${theme} chooseTheme=${chooseTheme} retry=${() => setRetry(n => n + 1)} />` : null}
      </div>
      ${groups.length ? html`<div class="wb"><footer class="ad-ver muted">Wandbild ${version}</footer></div>` : null}
    `}
  </main>`;
}
render(html`<${App} />`, document.getElementById('app'));
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
