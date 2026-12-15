import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { Designs } from './plugin-designs.js';

// Plug-ins (#25 slice 4, screen 18 and 118): every data plug-in with its kind, cadence and last fetch, and the form for a
// config plug-in (name, address, secret, cadence, the fields to keep, test, remove). An Admin adds, changes and removes
// config plug-ins; Standard and Code plug-ins come with Wandbild and are only shown. Family reads. The server checks
// every change and names the field that fails; a secret is chosen by its PLUGIN_ name and never read here.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const KINDS = { standard: 'Standard', code: 'Code', config: 'Config' };
const EVERY = [3600, 21600, 43200, 86400];  // the "Fetch every" choices, seconds; null is "Only when a screen needs it"
const hours = seconds => seconds % 3600 === 0 ? `${seconds / 3600} h` : seconds % 60 === 0 && seconds < 3600 ? `${seconds / 60} min` : `${Math.round(seconds / 360) / 10} h`;
const clock = iso => { const date = new Date(iso); return Number.isNaN(date.getTime()) ? '' : `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`; };
const cadence = plugin => plugin.interval ? `every ${hours(plugin.interval)}` : 'only when a screen needs it';
const CHECK = () => html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;
const PLUS = () => html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M12 5v14M5 12h14"/></svg>`;
const blank = () => ({ name: '', url: '', secret: '', interval: null, old_after: 43200, header: '', fields: [{ path: '', key: '' }] });

// The line under a plug-in's name in the list: what it last did.
function Status({ plugin }) {
  if (plugin.failing) {
    return html`<span class="err">${plugin.old ? 'Old: ' : ''}the last fetch failed${plugin.last_error ? ` (${plugin.last_error})` : ''}${plugin.fetched_at ? ` · last good ${clock(plugin.fetched_at)}` : ''}</span>`;
  }
  if (plugin.fetched_at) return html`<span class="muted ok"><${CHECK} />Last fetch ${clock(plugin.fetched_at)}</span>`;
  return null;
}

