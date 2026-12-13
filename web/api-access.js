import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api, when } from './api.js';

// API access (AD22): callers for scripts and apps, a token shown once, revoke. Admin only; the server enforces it.
export function ApiAccess({ token, me = '' }) {
  const [callers, setCallers] = useState(null);
  const [error, setError] = useState('');
  const [fresh, setFresh] = useState(null);  // the caller just created, with its token: shown once, never stored
  const [name, setName] = useState('');
  const [role, setRole] = useState('family');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [revoking, setRevoking] = useState(0);  // the id being revoked: one at a time
  const [loadTry, setLoadTry] = useState(0);
  const asked = useRef(0);

  async function load() {
    const mine = ++asked.current;  // only the newest answer counts: a slow earlier one must not undo a newer list
    try {
      const found = (await api(token, '/callers')).callers;
      if (mine === asked.current) { setCallers(found); setError(''); }
    } catch (failure) {
      if (mine === asked.current) setError(failure.status === 403 ? 'API access is for Admins.' : say(failure));
    }
  }
  useEffect(() => { load(); }, [token, loadTry]);

  async function create(event) {
    event.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    try {
      const made = await api(token, '/callers', { method: 'POST', body: { name: name.trim(), role } });
      setFresh(made); setName(''); setCopied(false); setError('');
      await load();
    } catch (failure) { setError(say(failure)); }
    setBusy(false);
  }
  async function revoke(caller) {
    if (revoking) return;
    setRevoking(caller.id);
    try { await api(token, `/callers/${caller.id}`, { method: 'DELETE' }); setError(''); await load(); }
    catch (failure) { setError(say(failure)); }
    setRevoking(0);
  }
  async function copy() {
    try { await navigator.clipboard.writeText(fresh.token); setCopied(true); } catch (_) { setError('Copy failed: select the token and copy it.'); }
  }

  const live = (callers || []).filter(item => !item.revoked_at);
  const mine = item => me && item.name.toLowerCase() === me.toLowerCase();  // revoking yourself would end this session
  const lastAdmin = live.filter(item => item.role === 'admin').length === 1;
  return html`<div class="wb"><div class="ad-main"><div class="ad-h"><h1>API access</h1></div>
    ${error && html`<p class="error" role="alert">${error}${callers === null && html` <button class="btn sm" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>`}</p>`}
    <div class="plan"><section>
      ${fresh && html`<div class="note once" role="status"><h3>${fresh.name}'s token, shown once</h3>
        <div class="tok"><code>${fresh.token}</code><button class="btn sm" onClick=${copy}>${copied ? 'Copied' : 'Copy'}</button></div>
        <p class="muted">Paste it into the caller. Wandbild can't show it again.</p></div>`}
      ${callers === null ? html`<p class="muted">${error ? '' : 'Loading'}</p>` : html`<table class="t"><thead><tr><th scope="col">Caller</th><th scope="col">Role</th>
        <th scope="col" class="only-d">Created</th><th scope="col">Last used</th><td></td></tr></thead><tbody>
        ${callers.map(item => item.revoked_at ? html`<tr class="gone" key=${item.id}><td><b>${item.name}</b></td><td>${label(item.role)}</td>
            <td class="only-d">${when(item.created_at)}</td><td colspan="2">Revoked ${when(item.revoked_at)}</td></tr>` :
          html`<tr key=${item.id}><td><b>${item.name}</b><span class="src only-m">${origin(item)} · ${when(item.created_at)}</span></td>
            <td>${label(item.role)}</td><td class="only-d">${origin(item)} · ${when(item.created_at)}</td><td>${when(item.last_used_at)}</td>
            <td style="width:120px"><button class="btn sm" aria-label=${'Revoke ' + item.name} disabled=${(item.role === 'admin' && lastAdmin) || mine(item) || revoking === item.id} onClick=${() => revoke(item)}>Revoke</button>
              ${item.role === 'admin' && lastAdmin ? html`<span class="src">The last Admin stays</span>` : mine(item) ? html`<span class="src">You are signed in as this caller</span>` : null}</td></tr>`)}
        </tbody></table>`}
      <p class="muted" style="margin-top:var(--tw-s-2)">Revoking takes effect at the caller's next call. Display tokens are on each display, under Displays.</p>
    </section>
    <section class="panel"><h2 class="first">Create a caller</h2>
      <p class="muted">For Home Assistant, a script or a shortcut. People get their token in People.</p>
      <form onSubmit=${create}><label class="f" for="cn">Name</label>
        <input type="text" id="cn" value=${name} placeholder="Backup script" maxlength="100" onInput=${e => setName(e.target.value)} />
        <label class="f">Role</label>
        <div class="range" role="group" aria-label="Role">
          <button type="button" aria-pressed=${role === 'family'} onClick=${() => setRole('family')}>Family</button>
          <button type="button" aria-pressed=${role === 'admin'} onClick=${() => setRole('admin')}>Admin</button></div>
        <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" type="submit" disabled=${busy || !name.trim()}>Create</button></div>
      </form></section></div></div></div>`;
}

const label = role => role === 'admin' ? 'Admin' : 'Family';
const origin = item => item.person_id ? 'Person' : 'Caller';

// The server's plain sentence when it sent one, else a sentence for a call that never arrived.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
