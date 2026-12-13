import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api, when } from './api.js';

// Day types (WF07, AD26 to AD29): the calendars, the ordered rules, today with its reason and the next 14 days.
// An Admin changes calendars and rules; Family reads. A calendar names where it is read, never a link: an iCal or
// CalDAV link is a secret (WANDBILD_CAL_*) that Settings holds and this page never shows.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
export const MAX_CALENDARS = 4;
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const SOURCES = { ha: 'Home Assistant', ical: 'iCal link', caldav: 'CalDAV' };
// The house words, each with the child type a rule stores.
export const TYPES = [['Day off', 'day-off'], ['School day', 'school'], ['Free day', 'weekend'], ['School holidays', 'school-holidays'], ['Public holiday', 'public-holiday']];
const HOUSE_OF = { school: 'School day', weekend: 'Free day', 'public-holiday': 'Public holiday', 'school-holidays': 'School holidays', 'day-off': 'Day off' };
const typeName = type => HOUSE_OF[type] || type;
const nameOf = name => name.charAt(0).toUpperCase() + name.slice(1).replace(/-/g, ' ');
const hasName = (words, person) => (words || []).some(word => new RegExp(`(?<![\\p{L}\\p{N}])${person.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\p{L}\\p{N}])`, 'iu').test(word));
const dayLabel = iso => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-GB', { timeZone: 'UTC', weekday: 'short', day: 'numeric' }).replace(/^(\w+) (\d+)$/, '$1 $2.');
const dayLong = iso => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-GB', { timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short' });

// Who a rule is for: a person named in its words, Everyone, or each child the entry names.
export function forWhom(rule, people) {
  if (!rule.child) return 'Everyone';
  return people.find(person => hasName(rule.words, person)) || '';
}

// The rule in one line, as the list shows it.
export function describeRule(rule, people, names = {}) {
  const days = rule.weekdays && rule.weekdays.length < 7 ? rule.weekdays.map(day => WEEKDAYS[day - 1]) : null;
  const dayText = days ? (days.length === 2 ? days.join(' and ') : days.join(', ')) : '';
  if (!rule.calendar) return dayText || 'Every day';
  const calendar = names[rule.calendar] || nameOf(rule.calendar);
  const all = rule.all_day === false ? 'An' : 'An all-day';
  const words = rule.words && rule.words.length ? ` containing ${rule.words.join(' or ')}` : '';
  const person = rule.child && !forWhom(rule, people) ? ' that names a child' : '';
  return `${all} ${calendar} entry${words}${person}${dayText ? `, on ${dayText}` : ''}`;
}
export const titleOf = (rule, people) => {
  const type = typeName(rule.type);
  const who = rule.child ? forWhom(rule, people) : '';
  return rule.type === 'day-off' && who ? `${type} for ${who}` : type;
};

// Today's reason: the first rule that stands for the house word, else the fallback every other day gets.
export function reasonFor(house, rules, people, children = null) {
  const type = Object.keys(HOUSE_OF).find(key => HOUSE_OF[key] === house);
  // A rule for one child counts only while that child has the type today.
  const at = rules.findIndex(rule => rule.type === type && (!children || !rule.child || !forWhom(rule, people) || children[forWhom(rule, people)] === type));
  if (at < 0) return type === 'school' ? 'Every other day.' : '';
  return `Rule ${at + 1}: ${describeRule(rules[at], people)}.`;
}

// What a calendar's newest read says, from GET /daytypes.
export function lastRead(source, state) {
  if (!state) return { text: 'Not read yet' };
  if (state.failing) return { error: 'No answer' };
  if (!state.ready) return { error: source.kind === 'ha' ? 'Not set up' : 'Link not set' };
  return { text: state.fetched_at ? `Read ${when(state.fetched_at)}` : 'Not read yet' };
}

const shortDay = iso => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'short' });
// What a test read found, in the words of the frame: "38 entries, 8 Dec to 14 Feb", "0 entries in the next 60 days" or the error.
export function testLine(result) {
  if (!result || typeof result !== 'object') return { error: 'No answer.' };
  if (!result.ok) return { error: typeof result.error === 'string' && result.error ? result.error : 'No answer.' };
  const count = Number(result.entries) || 0;
  if (!count || !result.from || !result.to) return { text: '0 entries in the next 60 days' };
  return { text: `${count} ${count === 1 ? 'entry' : 'entries'}, ${shortDay(result.from)} to ${shortDay(result.to)}` };
}