export function Plugins({ token, canEdit }) {
  const [list, setList] = useState(null);
  const [secrets, setSecrets] = useState([]);   // the PLUGIN_ names the picker offers
  const [open, setOpen] = useState('');         // the plug-in shown on the right: its id, 'new', or none
  const [draft, setDraft] = useState(null);     // the form's body while a config plug-in is open
  const [test, setTest] = useState(null);       // the last test: {ok, error, values}
  const [error, setError] = useState('');
  const [lost, setLost] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loadTry, setLoadTry] = useState(0);
  const newest = useRef(0);
  const chosen = useRef(0);                 // the newest click on a row; a slower detail answer for an earlier click is dropped

  async function load(keep) {
    const mine = ++newest.current;
    try {
      const [plugins, secret] = await Promise.all([api(token, '/plugins'), api(token, '/secrets').catch(() => null)]);
      if (!Array.isArray(plugins && plugins.plugins)) throw new Error('The server sent a list that cannot be read.');
      if (mine !== newest.current) return;
      setList(plugins.plugins); setLost(false); setError('');
      setSecrets(((secret && secret.secrets) || []).map(item => item.name).filter(name => String(name).startsWith('PLUGIN_')));
      if (keep !== undefined) setOpen(keep);
      return true;
    } catch (failure) { if (mine === newest.current) { setError(say(failure)); setLost(true); } return false; }
  }
  useEffect(() => { load(); }, [token, loadTry]);

  async function choose(plugin) {
    if (busy) return;
    setTest(null); setError('');
    const mine = ++chosen.current;
    setOpen(plugin.id); setDraft(null);
    if (plugin.kind !== 'config') return;
    try {
      const full = await api(token, `/plugins/${encodeURIComponent(plugin.id)}`);
      if (mine !== chosen.current) return;
      if (!full || !Array.isArray(full.fields)) throw new Error('The server sent a plug-in that cannot be read.');
      setDraft({ name: full.name, url: full.url, secret: full.secret || '', interval: full.interval, old_after: full.old_after, header: full.header || '', fields: full.fields.map(item => ({ ...item })) });
    } catch (failure) { if (mine === chosen.current) setError(say(failure)); }
  }
  const startNew = () => { if (busy) return; chosen.current++; setOpen('new'); setDraft(blank()); setTest(null); setError(''); };
  const set = changes => setDraft(old => ({ ...old, ...changes }));
  const setField = (at, changes) => setDraft(old => ({ ...old, fields: old.fields.map((item, i) => i === at ? { ...item, ...changes } : item) }));
  const body = () => {
    const out = { name: draft.name.trim(), url: draft.url.trim(), interval: draft.interval, old_after: draft.old_after, fields: draft.fields.filter(item => item.path.trim() || item.key.trim()).map(item => ({ path: item.path.trim(), key: item.key.trim() })) };
    if (draft.secret) out.secret = draft.secret;
    if (draft.header) out.header = draft.header;
    return out;
  };

  async function save() {
    if (busy || !draft) return;
    setBusy(true); setError('');
    try {
      const kept = open === 'new' ? await api(token, '/plugins', { method: 'POST', body: body() })
        : await api(token, `/plugins/${encodeURIComponent(open)}`, { method: 'PUT', body: body() });
      const fresh = await load(kept && kept.id ? kept.id : open);
      if (kept && kept.id) await choose({ id: kept.id, kind: 'config' });
      if (!fresh) { setError('Saved, but the list could not be reloaded. Try again.'); setLost(true); }
    } catch (failure) { setError(say(failure)); }
    finally { setBusy(false); }
  }
  async function remove() {
    if (busy || !draft || open === 'new') return;
    setBusy(true); setError('');
    try { await api(token, `/plugins/${encodeURIComponent(open)}`, { method: 'DELETE' }); chosen.current++; setList(old => old.filter(item => item.id !== open)); setOpen(''); setDraft(null); setTest(null); await load(''); }
    catch (failure) { setError(say(failure)); }  // a plug-in a screen uses is refused with the places named
    finally { setBusy(false); }
  }
  async function trial() {
    if (busy || !draft) return;
    setBusy(true); setError(''); setTest(null);
    try { setTest(await api(token, `/plugins/${open === 'new' ? 'draft' : encodeURIComponent(open)}/test`, { method: 'POST', body: body() })); }
    catch (failure) { setError(say(failure)); }
    finally { setBusy(false); }
  }
  const cancel = () => { if (open === 'new') { setOpen(''); setDraft(null); } else { const shown = list.find(item => item.id === open); if (shown) choose(shown); } setError(''); setTest(null); };

  const head = html`<div class="ad-h"><h1>Plug-ins</h1>${canEdit && html`<button class="btn sm" disabled=${busy || !list} onClick=${startNew}><${PLUS} />Add a plug-in</button>`}</div>`;
  if (!list) return html`<div class="wb"><div class="ad-main">${head}${error ? html`<p class="error" role="alert">${error}</p><button class="btn" style="margin-top:var(--tw-s-3)" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>` : html`<p class="muted">Loading…</p>`}</div></div>`;

  const shown = list.find(item => item.id === open);
  const offered = draft && draft.secret && !secrets.includes(draft.secret) ? [draft.secret, ...secrets] : secrets;
  const every = draft && draft.interval !== null && !EVERY.includes(draft.interval) ? [...EVERY, draft.interval].sort((a, b) => a - b) : EVERY;
  const oldAfter = draft && !EVERY.includes(draft.old_after) ? [...EVERY, draft.old_after].sort((a, b) => a - b) : EVERY;

  return html`<div class="wb"><div class="ad-main">${head}
    ${error && html`<p class="error" role="alert" style="margin-top:var(--tw-s-2)">${error}</p>${lost && html`<button class="btn" style="margin-top:var(--tw-s-2)" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>`}`}
    <div class="plan"><section aria-label="All plug-ins">
      ${list.map(plugin => html`<button class="dl pl" key=${plugin.id} aria-current=${open === plugin.id ? 'true' : undefined} onClick=${() => choose(plugin)}><b>${plugin.name}</b>
        <span class="muted">${KINDS[plugin.kind] || plugin.kind} · ${cadence(plugin)}</span><${Status} plugin=${plugin} /></button>`)}
      <p class="muted">Standard plug-ins come with Wandbild and need only their settings; the Home Assistant ones use the connection in Settings. Code and Config plug-ins are added ones.</p></section>
      ${(shown || open === 'new') && html`<section class="panel ed" aria-label="Edit a plug-in"><h2 class="first">${open === 'new' ? 'Add a plug-in' : shown.name}</h2>
        ${shown && shown.failing && html`<p class="chk-note">The last fetch failed${shown.last_error ? ` (${shown.last_error})` : ''}.${shown.fetched_at ? ` The TV shows the values from ${clock(shown.fetched_at)}, the last good fetch, until they are ${hours(shown.old_after)} old.` : ''}</p>`}
        ${shown && shown.kind !== 'config' && html`<p class="muted">${KINDS[shown.kind] || shown.kind} plug-in · ${cadence(shown)}</p><${Designs} key=${shown.id} token=${token} plugin=${shown} canEdit=${canEdit} />`}
        ${draft && html`<${Form} draft=${draft} set=${set} setField=${setField} offered=${offered} every=${every} oldAfter=${oldAfter} canEdit=${canEdit} busy=${busy} test=${test} trial=${trial} />
          ${canEdit && html`<div class="foot"><button class="btn pri" disabled=${busy} onClick=${save}>Save</button><button class="btn" disabled=${busy} onClick=${cancel}>Cancel</button>
            ${open !== 'new' && html`<button class="btn del" disabled=${busy} onClick=${remove}>Remove this plug-in</button>`}</div>`}`}
      </section>`}</div></div></div>`;
}

