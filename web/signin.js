import { html, useState } from './vendor/htm-preact-3.1.1.module.js';

// Signing in (AD07, AD08, AD09): a setup link, a pasted token, a token that stopped working, the home network.
export const SETUP = '#setup=';
export const TOKEN_KEY = 'wandbild-token';
export const COMMAND = 'python -m wandbild.store caller link';
const NO_STORAGE = 'This browser blocks storage, so it cannot keep a token. Allow site data for Wandbild, then open the link again.';
const GONE = `This setup link was used or has expired. Run ${COMMAND} on the server for a new one.`;
const FAILED = 'The server could not redeem the setup link. Open the same link again in a moment.';
const AWAY = 'The setup link works on the home network only. Connect to the home Wi-Fi, then open the link again.';

function storageWorks() {
  try { localStorage.setItem('wandbild-probe', '1'); const read = localStorage.getItem('wandbild-probe') === '1'; localStorage.removeItem('wandbild-probe'); return read; }
  catch (_) { return false; }
}

// A setup link opens the app at /#setup=<secret>. The secret leaves the address bar and the history first, before any
// other code reads the hash. A browser that cannot keep the token must not redeem the link: it works once.
// Answers null when the address holds no link, else {token} or {error}.
export function setupFromLink() {
  if (!location.hash.startsWith(SETUP)) return null;
  const secret = location.hash.slice(SETUP.length);
  history.replaceState(null, '', location.pathname + location.search);
  if (!storageWorks()) return Promise.resolve({ error: NO_STORAGE });
  return redeem(secret);
}

async function redeem(secret) {
  try {
    const response = await fetch('/api/v1/setup-link', { method: 'POST', cache: 'no-store', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ secret }) });
    if (response.status === 410) return { error: GONE };
    if (response.status === 403) return { error: AWAY };
    if (!response.ok) return { error: FAILED };
    const { token } = await response.json();
    if (!token) return { error: FAILED };
    try { localStorage.setItem(TOKEN_KEY, token); } catch (_) { return { error: NO_STORAGE }; }
    return { token };
  } catch (_) { return { error: 'Cannot reach the server. Connect to the home network, then open the link again.' }; }
}

// Any request with a token that the server answers 401 means the token is revoked or wrong, whichever screen made it.
export function watchUnauthorized(onUnauthorized, target = window) {
  const original = target.fetch.bind(target);
  target.fetch = async (input, init) => {
    const response = await original(input, init);
    const address = typeof input === 'string' ? input : input && input.url;
    const sent = init && init.headers && init.headers.Authorization;
    if (response.status === 401 && address && address.startsWith('/api/v1/') && sent) onUnauthorized(sent);
    return response;
  };
  return () => { target.fetch = original; };
}

const Logo = () => html`<img class="on-light" src="/design/logo/lockup.svg" alt="Wandbild" /><img class="on-dark" src="/design/logo/lockup-on-dark.svg" alt="Wandbild" />`;

// AD07, AD08 and the setup-link failures: paste a token. `problem` is the red note, if any.
export function SignIn({ problem, onToken }) {
  const [entry, setEntry] = useState('');
  return html`<div class="wb"><main class="ad-solo"><${Logo} /><h1>${problem === 'revoked' ? 'Not signed in' : 'Sign in'}</h1>
    ${problem === 'revoked' ? html`<div class="note err" role="alert"><p><b>This device's token was revoked or is wrong.</b></p>
        <p class="muted">Get a new token from an Admin and paste it here. If you are the Admin, run <code>${COMMAND}</code> on the server for a new setup link.</p></div>`
      : problem ? html`<div class="note err" role="alert"><p><b>${problem}</b></p></div>`
      : html`<p>Paste your token to plan what the wall shows.</p>`}
    <form onSubmit=${event => { event.preventDefault(); if (entry.trim()) { onToken(entry.trim()); setEntry(''); } }}>
      <label class="f" for="tk">Your token</label>
      <input type="password" id="tk" placeholder="wb_…" autocomplete="new-password" spellcheck="false" value=${entry} onInput=${e => setEntry(e.target.value)} />
      <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" type="submit" disabled=${!entry.trim()}>Sign in</button></div></form>
    <p class="muted" style="margin-top:var(--tw-s-4)">On another device: an Admin gives you a token in Setup › People. This device keeps it, so you paste it once.</p>
    <p class="muted" style="margin-top:var(--tw-s-2)">First time? Open the setup link the install step printed. It works once, for 15 minutes. If it was used or has expired, run <code>${COMMAND}</code> on the server for a new one.</p></main></div>`;
}

// AD09: nothing is shown while the server cannot be reached.
export function Offline({ onRetry }) {
  return html`<div class="wb"><main class="ad-solo"><${Logo} /><h1>Wandbild can't be reached</h1>
    <p>The app works on the home network only. Connect to the home Wi-Fi, then try again.</p>
    <div class="row" style="margin-top:var(--tw-s-4)"><button class="btn pri" onClick=${onRetry}>Try again</button></div></main></div>`;
}
