import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import {
  FREE, TYPES, ITEMS, slotsOf, typesOf, ownTimes, describe, targets, draftOf, blocksOf, withCell, withType, withStart,
  addSlot, removeSlot, renameSlot, problemWith, hhmm, templateLabel, normaliseSlots,
} from './plan-model.js';

// What each set-up step asks for, in the words of the reminder (AD01); a step the page does not know shows the server's title.
const NEXT = { plugins: 'type the secrets', 'home-assistant': 'connect Home Assistant', ai: 'pick an AI provider', display: 'pair a display',
  people: 'add the family', pictures: 'import the first pictures', 'day-types': 'check the day types and the slot plan' };

// The slot plan (AD01, AD23 to AD25): one display's plan as a table, a slot per row and a day type per column.
// An Admin edits; Family reads. The preview calls the render route with the draft, so what shows is what a save shows.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const WALLS = { Night: 'night', Early: 'early', Day: 'day', Afternoon: 'afternoon', Evening: 'evening' };
const slugOf = text => text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
const wall = name => 'wall-' + (WALLS[name] || 'day');
const dayName = iso => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-GB', { timeZone: 'UTC', weekday: 'short', day: 'numeric' }).replace(/^(\w+) (\d+)$/, '$1 $2.');

// The next day of a day type in the coming 14 days; an Evening cell also needs the day type that follows it.
const dayFor = (week, type, key) => week.find((item, at) => item.house === type && (!key || (week[at + 1] && week[at + 1].house === key))) || null;
const noDayWhy = (type, key) => `No ${key ? `${type} right before ${key}` : type} in the next 14 days.`;
const viennaDay = date => new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Vienna' }).format(date);  // 2026-12-14
const dayLong = iso => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-GB', { timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short' }).replace(/^(\w+),? /, '$1 ');  // Fri 18 Dec
// The day of a previewed slot in words for the line under the form: today, tomorrow, or the weekday and date.
export const dayWords = iso => {
  const plus = n => viennaDay(new Date(Date.now() + n * 86400000));
  return iso === plus(0) ? 'today' : iso === plus(1) ? 'tomorrow' : dayLong(iso);
};

// Cells ask for their picture when they come near the viewport, and three renders run at a time.
let running = 0;
const waiting = [];
const turn = () => new Promise(go => { const run = () => { running++; go(); }; if (running < 3) run(); else waiting.push(run); });
const release = () => { running--; const next = waiting.shift(); if (next) next(); };
function useNear() {
  const ref = useRef(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    if (near || !ref.current) return undefined;
    if (typeof IntersectionObserver === 'undefined') { setNear(true); return undefined; }
    const watch = new IntersectionObserver(found => { if (found.some(item => item.isIntersecting)) { setNear(true); watch.disconnect(); } }, { rootMargin: '300px' });
    watch.observe(ref.current);
    return () => watch.disconnect();
  }, [near]);
  return [ref, near];
}
function useNarrow() {
  const [narrow, setNarrow] = useState(() => !!window.matchMedia && window.matchMedia('(max-width: 999px)').matches);
  useEffect(() => {
    if (!window.matchMedia) return undefined;
    const query = window.matchMedia('(max-width: 999px)');
    const on = () => setNarrow(query.matches);
    if (query.addEventListener) query.addEventListener('change', on); else query.addListener(on);
    on();
    return () => { if (query.removeEventListener) query.removeEventListener('change', on); else query.removeListener(on); };
  }, []);
  return narrow;
}

