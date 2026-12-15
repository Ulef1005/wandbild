import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { Mount } from './thumb.js';
import { slotsOf, typesOf } from './plan-model.js';

// Art selection (#22, #291; AD47, AD48 and AD80 to AD86): the rules in the order that holds, the exceptions that never
// show, the pins and the next 7 days. An Admin changes them; Family reads. The server checks every change and says why
// it refuses; a refused change keeps its form open with the server's sentence. Every text is design's (frames 60, 61 and
// 93 to 98); where a case is not drawn the text is the nearest drawn one and the PR names it.
const DAY_TYPES = ['School day', 'Free day', 'School holidays', 'Public holiday', 'Day off'];
const WEATHER = [['sun', 'Sun'], ['clouds', 'Clouds'], ['rain', 'Rain'], ['storm', 'Storm'], ['snow', 'Snow'], ['fog', 'Fog'], ['wind', 'Wind'], ['hail', 'Hail']];
const SEASONS = [['spring', 'Spring (March to May)'], ['summer', 'Summer (June to August)'], ['autumn', 'Autumn (September to November)'], ['winter', 'Winter (December to February)']];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const REASONS = {
  never_show: words => `every picture tagged ${words} is under Never show`,
  no_picture: words => `no picture is tagged ${words}`,
  not_family_friendly: words => `no picture tagged ${words} is Family friendly: Yes`,
  not_a_poster: words => `no picture tagged ${words} fits the whole screen`,
  kind_limit: words => `every picture tagged ${words} is of a kind this display does not show`,  // frame 100 (#415)
};
// A display the address named is gone or unreadable: the address becomes the shared view too (replaced, no new history entry), so a reload or a bookmark does not meet the dead id again.
const sharedAddress = path => { try { if (location.hash.startsWith(path + '/')) { history.replaceState(null, '', path); window.dispatchEvent(new HashChangeEvent('hashchange')); } } catch (_) { /* the screen already shows the shared view */ } };
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const shade = colour => 'tg-' + (/^tag-[1-8]$/.test(colour) ? colour.slice(4) : '8');
const icon = path => html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d=${path} /></svg>`;
const PLUS = icon('M12 5v14M5 12h14');
const CROSS = icon('M6 6l12 12M18 6L6 18');
const PENCIL = icon('M14.5 5.5l4 4L9 19H5v-4z');
const orList = names => names.join(' or ');

// Starter rules from the house's tags (#427, frames 93 and 114): a fixed table of dated holiday tags, then one rule per
// Seasons tag. A tag needs 5 main pictures (not Few); a house's own tags get no date rule.
const HOLIDAYS = [['christmas', '12-01', '12-26'], ['halloween', '10-24', '10-31']];
const SEASON_NAMES = ['spring', 'summer', 'autumn', 'winter'];
const FEW = 5;
export function starterRules(topics) {
  const main = tag => Number(tag.main ?? 0);
  const tags = (topics || []).flatMap(topic => (topic.tags || []).map(tag => ({ ...tag, topic: topic.name })));
  const enough = tag => main(tag) >= FEW;
  const dated = HOLIDAYS.map(([word, from, to]) => [tags.find(tag => String(tag.name).toLowerCase() === word && enough(tag)), from, to])
    .filter(([tag]) => tag).map(([tag, from, to]) => ({ tag, when: { from, to } }));
  const seasons = tags.filter(tag => tag.topic === 'Seasons' && SEASON_NAMES.includes(String(tag.name).toLowerCase()) && enough(tag))
    .sort((a, b) => SEASON_NAMES.indexOf(String(a.name).toLowerCase()) - SEASON_NAMES.indexOf(String(b.name).toLowerCase()))
    .map(tag => ({ tag, when: { season: String(tag.name).toLowerCase() } }));
  return [...dated, ...seasons].map(({ tag, when }) => ({ name: tag.name, on: true, when, words: [tag.name], never: [], count: main(tag) }));
}

// "1 Dec" for a month and day (every year), "24 Dec 2026" for a date.
export function dayText(text) {
  const yearly = /^(\d\d)-(\d\d)$/.exec(text || '');
  if (yearly) return `${Number(yearly[2])} ${MONTHS[Number(yearly[1]) - 1]}`;
  const full = /^(\d{4})-(\d\d)-(\d\d)$/.exec(text || '');
  return full ? `${Number(full[3])} ${MONTHS[Number(full[2]) - 1]} ${full[1]}` : String(text || '');
}
// A range: "1 Dec to 26 Dec", "2 Jan to 6 Jan 2027" (one year), one day when the ends are the same.
export function rangeText(from, to) {
  if (from && to && from === to) return dayText(from);
  if (from && to) {
    const a = /^(\d{4})-/.exec(from), b = /^(\d{4})-/.exec(to);
    if (a && b && a[1] === b[1]) return `${dayText(from).replace(/ \d{4}$/, '')} to ${dayText(to)}`;
    return `${dayText(from)} to ${dayText(to)}`;
  }
  const yearly = text => /^\d\d-\d\d$/.test(text || '');
  if (yearly(from)) return `${dayText(from)} to 31 Dec`;  // a yearly range with one end: the server starts at 1 Jan and ends at 31 Dec
  if (yearly(to)) return `1 Jan to ${dayText(to)}`;
  return from ? `From ${dayText(from)}` : to ? `Until ${dayText(to)}` : '';
}
const WEATHER_WORDS = { snow: 'when it snows', rain: 'when it rains', storm: 'in a storm', hail: 'when it hails', fog: 'in fog', wind: 'when it is windy', sun: 'when it is sunny', clouds: 'when it is cloudy' };
// The conditions of a rule as a sentence: "Evening on a Free day", "School holidays, 24 Dec to 28 Dec", "In winter".
export function whenText(when) {
  const w = when || {};
  const parts = [];
  if (w.day_type) parts.push(w.slot ? `${w.slot} on ${w.day_type === 'School holidays' ? '' : 'a '}${w.day_type}` : w.day_type);
  if (w.from || w.to) parts.push(rangeText(w.from, w.to));
  if (w.season) parts.push(`${parts.length ? 'in' : 'In'} ${w.season}`);
  const weather = WEATHER_WORDS[w.weather];
  if (weather) parts.push(parts.length ? weather : weather[0].toUpperCase() + weather.slice(1));
  if (w.birthday === true) parts.push(parts.length ? 'on a birthday' : 'On a birthday');
  if (typeof w.entry === 'string' && w.entry.trim()) parts.push(`${parts.length ? 'when' : 'When'} the calendar has "${w.entry.trim()}"`);
  return parts.length ? parts.join(', ') : 'Every day';
}
const showText = (rule, name) => {
  const shown = (rule.words || []).length ? `Pictures tagged ${orList(rule.words.map(name))}` : 'Pictures with the tag set in the Slot plan';
  return (rule.never || []).length ? `${shown}, never ${(rule.never).map(name).join(', ')}` : shown;
};
const dayName = iso => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-GB', { timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short' });

const emptyForm = (kind, item = null) => {
  const when = (item && item.when) || {};
  const yearly = /^\d\d-\d\d$/.test(when.from || '') || /^\d\d-\d\d$/.test(when.to || '');
  const date = text => text && yearly && /^\d\d-\d\d$/.test(text) ? `${new Date().getFullYear()}-${text}` : (text || '');  // the date input holds a full date; "every year" keeps its month and day
  return { kind, id: item ? item.id : null, name: item ? item.name : '', day_type: when.day_type || '', slot: when.slot || '',
    from: date(when.from), to: date(when.to), yearly, season: when.season || '', weather: when.weather || '', birthday: when.birthday === true, entry: typeof when.entry === 'string' ? when.entry : '', words: item && item.words ? [...item.words] : [], never: item ? [...(item.never || [])] : [] };
};
const whenOf = form => {
  const cut = text => form.yearly && text ? text.slice(5) : text;  // a full date keeps its month and day
  return { ...(form.day_type ? { day_type: form.day_type } : {}), ...(form.day_type && form.slot ? { slot: form.slot } : {}),
    ...(form.from ? { from: cut(form.from) } : {}), ...(form.to ? { to: cut(form.to) } : {}), ...(form.season ? { season: form.season } : {}),
    ...(form.weather ? { weather: form.weather } : {}), ...(form.birthday ? { birthday: true } : {}), ...(form.entry.trim() ? { entry: form.entry.trim() } : {}) };
};

export function Selection({ token, canEdit, first = '' }) {
  const [displays, setDisplays] = useState([]);
  const [display, setDisplay] = useState(first);   // '' is the house's; `first` is the display the Display page's button named
  const [state, setState] = useState(null);          // {rules, never, own}
  const [check, setCheck] = useState(null);          // {days, sample}
  const [pins, setPins] = useState([]);
  const [pictures, setPictures] = useState([]);
  const [topics, setTopics] = useState([]);
  const [plan, setPlan] = useState(null);
  const [starter, setStarter] = useState(null);      // the suggested rules to confirm: [{...rule, count, ticked}]
  const [form, setForm] = useState(null);            // the open rule or exception form
  const [pinForm, setPinForm] = useState(null);      // {card_id, from, to, slot, query}
  const [adding, setAdding] = useState(null);        // 'words', 'never' or 'card': which chooser the form has open
  const [count, setCount] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loadTry, setLoadTry] = useState(0);
  const [askShared, setAskShared] = useState(false);  // the question before a display goes back to the shared rules
  const [stale, setStale] = useState(false);     // a read after a saved change failed: Try again reloads
  const newest = useRef(0);
  const current = useRef('');                    // the display on screen: an answer for another one is dropped
  current.current = display;

  const query = display ? `?display=${display}` : '';
  const editable = canEdit && (!display || (state && state.own));
  const colourOf = Object.fromEntries(topics.flatMap(topic => topic.tags.map(tag => [tag.name, topic.colour])));
  const titleOf = id => (pictures.find(card => card.card_id === id) || {}).title || id;
  const name = tag => pictures.some(card => card.card_id === tag) ? `${titleOf(tag)} (picture)` : tag;
  const tagNames = topics.flatMap(topic => topic.tags.map(tag => tag.name));

  async function load() {
    const mine = ++newest.current;
    try {
      const [rules, listed, grouped, shown, found, houses] = await Promise.all([
        api(token, '/selection/rules' + query), api(token, '/pins'), api(token, '/topics'), api(token, '/selection/check?days=7' + (display ? `&display=${display}` : '')),
        api(token, '/pictures'), api(token, '/displays')]);
      if (!Array.isArray(rules.rules) || !Array.isArray(rules.never) || !Array.isArray(listed.pins) || !Array.isArray(grouped.topics)) throw new Error('The server sent a list that cannot be read.');
      if (mine !== newest.current) return null;
      setState(rules); setPins(listed.pins); setTopics(grouped.topics); setCheck(shown); setPictures(Array.isArray(found.pictures) ? found.pictures : []);
      setDisplays(Array.isArray(houses.displays) ? houses.displays : []);
      if (display && !(houses.displays || []).some(item => String(item.id) === String(display))) { setDisplay(''); sharedAddress('#/art/selection'); return null; }  // the display is gone: back to the shared view
      setError(''); setStale(false);
      const chosen = (houses.displays || []).find(item => String(item.id) === String(display)) || (houses.displays || [])[0];
      if (chosen && chosen.plan) api(token, '/plans/' + encodeURIComponent(chosen.plan)).then(body => { if (mine === newest.current) setPlan(body); }, () => { if (mine === newest.current) setPlan(null); });
      else setPlan(null);
      return rules;
    } catch (failure) { if (mine === newest.current) { setError(say(failure)); if (display && !state) { setDisplay(''); sharedAddress('#/art/selection'); } } return null; }  // a display the address named that cannot be read: the shared view, which can
  }
  useEffect(() => { load(); }, [token, display, loadTry]);

  // "N pictures match": asked of the server while the form's tags change.
  const formTags = form ? `${form.words.join(',')}|${form.never.join(',')}` : '';
  useEffect(() => {
    if (!form || form.kind !== 'rule') { setCount(null); return undefined; }
    let live = true;
    const params = new URLSearchParams();
    form.words.forEach(word => params.append('words', word));
    form.never.forEach(item => params.append('never', item));
    const timer = setTimeout(() => api(token, '/selection/matches?' + params).then(found => { if (live) setCount(found.pictures); }, () => { if (live) setCount(null); }), 150);
    return () => { live = false; clearTimeout(timer); };
  }, [formTags, form ? form.kind : '', form ? form.id : '']);

  // One write: the whole list goes back, in the order that holds; the server answers with the lists it kept.
  async function write(rules, never, after) {
    if (busy) return;
    const shownFor = display;
    setBusy(true);
    try {
      const kept = await api(token, '/selection/rules' + query, { method: 'PUT', body: { rules, never } });
      if (current.current !== shownFor) return;
      newest.current += 1;  // a read that started before this write must not bring the old lists back
      setState(kept);
      if (after) after();
      setError('');
      await refresh(shownFor);
    } catch (failure) { if (current.current === shownFor) setError(say(failure)); }
    finally { setBusy(false); }
  }
  // The reads after a saved change: the next 7 days and the pins. A failure says the change is saved and offers Try again.
  async function refresh(shownFor) {
    try {
      const [listed, shown] = await Promise.all([api(token, '/pins'), api(token, '/selection/check?days=7' + (shownFor ? `&display=${shownFor}` : ''))]);
      if (current.current !== shownFor) return;
      setPins(listed.pins); setCheck(shown); setStale(false);
    } catch (failure) { if (current.current === shownFor) { setStale(true); setError('Saved, but the page could not be refreshed. ' + say(failure)); } }
  }
  const strip = item => ({ id: item.id, name: item.name, on: item.on, when: item.when, ...(item.words ? { words: item.words } : {}), never: item.never });
  const moved = (index, by) => {
    const rules = state.rules.map(strip);
    [rules[index], rules[index + by]] = [rules[index + by], rules[index]];
    write(rules, state.never.map(strip));
  };
  const toggle = (index, on) => write(state.rules.map((item, at) => strip(at === index ? { ...item, on } : item)), state.never.map(strip));
  const remove = (list, index) => list === 'rules' ? write(state.rules.filter((_, at) => at !== index).map(strip), state.never.map(strip))
    : write(state.rules.map(strip), state.never.filter((_, at) => at !== index).map(strip));

  const open = (kind, item = null) => { setStarter(null); setAskShared(false); setForm(emptyForm(kind, item)); setAdding(null); setPinForm(null); setError(''); };
  const suggest = () => { setForm(null); setPinForm(null); setError(''); setStarter(starterRules(topics).map(item => ({ ...item, ticked: true }))); };
  const addStarter = () => {
    const chosen = starter.filter(item => item.ticked).map(({ count, ticked, ...rule }) => rule);
    if (chosen.length) write([...state.rules.map(strip), ...chosen], state.never.map(strip), () => setStarter(null));
  };
  const close = () => { setForm(null); setAdding(null); setError(''); };
  const patch = changes => setForm(old => ({ ...old, ...changes }));

  const incomplete = form && form.kind === 'rule' && (!form.name.trim() || (form.words.length + form.never.length) === 0);
  function save() {
    if (!form || incomplete) return;
    const when = whenOf(form);
    const rest = list => list.map(strip);
    if (form.kind === 'rule') {
      const rule = { ...(form.id ? { id: form.id } : {}), name: form.name.trim(), on: form.id ? (state.rules.find(item => item.id === form.id) || {}).on !== false : true, when, words: form.words, never: form.never };
      write(form.id ? state.rules.map(item => item.id === form.id ? rule : strip(item)) : [...rest(state.rules), rule], rest(state.never), close);
    } else {
      const label = `Never: ${form.never.map(name).join(', ')}`.slice(0, 80);
      const kept = form.id && form.name && !form.name.startsWith('Never:') ? form.name : label;  // a name Ulf typed elsewhere stays
      const exception = { ...(form.id ? { id: form.id } : {}), name: kept || 'Never', when, never: form.never };
      write(rest(state.rules), form.id ? state.never.map(item => item.id === form.id ? exception : strip(item)) : [...rest(state.never), exception], close);
    }
  }

  async function pin() {
    if (busy || !pinForm || !pinForm.card_id || !pinForm.from) return;
    const shownFor = display;
    setBusy(true);
    try {
      await api(token, '/pins', { method: 'POST', body: { card_id: pinForm.card_id, from: pinForm.from, ...(pinForm.to ? { to: pinForm.to } : {}), ...(pinForm.slot ? { slot: pinForm.slot } : {}) } });
      setPinForm(null); setError('');
      await refresh(shownFor);
    } catch (failure) { setError(say(failure)); }
    finally { setBusy(false); }
  }
  async function unpin(id) {
    if (busy) return;
    const shownFor = display;
    setBusy(true);
    try {
      await api(token, `/pins/${encodeURIComponent(id)}`, { method: 'DELETE' });
      setError('');
      await refresh(shownFor);
    } catch (failure) { setError(say(failure)); }
    finally { setBusy(false); }
  }

  const slotsFor = type => { try { return plan && type ? slotsOf(plan, type).map(item => item.slot) : []; } catch (_) { return []; } };
  const allSlots = (() => { try { return plan ? [...new Set(typesOf(plan).flatMap(type => slotsOf(plan, type).map(item => item.slot)))] : []; } catch (_) { return []; } })();

  const head = html`<div class="ad-h"><h1>Art selection</h1>${editable && state && state.rules.length > 0 && !form && html`<button class="btn sm" disabled=${busy} onClick=${() => open('rule')}>Add a rule</button>`}</div>`;
  const problem = error && html`<p class="error" role="alert">${error}${(!state || stale) && html` <button class="btn sm" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>`}</p>`;
  if (!state) return html`<div class="wb"><div class="ad-main">${head}${problem}${!error && html`<p class="muted">Loading</p>`}</div></div>`;

  // The tags of one list of the form (`words` or `never`); an exception's `never` also holds picture ids, which the tag row leaves out.
  const tagChooser = list => {
    const items = form[list].filter(item => !pictures.some(card => card.card_id === item));
    return html`<div class="tgs">${items.map(tag => html`<span class=${'tg ' + shade(colourOf[tag])} key=${tag}>${tag}<button class="icbtn" aria-label=${'Remove ' + tag} type="button" onClick=${() => patch({ [list]: form[list].filter(item => item !== tag) })}>${CROSS}</button></span>`)}
      ${adding === list ? html`<select aria-label="Add a tag" value="" ref=${el => el && el.focus()} onChange=${event => { const tag = event.target.value; setAdding(null); if (tag && !form[list].includes(tag)) patch({ [list]: [...form[list], tag] }); }}>
          <option value=""></option>${topics.map(topic => html`<optgroup label=${topic.name} key=${topic.id}>${topic.tags.filter(tag => !form[list].includes(tag.name)).map(tag => html`<option value=${tag.name}>${tag.name}</option>`)}</optgroup>`)}</select>`
        : html`<button class="btn sm" type="button" aria-label="Add a tag" onClick=${() => setAdding(list)}>${PLUS}</button>`}</div>`;
  };

  const whenFields = id => html`<h3 style="margin-top:var(--tw-s-4)">When</h3><p class="muted">Everything you set must match. A field left open does not count.</p>
    <div class="two" style="gap:0 var(--tw-s-3)"><div><label class="f" for=${id + 't'}>Day type</label>
        <select id=${id + 't'} value=${form.day_type} onChange=${event => patch({ day_type: event.target.value, slot: '' })}><option value="">Any day type</option>${DAY_TYPES.map(type => html`<option value=${type}>${type}</option>`)}</select></div>
      <div><label class="f" for=${id + 's'}>Slot</label>
        <select id=${id + 's'} disabled=${!form.day_type} value=${form.slot} onChange=${event => patch({ slot: event.target.value })}>
          ${form.day_type ? html`<option value="">Any slot</option>${slotsFor(form.day_type).map(slot => html`<option value=${slot}>${slot}</option>`)}` : html`<option value="">Choose a day type first</option>`}</select></div>
      <div><label class="f" for=${id + 'f'}>From</label><input type="date" id=${id + 'f'} value=${form.from} onInput=${event => patch({ from: event.target.value })} /></div>
      <div><label class="f" for=${id + 'u'}>To</label><input type="date" id=${id + 'u'} value=${form.to} onInput=${event => patch({ to: event.target.value })} /></div></div>
    <label class="chk" style="margin-top:var(--tw-s-1)"><input type="checkbox" checked=${form.yearly} onChange=${event => patch({ yearly: event.target.checked })} /> Every year</label>
    <p class="muted">Without From there is no start, without To no end. With Every year, they count as 1 Jan and 31 Dec.</p>
    <label class="f" for=${id + 'z'}>Season</label><select id=${id + 'z'} value=${form.season} onChange=${event => patch({ season: event.target.value })}><option value="">Any season</option>${SEASONS.map(([key, text]) => html`<option value=${key}>${text}</option>`)}</select>
    <label class="f" for=${id + 'w'}>Weather</label><select id=${id + 'w'} value=${form.weather} onChange=${event => patch({ weather: event.target.value })}><option value="">Any weather</option>${WEATHER.map(([key, text]) => html`<option value=${key}>${text}</option>`)}</select>
    <p class="muted">Weather counts for today only, from the forecast.</p>
    <label class="chk" style="margin-top:var(--tw-s-2)"><input type="checkbox" checked=${form.birthday} onChange=${event => patch({ birthday: event.target.checked })} /> On a birthday</label>
    <p class="muted">A day when someone in People has a birthday.</p>
    <label class="f" for=${id + 'c'}>Calendar entry</label><input type="text" id=${id + 'c'} value=${form.entry} maxlength="100" onInput=${event => patch({ entry: event.target.value })} />
    <p class="muted">The title of an entry in the calendar, as it is there, for example Birthday party. Case and extra spaces do not count. Wandbild keeps only the titles that rules name.</p>`;

  const picker = html`<${PicturePicker} token=${token} pictures=${pictures} label="Choose a picture" onPick=${card => { setAdding(null); if (!form.never.includes(card.card_id)) patch({ never: [...form.never, card.card_id] }); }} onCancel=${() => setAdding(null)} />`;

  const ruleForm = html`<div class="panel" style="margin-bottom:var(--tw-s-2)"><h2 class="first">${form && form.id ? 'Edit rule' : 'Add a rule'}</h2>
    <label class="f" for="rn">Name</label><input type="text" id="rn" value=${form && form.name} maxlength="80" onInput=${event => patch({ name: event.target.value })} /><p class="muted">The next 7 days show this name.</p>
    ${form && whenFields('r')}
    <h3 style="margin-top:var(--tw-s-4)">Show pictures tagged</h3>${form && tagChooser('words')}
    <p class="muted" style="margin-top:var(--tw-s-1)">${form && form.words.length === 0 && form.never.length > 0 ? 'No tag: the tag set in the Slot plan counts.' : 'One of these tags is enough. Only main tags count.'}</p>
    <h3 style="margin-top:var(--tw-s-4)">Never show pictures tagged</h3>${form && tagChooser('never')}
    <p class="muted" style="margin-top:var(--tw-s-1)">Main tags and other tags count.</p>
    ${incomplete ? html`<p class="muted" style="margin-top:var(--tw-s-3)" role="status">Give the rule a name and at least one tag, to show or never to show.</p>`
      : count !== null && form && form.words.length > 0 && html`<p class="muted" style="margin-top:var(--tw-s-3)" role="status">${count === 1 ? '1 picture matches.' : `${count} pictures match.`}</p>`}
    ${error && html`<p class="error" role="alert">${error}</p>`}
    <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn pri" disabled=${busy} onClick=${save}>Save</button><button class="btn" onClick=${close}>Cancel</button></div></div>`;

  const exceptionForm = html`<div class="panel" style="margin-top:var(--tw-s-3)"><h2 class="first">${form && form.id ? 'Edit exception' : 'Add an exception'}</h2>
    <h3>Never show pictures tagged</h3>${form && tagChooser('never')}
    <p class="muted" style="margin-top:var(--tw-s-1)">Main tags and other tags count.</p>
    <h3 style="margin-top:var(--tw-s-4)">Never show these pictures</h3>
    ${form && form.never.filter(item => pictures.some(card => card.card_id === item)).map(id => html`<div class="pickp" key=${id}><${Mount} token=${token} id=${id} alt="" /><div><b>${titleOf(id)}</b><br /><span class="muted">${(pictures.find(card => card.card_id === id) || {}).artist || ''}</span></div>
      <button class="icbtn" type="button" aria-label=${'Remove ' + titleOf(id)} onClick=${() => patch({ never: form.never.filter(item => item !== id) })}>${CROSS}</button></div>`)}
    ${adding === 'card' ? picker : html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" type="button" onClick=${() => setAdding('card')}>Add a picture</button></div>`}
    ${form && whenFields('x')}
    ${error && html`<p class="error" role="alert">${error}</p>`}
    <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" disabled=${busy} onClick=${save}>Save</button><button class="btn" onClick=${close}>Cancel</button></div></div>`;

  const rowButtons = (item, index, length) => html`<div class="row" style="margin-top:var(--tw-s-2)">
    <button class="btn sm" aria-label=${`Move ${item.name} up`} disabled=${busy || index === 0} onClick=${() => moved(index, -1)}>Up</button>
    <button class="btn sm" aria-label=${`Move ${item.name} down`} disabled=${busy || index === length - 1} onClick=${() => moved(index, 1)}>Down</button>
    <button class="btn sm" aria-label=${'Edit ' + item.name} disabled=${busy} onClick=${() => open('rule', item)}>${PENCIL}Edit</button>
    <button class="btn sm" aria-label=${'Delete ' + item.name} disabled=${busy} onClick=${() => remove('rules', index)}>Delete</button>
    <label class="chk"><input type="checkbox" checked=${item.on !== false} disabled=${busy} onChange=${event => toggle(index, event.target.checked)} /> On</label></div>`;

  const rulesList = html`<ol class="rules" style="list-style:none;padding:0">${state.rules.map((item, index) => form && form.kind === 'rule' && form.id === item.id
      ? html`<li style="margin-bottom:var(--tw-s-2)" key=${item.id}>${ruleForm}</li>`
      : html`<li class="panel" style="margin-bottom:var(--tw-s-2)" key=${item.id}><h3 class="first">${item.name}</h3><p><b>When:</b> ${whenText(item.when)}</p><p><b>Show:</b> ${showText(item, name)}</p>
        ${editable ? rowButtons(item, index, state.rules.length) : item.on === false && html`<p class="muted">This rule is off.</p>`}</li>`)}
    <li class="panel" style="margin-bottom:var(--tw-s-2)"><p><b>When:</b> Otherwise</p><p><b>Show:</b> Pictures with the tag set in the Slot plan</p></li></ol>`;

  // A display's own rules (frames 100 to 102): it uses the shared rules until it is given its own; going back deletes its list.
  const shownName = (displays.find(item => String(item.id) === String(display)) || {}).name || '';
  const plural = (count, one) => `${count} ${one}${count === 1 ? '' : 's'}`;
  // What going back deletes, a part that is 0 left out (frame text of PR 399); nothing to delete means no question.
  const deletes = state ? [state.rules.length && plural(state.rules.length, 'own rule'), state.never.length && plural(state.never.length, 'own exception')].filter(Boolean) : [];
  async function useShared() {
    if (busy) return;
    const shownFor = display;
    setBusy(true);
    try {
      const kept = await api(token, '/selection/rules' + query, { method: 'PUT', body: { shared: true } });
      if (current.current !== shownFor) return;
      newest.current += 1;
      setState(kept); setAskShared(false); setForm(null); setError('');  // the answer holds the shared lists; the own ones are gone
      await refresh(shownFor);
    } catch (failure) { if (current.current === shownFor) setError(say(failure)); }
    finally { setBusy(false); }
  }
  const displayPanel = !state.own ? html`<div class="panel" style="margin-top:var(--tw-s-3)"><h3 class="first">${shownName} uses the shared rules</h3>
      <p class="muted">Its own rules would start as a copy and change only this display.</p>
      ${canEdit && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${busy} onClick=${() => write(state.rules.map(strip), state.never.map(strip))}>Make own rules for ${shownName}</button></div>`}</div>`
    : askShared ? html`<div class="panel" style="margin-top:var(--tw-s-3)" role="alertdialog" aria-label=${'Use the shared rules for ' + shownName}><h3 class="first">Use the shared rules for ${shownName}?</h3>
      <p>This deletes its ${deletes.join(' and ')}.</p>
      <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn pri" disabled=${busy} onClick=${useShared}>Use the shared rules</button><button class="btn" onClick=${() => { setAskShared(false); setError(''); }}>Keep its own rules</button></div></div>`
    : html`<div class="panel" style="margin-top:var(--tw-s-3)"><h3 class="first">${shownName} has its own rules</h3>
      <p class="muted">The shared rules do not count here. Pinned pictures still show.</p>
      ${canEdit && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${busy} onClick=${() => { setForm(null); setPinForm(null); setError(''); if (deletes.length) setAskShared(true); else useShared(); }}>Use the shared rules</button></div>`}</div>`;

  const dayRow = day => {
    let text;
    if (day.slot === null) text = 'No Wandbild picture';
    else {
      const label = day.rule ? day.rule.name + (day.later.length ? ` (also matches: ${day.later.join(', ')}, its rule comes later)` : '') : `Otherwise: ${day.word ? day.word : '—'}, from the Slot plan`;
      const reason = day.none_left ? REASONS[day.none_left.reason] : null;
      text = day.pinned ? `Pinned: ${titleOf(day.pinned)}` : reason ? `${label}: ${reason(orList(day.none_left.words))}` : label;
    }
    return html`<tr key=${day.date}><td style="white-space:nowrap">${dayName(day.date)}</td><td>${text}</td><td>${day.slot === null ? '—' : day.pictures}</td></tr>`;
  };

  return html`<div class="wb"><div class="ad-main">${head}${!form && problem}
    <div class="row"><label for="sd" class="muted">Display</label><select id="sd" style="width:auto" value=${display} onChange=${event => { setDisplay(event.target.value); setState(null); setCheck(null); setPlan(null); setForm(null); setAskShared(false); setPinForm(null); setError(''); }}>
      <option value="">All displays (shared)</option>${displays.map(item => html`<option value=${item.id}>${item.name}</option>`)}</select>
      ${!display && html`<span class="muted">For every display without its own rules. Choose a display to make own rules for it.</span>`}</div>
    ${display && displayPanel}
    <div class="two" style="margin-top:var(--tw-s-4)"><section><h2 class="first">Rules</h2>
      ${starter && state.rules.length === 0 && html`<div class="panel" style="margin-bottom:var(--tw-s-2)"><h3 class="first">Start with these rules</h3><p>Made from your tags. Untick a rule you do not want; you can change or delete each one later.</p>
        <ul style="list-style:none;padding:0;margin-top:var(--tw-s-3)">${starter.map((item, at) => html`<li key=${item.name} style="border-top:1px solid var(--tw-divider);padding:var(--tw-s-2) 0"><label class="chk"><input type="checkbox" checked=${item.ticked} disabled=${busy} onChange=${event => setStarter(starter.map((one, to) => to === at ? { ...one, ticked: event.target.checked } : one))} /> <b>${item.name}</b></label>
          <p><b>When:</b> ${whenText(item.when)}</p><p><b>Show:</b> ${showText(item, name)} <span class="muted">· ${plural(item.count, 'picture')}</span></p></li>`)}</ul>
        <p class="muted">Left out: tags with fewer than 5 main pictures, and tags with no date or season.</p>
        <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" disabled=${busy || !starter.some(item => item.ticked)} onClick=${addStarter}>Add ${plural(starter.filter(item => item.ticked).length, 'rule')}</button><button class="btn" disabled=${busy} onClick=${() => setStarter(null)}>Cancel</button></div></div>`}
      ${!starter && state.rules.length === 0 && !(form && form.kind === 'rule') && html`<div class="panel empty" style="margin-bottom:var(--tw-s-2)"><h3 class="first">No rule yet</h3><p>Each slot shows pictures with the tag set in the Slot plan. Add a rule for certain dates, a day type, a slot or a season.</p>
        ${editable && html`<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" disabled=${busy} onClick=${() => open('rule')}>Add a rule</button><button class="btn" disabled=${busy} onClick=${suggest}>Suggest rules from your tags</button></div>`}</div>`}
      ${form && form.kind === 'rule' && !form.id && ruleForm}
      ${rulesList}
      <p class="muted">${editable ? 'The first rule that matches picks the pictures. Up and Down change the order. A rule matches on dates, a day type, a slot or the season.' : 'The first rule that matches picks the pictures.'}</p>
      <h2>Never show</h2><div class="tgs"><span class="tg tg-8">Family friendly: No</span><span class="tg tg-8">Family friendly: Check first</span></div><p class="muted" style="margin-top:var(--tw-s-1)">These two always hold.</p>
      ${state.never.map((item, index) => form && form.kind === 'exception' && form.id === item.id ? html`<div key=${item.id}>${exceptionForm}</div>`
        : html`<div class="panel" style="margin-top:var(--tw-s-2)" key=${item.id}><p><b>Never:</b> ${(item.never || []).map(name).join(', ')}</p><p><b>When:</b> ${whenText(item.when)}</p>
          ${editable && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" aria-label=${'Edit ' + item.name} disabled=${busy} onClick=${() => open('exception', item)}>${PENCIL}Edit</button>
            <button class="btn sm" aria-label=${'Delete ' + item.name} disabled=${busy} onClick=${() => remove('never', index)}>Delete</button></div>`}</div>`)}
      ${form && form.kind === 'exception' && !form.id && exceptionForm}
      ${editable && !(form && form.kind === 'exception') && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${busy} onClick=${() => open('exception')}>Add an exception</button></div>`}</section>
    <section><h2 class="first">Next 7 days</h2>
      ${check && check.days.some(day => day.slot === null) && html`<p class="muted">No Wandbild picture: the plan has none that day, for example because the TV shows its own Art Mode.</p>`}
      <table class="t"><thead><tr><td><b>Day</b></td><td><b>Rule</b></td><td><b>Pictures</b></td></tr></thead><tbody>${(check ? check.days : []).map(dayRow)}</tbody></table>
      <h2>Pin a picture</h2><p class="muted">For a day, a date range or one slot, a picture you choose wins over every rule, on every display.</p>
      ${pins.map(item => html`<div class="panel row" style="justify-content:space-between;margin-top:var(--tw-s-2)" key=${item.id}><div><b>${titleOf(item.card_id)}</b><br /><span class="muted">${rangeText(item.from, item.to) } · ${item.slot || 'All day'}</span></div>
        ${canEdit && html`<button class="btn sm" aria-label=${'Unpin ' + titleOf(item.card_id)} disabled=${busy} onClick=${() => unpin(item.id)}>Unpin</button>`}</div>`)}
      ${pinForm ? html`<div class="panel" style="margin-top:var(--tw-s-3)"><${PicturePicker} token=${token} pictures=${pictures} label="Choose a picture" picked=${pinForm.card_id} onPick=${card => setPinForm({ ...pinForm, card_id: card.card_id })} />
          <div class="two" style="gap:0 var(--tw-s-3)"><div><label class="f" for="pf">From</label><input type="date" id="pf" value=${pinForm.from} onInput=${event => setPinForm({ ...pinForm, from: event.target.value })} /></div>
            <div><label class="f" for="pu">To</label><input type="date" id="pu" value=${pinForm.to} onInput=${event => setPinForm({ ...pinForm, to: event.target.value })} /></div></div><p class="muted">Leave To open for one day.</p>
          <label class="f" for="ps">Slot</label><select id="ps" value=${pinForm.slot} onChange=${event => setPinForm({ ...pinForm, slot: event.target.value })}><option value="">All day</option>${allSlots.map(slot => html`<option value=${slot}>${slot}</option>`)}</select>
          ${error && html`<p class="error" role="alert">${error}</p>`}
          <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" disabled=${busy} onClick=${pin}>Pin it</button><button class="btn" onClick=${() => { setPinForm(null); setError(''); }}>Cancel</button></div></div>`
        : canEdit && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${busy} onClick=${() => { setPinForm({ card_id: '', from: new Date().toLocaleDateString('sv-SE'), to: '', slot: '' }); setForm(null); setError(''); }}>Pin a picture</button>${pins.length === 0 && html`<span class="muted">No pins</span>`}</div>`}</section></div></div></div>`;
}

// Choose a picture (frame 97): a search over title, artist and tags, the hits as a radio list.
function PicturePicker({ token, pictures, label, picked, onPick, onCancel }) {
  const [text, setText] = useState('');
  const needle = text.trim().toLowerCase();
  const found = needle ? pictures.filter(card => [card.title, card.artist, ...(card.words || []), ...(card.also || [])].some(part => String(part || '').toLowerCase().includes(needle))) : pictures;
  return html`<h3 class="first">${label}</h3><label class="f" for="pq">Search by title, artist or tag</label><input type="text" id="pq" value=${text} onInput=${event => setText(event.target.value)} />
    <p class="muted" style="margin-top:var(--tw-s-1)" role="status">${found.length === 1 ? '1 picture found.' : `${found.length} pictures found.`}</p>
    <div role="radiogroup" aria-label=${label}>${found.slice(0, 12).map(card => html`<div class="pickp" key=${card.card_id}><${Mount} token=${token} id=${card.card_id} alt="" />
      <div><b>${card.title}</b><br /><span class="muted">${card.artist || ''}</span></div>
      <label class="chk"><input type="radio" name="pp" aria-label=${card.title} checked=${picked === card.card_id} onChange=${() => onPick(card)} /></label></div>`)}</div>
    ${onCancel && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" type="button" onClick=${onCancel}>Cancel</button></div>`}`;
}