export function DayTypes({ token, canEdit }) {
  const [data, setData] = useState(null);       // {calendars, rules, saved}
  const [days, setDays] = useState(null);       // GET /daytypes
  const [people, setPeople] = useState([]);     // the children's names
  const [secrets, setSecrets] = useState({});
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [rule, setRule] = useState(null);       // {index, draft} while a rule is open; index -1 is a new one
  const [adding, setAdding] = useState(null);   // a calendar draft while the form is open
  const [haTest, setHaTest] = useState(null);
  const [tests, setTests] = useState({});       // by calendar name: {state: 'running' | 'done', result?, failure?}
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(null);
  const asked = useRef(0);

  const askedDays = useRef(0);
  async function loadDays() {
    const mine = ++askedDays.current;  // only the newest answer counts
    try {
      const found = await api(token, '/daytypes?days=14');
      if (mine === askedDays.current && found && Array.isArray(found.days)) setDays(found);
    } catch (failure) { if (mine === askedDays.current) setError(say(failure)); }
  }
  async function testCalendar(name) {
    setTests(old => ({ ...old, [name]: { state: 'running' } }));
    try {
      const result = await api(token, '/calendars/test', { method: 'POST', body: { name } });
      setTests(old => ({ ...old, [name]: { state: 'done', result } }));
    } catch (failure) { setTests(old => ({ ...old, [name]: { state: 'done', failure: say(failure) } })); }
  }
  async function load() {
    const mine = ++asked.current;
    try {
      const [rules, kids, keys] = await Promise.all([api(token, '/daytypes/rules'), api(token, '/people'), api(token, '/secrets').catch(() => ({ secrets: [] }))]);
      if (mine !== asked.current) return;
      if (!rules || !Array.isArray(rules.rules) || !Array.isArray(rules.calendars)) throw new Error('The server answered with something unexpected.');
      setData(rules);
      setPeople((kids.people || []).filter(person => person.kind === 'child').map(person => person.name));
      setSecrets(Object.fromEntries((keys.secrets || []).map(item => [item.name, item.state])));
      setError('');
      loadDays();
    } catch (failure) { if (mine === asked.current) setError(say(failure)); }
  }
  useEffect(() => { load(); }, [token]);

  async function put(body, done) {
    setBusy(true); setError(''); setNote('');
    try {
      const stored = await api(token, '/daytypes/rules', { method: 'PUT', body });
      if (!stored || !Array.isArray(stored.rules) || !Array.isArray(stored.calendars)) throw new Error('The server answered with something unexpected.');
      setData(stored);
      if (done) done();
      loadDays();
      return true;
    } catch (failure) { setError(say(failure)); return false; } finally { setBusy(false); }
  }

  if (!data) return html`<section aria-label="Day types"><div class="ad-h"><h1>Day types</h1></div>${error ? html`<p class="note err" role="alert">${error} <button class="btn sm" onClick=${load}>Try again</button></p>` : html`<p class="muted">Loading</p>`}</section>`;

  const calendars = data.calendars || [];
  const rules = data.rules || [];
  const state = Object.fromEntries(((days && days.calendars) || []).map(item => [item.name, item]));
  const names = {};
  const today = days && days.days && days.days[0];
  const kids = today ? Object.keys(today.children) : people;
  const noHa = calendars.some(source => source.kind === 'ha' && state[source.name] && state[source.name].failing);

  if (!data.saved && !people.length) {
    return html`<section aria-label="Day types"><div class="ad-h"><h1>Day types</h1></div>
      <div class="panel empty"><h2 class="first">No calendar and no child yet</h2>
        <p>Every day is a Free day until Wandbild knows the week. Add a child in People, then a calendar here. A calendar can be Home Assistant, an iCal link or CalDAV.</p>
        ${error && html`<p class="note err" role="alert">${error}</p>`}
        <div class="row"><a class="btn pri" href="#/setup/people">Add a child</a>${canEdit && html`<button class="btn" onClick=${() => setAdding({ name: '', kind: 'ical', where: '' })}>Add a calendar</button>`}</div></div>
      ${adding && html`<${CalendarForm} draft=${adding} secrets=${secrets} busy=${busy} onCancel=${() => setAdding(null)} onSave=${draft => save(draft)} />`}
    </section>`;
  }

  function newCalendar(draft) {
    const name = draft.name.trim();
    const source = { name, kind: draft.kind };
    if (draft.kind === 'ha') source.entity = draft.where.trim(); else source.url_env = draft.where.trim();
    return source;
  }
  function save(draft) { return put({ calendars: [...(data.saved ? calendars : []), newCalendar(draft)] }, () => setAdding(null)); }
  const removeCalendar = name => put({ calendars: calendars.filter(source => source.name !== name) });
  const saveRules = next => put({ rules: next });
  function move(from, to) {
    if (busy || to < 0 || to >= rules.length || from === to) return;
    setRule(null);  // the open editor is positional: close it so a save never lands on another rule
    const next = rules.slice();
    next.splice(to, 0, next.splice(from, 1)[0]);
    saveRules(next);
  }
  async function testHa() {
    setHaTest({ state: 'running' });
    try { setHaTest({ state: 'done', result: await api(token, '/connections/ha/test', { method: 'POST' }) }); } catch (failure) { setHaTest({ state: 'done', failure: say(failure) }); }
  }
  const reason = today ? reasonFor(today.house, rules, kids, today.children) : '';

  return html`<section aria-label="Day types">
    <div class="ad-h"><h1>Day types</h1></div>
    ${error && html`<p class="note err" role="alert">${error}</p>`}
    ${note && html`<p class="muted" role="status">${note}</p>`}
    ${noHa && html`<div class="note err"><p><b>Home Assistant does not answer</b></p>
      <p class="muted">Calendars, the dashboard and sensors wait. Until it answers, day types follow the Free day rules.</p>
      ${canEdit && html`<div class="row"><button class="btn sm" disabled=${haTest && haTest.state === 'running'} onClick=${testHa}>Test the connection</button>
        ${haTest && haTest.state === 'done' && html`<span class="muted" role="status">${haTest.failure || (!haTest.result ? 'No answer.' : haTest.result.ok ? `It answers (version ${haTest.result.version}).` : `Still no answer: ${haTest.result.error}.`)}</span>`}</div>`}</div>`}
    ${today && html`<div class="note"><p><b>Today, ${dayLong(today.date)}: ${today.house}</b>${reason}</p></div>`}
    <h2 class="first">Calendars</h2>
    <table class="t cals"><thead><tr><td><b>Name</b></td><td><b>Source</b></td><td><b>Where</b></td><td><b>Last read</b></td><td></td></tr></thead>
      <tbody>${calendars.map(source => {
        const test = tests[source.name];
        const read = !test ? lastRead(source, state[source.name]) : test.state === 'running' ? { text: 'Reading…' }
          : test.failure ? { error: test.failure } : testLine(test.result);
        const secret = source.url_env;
        return html`<tr key=${source.name}><td><b>${nameOf(source.name)}</b></td><td>${SOURCES[source.kind] || source.kind}</td>
          <td>${source.entity || secret}${secret && html`<span class="src">A secret. ${secrets[secret] === 'set' ? 'Set in Settings.' : html`Not set yet: <a href="#/setup/settings">set it in Settings</a>.`}</span>`}</td>
          <td>${read.error ? html`<span class="errt">${read.error}</span>` : html`<span class="muted">${read.text}</span>`}</td>
          <td><div class="row tight">${canEdit && html`<button class="btn sm" disabled=${test && test.state === 'running'} aria-label=${'Test fetch of ' + nameOf(source.name)} onClick=${() => testCalendar(source.name)}>Test fetch</button>`}
            ${canEdit && calendars.length > 1 && html`<button class="btn sm del" disabled=${busy} aria-label=${'Remove ' + nameOf(source.name)} onClick=${() => removeCalendar(source.name)}>Remove</button>`}</div></td></tr>`;
      })}</tbody></table>
    ${canEdit && html`<div class="row"><button class="btn sm" disabled=${calendars.length >= MAX_CALENDARS} onClick=${() => setAdding({ name: '', kind: 'ical', where: '' })}>Add a calendar</button>
      <span class="muted">Up to ${MAX_CALENDARS}. An iCal or CalDAV link is a secret: Wandbild asks for its name, and the link itself is set in Settings and never shown.</span></div>`}
    ${adding && html`<${CalendarForm} draft=${adding} secrets=${secrets} busy=${busy} onCancel=${() => setAdding(null)} onSave=${save} />`}
    <div class=${rule ? 'two' : ''} style="margin-top:var(--tw-s-5)"><section><h2 class="first">Rules</h2>
      <ol class="rules">${rules.map((item, index) => html`<li class=${'rule' + (rule && rule.index === index ? ' sel' : '')} key=${index}
          draggable=${canEdit} onDragStart=${() => setDrag(index)} onDragEnd=${() => setDrag(null)} onDragOver=${event => event.preventDefault()} onDrop=${() => { if (drag !== null) move(drag, index); setDrag(null); }}>
        <button class="icbtn" disabled=${!canEdit} aria-label=${'Drag ' + titleOf(item, kids)} title="Drag to reorder"
          onKeyDown=${event => { if (event.key === 'ArrowUp') { event.preventDefault(); move(index, index - 1); } if (event.key === 'ArrowDown') { event.preventDefault(); move(index, index + 1); } }}>⋮⋮</button>
        <span class="rn">${index + 1}</span>
        <div><b>${titleOf(item, kids)}</b><span class="muted">${describeRule(item, kids, names)}</span></div>
        <div class="row tight"><button class="btn sm" onClick=${() => setRule({ index, draft: draftOf(item, kids) })}>${canEdit ? 'Edit' : 'Show'}</button>
          ${canEdit && html`<button class="btn sm del" disabled=${busy} onClick=${() => { setRule(null); saveRules(rules.filter((_, at) => at !== index)); }}>Delete</button>`}</div></li>`)}
        ${!rules.some(item => item.type === 'school') && html`<li class="rule"><span></span><span class="rn">${rules.length + 1}</span><div><b>School day</b><span class="muted">Every other day</span></div><span></span></li>`}</ol>
      ${canEdit && html`<div class="row"><button class="btn sm" onClick=${() => setRule({ index: -1, draft: draftOf(null, kids, calendars) })}>Add a rule</button>
        <span class="muted">The first rule that matches wins. Drag to change the order.</span></div>`}</section>
      ${rule && html`<${RuleForm} key=${rule.index} rule=${rule} rules=${rules} kids=${kids} calendars=${calendars} canEdit=${canEdit} busy=${busy}
        onCancel=${() => setRule(null)} onSave=${next => saveRules(rule.index < 0 ? [...rules, next] : rules.map((old, at) => at === rule.index ? next : old)).then(ok => ok && setRule(null))} />`}</div>
    <h2>Next 14 days</h2>
    <table class="t"><thead><tr><td><b>Day</b></td>${kids.map(name => html`<td><b>${name}</b></td>`)}<td><b>On the TV</b></td></tr></thead>
      <tbody>${((days && days.days) || []).map(day => html`<tr key=${day.date}><td><b>${dayLabel(day.date)}</b></td>
        ${kids.map(name => html`<td>${typeName(day.children[name])}</td>`)}<td>${day.house}</td></tr>`)}</tbody></table>
    <p class="muted" style="margin-top:var(--tw-s-2)">When people differ, the TV uses the school day if one of them has school.</p>
  </section>`;
}