// One screen of a cell: its picture (the render of the next day of its type), or the box for Art only and TV off.
function Target({ token, canEdit, display, plan, saved, week, weekReady, templates, type, slot, tkey, id, open, panelImage, onRetryOpen, onEdit }) {
  const shown = describe(plan, id, templates);
  const start = (slotsOf(plan, type).find(item => item.slot === slot) || {}).start;
  const sig = JSON.stringify([id, plan.screens[id], start]);
  const [ref, near] = useNear();
  const [mine, setMine] = useState({ state: 'loading', key: '' });
  const [tries, setTries] = useState(0);
  const last = useRef(mine);
  const drawn = shown.mode !== 'off' && shown.mode !== 'art';
  const day = dayFor(week, type, tkey);
  const wanted = drawn && !open && near && weekReady;
  useEffect(() => {
    if (!wanted) return undefined;
    const key = `${sig}|${day ? day.date : ''}|${display.id}|${canEdit}`;
    if (last.current.key === key && last.current.state !== 'failed') return undefined;
    let live = true;
    const stop = new AbortController();
    const put = next => { last.current = next; setMine(next); };
    if (!day) { put({ state: 'failed', noDay: true, key }); return undefined; }
    put({ state: 'loading', key });
    (async () => {
      await turn();
      try {
        if (!live) return;
        const url0 = `/api/v1/displays/${display.id}/render?at=${day.date}T${start}:00`;
        const response = await fetch(url0, canEdit
          ? { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify(plan), signal: stop.signal }
          : { headers: { Authorization: `Bearer ${token}` }, signal: stop.signal });
        if (!response.ok) { if (live) put({ state: 'failed', key }); return; }
        const url = URL.createObjectURL(await response.blob());
        if (live) put({ state: 'loaded', url, key }); else URL.revokeObjectURL(url);
      } catch (_) { if (live) put({ state: 'failed', key }); } finally { release(); }
    })();
    return () => {  // a render that was cut off (the panel opened, the plan changed) is asked for again next time
      live = false; stop.abort();
      if (last.current.key === key && last.current.state === 'loading') last.current = { ...last.current, key: '' };
    };
  }, [wanted, sig, day && day.date, tries, display.id, canEdit]);
  useEffect(() => () => { if (mine.url) URL.revokeObjectURL(mine.url); }, [mine.url]);
  const view = open ? (panelImage || { state: 'loading' }) : mine;
  const there = saved && saved.playlist[type] && saved.playlist[type][slot] ? targets(saved.playlist[type][slot]).find(item => item.key === tkey) : null;
  const before = there ? JSON.stringify([there.id, saved.screens[there.id], (slotsOf(saved, type).find(item => item.slot === slot) || {}).start]) : null;
  const changed = canEdit && saved && before !== sig;
  const alt = `Preview: ${type}${tkey ? `, evening before ${tkey}` : ''}, ${slot}`;
  return html`<div class=${'cell' + (open ? ' editing' : '')} ref=${ref}>
    ${tkey && html`<span class="muted">Evening before ${tkey}</span>`}
    <div class="tv">${shown.mode === 'off' ? html`<div class="tv-off">Off</div>`
      : shown.mode === 'art' ? html`<div class="art-mode">The TV shows its own art</div>`
      : view.state === 'loaded' ? html`<img src=${view.url} alt=${alt} />`
      : html`<div class="tv-off">${view.state === 'failed' ? 'No preview' : 'Loading'}</div>`}</div>
    ${changed && html`<p><b>Not saved</b></p>`}
    <b>${shown.label}</b>
    ${drawn && view.state === 'failed' && view.noDay && html`<p class="muted">${noDayWhy(type, tkey)}</p>`}
    ${shown.items.length > 0 && html`<div class="items">${shown.items.join(', ')}</div>`}
    <div class="row tight">${drawn && view.state === 'failed' && !view.noDay && html`<button class="btn sm" onClick=${() => open ? onRetryOpen() : setTries(count => count + 1)}>Try again</button>`}
      <button class="btn sm" onClick=${() => onEdit({ type, slot, key: tkey })}>${canEdit ? 'Edit' : 'Show'}</button></div>
  </div>`;
}