function Form({ draft, set, setField, offered, every, oldAfter, canEdit, busy, test, trial }) {
  const off = !canEdit || busy;
  const lastTest = test && (test.ok ? `Last test: ${Object.entries(test.values || {}).map(([key, value]) => `${key} = ${value}`).join(', ')}.` : `The test failed: ${test.error}`);
  return html`<label class="f" for="pn">Name</label><input type="text" id="pn" value=${draft.name} disabled=${off} onInput=${event => set({ name: event.target.value })} />
    <label class="f" for="pu">Address</label><input type="text" id="pu" value=${draft.url} disabled=${off} spellcheck="false" onInput=${event => set({ url: event.target.value })} />
    <label class="f" for="ps">Secret, from Settings › Secrets</label>
    <select id="ps" aria-describedby="psh" value=${draft.secret} disabled=${off} onChange=${event => set({ secret: event.target.value })}>${offered.map(name => html`<option key=${name} value=${name}>${name}</option>`)}<option value="">None</option></select>
    <p class="muted" id="psh" style="margin-top:var(--tw-s-1)">${offered.length ? 'Only secrets whose name starts with PLUGIN_ are offered. Add one in Settings › Secrets, for example PLUGIN_POLLEN_KEY.' : 'No plug-in secret yet. In Settings › Secrets, add one whose name starts with PLUGIN_.'}</p>
    <div class="two"><div><label class="f" for="pe">Fetch every</label>
      <select id="pe" value=${draft.interval === null ? '' : String(draft.interval)} disabled=${off} onChange=${event => set({ interval: event.target.value === '' ? null : Number(event.target.value) })}>
        ${every.map(seconds => html`<option key=${seconds} value=${String(seconds)}>${hours(seconds)}</option>`)}<option value="">Only when a screen needs it</option></select></div>
      <div><label class="f" for="po">Old after</label>
      <select id="po" value=${String(draft.old_after)} disabled=${off} onChange=${event => set({ old_after: Number(event.target.value) })}>${oldAfter.map(seconds => html`<option key=${seconds} value=${String(seconds)}>${hours(seconds)}</option>`)}</select></div></div>
    <label class="f">Fields</label><table class="t"><tbody><tr><td class="muted">In the answer</td><td class="muted">Data key</td></tr>
      ${draft.fields.map((item, at) => html`<tr key=${at}><td><input type="text" aria-label=${`In the answer, field ${at + 1}`} value=${item.path} disabled=${off} spellcheck="false" onInput=${event => setField(at, { path: event.target.value })} /></td>
        <td><input type="text" aria-label=${`Data key, field ${at + 1}`} value=${item.key} disabled=${off} spellcheck="false" onInput=${event => setField(at, { key: event.target.value })} /></td></tr>`)}</tbody></table>
    ${canEdit && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${busy || draft.fields.length >= 20} onClick=${() => set({ fields: [...draft.fields, { path: '', key: '' }] })}><${PLUS} />Add a field</button>
      <button class="btn sm" disabled=${busy} onClick=${trial}>Test fetch</button></div>`}
    ${lastTest && html`<p class=${test.ok ? 'muted' : 'errt'} role="status" style="margin-top:var(--tw-s-1)">${lastTest}</p>`}`;
}
