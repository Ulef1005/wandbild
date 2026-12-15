import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { Mount } from './thumb.js';
import { WallMount, readSettings } from './wall-thumb.js';
import { VaultPreview } from './vault-preview.js';
import { TagChips } from './tag-chips.js';
import { RetagArea } from './retag.js';

// Vault (AD02, screen 14): the pictures with filters by kind, tag and family friendly, and, for an Admin, bulk edits.
// One list from the server; the filters and counts are worked out here. Each card shows its thumbnail (thumb.js).
const KINDS = [['artwork', 'Artwork'], ['poster', 'Poster'], ['photo', 'Photo'], ['drawing', 'Drawing']];
const KIND = Object.fromEntries(KINDS);
const FAMILY = [['ok', 'Yes'], ['ask', 'Check first'], ['no', 'No']];
const FAMILY_NAME = Object.fromEntries(FAMILY);
const PAGE = 24;
const PLUS = html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M12 5v14M5 12h14" /></svg>`;
const shade = colour => 'tg-' + (/^tag-[1-8]$/.test(colour) ? colour.slice(4) : '8');
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const PLAIN = { wall: 'white', frame_colour: 'mat', shadow_box: false, art_full: 'white-wall' };  // when no Art settings can be read: a white wall, no shadow
const PENCIL = html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M14.5 5.5l4 4L9 19H5v-4z"/></svg>`;
const CHEVRON = html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M9 6l6 6-6 6"/></svg>`;
const held = card => card.family === 'ask' ? 'Check first' : card.family === 'no' ? 'Not for the family' : '';
const has = (card, tag) => card.words.includes(tag) || card.also.includes(tag);

