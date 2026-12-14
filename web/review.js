import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { Thumb } from './thumb.js';
import { TagChips } from './tag-chips.js';

// Art review (AD45 and AD46, frames 58 and 59): the pictures the tagging was unsure about, with tabs and counts.
// An Admin keeps, refuses or brings back one picture or several; Family reads. The server decides (POST /review/decisions).
const TABS = [['needs', 'Needs you'], ['done', 'Done'], ['refused', 'Refused']];
const KIND = { artwork: 'Artwork', poster: 'Poster', photo: 'Photo', drawing: 'Drawing' };
const FAMILY = [['ok', 'Yes'], ['ask', 'Check first'], ['no', 'No']];
const shade = colour => 'tg-' + (/^tag-[1-8]$/.test(colour) ? colour.slice(4) : '8');
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';

export function Review({ token, canEdit }) {
  const [tab, setTab] = useState('needs');
  const [found, setFound] = useState(null);       // {tabs, pictures} of the open tab
  const [people, setPeople] = useState([]);
  const [topics, setTopics] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [chosen, setChosen] = useState([]);       // card ids
  const [mine, setMine] = useState({});           // card id -> {family, drawn} the Admin picked, not yet sent
  const newest = useRef(0);
  const open = useRef(tab);                     // the tab that is open now, for a reload after a decision
  const working = useRef(false);
  open.current = tab;

  async function load(which = open.current) {
    const turn = ++newest.current;               // only the newest answer counts
    try {
      const answer = await api(token, `/review?tab=${which}`);
      if (!answer || !Array.isArray(answer.pictures) || !answer.tabs) throw new Error('The server sent a list that cannot be read.');
      if (turn !== newest.current) return true;
      if (answer.tab !== which) throw new Error('The server sent a list for another tab.');
      setFound({ ...answer, pictures: answer.pictures.filter(row => row && typeof row === 'object' && typeof row.card_id === 'string')
        .map(row => ({ ...row, title: String(row.title ?? ''), words: Array.isArray(row.words) ? row.words : [], also: Array.isArray(row.also) ? row.also : [] })) }); setError('');
      const ids = new Set(answer.pictures.map(row => row && row.card_id));
      setChosen(before => before.filter(id => ids.has(id)));
      setMine(before => Object.fromEntries(Object.entries(before).filter(([id]) => ids.has(id))));
      return true;
    } catch (failure) { if (turn === newest.current) setError(say(failure)); return false; }
  }
  useEffect(() => { setFound(null); setChosen([]); load(tab); }, [token, tab]);
  useEffect(() => {
    api(token, '/people').then(answer => setPeople(Array.isArray(answer.people) ? answer.people : [])).catch(() => {});
    api(token, '/topics').then(answer => setTopics(Array.isArray(answer.topics) ? answer.topics : [])).catch(() => {});
  }, [token]);

  const colourOf = {};
  topics.forEach(topic => topic.tags.forEach(item => { colourOf[item.name] = topic.colour; }));
  const name = id => (people.find(person => person.id === id) || {}).name;
  const head = html`<div class="ad-h"><h1>Art review</h1></div>`;
  const counts = found ? found.tabs : {};
  const tabs = html`<div class="range" role="tablist" aria-label="Review">${TABS.map(([key, label]) => html`<button type="button" role="tab" key=${key}
    aria-selected=${tab === key} aria-pressed=${tab === key} onClick=${() => setTab(key)}>${label}${counts[key] !== undefined ? ` · ${counts[key]}` : ''}</button>`)}</div>`;
  const problem = error && html`<p class="error" role="alert">${error}${found === null && html` <button class="btn sm" onClick=${() => load()}>Try again</button>`}</p>`;
  if (found === null || found.tab !== tab) return html`<div class="wb"><div class="ad-main">${head}${tabs}${problem}${!error && html`<p class="muted">Loading</p>`}</div></div>`;

  const cards = found.pictures;
  const pick = (id, patch) => setMine(before => ({ ...before, [id]: { ...before[id], ...patch } }));
  const toggle = id => setChosen(before => before.includes(id) ? before.filter(item => item !== id) : [...before, id]);

  async function decide(ids, decision, extra = {}) {
    setBusy(true); setError('');
    try {
      await api(token, '/review/decisions', { method: 'POST', body: { ids, decision, ...extra } });
      setMine(before => Object.fromEntries(Object.entries(before).filter(([id]) => !ids.includes(id))));
      if (!(await load())) setError('Done, but the list could not be reloaded. Reload the page.');
    } catch (failure) { const sentence = say(failure); if (failure.status === undefined) await load(); setError(sentence); }
    setBusy(false);
  }
  const guard = async work => { if (working.current) return; working.current = true; try { await work(); } finally { working.current = false; } };
  const keep = card => {
    const own = mine[card.card_id] || {};
    const extra = {};
    if (own.family) extra.family = own.family;
    if (own.drawn) extra.drawn_by = Number(own.drawn);
    return guard(() => decide([card.card_id], 'keep', extra));
  };
  async function keepChosen() {
    // The pictures with their own choices go one by one; the others in one call.
    const plain = chosen.filter(id => !(mine[id] && (mine[id].family || mine[id].drawn)));
    setBusy(true); setError('');
    try {
      if (plain.length) await api(token, '/review/decisions', { method: 'POST', body: { ids: plain, decision: 'keep' } });
      for (const id of chosen.filter(id => !plain.includes(id))) {
        const own = mine[id]; const body = { ids: [id], decision: 'keep' };
        if (own.family) body.family = own.family;
        if (own.drawn) body.drawn_by = Number(own.drawn);
        await api(token, '/review/decisions', { method: 'POST', body });
      }
      setMine(before => Object.fromEntries(Object.entries(before).filter(([id]) => !chosen.includes(id))));
      if (!(await load())) setError('Done, but the list could not be reloaded. Reload the page.');
    } catch (failure) { const sentence = say(failure); await load(); setError(sentence); }  // some were kept: show the list as it is now, with the reason
    setBusy(false);
  }

  if (cards.length === 0) {
    return html`<div class="wb"><div class="ad-main">${head}${tabs}${problem}<div class="panel empty" style="margin-top:var(--tw-s-4)">
      ${tab === 'needs' ? html`<h2 class="first">Nothing needs you</h2><p class="muted">Every new picture was tagged with enough confidence. Pictures you refused stay under Refused and can be brought back.</p>
        <div class="row" style="margin-top:var(--tw-s-3)"><a class="btn" href="#/art/vault">Open the vault</a></div>`
      : html`<h2 class="first">${tab === 'done' ? 'Nothing kept yet' : 'Nothing refused'}</h2><p class="muted">${tab === 'done' ? 'Pictures you keep from Needs you appear here.' : 'Pictures you refuse stay here and can be brought back.'}</p>`}</div></div></div>`;
  }

  const all = chosen.length === cards.length;
  return html`<div class="wb"><div class="ad-main">${head}${tabs}${problem}
    ${canEdit && tab === 'needs' && html`<div class="bulk" style="margin-top:var(--tw-s-4)">
      <label class="chk"><input type="checkbox" checked=${all} onChange=${() => setChosen(all ? [] : cards.map(card => card.card_id))} /> Select all · ${cards.length}</label>
      <span class="muted">${chosen.length} selected</span>
      <button class="btn sm" disabled=${busy || !chosen.length} onClick=${() => guard(keepChosen)}>Keep selected</button>
      <button class="btn sm" disabled=${busy || !chosen.length} onClick=${() => guard(() => decide(chosen, 'refuse'))}>Refuse selected</button></div>`}
    <div class="cards" style="margin-top:var(--tw-s-4)">${cards.map(card => {
      const own = mine[card.card_id] || {};
      const drawn = own.drawn !== undefined ? own.drawn : (card.drawn_by && name(card.drawn_by) ? String(card.drawn_by) : '');
      const question = card.kind === 'drawing' && !card.drawn_by ? 'Which person drew it?' : card.family === 'ask' ? 'Family friendly: Check first' : '';
      return html`<article class=${'card' + (card.kind ? ' k-' + card.kind : '')} key=${card.card_id} aria-label=${(KIND[card.kind] || 'Picture') + ': ' + card.title}>
        ${canEdit && tab === 'needs' && html`<label class="chk"><input type="checkbox" aria-label=${'Select ' + card.title} checked=${chosen.includes(card.card_id)} onChange=${() => toggle(card.card_id)} /> Select</label>`}
        <div class="mount"><${Thumb} token=${token} id=${card.card_id} alt=${card.title} fallback=${html`<span class="muted"></span>`} /></div>
        <h3><a href=${`#/art/vault/${encodeURIComponent(card.card_id)}`}>${card.title}</a></h3>
        <p><span class=${'chip' + (card.kind ? ' k-' + card.kind : '')}>${KIND[card.kind] || 'No kind'}</span></p>
        ${tab === 'needs' && question && html`<p><b>${question}</b></p>`}
        ${tab === 'needs' && card.family === 'ask' && html`<div class="range" role="group" aria-label="Family friendly">${FAMILY.map(([key, label]) => html`<button type="button" key=${key}
          disabled=${!canEdit} aria-pressed=${own.family ? own.family === key : key === 'ask'} onClick=${() => pick(card.card_id, { family: key })}>${label}</button>`)}</div>`}
        ${tab === 'needs' && card.kind === 'drawing' && html`<label class="f" for=${'dr-' + card.card_id}>Drawn by</label>
          <select id=${'dr-' + card.card_id} value=${drawn} disabled=${!canEdit} onChange=${event => pick(card.card_id, { drawn: event.target.value })}>
            <option value="">Choose a person</option>${people.map(person => html`<option key=${person.id} value=${String(person.id)}>${person.name}</option>`)}</select>`}
        ${tab !== 'needs' && card.drawn_by && html`<p class="muted">Drawn by ${name(card.drawn_by) || 'nobody known'}</p>`}
        <${TagChips} card=${card} shade=${shade} colourOf=${colourOf} />
        <div class="row">${canEdit && tab === 'needs' && html`<button class="btn sm" disabled=${busy} onClick=${() => keep(card)}>Keep</button>`}
          ${canEdit && tab !== 'refused' && html`<button class="btn sm" disabled=${busy} onClick=${() => guard(() => decide([card.card_id], 'refuse'))}>Refuse</button>`}
          ${canEdit && tab === 'refused' && html`<button class="btn sm" disabled=${busy} onClick=${() => guard(() => decide([card.card_id], 'bring_back'))}>Bring back</button>`}
          <a class="btn sm" href=${`#/art/vault/${encodeURIComponent(card.card_id)}`}>Change tags</a></div></article>`;
    })}</div>
    <p class="muted" style="margin-top:var(--tw-s-3)">Keep sets Family friendly to Yes unless you chose otherwise. Refused pictures stay under Refused and can be brought back.</p></div></div>`;
}