function draftOf(rule, kids, calendars = []) {
  if (!rule) return { type: 'school', who: 'everyone', calendar: calendars[0] ? calendars[0].name : '', words: '', allDay: true, weekdays: [], keep: {} };
  const who = rule.child ? (forWhom(rule, kids) || 'named') : 'everyone';
  return { type: rule.type, who, calendar: rule.calendar || '', words: (rule.words || []).join(', '), allDay: rule.all_day !== false,
    weekdays: rule.weekdays || [], keep: { word_end: rule.word_end } };
}

// The rule a draft stands for, or the sentence that says why not.
export function ruleOf(draft, kids) {
  const rule = { type: draft.type };
  const words = draft.words.split(',').map(word => word.trim()).filter(Boolean);
  if (draft.calendar) {
    rule.calendar = draft.calendar;
    if (words.length) rule.words = words;
    if (!draft.allDay) rule.all_day = false;
    if (words.length && draft.keep && draft.keep.word_end !== undefined) rule.word_end = draft.keep.word_end;
    if (draft.who !== 'everyone') {
      if (!words.length) return { problem: 'A rule for one child needs the words, like Mia schulfrei' };
      rule.child = true;
      if (draft.who !== 'named' && !hasName(words, draft.who)) return { problem: `The words must contain ${draft.who}, like ${draft.who} schulfrei` };
    }
  } else if (!draft.weekdays.length) return { problem: 'Pick a calendar or at least one weekday' };
  else if (draft.who !== 'everyone') return { problem: 'A weekday rule is for everyone. Pick Everyone, or pick a calendar' };
  if (draft.weekdays.length) rule.weekdays = [...draft.weekdays].sort();
  return { rule };
}

