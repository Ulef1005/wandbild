import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';

// People (AD15 to AD17): who the household is. An Admin edits; Family reads. The server enforces both.
const COLOURS = [['', 'None'], ['#7A3B57', 'Plum'], ['#1F5C70', 'Teal']];
const KINDS = [['child', 'Child'], ['adult', 'Adult'], ['guest', 'Guest']];
const SIGNIN = [['none', 'No sign-in'], ['family', 'Family'], ['admin', 'Admin']];
const KIND = Object.fromEntries(KINDS);
const SIGN = Object.fromEntries(SIGNIN);
const BLANK = { name: '', kind: 'adult', colour: '', birthday: '', role: 'none' };

const form = person => ({ name: person.name, kind: person.kind, colour: person.colour || '', birthday: person.birthday || '', role: person.role });
const sub = person => `${KIND[person.kind]} · ${person.role === 'none' ? (person.kind === 'guest' ? 'birthday only' : 'no sign-in') : SIGN[person.role]}`;
const colourName = hex => (COLOURS.find(([value]) => value.toLowerCase() === (hex || '').toLowerCase()) || [0, hex])[1];
const day = iso => iso ? new Date(iso + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', timeZone: 'UTC' }) : 'Not set';
const today = () => { const now = new Date(); return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`; };  // the local date, as the picker shows it
// The server's plain sentence when it sent one, else a sentence for a call that never arrived.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';

export function People({ token, canEdit, selfId = null }) {
  const [people, setPeople] = useState(null);
  const [error, setError] = useState('');
  const [picked, setPicked] = useState(null);  // a person's id, 'new' or null (the first one)
  const [fresh, setFresh] = useState(null);    // the token of a sign-in just made: shown once, never stored
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loadTry, setLoadTry] = useState(0);
  const asked = useRef(0);

  async function load() {
    const mine = ++asked.current;  // only the newest answer counts
    try {
      const found = (await api(token, '/people')).people;
      if (mine === asked.current) { setPeople(found); setError(''); }
      return mine === asked.current;
    } catch (failure) { if (mine === asked.current) setError(say(failure)); return false; }
  }
  useEffect(() => { load(); }, [token, loadTry]);

  const current = picked === 'new' ? null : (people || []).find(item => item.id === picked) || (people && people[0]) || null;
  const adding = picked === 'new';

  const choose = id => { setPicked(id); setFresh(null); setError(''); };

  async function save(values) {
    if (busy || !values.name.trim()) return;
    const body = { name: values.name.trim(), kind: values.kind, colour: values.colour || null, birthday: values.birthday || null, role: values.role };
    setBusy(true);
    try {
      const made = adding ? await api(token, '/people', { method: 'POST', body })
                          : await api(token, `/people/${current.id}`, { method: 'PUT', body });
      if (made.token) { setFresh({ name: made.name, token: made.token }); setCopied(false); }  // a save that mints none keeps the note
      setError('');
      if (await load()) setPicked(made.id);  // the person is in the list before it is picked
    } catch (failure) { setError(say(failure)); }
    setBusy(false);
  }
  async function remove() {
    if (busy) return;
    setBusy(true);
    try { await api(token, `/people/${current.id}`, { method: 'DELETE' }); setError(''); setFresh(null); setPicked(null); await load(); }
    catch (failure) { setError(say(failure)); }
    setBusy(false);
  }
  async function copy() {
    try { await navigator.clipboard.writeText(fresh.token); setCopied(true); } catch (_) { setError('Copy failed: select the token and copy it.'); }
  }

  const head = html`<div class="ad-h"><h1>People</h1>${canEdit && people && people.length > 0 && html`<button class="btn sm" onClick=${() => choose('new')}>Add a person</button>`}</div>`;
  const problem = error && html`<p class="error" role="alert">${error}${people === null && html` <button class="btn sm" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>`}</p>`;
  if (people === null) return html`<div class="wb"><div class="ad-main">${head}${problem}${!error && html`<p class="muted">Loading</p>`}</div></div>`;
  if (people.length === 0 && !adding) {
    return html`<div class="wb"><div class="ad-main">${head}${problem}<div class="panel empty"><h2 class="first">No people yet</h2>
      <p>Timetables, birthdays and drawings need people. Children usually need no sign-in.${canEdit && ' You are signed in as the first Admin.'}</p>
      ${canEdit && html`<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" onClick=${() => choose('new')}>Add a person</button></div>`}</div></div></div>`;
  }
  const roles = html`<div><h2>Roles</h2><table class="t"><thead><tr><td></td><td style="width:80px"><b>Family</b></td><td style="width:80px"><b>Admin</b></td></tr></thead><tbody>
    <tr><td>See every screen except API access</td><td>${yes()}</td><td>${yes()}</td></tr>
    <tr><td>Try now on a display</td><td>${yes()}</td><td>${yes()}</td></tr>
    <tr><td>Add, change or remove anything</td><td>No</td><td>${yes()}</td></tr></tbody></table>
    <p class="muted" style="margin-top:var(--tw-s-2)">At least one Admin always stays.</p></div>`;
  const shown = adding ? { name: 'New person' } : current;
  return html`<div class="wb"><div class="ad-main">${head}${problem}
    <div class="disp"><aside>${people.map(item => html`<button class="dl" key=${item.id} aria-current=${!adding && current && current.id === item.id ? 'true' : null}
        disabled=${busy} onClick=${() => choose(item.id)}><b>${item.name}</b><span class="muted">${sub(item)}</span></button>`)}</aside>
      <section><h2 class="first">${shown.name}</h2>
        ${fresh && html`<div class="note once" role="status"><h3>${fresh.name}'s token, shown once</h3>
          <div class="tok"><code>${fresh.token}</code><button class="btn sm" onClick=${copy}>${copied ? 'Copied' : 'Copy'}</button></div>
          <p class="muted">Paste it once on ${fresh.name}'s phone or laptop. Wandbild can't show it again. No sign-in revokes it.</p></div>`}
        ${canEdit ? html`<${Editor} key=${adding ? 'new' : current.id + JSON.stringify(current)} current=${adding ? null : current} busy=${busy} onSave=${save} onRemove=${remove} onCancel=${() => choose(null)} roles=${roles} isSelf=${!!current && selfId !== null && current.id === selfId} />` :
        html`<dl class="meta ro"><dt>Kind</dt><dd>${KIND[current.kind]}</dd>
            <dt>Colour on the TV</dt><dd>${current.colour && html`<span class="sw" style=${'background:' + current.colour}></span>`}${current.colour ? colourName(current.colour) : 'None'}</dd>
            <dt>Birthday</dt><dd>${day(current.birthday)}</dd><dt>Sign-in</dt><dd>${SIGN[current.role]}</dd></dl>
          <p class="muted" style="margin-top:var(--tw-s-3)">You can see the household. An Admin changes it.</p>${roles}`}
      </section></div></div></div>`;
}

const yes = () => html`<span class="done"><svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>Yes</span>`;
const choice = (text, options, value, pick, locked = false) => html`<label class="f" id=${'l' + text}>${text}</label><div class="range" role="group" aria-labelledby=${'l' + text}>
  ${options.map(([key, name]) => html`<button type="button" aria-pressed=${value === key} disabled=${locked} onClick=${() => pick(key)}>${name}</button>`)}</div>`;

// One person's form. The parent gives it a new key for each person and each saved change, so its fields start from that person.
function Editor({ current, busy, onSave, onRemove, onCancel, roles, isSelf }) {
  const [values, setValues] = useState(current ? form(current) : BLANK);
  const [removing, setRemoving] = useState(false);
  const set = (key, value) => setValues(before => ({ ...before, [key]: value }));
  // A colour the app does not offer (set by another client) stays listed, so saving does not change it.
  const colours = !values.colour || COLOURS.some(([value]) => value.toLowerCase() === values.colour.toLowerCase()) ? COLOURS : [...COLOURS, [values.colour, values.colour]];
  return html`<form onSubmit=${event => { event.preventDefault(); onSave(values); }}><div class="two"><div>
      <label class="f" for="pn">Name on the TV</label>
      <input type="text" id="pn" value=${values.name} maxlength="100" onInput=${e => set('name', e.target.value)} />
      ${choice('Kind', KINDS, values.kind, value => set('kind', value))}
      <label class="f" for="pc">Colour on the TV</label>
      <select id="pc" onChange=${e => set('colour', e.target.value)}>${colours.map(([value, text]) => html`<option value=${value} selected=${value.toLowerCase() === values.colour.toLowerCase()}>${text}</option>`)}</select>
      <label class="f" for="pb">Birthday</label>
      <input type="date" id="pb" value=${values.birthday} min="1900-01-01" max=${today()} onInput=${e => set('birthday', e.target.value)} />
      ${choice('Sign-in', SIGNIN, values.role, value => set('role', value), isSelf)}
      ${isSelf && html`<p class="muted">This is you. Another Admin changes your sign-in or removes you.</p>`}</div>${roles}</div>
    <div class="foot"><button class="btn pri" type="submit" disabled=${busy || !values.name.trim()}>Save</button>
      <button class="btn" type="button" onClick=${() => { setRemoving(false); current ? setValues(form(current)) : onCancel(); }}>Cancel</button>
      ${current && !removing && !isSelf && html`<button class="btn del" type="button" onClick=${() => setRemoving(true)}>Remove ${current.name}</button>`}
      ${current && removing && html`<span role="status">Remove ${current.name}, and revoke the sign-in?
        <button class="btn del" type="button" ref=${el => el && el.focus()} disabled=${busy} onClick=${onRemove}>Yes, remove</button>
        <button class="btn" type="button" onClick=${() => setRemoving(false)}>Keep</button></span>`}</div></form>`;
}
