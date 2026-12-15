import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api, when } from './api.js';

// Settings (AD18, AD20, AD21): secrets that are written and never read back, and the two connections. An Admin changes
// them; Family sees names and states only. The server enforces both.
const PROVIDERS = [['anthropic', 'Anthropic'], ['openrouter', 'OpenRouter'], ['on-device', 'On the device']];
const MODELS = [['claude-sonnet-5-5', 'Claude Sonnet 5.5'], ['claude-haiku-5-5', 'Claude Haiku 5.5'], ['claude-opus-5-5', 'Claude Opus 5.5']];
const PROVIDER = Object.fromEntries(PROVIDERS);
const AI_KEY = 'AI_API_KEY', HA_TOKEN = 'HA_LONG_LIVED_TOKEN';
const SAYS = {
  NotSet: 'Not set up: the address or the token is missing',
  Offline: 'Offline: it does not answer',
  NotAllowed: 'Not allowed: the token was refused',
  RateLimited: 'Rate limited: it asked to wait',
  ServerError: 'Server error: it answered with an error',
  HTTPFailed: 'Failed: it answered something unexpected',
  BadAnswer: 'Not understood: the answer was not what Wandbild expects',
};
// The server's plain sentence when it sent one, else a sentence for a call that never arrived.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const who = secret => (secret.used_by || []).map(use => use.plugin).join(', ');
// A number as typed ("2", "0,5"): null for empty, NaN for text or a value out of range.
const num = (text, top) => { const t = String(text).trim().replace(',', '.'); if (!t) return null; const n = /^\d+(\.\d+)?$/.test(t) ? Number(t) : NaN; return n <= top ? n : NaN; };
const show = n => n === null || n === undefined ? '' : String(n);
const eur = n => String(Number(n.toFixed(n < 0.1 ? 3 : 2)));
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
// How often a display gets a new picture (#418, frames 51 and 52): the house's rate, which a display can replace with its own.
const RATES = [[1, 'Every hour'], [3, 'Every 3 hours'], [6, 'Every 6 hours'], [24, 'Once a day']];
const stopped = secret => (secret.used_by || []).some(use => use.stopped);

export function Settings({ token, canEdit, children }) {
  const [secrets, setSecrets] = useState(null);
  const [ha, setHa] = useState(null);
  const [ai, setAi] = useState(null);
  const [quiet, setQuiet] = useState(null);  // {quiet_hours}: the house window, an Admin's to read and write
  const [rate, setRate] = useState(null);    // {refresh}: the house's rate, read by Family too; null when it cannot be read (the section is left out)
  const [error, setError] = useState('');
  const [loadTry, setLoadTry] = useState(0);
  const asked = useRef(0);

  async function load() {
    const mine = ++asked.current;  // only the newest answer counts
    try {
      const [list, haNow, aiNow, quietNow, rateNow] = await Promise.all([api(token, '/secrets'), api(token, '/connections/ha'), api(token, '/connections/ai'),
        canEdit ? api(token, '/quiet-hours') : Promise.resolve({ quiet_hours: null }), api(token, '/refresh').catch(() => null)]);
      if (!Array.isArray(list && list.secrets) || !haNow || !aiNow || !quietNow) throw new Error('The server sent an answer Wandbild does not understand.');
      if (mine === asked.current) { setSecrets(list.secrets); setHa(haNow); setAi(aiNow); setRate(rateNow && typeof rateNow.refresh === 'number' ? rateNow : null); setQuiet(canEdit ? quietNow : null); setError(''); }
      return mine === asked.current;
    } catch (failure) { if (mine === asked.current) setError(say(failure)); return false; }
  }
  useEffect(() => { load(); }, [token, canEdit, loadTry]);

  const head = html`<div class="ad-h"><h1>Settings</h1></div>`;
  if (!secrets || !ha || !ai || (canEdit && !quiet)) {  // an Admin's page waits for the window: its fields start from it
    return html`<div class="wb"><div class="ad-main">${head}${error ? html`<p class="error" role="alert">${error} <button class="btn sm" onClick=${() => setLoadTry(n => n + 1)}>Try again</button></p>` : html`<p class="muted">Loading</p>`}${children}</div></div>`;
  }
  return html`<div class="wb"><div class="ad-main">${head}${error && html`<p class="error" role="alert">${error}</p>`}
    <div class="two"><${Secrets} token=${token} secrets=${secrets} canEdit=${canEdit} reload=${load} setError=${setError} />
      ${canEdit ? html`<${Connections} key=${String(quiet.quiet_hours)} token=${token} ha=${ha} ai=${ai} quiet=${quiet} rate=${rate} secrets=${secrets} reload=${load} setError=${setError} setHa=${setHa} setAi=${setAi} setRate=${setRate} setQuiet=${setQuiet} />`
        : html`<${ReadOnly} ha=${ha} ai=${ai} rate=${rate} />`}</div>
    ${children}</div></div>`;
}

