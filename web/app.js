import { html, render, useState, useEffect } from './vendor/htm-preact-3.1.1.module.js';
import { PreviewPane } from './preview-pane.js';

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
function App() {
  const [token, setToken] = useState(() => read(tokenKey));
  const [entry, setEntry] = useState('');
  const [view, setView] = useState('home');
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
    ${notice && html`<p class="notice" role="status">${notice}</p>`}
    ${!token ? html`<form onSubmit=${enter}>
      <label for="token">Bearer token</label>
      <input id="token" type="password" autoComplete="off" required value=${entry} onInput=${e => setEntry(e.target.value)} />
      <button type="submit">Continue</button>
    </form>` : html`
      <nav aria-label="Main">
        <button aria-current=${view === 'home' ? 'page' : undefined} onClick=${() => setView('home')}>Home</button>
        <button aria-current=${view === 'settings' ? 'page' : undefined} onClick=${() => setView('settings')}>Settings</button>
      </nav>
      <p class="sync" data-state=${state} role="status">${state}</p>
      ${view === 'home' ? html`<section aria-label="Home"><${PreviewPane} token=${token} at=${previewAt} />
        <p>Version ${version}</p><button onClick=${() => setRetry(n => n + 1)}>Sync now</button></section>` : html`
        <section aria-label="Settings"><h2>Settings</h2>
          <label for="theme">Theme </label><select id="theme" value=${theme} onChange=${chooseTheme}>
            <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
          </select>
          <p><button onClick=${() => { save(tokenKey, ''); setToken(''); setVersion('—'); }}>Forget token</button></p>
        </section>`}
    `}
  </main>`;
}
render(html`<${App} />`, document.getElementById('app'));
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