function RuleForm({ rule, rules, kids, calendars, canEdit, busy, onCancel, onSave }) {
  const [draft, setDraft] = useState(rule.draft);
  const set = patch => setDraft(old => ({ ...old, ...patch }));
  const built = ruleOf(draft, kids);
  const heading = rule.index < 0 ? 'A new rule' : `Rule ${rule.index + 1}: ${titleOf(rules[rule.index], kids)}`;
  return html`<section class="panel ed" aria-label="Edit a rule"><h2 class="first">${heading}</h2>
    <label class="f" for="rt">Day type</label>
    <select id="rt" value=${draft.type} disabled=${!canEdit} onChange=${event => set({ type: event.target.value })}>${TYPES.map(([word, type]) => html`<option value=${type}>${word}</option>`)}</select>
    <label class="f" for="rp">For</label>
    <select id="rp" value=${draft.who} disabled=${!canEdit || !draft.calendar} onChange=${event => set({ who: event.target.value })}>
      ${kids.map(name => html`<option value=${name}>${name}</option>`)}<option value="everyone">Everyone</option><option value="named">Each child the entry names</option></select>
    <p class="muted">The people come from People. A day off for one child leaves the others alone.</p>
    <label class="f" for="rc">When this calendar has an entry</label>
    <select id="rc" value=${draft.calendar} disabled=${!canEdit} onChange=${event => set({ calendar: event.target.value })}>
      <option value="">No calendar: by weekday</option>${calendars.map(source => html`<option value=${source.name}>${nameOf(source.name)}</option>`)}</select>
    ${draft.calendar && html`<label class="f" for="rx">that contains</label>
      <input type="text" id="rx" value=${draft.words} readOnly=${!canEdit} onInput=${event => set({ words: event.target.value })} />
      <p class="muted">Separate several words with a comma: any one of them matches.</p>
      <label class="chk" style="margin-top:var(--tw-s-2)"><input type="checkbox" checked=${draft.allDay} disabled=${!canEdit} onChange=${event => set({ allDay: event.target.checked })} /> Only all-day entries</label>
      <p class="muted">Wandbild keeps an entry's title only when a rule or a block reads it.</p>`}
    <label class="f">On these weekdays${draft.calendar ? ' (leave empty for every day)' : ''}</label>
    <div class="row">${WEEKDAYS.map((day, index) => html`<label class="chk"><input type="checkbox" checked=${draft.weekdays.includes(index + 1)} disabled=${!canEdit}
      onChange=${event => set({ weekdays: event.target.checked ? [...draft.weekdays, index + 1] : draft.weekdays.filter(item => item !== index + 1) })} /> ${day.slice(0, 3)}</label>`)}</div>
    ${built.problem && html`<p class="note err" role="alert">${built.problem}.</p>`}
    <div class="foot">${canEdit && html`<button class="btn pri" disabled=${busy || !!built.problem} onClick=${() => onSave(built.rule)}>Save</button>`}<button class="btn" onClick=${onCancel}>${canEdit ? 'Cancel' : 'Close'}</button></div>
  </section>`;
}

function CalendarForm({ draft, secrets, busy, onCancel, onSave }) {
  const [form, setForm] = useState(draft);
  const set = patch => setForm(old => ({ ...old, ...patch }));
  const ha = form.kind === 'ha';
  const problem = !/^[a-z][a-z0-9-]{0,31}$/.test(form.name) ? 'The name is lowercase letters, digits or -, such as school'
    : ha && !/^calendar\.[a-z0-9_]+$/.test(form.where) ? 'The entity looks like calendar.family'
    : !ha && !/^WANDBILD_CAL_[A-Z0-9_]+$/.test(form.where) ? 'The secret name starts with WANDBILD_CAL_, such as WANDBILD_CAL_SCHOOL' : '';
  return html`<section class="panel ed" aria-label="Add a calendar" style="max-width:640px;margin-top:var(--tw-s-3)"><h2 class="first">Add a calendar</h2>
    <label class="f" for="cn">Name</label><input type="text" id="cn" value=${form.name} onInput=${event => set({ name: event.target.value })} />
    <label class="f" for="ck">Source</label><select id="ck" value=${form.kind} onChange=${event => set({ kind: event.target.value, where: '' })}>
      ${Object.entries(SOURCES).map(([kind, label]) => html`<option value=${kind}>${label}</option>`)}</select>
    <label class="f" for="cw">${ha ? 'Home Assistant calendar' : 'Name of the secret that holds the link'}</label>
    <input type="text" id="cw" value=${form.where} placeholder=${ha ? 'calendar.family' : 'WANDBILD_CAL_SCHOOL'} onInput=${event => set({ where: event.target.value })} />
    ${!ha && html`<p class="muted">The link itself is set in <a href="#/setup/settings">Settings</a> under this name and is never shown here.</p>`}
    ${form.name && problem && html`<p class="note err" role="alert">${problem}.</p>`}
    <div class="foot"><button class="btn pri" disabled=${busy || !!problem} onClick=${() => onSave(form)}>Add</button><button class="btn" onClick=${onCancel}>Cancel</button></div></section>`;
}