function Cell({ common, type, slot, start, onStart }) {
  const { plan, draftPlan, at, canEdit } = common;
  const open = !!at && at.type === type && at.slot === slot;
  const view = open && draftPlan ? draftPlan : plan;
  const cell = view.playlist[type][slot];
  return html`<td>${start && html`<label class="muted">From <input class="time" type="text" value=${start} aria-label=${`Start of ${slot} on ${type}`} readOnly=${!canEdit} inputmode="numeric" onChange=${event => onStart(event.target.value.trim())} /></label>`}
    ${targets(cell).map(({ key, id }) => html`<${Target} key=${id + (key || '')} ...${common} plan=${view} type=${type} slot=${slot} tkey=${key} id=${id}
      open=${open && (at.key || null) === (key || null)} />`)}</td>`;
}

// What the TV does, the template and the information with its data column.
function SlotPanel({ plan, at, templates, topics, kids, canEdit, onSave, onCancel, preview, display, daysIn }) {
  const [draft, setDraft] = useState(() => draftOf(plan, plan.playlist[at.type][at.slot] && targets(plan.playlist[at.type][at.slot]).find(t => t.key === at.key).id, templates));
  const shape = templates.find(t => t.id === draft.template);
  const choose = patch => setDraft(old => ({ ...old, ...patch }));
  const page = draft.mode === 'info' && !shape;  // a page of ours with no template: shown as it is until one is picked
  const built = draft.mode === 'info' && shape ? blocksOf(draft, shape, kids) : {};
  const candidate = !built.problem && !(draft.mode === 'info' && !shape) ? (() => { try { return withCell(plan, at.type, at.slot, at.key, draft, shape, kids); } catch (_) { return null; } })() : null;
  const first = useRef(null);  // the first candidate is the slot as the editor reads it: while it stays so, nothing changed
  if (first.current === null) first.current = JSON.stringify(candidate);
  useEffect(() => { preview(candidate, JSON.stringify(candidate) === first.current); }, [JSON.stringify(candidate), daysIn]);
  const columns = shape ? shape.columns : 0;
  return html`<section class="panel ed" aria-label="Edit a slot"><h2 class="first">${at.type}, ${at.slot}</h2>
    <div class="range" role="group" aria-label="What the TV does">${[['info', 'Info'], ['art', 'Art only'], ['off', 'TV off']].map(([mode, label]) =>
      html`<button aria-pressed=${draft.mode === mode ? 'true' : 'false'} disabled=${!canEdit} onClick=${() => choose({ mode })}>${label}</button>`)}</div>
    ${draft.mode === 'info' && html`
      <label class="f" for="template">Template</label>
      <select id="template" class="grow" value=${draft.template} disabled=${!canEdit} onChange=${event => { const next = templates.find(t => t.id === event.target.value); choose({ template: event.target.value, area: Object.fromEntries(Object.entries(draft.area).filter(([, v]) => v).map(([k, v]) => [k, next && next.columns ? Math.min(v, next.columns) : 0]).filter(([, v]) => v)) }); }}>
        <option value="">Pick a template</option>
        ${templates.map(item => html`<option value=${item.id}>${templateLabel(item)}</option>`)}
      </select>
      <a class="btn sm" href="#/look/templates">Edit templates</a>
      ${draft.template && html`<label class="f" for="pt">Picture tag</label>
        <select id="pt" value=${draft.word} disabled=${!canEdit} onChange=${event => choose({ word: event.target.value })}>
          ${topics.map(topic => html`<optgroup label=${topic.name} key=${topic.id}>${topic.tags.map(item => html`<option value=${item.name}>${item.name}</option>`)}</optgroup>`)}
          ${!topics.some(topic => topic.tags.some(item => item.name === draft.word)) && html`<option value=${draft.word}>${draft.word}</option>`}</select>
        <p class="muted">Wandbild picks pictures with this main tag, unless a rule in Art selection matches.</p>`}
      <label class="f">Information, and where it goes</label>
      ${ITEMS.map(item => html`<div class="itemrow"><label class="chk"><input type="checkbox" checked=${!!draft.area[item.id]} disabled=${!canEdit || !columns}
          onChange=${event => choose({ area: { ...draft.area, [item.id]: event.target.checked ? 1 : 0 } })} /> <span>${item.label}</span></label>
        <select aria-label=${'Area for ' + item.label} disabled=${!canEdit || !draft.area[item.id]} value=${String(draft.area[item.id] || 1)}
          onChange=${event => choose({ area: { ...draft.area, [item.id]: Number(event.target.value) } })}>
          ${Array.from({ length: columns }, (_, n) => html`<option value=${String(n + 1)}>Data ${n + 1}</option>`)}</select></div>`)}
      ${page && html`<p class="muted">This slot shows a page of ours. Pick a template to change it.</p>`}
      ${built.problem && html`<p class="note err" role="alert">${built.problem}.</p>`}`}
    ${canEdit && html`<div class="foot"><button class="btn pri" disabled=${!!built.problem || page} onClick=${() => onSave(candidate)}>Apply</button>
      <button class="btn" onClick=${onCancel}>Cancel</button></div>`}
    ${!canEdit && html`<div class="foot"><button class="btn" onClick=${onCancel}>Close</button></div>`}
  </section>`;
}

