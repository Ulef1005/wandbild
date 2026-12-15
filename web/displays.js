import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api, when } from './api.js';
import { describe } from './tv-status.js';
import { ShowNow } from './show-now.js';

// Displays (AD04 and AD11 to AD14): each screen with its state and the reason, what it shows now, its log, pairing.
// An Admin changes them; Family reads and may press Try now. The server enforces both.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const check = () => html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;
const SHORT = { 'frame-2022': 'The Frame', web: 'Web screen' };
const kindName = (types, id) => (types.find(type => type.id === id) || {}).name || id;
const shortKind = (types, id) => SHORT[id] || kindName(types, id);

// The line under a display's name in the list. A time that is not known is left out.
export function summary(tv, kind) {
  const state = describe(tv);
  const at = when(tv.last_answer || tv.checked_at);
  const prefix = kind ? `${kind} · ` : '';
  if (tv.shown === 'never') return { text: `${prefix}not checked in yet` };
  if (state.error) return { problem: tv.since ? `Not reachable since ${when(tv.since)}` : 'Not reachable', text: ' Is the TV on and on the network?' };
  const shown = tv.shown === 'art' ? 'Art Mode' : tv.shown === 'off' ? 'TV off' : tv.shown === 'tv' ? 'Normal TV' : tv.shown === 'unknown' ? 'something else' : 'showing ours';
  const mismatch = tv.mismatch ? ' · not as planned' : '';
  return { text: `${prefix}${shown}${mismatch}${at !== 'never' ? ` · ${tv.pull ? 'checked in' : 'answered'} ${at}` : ''}` };
}