const focusOnce = el => { if (el && !el.dataset.seen) { el.dataset.seen = '1'; el.focus(); } };

function Secrets({ token, secrets, canEdit, reload, setError }) {
  const [editing, setEditing] = useState('');  // the name being written
  const [value, setValue] = useState('');       // typed once, sent, then dropped: never kept after the call
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);  // "Add a secret for a plug-in" (frames 119 and 120): the name and the value of a new PLUGIN_ secret
  const [newName, setNewName] = useState('');
  const [newValue, setNewValue] = useState('');
  const [nameWrong, setNameWrong] = useState(false);
  const closeAdd = () => { setAdding(false); setNewName(''); setNewValue(''); setNameWrong(false); };
  async function add() {
    const name = newName.trim();
    if (busy || !newValue) return;
    if (!name.startsWith('PLUGIN_')) { setNameWrong(true); return; }  // the server holds the same rule; this saves the trip and shows frame 120's line
    setBusy(true);
    try { await api(token, `/secrets/${encodeURIComponent(name)}`, { method: 'PUT', body: { value: newValue } }); setError(''); closeAdd(); await reload(); }
    catch (failure) { setError(say(failure)); }  // the typed value stays, so a retry needs no second paste
    setBusy(false);
  }
  async function save(name) {
    if (busy || !value) return;
    setBusy(true);
    try { await api(token, `/secrets/${encodeURIComponent(name)}`, { method: 'PUT', body: { value } }); setValue(''); setError(''); setEditing(''); await reload(); }
    catch (failure) { setError(say(failure)); }  // the typed value stays, so a retry needs no second paste
    setBusy(false);
  }
  const state = secret => secret.state === 'set' ? 'Set' : secret.state === 'pairing' ? 'Set by pairing' : html`<b class="errt">Missing</b>`;
  return html`<section><h2 class="first">Secrets</h2><table class="t sec"><tbody>
    ${secrets.map(secret => html`<tr key=${secret.name}><td style="overflow-wrap:break-word"><b>${String(secret.name).split(/(?<=_)/).map((part, i) => i ? html`<wbr />${part}` : part)}</b><span class="src">${who(secret) || 'Not used yet'}${stopped(secret) ? ': stopped' : ''}</span></td>
      <td style="width:110px">${state(secret)}</td>
      ${canEdit && html`<td style="width:120px">${secret.state === 'pairing' ? html`<span class="muted">On Displays</span>` :
        editing === secret.name ? null :
        html`<button class="btn sm" aria-label=${(secret.state === 'set' ? 'Replace ' : 'Set value of ') + secret.name} onClick=${() => { setEditing(secret.name); setValue(''); }}>${secret.state === 'set' ? 'Replace' : 'Set value'}</button>`}</td>`}</tr>
      ${canEdit && editing === secret.name && html`<tr key=${secret.name + '-edit'}><td colspan="3"><form onSubmit=${event => { event.preventDefault(); save(secret.name); }}>
        <label class="f" for="sv">New value for ${secret.name}</label>
        <input type="password" id="sv" autocomplete="new-password" spellcheck="false" value=${value} onInput=${e => setValue(e.target.value)} ref=${focusOnce} />
        <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm pri" type="submit" disabled=${busy || !value}>Save</button>
          <button class="btn sm" type="button" onClick=${() => { setEditing(''); setValue(''); }}>Cancel</button></div></form></td></tr>`}`)}
    </tbody></table>
    ${canEdit && !adding && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" onClick=${() => setAdding(true)}><svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M12 5v14M5 12h14"/></svg>Add a secret for a plug-in</button></div>`}
    ${canEdit && adding && html`<section class="panel" aria-label="Add a secret for a plug-in" style="margin-top:var(--tw-s-2)"><form onSubmit=${event => { event.preventDefault(); add(); }}>
      <h3 class="first">Add a secret for a plug-in</h3>
      <label class="f" for="sn">Name</label><input type="text" id="sn" value=${newName} autocomplete="off" spellcheck="false" aria-invalid=${nameWrong ? 'true' : undefined} aria-describedby=${nameWrong ? 'snerr' : 'snh'} ref=${focusOnce}
        onInput=${event => { setNewName(event.target.value); setNameWrong(false); }} />
      ${nameWrong ? html`<p class="errt" id="snerr" role="alert" style="margin-top:var(--tw-s-1)"><b>The name must start with PLUGIN_.</b></p>`
        : html`<p class="muted" id="snh" style="margin-top:var(--tw-s-1)">Starts with PLUGIN_. Only plug-ins can use it.</p>`}
      <label class="f" for="nsv">Value</label><input type="password" id="nsv" autocomplete="off" spellcheck="false" value=${newValue} onInput=${event => setNewValue(event.target.value)} />
      <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" type="submit" disabled=${busy || !newValue || !newName.trim()}>Save</button><button class="btn sm" type="button" onClick=${closeAdd}>Cancel</button></div></form></section>`}
    <p class="muted" style="margin-top:var(--tw-s-2)">You type a value once. Wandbild keeps it encrypted on the server and never shows it again; other screens name the secret, never its value.</p></section>`;
}

function Status({ test, ok, what }) {
  if (!test) return null;
  if (test.ok) return html`<p class="done"><b>Connected${what(test)} · tested ${when(test.at)}</b></p>`;
  return html`<div class="note err"><p><b>${SAYS[test.error] || 'Failed'} · ${when(test.at)}</b></p></div>`;
}

// The house window as the two time fields: "22:00-06:00" is ['22:00', '06:00'], none is two empty fields.
const parts = text => (/^\d\d:\d\d-\d\d:\d\d$/.test(text || '') ? text.split('-') : ['', '']);

function Connections({ token, ha, ai, quiet, rate, secrets, reload, setError, setHa, setAi, setRate, setQuiet }) {
  const [url, setUrl] = useState(ha.url || '');
  // Nothing saved yet: Anthropic and its first model are offered, and Save writes them.
  const [provider, setProvider] = useState(ai.provider || 'anthropic');
  const [model, setModel] = useState(ai.model || ((ai.provider || 'anthropic') === 'anthropic' ? MODELS[0][0] : ''));
  const [baseUrl, setBaseUrl] = useState(ai.base_url || '');
  const lim = ai.limits || {};
  const [priceIn, setPriceIn] = useState(show(lim.price_in_eur));
  const [priceOut, setPriceOut] = useState(show(lim.price_out_eur));
  const [cap, setCap] = useState(show(lim.cap_eur));
  const [mode, setMode] = useState(ai.retag_mode || 'add');  // what a re-tag does with the AI's earlier tags (#472)
  const [from, setFrom] = useState(parts(quiet.quiet_hours)[0]);
  const [to, setTo] = useState(parts(quiet.quiet_hours)[1]);
  const [hours, setHours] = useState(rate ? rate.refresh : null);
  const [busy, setBusy] = useState('');
  const haUses = who(secrets.find(secret => secret.name === HA_TOKEN) || {});
  const aiKey = secrets.find(secret => secret.name === AI_KEY);
  const dirtyHa = url.trim() !== (ha.url || '');
  const same = !!from && from === to;  // a window needs a start that differs from its end
  const half = !from !== !to;          // one field filled: not a window, and not "none"
  const asText = from && to && !same ? `${from}-${to}` : null;
  const was = parts(quiet.quiet_hours)[0] ? quiet.quiet_hours : null;  // a stored text the fields cannot show counts as none
  const dirtyQ = !same && !half && asText !== was;
  const dirtyR = !!rate && hours !== rate.refresh;
  const nIn = num(priceIn, 100000), nOut = num(priceOut, 100000), nCap = num(cap, 10000);
  const priced = provider === 'anthropic';  // OpenRouter reports its cost and the device costs nothing
  const capped = provider !== 'on-device';
  // Only the fields on screen count: a value in a hidden field neither blocks Save nor is sent.
  const badLimit = (priced && (Number.isNaN(nIn) || Number.isNaN(nOut))) || (capped && Number.isNaN(nCap));
  const changes = {};
  if (priced && nIn !== (lim.price_in_eur ?? null) && !Number.isNaN(nIn)) changes.price_in_eur = nIn;
  if (priced && nOut !== (lim.price_out_eur ?? null) && !Number.isNaN(nOut)) changes.price_out_eur = nOut;
  if (capped && nCap !== (lim.cap_eur ?? null) && !Number.isNaN(nCap)) changes.cap_eur = nCap;  // empty clears it: the default 5
  if (mode !== (ai.retag_mode || 'add')) changes.retag_mode = mode;
  const dirtyLimits = Object.keys(changes).length > 0;
  const pricesMissing = priced && (lim.price_in_eur == null || lim.price_out_eur == null);
  const dirtyAi = provider !== ai.provider || model.trim() !== (ai.model || '') || (provider !== 'anthropic' && baseUrl.trim() !== (ai.base_url || ''));
  // The server replaces the whole AI setting: an address no longer shown (Anthropic has none) or cleared is left out, so it goes.
  const aiBody = () => ({ provider, model: model.trim(), ...(provider !== 'anthropic' && baseUrl.trim() ? { base_url: baseUrl.trim() } : {}) });

  async function saveHa() { if (dirtyHa) setHa(await api(token, '/connections/ha', { method: 'PUT', body: { url: url.trim() } })); }
  async function saveQuiet() { if (dirtyQ) { const next = await api(token, '/quiet-hours', { method: 'PUT', body: { quiet_hours: asText } }); setQuiet(next && typeof next === 'object' ? next : { quiet_hours: asText }); } }
  async function saveRate() { if (dirtyR) { const next = await api(token, '/refresh', { method: 'PUT', body: { refresh: hours } }); setRate(next && typeof next === 'object' ? next : { refresh: hours }); } }
  async function saveAi() { if (dirtyAi) setAi(await api(token, '/connections/ai', { method: 'PUT', body: aiBody() })); }
  async function saveLimits() {
    if (!dirtyLimits) return;
    const next = await api(token, '/connections/ai/limits', { method: 'PUT', body: changes });
    setAi(next);
    const now = (next && next.limits) || {};  // what the server keeps: an emptied cap comes back as the default
    setPriceIn(show(now.price_in_eur)); setPriceOut(show(now.price_out_eur)); setCap(show(now.cap_eur)); setMode(next.retag_mode || 'add');
  }
  async function run(label, work) {
    if (busy) return;
    setBusy(label);
    try { if (await work() !== false) setError(''); } catch (failure) { setError(say(failure)); }
    setBusy('');
  }
  const save = () => run('save', async () => { await saveHa(); await saveAi(); await saveLimits(); await saveRate(); await saveQuiet(); return reload(); });  // a failed refresh keeps its own error
  const test = (which) => run(which, async () => {
    if (which === 'ha') { await saveHa(); setHa({ ...(await api(token, '/connections/ha')), last_test: await api(token, '/connections/ha/test', { method: 'POST' }) }); }
    else { await saveAi(); setAi({ ...(await api(token, '/connections/ai')), last_test: await api(token, '/connections/ai/test', { method: 'POST' }) }); }
  });
  const pick = next => {
    setProvider(next);
    if (next === 'anthropic' && !MODELS.some(([id]) => id === model)) setModel(MODELS[0][0]);
    if (next !== 'anthropic' && MODELS.some(([id]) => id === model)) setModel('');  // an Anthropic id means nothing to the other providers
  };
  const models = MODELS.some(([id]) => id === model) || !model ? MODELS : [...MODELS, [model, model]];

  return html`<section><h2 class="first">Home Assistant</h2>
      <${Status} test=${ha.last_test} what=${test => test.version ? ' · Home Assistant ' + test.version : ''} />
      <label class="f" for="ha">Address</label><input type="text" id="ha" value=${url} placeholder="http://192.168.1.10:8123" onInput=${e => setUrl(e.target.value)} />
      <p class="muted" style="margin-top:var(--tw-s-2)">Token: ${HA_TOKEN} from Secrets, made for a Home Assistant user just for Wandbild.</p>
      <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${!!busy} onClick=${() => test('ha')}>Test the connection</button></div>
      ${haUses && html`<h3 style="margin-top:var(--tw-s-4)">Uses it</h3><p class="muted">${haUses}</p>`}</section>
    <section style="grid-column:1 / -1"><div class="two"><div><h2 class="first">AI for tagging</h2>
      <${Status} test=${ai.last_test} what=${() => ''} />
      <label class="f" id="lProvider">Provider</label><div class="range" role="group" aria-labelledby="lProvider">
        ${PROVIDERS.map(([id, text]) => html`<button type="button" aria-pressed=${provider === id} onClick=${() => pick(id)}>${text}</button>`)}</div>
      <label class="f" for="m">Model</label>
      ${provider === 'anthropic' ? html`<select id="m" onChange=${e => setModel(e.target.value)}>${models.map(([id, text]) => html`<option value=${id} selected=${id === model}>${text}</option>`)}</select>`
        : html`<input type="text" id="m" value=${model} maxlength="100" onInput=${e => setModel(e.target.value)} />`}
      ${provider !== 'anthropic' && html`<label class="f" for="bu">Server address${provider === 'openrouter' ? ' (optional)' : ''}</label>
        <input type="text" id="bu" value=${baseUrl} onInput=${e => setBaseUrl(e.target.value)} />`}
      ${provider !== 'on-device' && html`<p class="muted" style="margin-top:var(--tw-s-2)">Key: ${AI_KEY} from Secrets${aiKey && aiKey.state === 'missing' ? ' (not set yet)' : ''}.</p>`}
      ${pricesMissing && html`<div class="note err" role="status" style="margin-top:var(--tw-s-3)"><p><b>The prices of this model are missing</b></p>
        <p class="muted">Art import does not tag pictures until both are set. Without them, Wandbild cannot keep the monthly cap.</p></div>`}
      ${priced && html`<div class="two" style="row-gap:0"><div><label class="f" for="pi">Input price</label><input type="text" id="pi" value=${priceIn} inputmode="decimal" aria-describedby="pn" aria-invalid=${Number.isNaN(nIn) ? 'true' : null} onInput=${e => setPriceIn(e.target.value)} /></div>
        <div><label class="f" for="po">Output price</label><input type="text" id="po" value=${priceOut} inputmode="decimal" aria-describedby="pn" aria-invalid=${Number.isNaN(nOut) ? 'true' : null} onInput=${e => setPriceOut(e.target.value)} /></div></div>
        <p class="muted" id="pn">EUR per million tokens. Anthropic lists them in US dollars, so convert them first.</p>`}
      ${provider !== 'on-device' && !pricesMissing && ai.estimate_per_picture_eur != null && html`<p style="margin-top:var(--tw-s-2)"><b>About ${eur(ai.estimate_per_picture_eur)} EUR a picture</b> with this model.</p>`}
      ${provider !== 'on-device' && ai.spent && html`<p><b>Spent in ${MONTHS[Number(String(ai.spent.month).slice(5, 7)) - 1] || ai.spent.month}: ${eur(ai.spent.eur)} EUR of ${eur(lim.cap_eur ?? 5)} EUR</b> <span class="muted">on <span style="white-space:nowrap">${ai.spent.pictures} pictures</span></span></p>`}
      ${provider !== 'on-device' && html`<label class="f" for="cap">Monthly cap (EUR)</label><input type="text" id="cap" value=${cap} inputmode="decimal" style="max-width:8rem" aria-invalid=${Number.isNaN(nCap) ? 'true' : null} onInput=${e => setCap(e.target.value)} />
        <p class="muted">Default 5 EUR. At the cap, tagging pauses until next month or until you raise it.</p>`}
      <label class="f" id="lRetag">When re-tagging</label><div class="range" role="group" aria-labelledby="lRetag">
        <button type="button" aria-pressed=${mode === 'add'} onClick=${() => setMode('add')}>Add tags only</button>
        <button type="button" aria-pressed=${mode === 'replace'} onClick=${() => setMode('replace')}>Replace the AI's tags</button></div>
      <p class="muted">Add tags only never removes a tag. Replace the AI's tags takes off tags the AI set that no longer fit. Tags you set yourself always stay.</p>
      <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${!!busy} onClick=${() => test('ai')}>Test the connection</button></div></div>
      <div><h2 class="first">Where the pictures go</h2><p>With Anthropic or OpenRouter, one 1024 px copy of each picture, EXIF removed, goes to the provider named here. Private cards are included.</p>
        <p class="muted" style="margin-top:var(--tw-s-2)">On the device: no picture leaves the house. It needs a Mac running the Wandbild helper.</p></div></div></section>
    <section style="grid-column:1 / -1"><h2 class="first">Quiet hours</h2><p>No automatic sends in this window. The TV stays as it is and nothing wakes it. Show now still works.</p>
      <div class="row" style="margin-top:var(--tw-s-2)"><label for="qs" class="muted">From</label><input type="time" id="qs" value=${from} style="width:8em" aria-invalid=${same ? 'true' : null} aria-describedby=${same ? 'qerr' : null} onInput=${e => setFrom(e.target.value)} />
        <label for="qe" class="muted">To</label><input type="time" id="qe" value=${to} style="width:8em" aria-invalid=${same ? 'true' : null} aria-describedby=${same ? 'qerr' : null} onInput=${e => setTo(e.target.value)} /></div>
      ${same && html`<p class="errt" id="qerr" role="alert" style="margin-top:var(--tw-s-2)"><b>From and To must differ.</b></p>`}
      <p class="muted" style="margin-top:var(--tw-s-2)">Vienna time. A window can cross midnight: 22:00 to 06:00 runs overnight. Leave both empty for no quiet hours. A display can have its own window, which replaces this one for that display.</p></section>
    ${rate && html`<section style="grid-column:1 / -1"><h2 class="first">Change the picture</h2><p>How often a display gets a new picture.</p>
      <div style="margin-top:var(--tw-s-2)"><div class="range wrap" role="group" aria-label="Change the picture">${RATES.map(([value, text]) => html`<button type="button" key=${value} aria-pressed=${hours === value} onClick=${() => setHours(value)}>${text}</button>`)}</div></div>
      <p class="muted" style="margin-top:var(--tw-s-2)">A display can have its own rate, which replaces this one for that display. A Frame TV gets a new upload with each change.</p></section>`}
      <div class="foot" style="grid-column:1 / -1"><button class="btn pri" disabled=${!!busy || !(dirtyHa || dirtyAi || dirtyQ || dirtyLimits || dirtyR) || (dirtyAi && !model.trim()) || same || half || badLimit} onClick=${save}>Save</button>
        <button class="btn" disabled=${!!busy} onClick=${() => { setUrl(ha.url || ''); setProvider(ai.provider || 'anthropic'); setModel(ai.model || ((ai.provider || 'anthropic') === 'anthropic' ? MODELS[0][0] : '')); setBaseUrl(ai.base_url || ''); setPriceIn(show(lim.price_in_eur)); setPriceOut(show(lim.price_out_eur)); setCap(show(lim.cap_eur)); setMode(ai.retag_mode || 'add'); setFrom(parts(quiet.quiet_hours)[0]); setTo(parts(quiet.quiet_hours)[1]); setHours(rate ? rate.refresh : null); }}>Cancel</button></div>`;
}

function ReadOnly({ ha, ai, rate }) {
  const line = (test, what) => !test ? 'Not tested yet' : test.ok ? `Connected${what} · tested ${when(test.at)}` : `${(SAYS[test.error] || 'Failed').split(':')[0]} · tested ${when(test.at)}`;
  return html`<section><h2 class="first">Connections</h2><dl class="meta ro">
    <dt>Home Assistant</dt><dd>${ha.url ? line(ha.last_test, ha.last_test && ha.last_test.version ? ' · ' + ha.last_test.version : '') : 'Not set up'}</dd>
    <dt>AI for tagging</dt><dd>${ai.provider ? `${PROVIDER[ai.provider] || ai.provider} · ${line(ai.last_test, '')}` : 'Not set up'}</dd></dl>
    <p class="muted" style="margin-top:var(--tw-s-3)">You can see what is set up. An Admin changes it.</p></section>
    ${rate && html`<section><h2 class="first">Change the picture</h2><p>How often a display gets a new picture.</p>${RATES.some(([value]) => value === rate.refresh) && html`<p><b>${RATES.find(([value]) => value === rate.refresh)[1]}</b></p>`}</section>`}`;
}