export function SlotPlan({ token, canEdit }) {
  const [displays, setDisplays] = useState(null);
  const [picked, setPicked] = useState(null);
  const [plan, setPlan] = useState(null);       // the draft: what the editor holds
  const [saved, setSaved] = useState(null);     // what the server holds
  const [templates, setTemplates] = useState([]);
  const [topics, setTopics] = useState([]);      // the house's tags by topic: the picture tag list
  const [week, setWeek] = useState([]);
  const [weekReady, setWeekReady] = useState(false);  // the cells wait for the day types before they ask for a picture
  const [draftPlan, setDraftPlan] = useState(null);   // the plan with the open slot's draft in it, for its cell
  const [dayType, setDayType] = useState(null);       // the day type the phone shows
  const narrow = useNarrow();
  const [kids, setKids] = useState(1);
  const [at, setAt] = useState(null);           // {type, slot, key}
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [owned, setOwned] = useState([]);     // day types whose own times are switched on, even while equal to the first column's
  const [image, setImage] = useState(null);     // {url, state} of the render
  const [lend, setLend] = useState('');          // the plan picked for a display that has none
  const [setup, setSetup] = useState(null);     // GET /setup: the reminder shows while steps are open; null hides it
  const asked = useRef(0);
  const shownAt = useRef(0);
  const draftPreview = useRef(null);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const [list, made, people, tagged] = await Promise.all([api(token, '/displays'), api(token, '/templates'), api(token, '/people'), api(token, '/topics')]);
        if (!live) return;
        setDisplays(list.displays);
        setTemplates(made.templates);
        setTopics(Array.isArray(tagged.topics) ? tagged.topics : []);
        setKids(Math.max(1, (people.people || []).filter(person => person.kind === 'child').length));
        setPicked(old => old ?? (list.displays[0] && list.displays[0].id) ?? null);
      } catch (failure) { if (live) setError(say(failure)); }
      try { const days = await api(token, '/daytypes?days=14'); if (live) setWeek(days.days || []); } catch (_) { /* the week is a hint only */ }
      if (live) setWeekReady(true);
      try {
        const found = await api(token, '/setup');
        if (live && found && Array.isArray(found.steps) && typeof found.done === 'number' && typeof found.total === 'number') setSetup(found);
      } catch (_) { /* the plan works without the reminder */ }
    })();
    return () => { live = false; };
  }, [token]);

  const display = (displays || []).find(item => item.id === picked) || null;
  const planName = display && display.plan;
  useEffect(() => {
    setAt(null); setNote(''); setOwned([]); setImage(null); setDraftPlan(null); shownAt.current++;
    setPlan(null); setSaved(null);  // the old plan never stays under the new name
    if (!planName) return;
    const mine = ++asked.current;
    api(token, '/plans/' + encodeURIComponent(planName)).then(found => {
      if (mine === asked.current) { setPlan(found); setSaved(found); setError(''); }
    }).catch(failure => { if (mine === asked.current) setError(say(failure)); });
  }, [token, planName]);

  // The preview of the draft of the open slot, or the saved plan: one render at a time, the newest answer counts.
  async function preview(candidate, untouched) {
    draftPreview.current = candidate;
    setDraftPlan(untouched ? null : candidate);  // an unchanged slot is the plan's own: its cell never says Not saved for it
    if (!display || !at) return;
    const mine = ++shownAt.current;
    const body = candidate || plan;
    const slot = slotsOf(body, at.type).find(item => item.slot === at.slot);
    if (!slot) return;
    // The day the cell applies to: of its day type and, for an Evening cell, followed by the day type of its key.
    const day = dayFor(week, at.type, at.key);
    if (!day) { setImage({ url: null, state: 'failed', why: `${noDayWhy(at.type, at.key).slice(0, -1)}, so there is nothing to draw.`, noDay: true }); return; }
    const when = `${day.date}T${slot.start}:00`;
    setImage({ url: null, state: 'loading' });
    try {
      const url0 = `/api/v1/displays/${display.id}/render?at=${when}`;
      const response = await fetch(url0, canEdit
        ? { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : { headers: { Authorization: `Bearer ${token}` } });
      if (!response.ok) {
        let detail = ''; try { detail = (await response.json()).detail; } catch (_) { /* no body */ }
        if (mine === shownAt.current) setImage({ url: null, state: 'failed', why: typeof detail === 'string' ? detail : '' });
        return;
      }
      const url = URL.createObjectURL(await response.blob());
      if (mine === shownAt.current) setImage({ url, state: 'loaded' }); else URL.revokeObjectURL(url);
    } catch (_) { if (mine === shownAt.current) setImage({ url: null, state: 'failed', why: 'Cannot reach the server.' }); }
  }
  useEffect(() => () => { if (image && image.url) URL.revokeObjectURL(image.url); }, [image && image.url]);

  const dirty = plan && saved && JSON.stringify(plan) !== JSON.stringify(saved);
  const problem = plan ? problemWith(plan) : '';
  const change = next => { setPlan(next); setNote(''); };
  async function save() {
    setBusy(true); setError('');
    try {
      const stored = await api(token, '/plans/' + encodeURIComponent(planName), { method: 'PUT', body: plan });
      const fresh = stored && stored.slots ? stored : plan;
      setPlan(fresh); setSaved(fresh); setNote(`Saved. ${shared.length ? `${[display.name, ...shared.map(item => item.name)].join(' and ')} now show it.` : `${display.name} shows it at its next check.`}`);
    } catch (failure) { setError(say(failure)); } finally { setBusy(false); }
  }
  async function ownCopy(from) {
    setBusy(true); setError('');
    try {
      const made = await api(token, `/displays/${display.id}/plan/own`, { method: 'POST', ...(from ? { body: { from } } : {}) });
      setDisplays(list => list.map(item => item.id === display.id ? { ...item, plan: made.plan } : item));
    } catch (failure) { setError(say(failure)); } finally { setBusy(false); }
  }

  async function givePlan(name) {
    setBusy(true); setError('');
    try {
      const done = await api(token, `/displays/${display.id}`, { method: 'PUT', body: { plan: name } });
      setDisplays(list => list.map(item => item.id === display.id ? { ...item, plan: (done && done.plan) || name } : item));
    } catch (failure) { setError(say(failure)); } finally { setBusy(false); }
  }

  function ownTimesFor(type, on) {
    setOwned(old => on ? [...old, type] : old.filter(item => item !== type));
    if (!on) change(normaliseSlots({ ...plan, slots: Object.fromEntries(typesOf(plan).map(t => [t, slotsOf(plan, t === type ? typesOf(plan)[0] : t)])) }));
  }
  // The plans a display without one may use: the plan of each other display, once per plan name (AD49).
  const lendable = !planName ? [...new Map((displays || []).filter(item => item.id !== (display && display.id) && item.plan).map(item => [item.plan, item])).values()] : [];
  const pickedPlan = lendable.some(item => item.plan === lend) ? lend : (lendable[0] ? lendable[0].plan : '');
  const shared = display && planName ? (displays || []).filter(item => item.id !== display.id && item.plan === planName) : [];
  const head = html`<div class="ad-h"><h1>Slot plan</h1></div>`;
  if (error && !plan && !displays) return html`<section aria-label="Slot plan">${head}<p class="note err" role="alert">${error}</p></section>`;
  if (!displays) return html`<section aria-label="Slot plan">${head}<p class="muted">Loading</p></section>`;
  if (!displays.length) return html`<section aria-label="Slot plan">${head}<p class="muted">No display yet. Add one under Setup, Displays.</p></section>`;

  const types = plan ? typesOf(plan) : [];
  const own = plan ? ownTimes(plan) : {};
  const first = types[0];
  const list = plan ? slotsOf(plan, first) : [];
  const openCell = at && plan && plan.playlist[at.type] && plan.playlist[at.type][at.slot];
  const closePanel = () => { shownAt.current++; setAt(null); setImage(null); setDraftPlan(null); };
  const common = { token, canEdit, display, plan, saved, draftPlan, week, weekReady, templates, at, panelImage: image, onRetryOpen: () => preview(draftPreview.current, !draftPlan), onEdit: setAt };
  const rename = (item, event) => { const name = event.target.value.trim(); if (name && name !== item.slot && !list.some(s => s.slot === name || slugOf(s.slot) === slugOf(name))) change(renameSlot(plan, item.slot, name)); else if (name !== item.slot) setError(`${name || 'A slot'} is not a name this plan can use`); };
  const restart = (item, event, type) => { const text = event.target.value.trim(); if (hhmm(text)) change(withStart(plan, type, item.slot, text, owned)); else setError(`${item.slot} needs a start like 06:00`); };
  const slotName = item => html`<input type="text" value=${item.slot} aria-label="Slot name" readOnly=${!canEdit} onChange=${event => rename(item, event)} />`;
  const remove = item => canEdit && list.length > 1 && html`<button class="icbtn" aria-label=${'Remove ' + item.slot} title="Remove" onClick=${() => change(removeSlot(plan, item.slot))}>×</button>`;
  const addSlotRow = canEdit && html`<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn sm" onClick=${() => {
    const last = list[list.length - 1];
    const hour = Math.min(23, Number(last.start.slice(0, 2)) + 1);
    let name = 'New slot', n = 1;
    while (list.some(s => s.slot === name)) name = `New slot ${++n}`;
    change(addSlot(plan, name, `${String(hour).padStart(2, '0')}:${last.start.slice(3)}`));
  }}>Add a slot</button><span class="muted">Each slot runs until the next one starts.</span></div>`;
  const below = html`<p class="muted" style="margin-top:var(--tw-s-3)">Each preview shows the next day of its type.</p>
    <p class="muted">Evening follows tomorrow's day type. Night runs until the first slot of the next day.</p>
    ${problem && html`<p class="note err" role="alert">${problem}.</p>`}
    ${canEdit && html`<div class="foot"><button class="btn pri" disabled=${busy || !dirty || !!problem} onClick=${save}>Save plan</button>
      <button class="btn" disabled=${!dirty} onClick=${() => { setPlan(saved); closePanel(); }}>Discard changes</button>
      ${note && html`<span class="muted" role="status">${note}</span>`}</div>`}`;
  const panel = openCell && html`<${SlotPanel} key=${at.type + at.slot + (at.key || '')} plan=${plan} at=${at} templates=${templates} topics=${topics} kids=${kids} canEdit=${canEdit}
    display=${display} preview=${preview} daysIn=${weekReady} onCancel=${closePanel} onSave=${next => { if (next) change(next); closePanel(); }} />`;
  const failure = image && image.state === 'failed' && html`<div class="note err" role="alert"><b>${image.noDay ? 'No preview.' : `No picture for ${at.slot} on a ${at.type}.`}</b> ${image.why || 'The server could not draw it.'}
    ${!image.noDay && html`<a class="btn sm" href="#/art/selection">Open Art selection</a>`}</div>`;
  const openDay = at ? dayFor(week, at.type, at.key) : null;
  const openStart = at && plan ? (slotsOf(plan, at.type).find(s => s.slot === at.slot) || {}).start : '';
  const where = display ? (openDay && openStart ? `${display.name}, ${dayWords(openDay.date)} at ${openStart}.` : `${display.name}.`) : '';
  const toPreview = openDay && display ? html` <a class="link" href=${`#/plan/preview/${display.id}/${openDay.date}`}>Open in Preview</a>` : '';
  const chosen = types.includes(dayType) ? dayType : first;
  const startOf = (item, type) => (slotsOf(plan, type).find(s => s.slot === item.slot) || {}).start;
  const ownHere = type => type !== first && (own[type] || owned.includes(type));

  return html`<section aria-label="Slot plan">
    ${setup && setup.done < setup.total && html`<div class="note row" style="justify-content:space-between;margin-bottom:var(--tw-s-4)"><p><b>Set-up: ${setup.done} of ${setup.total} steps done</b>${(() => {
      const next = setup.steps.find(step => !step.done);
      return next ? `Next: ${NEXT[next.id] || next.title}.` : '';
    })()}</p><a class="btn" href="#/setup/start">Continue set-up</a></div>`}
    <div class="ad-h"><h1>Slot plan</h1><div class="row"><label for="disp" class="muted">Display</label>
      <select id="disp" style="width:auto" value=${picked} onChange=${event => { setPicked(Number(event.target.value)); setImage(null); }}>
        ${displays.map(item => html`<option value=${item.id}>${item.name}</option>`)}</select></div></div>
    ${!planName && html`<div class="note" style="margin-bottom:var(--tw-s-4)"><p><b>${display.name} has no plan yet.</b></p>${canEdit && html`<p class="muted">Until it has one, it shows nothing from a plan.</p>`}</div>`}
    ${!planName && canEdit && lendable.length === 0 && html`<div class="panel"><h2 class="first">Give it a plan</h2>
      <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" disabled=${busy} onClick=${() => ownCopy()}>Start its own plan</button><span class="muted">It begins as a copy of the starter plan and changes only for this display.</span></div></div>`}
    ${!planName && canEdit && lendable.length > 0 && html`<div class="panel"><h2 class="first">Give it a plan</h2><label class="f" for="usep">Use the plan of</label>
      <select id="usep" style="max-width:24em" value=${pickedPlan} onChange=${event => setLend(event.target.value)}>${lendable.map(item => html`<option value=${item.plan}>${item.name} · ${item.plan}</option>`)}</select>
      <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" disabled=${busy} onClick=${() => givePlan(pickedPlan)}>Use this plan</button><span class="muted">Both displays then share the plan. You can make an own copy later.</span></div>
      <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn" disabled=${busy} onClick=${() => ownCopy(pickedPlan)}>Start its own plan</button><span class="muted">It begins as a copy of the plan chosen above and changes only for this display.</span></div></div>`}
    ${planName && shared.length > 0 && html`<div class="note row" style="justify-content:space-between"><p><b>${[display.name, ...shared.map(item => item.name)].join(' and ')} share the plan ${planName}</b>
      A change here changes ${shared.length === 1 ? 'both displays' : 'all of them'}.</p>
      ${canEdit && html`<button class="btn" disabled=${busy} onClick=${() => ownCopy()}>Make an own copy for ${display.name}</button>`}</div>`}
    ${planName && shared.length === 0 && html`<p class="muted">${display.name} has its own plan, ${planName}.</p>`}
    ${error && html`<p class="note err" role="alert">${error}</p>`}
    ${plan && html`
      <div class="week" aria-label="This week">${week.slice(0, 7).map(day => html`<div key=${day.date}><b>${dayName(day.date)}</b><span class="muted">${day.house}</span></div>`)}</div>
      <p class="muted">Day types come from the calendar plug-in. Shown in this plan:</p>
      <div class="row">${TYPES.map(type => html`<label class="chk"><input type="checkbox" checked=${types.includes(type)} disabled=${!canEdit || type === FREE}
        onChange=${event => change(withType(plan, type, event.target.checked))} /> ${type}</label>`)}</div>
      <p class="muted">A day type without a column uses ${FREE}.</p>
      <div class="timeline" aria-hidden="true">${list.map((item, index) => {
        const next = list[index + 1];
        const toMin = text => Number(text.slice(0, 2)) * 60 + Number(text.slice(3));
        const minutes = (next ? toMin(next.start) : 1440) - toMin(item.start);
        return html`<span class=${wall(item.slot)} style=${`flex:${Math.max(minutes, 0)}`} title=${item.slot}><span class="tl">${item.slot}</span></span>`; })}</div>
      <div class="ticks muted" aria-hidden="true"><span>0:00</span><span>6:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div>
      <ul class="tlkey" aria-label="Day parts">${list.map(item => html`<li key=${item.slot}><span class=${'sw ' + wall(item.slot)} aria-hidden="true"></span>${item.slot} ${item.start.replace(/^0/, '')}</li>`)}</ul>
      ${narrow ? html`<div class="only-m" style="margin-top:var(--tw-s-4)"><label class="f" for="dt">Day type</label>
        <select id="dt" value=${chosen} onChange=${event => { setDayType(event.target.value); closePanel(); }}>${types.map(type => html`<option value=${type}>${type}</option>`)}</select>
        ${list.map(item => { const here = !!at && at.type === chosen && at.slot === item.slot; return html`<section class="panel slotcard" key=${item.slot}>
          <div class=${wall(item.slot) + ' row tight'}>${slotName(item)}
            <input class="time" type="text" value=${startOf(item, chosen)} aria-label=${'Start of ' + item.slot} readOnly=${!canEdit} inputmode="numeric" onChange=${event => restart(item, event, ownHere(chosen) ? chosen : null)} />
            ${remove(item)}</div>
          <div><${Cell} common=${common} type=${chosen} slot=${item.slot} />
            ${here && html`${panel}${failure}<p class="muted">${where} Changes show above before you save.${toPreview}</p>`}</div></section>`; })}
        ${addSlotRow}${below}</div>`
      : html`<div class="plan"><div>
        <table class="sp"><thead><tr><th class="slot">Slot and start</th>${types.map((type, index) => html`<th>${type}
          ${index === 0 ? html`<span class="muted"><br />Times on the left</span>`
            : html`<label class="chk"><input type="checkbox" checked=${own[type] || owned.includes(type)} disabled=${!canEdit}
              onChange=${event => ownTimesFor(type, event.target.checked)} /> Own times</label>`}</th>`)}</tr></thead>
        <tbody>${list.map(item => html`<tr key=${item.slot}>
          <th class=${'slot ' + wall(item.slot)} scope="row">
            ${slotName(item)}
            <input class="time" type="text" value=${item.start} aria-label=${'Start of ' + item.slot} readOnly=${!canEdit} inputmode="numeric" onChange=${event => restart(item, event, null)} />
            ${remove(item)}
          </th>
          ${types.map((type, index) => html`<${Cell} common=${common} type=${type} slot=${item.slot}
            start=${ownHere(type) ? startOf(item, type) : ''}
            onStart=${text => { if (hhmm(text)) change(withStart(plan, type, item.slot, text, owned)); else setError(`${item.slot} needs a start like 06:00`); }} />`)}</tr>`)}</tbody></table>
        ${addSlotRow}${below}
      </div>
      ${openCell && html`<div>${panel}
        <div class="tv" aria-label="Preview">${image && image.state === 'loaded' ? html`<img src=${image.url} alt=${`${display.name}, ${at.slot} on a ${at.type}`} style="width:100%" />`
          : html`<div class="scr mat"><span class="muted">${image && image.state === 'failed' ? 'No preview' : 'Loading'}</span></div>`}</div>
        ${failure}
        <p class="muted">${where} Changes show here and in the plan before you save.${toPreview}</p></div>`}
      </div>`}`}
  </section>`;
}