export function Vault({ token, canEdit }) {
  const [cards, setCards] = useState(null);
  const [topics, setTopics] = useState([]);
  const [settings, setSettings] = useState(null);  // the shared Art settings, or null when they cannot be read: the cards then show the plain picture
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [tag, setTag] = useState('');
  const [kind, setKind] = useState('');
  const [family, setFamily] = useState('');
  const [onlyFew, setOnlyFew] = useState(false);
  const [chosen, setChosen] = useState([]);       // card ids
  const [tool, setTool] = useState(null);         // add, remove, kind or family: the bulk form that is open
  const [value, setValue] = useState('');
  const [shown, setShown] = useState(PAGE);
  const [want, setWant] = useState(null);         // re-tag (#472): 'new' (the new tags) or 'selected' (the chosen pictures), the panel that is open
  const [open, setOpen] = useState(null);         // the card id whose preview panel is open (#425)
  const panel = useRef(null);
  const heading = useRef(null);
  const [jump, setJump] = useState(0);            // a tag tapped on a card: focus goes to the line with the number of pictures
  const countLine = useRef(null);
  useEffect(() => { if (jump && countLine.current) countLine.current.focus(); }, [jump]);
  useEffect(() => {  // a preview opens: the page scrolls to the panel and focus goes to its heading
    if (open && panel.current) { if (panel.current.scrollIntoView) panel.current.scrollIntoView({ block: 'nearest' }); if (heading.current) heading.current.focus(); }
  }, [open]);
  const back = useRef(null);  // the card whose Preview button gets focus when the panel closes
  useEffect(() => {
    if (open === null && back.current !== null) {
      const button = document.querySelector(`[data-preview="${CSS.escape(back.current)}"]`);
      back.current = null;
      if (button) button.focus();
    }
  }, [open]);
  const closePreview = () => { back.current = open; setOpen(null); };
  const [loadTry, setLoadTry] = useState(0);
  const newest = useRef(0);

  async function load() {
    const mine = ++newest.current;  // only the newest answer counts
    try {
      const [listed, grouped] = await Promise.all([api(token, '/pictures'), api(token, '/topics')]);
      if (!Array.isArray(listed.pictures) || !Array.isArray(grouped.topics)) throw new Error('The server sent a list that cannot be read.');
      if (mine === newest.current) {
        const rows = listed.pictures.filter(row => row && typeof row === 'object' && typeof row.card_id === 'string')
          .map(row => ({ ...row, title: String(row.title ?? ''), words: Array.isArray(row.words) ? row.words : [], also: Array.isArray(row.also) ? row.also : [] }));
        const ids = new Set(rows.map(row => row.card_id));
        setCards(rows); setTopics(grouped.topics); setError('');
        setChosen(before => before.filter(id => ids.has(id)));   // a picture that vanished is no longer selected
      }
      return true;
    } catch (failure) { if (mine === newest.current) setError(say(failure)); return false; }
  }
  useEffect(() => { load(); }, [token, loadTry]);
  // The settings never hold the list back: the cards show the plain picture until they arrive, and for good when they cannot be read.
  useEffect(() => { let live = true; api(token, '/art-settings').then(readSettings, () => null).then(found => { if (live) setSettings(found); }); return () => { live = false; }; }, [token, loadTry]);

  const colourOf = {};
  const topicOf = {};
  topics.forEach(topic => topic.tags.forEach(item => { colourOf[item.name] = topic.colour; topicOf[item.name] = topic.name; }));
  const head = (total, retag) => html`<div class="ad-h"><div class="row" style="align-items:baseline"><h1>Vault</h1>${total !== null && html`<small>${total} ${total === 1 ? 'picture' : 'pictures'}</small>`}</div>
    ${retag && html`<button type="button" class="btn sm" aria-expanded=${want === 'new'} onClick=${() => setWant(want === 'new' ? null : 'new')}>Re-tag for new tags</button>`}</div>`;
  const problem = error && html`<p class="error" role="alert">${error}${cards === null && html` <button class="btn sm" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>`}</p>`;
  if (cards === null) return html`<div class="wb"><div class="ad-main">${head(null)}${problem}${!error && html`<p class="muted">Loading</p>`}</div></div>`;
  if (cards.length === 0) {
    return html`<div class="wb"><div class="ad-main">${head(0)}${problem}<div class="panel empty"><h2 class="first">No pictures yet</h2>
      <p>The vault holds the pictures Wandbild can show. Import some to start.</p><a class="btn pri" href=${`#/art/import`}>Import pictures</a></div></div></div>`;
  }

  const count = (test) => cards.filter(test).length;
  const shownCards = cards.filter(card => (!tag || has(card, tag)) && (!kind || (card.kind || 'none') === kind) && (!family || card.family === family));
  const visible = shownCards.slice(0, shown);
  const filtered = tag || kind || family || onlyFew;
  const where = [kind && (KIND[kind] || 'No kind'), tag && (topicOf[tag] ? `${topicOf[tag]} › ${tag}` : tag), family && `Family friendly: ${FAMILY_NAME[family]}`].filter(Boolean).join(' · ');
  const clear = () => { setTag(''); setKind(''); setFamily(''); setOnlyFew(false); setShown(PAGE); };
  const pick = (setter, current, next) => { setter(current === next ? '' : next); setShown(PAGE); };
  const toggle = id => setChosen(before => before.includes(id) ? before.filter(item => item !== id) : [...before, id]);
  const openTool = name => { setTool(tool === name ? null : name); setValue(''); setError(''); };

  const selected = cards.filter(card => chosen.includes(card.card_id));
  const onSelected = [...new Set(selected.flatMap(card => card.words.concat(card.also)))].sort();
  const allTags = topics.flatMap(topic => topic.tags.map(item => item.name));

  async function apply(changes) {
    if (busy || !selected.length) return;
    setBusy(true);
    try {
      await api(token, '/pictures', { method: 'PATCH', body: { ids: selected.map(card => card.card_id), ...changes } });
      setTool(null); setValue(''); setError('');
      if (!(await load())) setError('Done, but the list could not be reloaded. Reload the page.');
    } catch (failure) { setError(say(failure)); }
    setBusy(false);
  }
  const options = {
    add: ['Add a main tag', 'Tag', allTags.map(name => [name, name]), v => ({ add_tags: [v] })],
    remove: ['Remove a tag', 'Tag', onSelected.map(name => [name, name]), v => ({ remove_tags: [v] })],
    kind: ['Change kind', 'Kind', [...KINDS, ['none', 'No kind']], v => ({ kind: v === 'none' ? null : v })],
    family: ['Family friendly', 'Family friendly', FAMILY.map(([key, name]) => [key, name]), v => ({ family: v })],
  };
  const form = tool && html`<form class="bulk inl" onSubmit=${event => { event.preventDefault(); if (value) apply(options[tool][3](value)); }}>
    <label class="f" for="vl-value">${options[tool][1]}</label><select id="vl-value" value=${value} onChange=${e => setValue(e.target.value)}>
      <option value="">Choose</option>${options[tool][2].map(([key, name]) => html`<option key=${key} value=${key}>${name}</option>`)}</select>
    <button class="btn sm pri" type="submit" disabled=${busy || !value || !selected.length}>Apply to ${selected.length}</button><button class="btn sm" type="button" onClick=${() => setTool(null)}>Cancel</button></form>`;

  const main = item => typeof item.main === 'number' ? item.main : item.pictures;  // a rule picks only by main tags (#365)
  const few = item => main(item) < 5;  // not the server's `few`, which counts both kinds
  const topicBlock = topic => {
    if (topic.name === 'Family friendly') return null;  // the fixed block below owns that name
    const items = topic.tags.filter(item => !onlyFew || few(item) || item.name === tag);
    if (!items.length) return null;
    return html`<div class="topic" key=${topic.id}><h3>${topic.name}</h3><div class="chips">${items.map(item => html`<button type="button" key=${item.id}
      class=${'chip tg ' + shade(topic.colour) + (few(item) ? ' few' : '')} aria-pressed=${tag === item.name} onClick=${() => pick(setTag, tag, item.name)}><span>${item.name} · ${item.pictures}${few(item) && html` · <em>Few</em>${main(item) < item.pictures ? `: ${main(item)} main` : ''}`}</span></button>`)}</div></div>`;
  };
  const withKind = [...KINDS, ['none', 'No kind']].filter(([key]) => key !== 'none' || kind === 'none' || count(card => !card.kind) > 0);

  return html`<div class="wb"><div class="ad-main">${head(cards.length, canEdit)}${problem}
    <div class="vault"><aside><h2 class="first">Kind</h2>
      <div class="kindkey">${withKind.map(([key, name]) => html`<button type="button" key=${key} class=${'chip k-' + key} aria-pressed=${kind === key}
        onClick=${() => pick(setKind, kind, key)}>${name} · ${count(card => (card.kind || 'none') === key)}</button>`)}</div>
      <p class="muted" style="margin-top:var(--tw-s-1)">Photo: family photos from Immich. Drawing: the children's drawings.</p>
      <h2>Filter by tag</h2><p class="muted">The number is how many pictures have the tag. <b>Few</b> marks a tag that is a main tag on fewer than 5 pictures: rules that use it soon repeat a picture.</p>
      ${topics.map(topicBlock)}
      <div class="topic"><h3>Family friendly</h3><div class="chips">${FAMILY.map(([key, name]) => html`<button type="button" key=${key} class="chip tg tg-8" aria-pressed=${family === key}
        onClick=${() => pick(setFamily, family, key)}>${name} · ${count(card => card.family === key)}</button>`)}</div></div>
      <label class="chk"><input type="checkbox" checked=${onlyFew} onChange=${e => setOnlyFew(e.target.checked)} /> Only Few tags</label></aside>
      <section><div class="ad-h" style="margin-bottom:0"><h2 class="first" ref=${countLine} tabindex="-1">${shownCards.length} ${shownCards.length === 1 ? 'picture' : 'pictures'}${where && ' · ' + where}</h2>
          ${filtered && html`<button class="btn sm" onClick=${clear}>Clear filters</button>`}</div>
        ${canEdit && html`<div class="bulk"><span class="muted">${chosen.length} selected</span>
          ${Object.entries(options).map(([name, [label]]) => html`<button class="btn sm" key=${name} disabled=${busy || !chosen.length} aria-expanded=${tool === name} onClick=${() => openTool(name)}>${name === 'add' && PLUS}${label}</button>`)}
          <button class="btn sm" disabled=${busy || !chosen.length} aria-expanded=${want === 'selected'} onClick=${() => setWant(want === 'selected' ? null : 'selected')}>Re-tag</button>
          ${chosen.length > 0 && html`<button class="btn sm" onClick=${() => { setChosen([]); setTool(null); }}>Clear selection</button>`}</div>${form}`}
        ${shownCards.length === 0 && html`<div class="panel empty"><h3 class="first">No picture matches</h3><p>Try fewer filters.</p><button class="btn sm" onClick=${clear}>Clear filters</button></div>`}
        <p class="muted" style="margin-bottom:var(--tw-s-2)">${settings && 'Each picture shows as on the wall, with the shared Art settings. '}Filled tags are main tags: Wandbild picks the picture for them. Outlined tags are other tags: you can see them in the picture.</p>
        ${canEdit && html`<${RetagArea} token=${token} want=${want} onClose=${() => setWant(null)} chosen=${chosen} cards=${cards} topics=${topics} onChanged=${load} />`}
        ${open && shownCards.some(card => card.card_id === open) && html`<div ref=${panel}><${VaultPreview} key=${open} token=${token} fallback=${held(shownCards.find(card => card.card_id === open))} card=${shownCards.find(card => card.card_id === open)} canEdit=${canEdit} house=${settings || PLAIN} heading=${heading} onClose=${closePreview} /></div>`}
        <div class="cards">${visible.map(card => html`<article class=${'card' + (card.kind ? ' k-' + card.kind : '') + (open === card.card_id ? ' on' : '')} key=${card.card_id} aria-label=${(KIND[card.kind] || 'Picture') + ': ' + card.title}>
          ${canEdit && html`<label class="chk"><input type="checkbox" aria-label=${'Select ' + card.title} checked=${chosen.includes(card.card_id)} onChange=${() => toggle(card.card_id)} /> Select</label>`}
          <a class="mountlink" style="display:block" href=${`#/art/vault/${encodeURIComponent(card.card_id)}`} tabindex="-1" aria-hidden=${settings ? null : 'true'}>${settings
            ? html`<${WallMount} token=${token} card=${card} settings=${settings} fallback=${held(card)} />`
            : html`<${Mount} token=${token} id=${card.card_id} alt=${card.title} fallback=${html`<span class="muted">${held(card)}</span>`} />`}</a>
          <h3><a href=${`#/art/vault/${encodeURIComponent(card.card_id)}`}>${card.title}</a></h3>
          <${TagChips} card=${card} shade=${shade} colourOf=${colourOf} active=${tag} onPick=${name => { pick(setTag, tag, name); setJump(n => n + 1); }} />
          ${html`<div class="row tight">${canEdit && html`<a class="btn sm" href=${`#/art/vault/${encodeURIComponent(card.card_id)}`}>${PENCIL}Edit</a>`}
            <button type="button" class="btn sm" data-preview=${card.card_id} aria-expanded=${open === card.card_id ? 'true' : 'false'} onClick=${() => setOpen(open === card.card_id ? null : card.card_id)}>${CHEVRON}Preview</button></div>`}</article>`)}</div>
        ${shownCards.length > shown && html`<button class="btn" style="margin-top:var(--tw-s-4)" onClick=${() => setShown(n => n + PAGE)}>Show more</button>`}
      </section></div></div></div>`;
}
