import { html, useState, useEffect } from './vendor/htm-preact-3.1.1.module.js';
import { api, when } from './api.js';

// API access (AD22): callers for scripts and apps, a token shown once, revoke. Admin only; the server enforces it.
export function ApiAccess({ token }) {
  const [callers, setCallers] = useState(null);
  const [error, setError] = useState('');
  const [fresh, setFresh] = useState(null);  // the caller just created, with its token: shown once, never stored
  const [name, setName] = useState('');
  const [role, setRole] = useState('family');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  async function load() {
    try { setCallers((await api(token, '/callers')).callers); setError(''); }
    catch (failure) { setError(failure.status === 403 ? 'API access is for Admins.' : failure.message); }
  }
  useEffect(() => { load(); }, [token]);

  async function create(event) {
    event.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    try {
      const made = await api(token, '/callers', { method: 'POST', body: { name: name.trim(), role } });
      setFresh(made); setName(''); setCopied(false); setError('');
      await load();
    } catch (failure) { setError(failure.status === 409 ? 'A caller with this name exists.' : failure.message); }
    setBusy(false);
  }
  async function revoke(caller) {
    try { await api(token, `/callers/${caller.id}`, { method: 'DELETE' }); setError(''); await load(); }
    catch (failure) { setError(failure.status === 409 ? 'The last Admin stays.' : failure.message); }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(fresh.token); setCopied(true); } catch (_) { setError('Copy failed: select the token and copy it.'); }
  }

  const live = (callers || []).filter(item => !item.revoked_at);
  const lastAdmin = live.filter(item => item.role === 'admin').length === 1;
  return html`<div class="wb"><main class="ad-main"><div class="ad-h"><h1>API access</h1></div>
    ${error && html`<p class="error" role="alert">${error}</p>`}
    <div class="plan"><section>
      ${fresh && html`<div class="note once" role="status"><h3>${fresh.name}'s token, shown once</h3>
        <div class="tok"><code>${fresh.token}</code><button class="btn sm" onClick=${copy}>${copied ? 'Copied' : 'Copy'}</button></div>
        <p class="muted">Paste it into the caller. Wandbild can't show it again.</p></div>`}
      ${callers === null ? html`<p class="muted">Loading</p>` : html`<table class="t"><thead><tr><td><b>Caller</b></td><td><b>Role</b></td>
        <td class="only-d"><b>Created</b></td><td><b>Last used</b></td><td></td></tr></thead><tbody>
        ${callers.map(item => item.revoked_at ? html`<tr class="gone" key=${item.id}><td><b>${item.name}</b></td><td>${label(item.role)}</td>
            <td class="only-d">${when(item.created_at)}</td><td colspan="2">Revoked ${when(item.revoked_at)}</td></tr>` :
          html`<tr key=${item.id}><td><b>${item.name}</b><span class="src only-m">${origin(item)} · ${when(item.created_at)}</span></td>
            <td>${label(item.role)}</td><td class="only-d">${origin(item)} · ${when(item.created_at)}</td><td>${when(item.last_used_at)}</td>
            <td style="width:120px"><button class="btn sm" disabled=${item.role === 'admin' && lastAdmin} onClick=${() => revoke(item)}>Revoke</button>
              ${item.role === 'admin' && lastAdmin && html`<span class="src">The last Admin stays</span>`}</td></tr>`)}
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
      </form></section></div></main></div>`;
}

const label = role => role === 'admin' ? 'Admin' : 'Family';
const origin = item => item.person_id ? 'Person' : 'Caller';