export function Displays({ token, canEdit }) {
  const [list, setList] = useState(null);     // [{...status, kind, detail}]
  const [types, setTypes] = useState([]);
  const [error, setError] = useState('');
  const [picked, setPicked] = useState(null);  // a display's id, 'new' or null (the first one)
  const [fresh, setFresh] = useState(null);    // {name, url}: a screen address shown once, never stored
  const [copied, setCopied] = useState(false);
  const [loadTry, setLoadTry] = useState(0);
  const asked = useRef(0);

  async function load() {
    const mine = ++asked.current;  // only the newest answer counts
    try {
      const [shown, kinds] = await Promise.all([api(token, '/displays'), api(token, '/display-types')]);
      if (!Array.isArray(shown && shown.displays) || !Array.isArray(kinds && kinds.display_types)) throw new Error('The server answered with something unexpected.');
      const rows = await Promise.all(shown.displays.map(async tv => {
        if (!canEdit) return tv;
        try { return { ...tv, detail: await api(token, `/displays/${tv.id}`) }; } catch (_) { return { ...tv, detailFailed: true }; }
      }));
      if (mine === asked.current) { setTypes(kinds.display_types); setList(rows); setError(''); }
      return mine === asked.current;
    } catch (failure) { if (mine === asked.current) setError(say(failure)); return false; }
  }
  useEffect(() => { load(); }, [token, canEdit, loadTry]);

  const adding = picked === 'new';
  const current = adding ? null : (list || []).find(item => item.id === picked) || (list && list[0]) || null;
  const choose = id => { setPicked(id); setFresh(null); setError(''); };
  const kindOf = tv => (tv.detail ? shortKind(types, tv.detail.adapter) : '');
  const address = (id, secret) => `${location.origin}/api/v1/displays/${id}/screen?token=${secret}`;
  const shownOnce = (made, secret) => { setFresh({ name: made.name, url: address(made.id, secret) }); setCopied(false); };
  async function copy() {
    try { await navigator.clipboard.writeText(fresh.url); setCopied(true); } catch (_) { setError('Copy failed: select the address and copy it.'); }
  }

  const head = html`<div class="ad-h"><h1>Displays</h1>${canEdit && list && list.length > 0 && html`<button class="btn sm" onClick=${() => choose('new')}>Add a display</button>`}</div>`;
  const problem = error && html`<p class="error" role="alert">${error}${list === null && html` <button class="btn sm" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>`}</p>`;
  if (list === null) return html`<div class="wb"><div class="ad-main">${head}${problem}${!error && html`<p class="muted">Loading</p>`}</div></div>`;
  if (list.length === 0 && !adding) {
    return html`<div class="wb"><div class="ad-main">${head}${problem}<div class="panel empty"><h2 class="first">No display yet</h2>
      <p>Turn the TV on and keep it on the same network as Wandbild. Pairing takes three steps and the TV remote. A tablet or any screen with a browser can be a web screen instead.</p>
      ${canEdit && html`<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" onClick=${() => choose('new')}>Add a display</button></div>`}</div></div></div>`;
  }
  return html`<div class="wb"><div class="ad-main">${head}${problem}
    <div class="disp"><aside>${list.map(item => {
        const line = summary({ ...item, pull: item.detail && (types.find(type => type.id === item.detail.adapter) || { capabilities: {} }).capabilities.delivery === 'pull' }, kindOf(item));
        return html`<button class="dl" key=${item.id} aria-current=${!adding && current && current.id === item.id ? 'true' : null} onClick=${() => choose(item.id)}>
          <b>${item.name}</b>${line.problem && html`<span class="err">${line.problem}</span>`}<span class="muted">${line.text}</span></button>`;
      })}
      ${adding && html`<button class="dl" aria-current="true"><b>New display</b><span class="muted">Not added yet</span></button>`}
      <p class="muted">Apple TV and Hisense CanvasTV come later, as their own kinds.</p></aside>
      <section>${fresh && html`<div class="note once" role="status"><h3>Screen address, shown once</h3>
          <div class="tok"><code>${fresh.url}</code><button class="btn sm" onClick=${copy}>${copied ? 'Copied' : 'Copy'}</button></div>
          <p class="muted">Open it in the device's browser, full screen. It holds this display's own token, so no other picture is reachable from it. Wandbild can't show it again: Make a new address revokes this one.</p></div>`}
        ${adding ? html`<${Connection} key="new" token=${token} types=${types} current=${null} onChange=${async made => { await load(); setPicked(made.id); }} onSecret=${shownOnce} onCancel=${() => choose(null)} />`
          : html`<${Detail} key=${current.id} token=${token} tv=${current} canEdit=${canEdit} types=${types} reload=${load}
              onGone=${async () => { setPicked(null); setFresh(null); await load(); }} onSecret=${shownOnce} />`}
      </section></div></div></div>`;
}

// One display: now, Try now, the log and (for an Admin) the connection.
function Detail({ token, tv, canEdit, types, reload, onGone, onSecret }) {
  const [now, setNow] = useState(null);
  const [rows, setRows] = useState(null);
  const [next, setNext] = useState(null);
  const [whole, setWhole] = useState(false);
  const [note, setNote] = useState('');
  const [saved, setSaved] = useState(false);  // the form's Save went through; it lives here because a saved name remounts the form
  const [problem, setProblem] = useState('');
  const asked = useRef(0);
  const later = useRef(null);  // the refresh after Try now

  async function look(more = whole) {
    const mine = ++asked.current;
    try {
      const [state, log] = await Promise.all([api(token, `/displays/${tv.id}/now`), api(token, `/displays/${tv.id}/log?limit=${more ? 100 : 5}`)]);
      if (!Array.isArray(log && log.rows)) throw new Error('The server answered with something unexpected.');
      if (mine === asked.current) { setNow(state); setRows(log.rows); setNext(log.next); setProblem(''); }
    } catch (failure) { if (mine === asked.current) setProblem(say(failure)); }
  }
  useEffect(() => { setSaved(false); look(); return () => { asked.current += 1; clearTimeout(later.current); }; }, [token, tv.id]);

  async function more() {
    try {
      const log = await api(token, `/displays/${tv.id}/log?limit=100${whole && next ? `&before=${encodeURIComponent(next)}` : ''}`);
      setRows(whole ? [...rows, ...log.rows] : log.rows); setNext(log.next); setWhole(true); setProblem('');
    } catch (failure) { setProblem(say(failure)); }
  }
  async function tryNow() {
    try {
      await api(token, `/displays/${tv.id}/check`, { method: 'POST' });
      setNote('Asked. The answer shows here in a moment.'); setProblem('');
      clearTimeout(later.current);
      later.current = setTimeout(() => { look(); reload(); setNote(''); }, 4000);
    } catch (failure) { setNote(''); setProblem(say(failure)); }
  }

  const found = describe(now || tv);
  const state = found.loading ? { title: 'Not checked yet', line: 'Wandbild checks once a minute.' } : found;
  const reason = now && now.reason;
  const slot = now && now.slot ? `Slot ${now.slot}${now.day_type ? `, ${now.day_type}` : ''}${now.slot_start ? ` · since ${when(now.slot_start)}` : ''}` : '';
  const answered = tv.last_answer ? ` · answered ${when(tv.last_answer)}` : '';
  return html`<h2 class="first">${tv.name}</h2>
    ${problem && html`<p class="error" role="alert">${problem}</p>`}
    ${state.error ? html`<div class="note err"><p><b>${tv.since ? `Not reachable since ${when(tv.since)}` : 'Not reachable'}</b></p>
        <p class="muted">Is the TV on and on the network? Wandbild tries again every minute.</p>
        <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" onClick=${tryNow}>Try now</button></div></div>`
      : html`<div class="status"><section class="tvstate" aria-label="Now on this display"><p><b>${state.title}</b><small>${[slot, state.line].filter(Boolean).join(' · ')}${slot ? '' : answered}</small></p>
          ${reason && html`<p class="muted">${reason}</p>`}</section></div>
        <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" onClick=${tryNow}>Try now</button><span class="muted">Checks the TV and shows the right picture at once.</span></div>`}
    ${found.mismatch && html`<p class="muted">Not as planned: the playlist says ${now && now.screen_expected || 'another screen'}.</p>`}
    ${note && html`<p class="muted" role="status">${note}</p>`}
    ${canEdit && html`<${ShowNow} token=${token} tv=${tv} plan=${tv.detail && tv.detail.plan} now=${now} onChange=${async () => { await look(); reload(); }} />`}
    <h2>What happened</h2>
    ${rows === null ? html`<p class="muted">Loading</p>` : rows.length === 0 ? html`<p class="muted">Nothing yet.</p>` : html`<table class="t"><tbody>${rows.map(row => html`<tr key=${row.id}>
      <td style="width:72px">${when(row.at)}</td><td>${row.reason || row.help || entry(row)}</td></tr>`)}</tbody></table>`}
    ${(!whole || next) && rows && rows.length > 0 && (whole ? next : true) && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" onClick=${more}>${whole ? 'Show more' : 'Show the whole log'}</button></div>`}
    ${canEdit && tv.detailFailed && html`<p class="error" role="alert">The connection could not be read. <button class="btn sm" onClick=${reload}>Try again</button></p>`}
    ${canEdit && tv.detail ? html`<h2>Connection</h2><${Connection} key=${JSON.stringify(tv.detail)} token=${token} types=${types} current=${tv.detail} saved=${saved} onSaved=${setSaved} onChange=${async () => { await reload(); }} onGone=${onGone} onSecret=${onSecret} />`
      : !canEdit && html`<p class="muted" style="margin-top:var(--tw-s-3)">You can see the displays and press Try now. An Admin changes them.</p>`}`;
}

// "22:00-06:00" as the two time fields; no window is two empty fields.
const parts = text => (/^\d\d:\d\d-\d\d:\d\d$/.test(text || '') ? text.split('-') : ['', '']);

// How often a display changes its picture (#60, frames 73 and 74): the hours the routes take, and the words for them.
const RATES = [[null, 'House default'], [1, 'Every hour'], [3, 'Every 3 hours'], [6, 'Every 6 hours'], [24, 'Once a day']];
const EVERY = { 1: 'every hour', 3: 'every 3 hours', 6: 'every 6 hours', 24: 'once a day' };
// The card kinds a display may show (#415, frames 73 and 74), in the order of the frames; the server keeps them in this order.
const KINDS = [['artwork', 'Artworks'], ['drawing', 'Drawings'], ['photo', 'Photos'], ['poster', 'Posters']];
const allKinds = () => KINDS.map(([id]) => id);
const kindsOf = found => { const some = Array.isArray(found) ? allKinds().filter(id => found.includes(id)) : []; return some.length ? some : allKinds(); };  // anything else is all four: no limit
const known = hours => (Object.hasOwn(EVERY, hours) ? Number(hours) : null);  // anything but the four rates is the house's

// A log row with no reason of its own: what the engine did.
const entry = row => ({ check: 'Checked the TV', upload: 'Uploaded a picture', show: 'Showed a picture', power: 'Switched the TV' }[row.action] || row.action || 'Event');

// The Admin's form: name, kind, size, address and pairing. A new display is added here; an existing one is changed or removed.
function Connection({ token, types, current, saved, onSaved, onChange, onGone, onSecret, onCancel }) {
  const [name, setName] = useState(current ? current.name : '');
  const [adapter, setAdapter] = useState(current ? current.adapter : '');
  const [size, setSize] = useState(current ? current.resolution : '');
  const [where, setWhere] = useState(current && current.address ? current.address : '');
  const [own, setOwn] = useState(!!(current && current.quiet_hours));  // an own window replaces the house window for this display
  const [from, setFrom] = useState(parts(current && current.quiet_hours)[0]);
  const [to, setTo] = useState(parts(current && current.quiet_hours)[1]);
  const [house, setHouse] = useState(null);  // the house window's text, for the line beside the choice
  const [rate, setRate] = useState(current ? known(current.refresh) : null);  // hours between pictures; null follows the house
  const [houseRate, setHouseRate] = useState(null);  // the house's rate, for the line under the choice
  const [kinds, setKinds] = useState(current ? kindsOf(current.kinds) : allKinds());  // the kinds ticked; all four is no limit
  const [ownRules, setOwnRules] = useState(null);  // whether the display has rules of its own; null until read: the line is left out
  const [noneLeft, setNoneLeft] = useState(0);  // days of the next 7 on which no picture fits (the saved state)
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [removing, setRemoving] = useState(false);
  useEffect(() => {
    if (!current) return undefined;
    let live = true;
    api(token, '/quiet-hours').then(found => { if (live) setHouse((found && found.quiet_hours) || null); }, () => {});  // the line is left out when it cannot be read
    api(token, '/refresh').then(found => { if (live) setHouseRate(found ? known(found.refresh) : null); }, () => {});
    api(token, `/selection/rules?display=${current.id}`).then(found => { if (live) setOwnRules(found && typeof found.own === 'boolean' ? found.own : null); }, () => {});
    api(token, `/selection/check?days=7&display=${current.id}`).then(found => { if (live) setNoneLeft(found && Array.isArray(found.days) ? found.days.filter(day => day && day.none_left).length : 0); }, () => {});  // left out when it cannot be read
    return () => { live = false; };
  }, [token, current && current.id]);
  const same = own && !!from && from === to;
  const half = own && !from !== !to;
  const windowText = own && from && to && !same ? `${from}-${to}` : null;
  const dirtyQ = !!current && !same && !half && (own ? windowText : null) !== (current.quiet_hours || null) && !(own && !windowText);
  const dirtyR = !!current && rate !== known(current.refresh);
  const was = current ? kindsOf(current.kinds) : allKinds();
  const dirtyK = !!current && kinds.join() !== was.join();
  const kind = types.find(type => type.id === adapter);
  const caps = (kind && kind.capabilities) || {};
  const pull = !!kind && caps.delivery === 'pull';
  const sizes = caps.sizes || [];
  const pick = id => { const type = types.find(item => item.id === id); setAdapter(id); setSize(type && (type.capabilities.sizes || []).includes(size) ? size : (type && type.capabilities.sizes ? type.capabilities.sizes[0] : '')); };

  async function save(event) {
    event.preventDefault();
    if (busy || !name.trim()) return;
    if (current && kinds.length === 0) { setProblem('Tick at least one kind.'); return; }
    setBusy(true);
    if (onSaved) onSaved(false);
    try {
      if (current) { await api(token, `/displays/${current.id}`, { method: 'PUT', body: { name: name.trim(), resolution: size, ...(dirtyQ ? { quiet_hours: windowText } : {}), ...(dirtyR ? { refresh: rate } : {}), ...(dirtyK ? { kinds } : {}) } }); await onChange(current); if (onSaved) onSaved(true); }
      else {
        const made = await api(token, '/displays', { method: 'POST', body: { name: name.trim(), adapter, resolution: size, ...(pull ? {} : { address: where.trim() }) } });
        if (made.token) onSecret(made, made.token);
        await onChange(made);
      }
      setProblem('');
    } catch (failure) { setProblem(say(failure)); }
    setBusy(false);
  }
  async function remove() {
    setBusy(true);
    try { await api(token, `/displays/${current.id}`, { method: 'DELETE' }); await onGone(); }
    catch (failure) { setProblem(say(failure)); setBusy(false); }
  }
  async function renew() {
    setBusy(true);
    try { const made = await api(token, `/displays/${current.id}/token`, { method: 'POST' }); if (!made.token) throw new Error('The server sent no new address.'); onSecret(current, made.token); setProblem(''); }
    catch (failure) { setProblem(say(failure)); }
    setBusy(false);
  }
  const ready = name.trim() && adapter && size && (pull || where.trim()) && !same && !half && !(own && !windowText);
  return html`<form onSubmit=${save}>${!current && html`<h2 class="first">Add a display</h2>`}
    ${problem && html`<p class="error" role="alert">${problem}</p>`}
    <div class="two"><div>
      <label class="f" for="dn">Name</label>
      <input type="text" id="dn" value=${name} maxlength="100" onInput=${e => setName(e.target.value)} />
      <label class="f" for="dk">Kind</label>
      <select id="dk" disabled=${!!current} onChange=${e => pick(e.target.value)}>${!adapter && html`<option value="" selected>Choose a kind</option>`}
        ${types.map(type => html`<option value=${type.id} selected=${type.id === adapter}>${type.name}</option>`)}<option disabled>Apple TV (later)</option></select>
      ${kind && sizes.length > 1 && html`<label class="f" for="ds">Size</label>
        <select id="ds" onChange=${e => setSize(e.target.value)}>${sizes.map(item => html`<option value=${item} selected=${item === size}>${item}</option>`)}</select>`}
      ${kind && !pull && html`<label class="f" for="di">Network address</label>
        <input type="text" id="di" value=${where} disabled=${!!current} spellcheck="false" onInput=${e => setWhere(e.target.value)} />`}</div>
      <div>${pull ? html`<p class="muted" style="margin-top:var(--tw-s-4)">The page shows this display's picture full screen and changes by itself with the slot. In an off slot it goes black.</p>
          ${current && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" type="button" disabled=${busy} onClick=${renew}>Make a new address</button></div>`}`
        : kind && kind.pairing && current ? html`<${Pairing} token=${token} id=${current.id} reload=${onChange} />`
        : kind && kind.pairing ? html`<p class="muted" style="margin-top:var(--tw-s-4)">Pairing takes three steps and the TV remote. Add the display first, then press Pair.</p>` : null}</div></div>
    ${current && html`<h2>Quiet hours</h2><div class="two"><div><div class="range" role="group" aria-label="Quiet hours">
        <button type="button" aria-pressed=${!own} onClick=${() => setOwn(false)}>House window</button><button type="button" aria-pressed=${own} onClick=${() => setOwn(true)}>Own window</button></div>
      ${own && html`<div class="row" style="margin-top:var(--tw-s-2)"><label for="dqs" class="muted">From</label><input type="time" id="dqs" value=${from} style="width:8em" aria-invalid=${same ? 'true' : null} aria-describedby=${same ? 'dqerr' : null} onInput=${e => setFrom(e.target.value)} />
        <label for="dqe" class="muted">To</label><input type="time" id="dqe" value=${to} style="width:8em" aria-invalid=${same ? 'true' : null} aria-describedby=${same ? 'dqerr' : null} onInput=${e => setTo(e.target.value)} /></div>`}
      ${same && html`<p class="errt" id="dqerr" role="alert" style="margin-top:var(--tw-s-2)"><b>From and To must differ.</b></p>`}</div>
      <div>${parts(house)[0] && html`<p class="muted">The house window is ${parts(house)[0]} to ${parts(house)[1]} (Settings). An own window replaces it for ${current.name}.</p>`}</div></div>
    <h2>Pictures</h2><div class="two"><div><label class="f" id="drl">Change the picture</label>
      <div class="range wrap" role="group" aria-label="Refresh">${RATES.map(([hours, label]) => html`<button type="button" key=${label} aria-pressed=${rate === hours} onClick=${() => setRate(hours)}>${label}</button>`)}</div>
      <p class="muted" style="margin-top:var(--tw-s-1)">${rate === null ? 'This display follows the house default, set in Settings.'
        : `${current.name} changes the picture ${EVERY[rate]}${rate === 24 ? '' : ', inside a slot'}.${houseRate ? ` The house default is ${EVERY[houseRate]}.` : ''}`} ${pull ? 'A web screen just shows the new picture.' : 'A Frame TV gets a new upload with each change.'}</p></div>
      <div><label class="f" id="lk">Art this display may show</label>
        <div role="group" aria-labelledby="lk">${KINDS.map(([id, label]) => html`<label class="chk" key=${id}><input type="checkbox" checked=${kinds.includes(id)}
          onChange=${e => setKinds(KINDS.map(([kind]) => kind).filter(kind => (kind === id ? e.target.checked : kinds.includes(kind))))} /> ${label}</label>`)}</div>
        <p class="muted">A kind without a tick never shows here, whatever the rules say. Pinned pictures still show.</p>
        ${ownRules !== null && html`<p style="margin-top:var(--tw-s-3)"><b>${current.name} ${ownRules ? 'has its own rules' : 'uses the shared rules'}</b></p>`}
        ${noneLeft > 0 && html`<div class="note" role="status" style="margin:var(--tw-s-2) 0"><p>No picture fits on ${noneLeft} of the next 7 days. Art selection shows why.</p></div>`}
        <div class="row" style="margin-top:var(--tw-s-1)"><a class="btn sm" href=${`#/art/selection/${current.id}`}>Open Art selection</a><a class="btn sm" href=${`#/look/art-settings/${current.id}`}>Art settings for this display</a></div></div></div>`}
    <div class="foot"><button class="btn pri" type="submit" disabled=${busy || !ready}>${current ? 'Save' : 'Add'}</button>
      <button class="btn" type="button" onClick=${() => { setRemoving(false); if (current) { setName(current.name); setSize(current.resolution); setOwn(!!current.quiet_hours); setFrom(parts(current.quiet_hours)[0]); setTo(parts(current.quiet_hours)[1]); setRate(known(current.refresh)); setKinds(kindsOf(current.kinds)); setProblem(''); } else onCancel(); }}>Cancel</button>
      ${current && saved && name.trim() === current.name && size === current.resolution && !dirtyQ && !dirtyR && !dirtyK && own === !!current.quiet_hours && html`<span class="muted" role="status">Saved</span>`}
      ${current && !removing && html`<button class="btn del" type="button" onClick=${() => setRemoving(true)}>Remove this display</button>`}
      ${current && removing && html`<span role="status">Remove ${current.name}? Its pictures and log stay.
        <button class="btn del" type="button" ref=${el => el && el.focus()} disabled=${busy} onClick=${remove}>Yes, remove</button>
        <button class="btn" type="button" onClick=${() => setRemoving(false)}>Keep</button></span>`}</div></form>`;
}

// The three pairing steps (AD11). The server runs the pairing in the background; this reads its step every two seconds.
function Pairing({ token, id, reload }) {
  const [state, setState] = useState({ state: 'idle', step: 0, steps: 3, error: null });
  const [problem, setProblem] = useState('');
  const was = useRef('idle');
  const polls = useRef(0);
  const read = async () => {
    try { const found = await api(token, `/displays/${id}/pair`); if (!found || !found.state) throw new Error('The server answered with something unexpected.'); setState(found); setProblem(''); return found; }
    catch (failure) { setProblem(say(failure)); return null; }
  };
  useEffect(() => { read(); }, [token, id]);
  useEffect(() => {
    if (state.state !== 'running') {
      if (was.current === 'running' && state.state === 'done') reload();
      was.current = state.state;
      return undefined;
    }
    was.current = 'running';
    polls.current = 0;
    const timer = setInterval(() => {
      if (++polls.current > 45) { clearInterval(timer); setState({ state: 'failed', step: 0, steps: 3, error: 'The TV did not answer in time.' }); return; }
      read();
    }, 2000);
    return () => clearInterval(timer);
  }, [state.state, token, id]);
  async function start() {
    try { await api(token, `/displays/${id}/pair`, { method: 'POST' }); setProblem(''); setState({ state: 'running', step: 0, steps: 3, error: null }); }
    catch (failure) { setProblem(say(failure)); }
  }
  const running = state.state === 'running';
  const done = state.state === 'done';
  const marks = [
    ['Turn the TV on, on the same network as Wandbild', running || done || state.state === 'failed' ? 'Done' : ''],
    ['Press Pair', running || done ? 'Done' : html`<button class="btn sm" type="button" onClick=${start}>Pair</button>`],
    ['On the TV, choose Allow with the remote', done ? 'Done' : running ? 'Waiting' : ''],
  ];
  return html`<h3 style="margin-top:var(--tw-s-4)">Pairing</h3><ol class="steps">${marks.map(([text, mark]) => html`<li key=${text}><span>${text}</span>
      <span class=${mark === 'Done' ? 'muted done' : 'muted'}>${mark === 'Done' && check()}${mark}</span></li>`)}</ol>
    ${state.state === 'failed' && html`<p class="error" role="alert">${state.error || 'Pairing did not finish.'} Check that the TV is on, then press Pair again.</p>`}
    ${problem && html`<p class="error" role="alert">${problem}</p>`}
    ${running ? html`<p class="muted" style="margin-top:var(--tw-s-2)">The TV shows "Allow Wandbild?". If nothing happens in 60 s, check that the TV is on and press Pair again.</p>`
      : done ? html`<p class="muted" style="margin-top:var(--tw-s-2)">Paired. Its token is kept on the host.</p>
        <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" type="button" onClick=${start}>Pair again</button></div>`
      : state.state === 'failed' ? html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" type="button" onClick=${start}>Pair again</button></div>` : null}`;
}
