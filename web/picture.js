import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { useThumb } from './thumb.js';
import { ShowCard } from './show-card.js';
import { PicturePin } from './picture-pin.js';

// Picture (AD03, frame 15; the delete question is frame 80): one vault picture's card, its framing with a live preview
// in the shape of the display, and what the wall did with it. An Admin edits; Family reads. The preview is worked out
// here from the same numbers the server uses (wandbild/framing.py): nothing is sent until Save, and the original file is
// never changed. The small picture it uses is the vault's thumbnail (GET /pictures/{id}/thumb).
const KINDS = [['artwork', 'Artwork'], ['poster', 'Poster'], ['photo', 'Photo'], ['drawing', 'Drawing']];
const FAMILY = [['ok', 'Yes'], ['ask', 'Check first'], ['no', 'No']];
const SWATCHES = [['White', '#FFFFFF'], ['Cream', '#F4EFE6'], ['Stone', '#CEC8BC'], ['Black', '#1C1B19', 'dk']];
const HEX = /^#[0-9a-fA-F]{6}$/;
const SCREEN_W = 1920;
const SCREEN_H = 1080;
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const PLUS = html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M12 5v14M5 12h14" /></svg>`;
const CROSS = html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M6 6l12 12M18 6L6 18" /></svg>`;
const CHECK = html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>`;
const shade = colour => 'tg-' + (/^tag-[1-8]$/.test(colour) ? colour.slice(4) : '8');
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const clamp = (value, low, high) => Math.min(Math.max(value, low), high);
const num = (value, fallback) => typeof value === 'number' && Number.isFinite(value) ? value : fallback;

// "Mon 7." for a day like 2026-12-07.
export function dayName(iso) {
  const found = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ''));
  if (!found) return '';
  const date = new Date(Number(found[1]), Number(found[2]) - 1, Number(found[3]));
  return Number.isNaN(date.getTime()) ? '' : `${WEEKDAYS[date.getDay()]} ${date.getDate()}.`;
}

// Where the picture sits in the preview, as the server composes it (framing.window, framing.cover): shares of the
// picture cut away by zoom around the focal point, then fill covers the area, fit puts the whole window in it. The
// screen is 1920 x 1080; the mat is `mat` of its height, round to a pixel. Every number is a percent of the screen
// (`area`) or of the area (`img`). `w` and `h` are the picture's size.
export function layout({ w, h, mode, zoom, focus, mat }) {
  const matPx = Math.round(mat * SCREEN_H);
  const areaW = SCREEN_W - 2 * matPx;
  const areaH = SCREEN_H - 2 * matPx;
  const share = 1 / zoom;
  const left = clamp(focus[0] - share / 2, 0, 1 - share);
  const top = clamp(focus[1] - share / 2, 0, 1 - share);
  const right = 1 - share - left;
  const bottom = 1 - share - top;
  const winW = w * (1 - left - right);
  const winH = h * (1 - top - bottom);
  let boxW = areaW;
  let boxH = areaH;
  let scale;
  let offX;
  let offY;
  if (mode === 'fill') {
    scale = Math.max(areaW / winW, areaH / winH);
    const fx = clamp((focus[0] - left) / (1 - left - right), 0, 1);
    const fy = clamp((focus[1] - top) / (1 - top - bottom), 0, 1);
    offX = -(left * w * scale + (winW * scale - areaW) * fx);
    offY = -(top * h * scale + (winH * scale - areaH) * fy);
  } else {
    scale = Math.min(areaW / winW, areaH / winH);
    boxW = winW * scale;
    boxH = winH * scale;
    offX = -left * w * scale;
    offY = -top * h * scale;
  }
  const pct = (value, of) => `${(value / of * 100).toFixed(2)}%`;
  return {
    area: { left: pct(matPx + (areaW - boxW) / 2, SCREEN_W), top: pct(matPx + (areaH - boxH) / 2, SCREEN_H), width: pct(boxW, SCREEN_W), height: pct(boxH, SCREEN_H) },
    img: { width: pct(w * scale, boxW), height: pct(h * scale, boxH), left: pct(offX, boxW), top: pct(offY, boxH) },
  };
}

// The mean colour along the edge of a picture: what "From the picture" offers as a mat.
function edgeColour(image) {
  try {
    const side = 64;
    const canvas = document.createElement('canvas');
    canvas.width = side; canvas.height = side;
    const context = canvas.getContext('2d', { willReadFrequently: true });
    context.drawImage(image, 0, 0, side, side);
    const { data } = context.getImageData(0, 0, side, side);
    const sum = [0, 0, 0];
    let count = 0;
    for (let y = 0; y < side; y += 1) {
      for (let x = 0; x < side; x += 1) {
        if (x > 1 && y > 1 && x < side - 2 && y < side - 2) continue;
        for (let c = 0; c < 3; c += 1) sum[c] += data[(y * side + x) * 4 + c];
        count += 1;
      }
    }
    return '#' + sum.map(total => Math.round(total / count).toString(16).padStart(2, '0')).join('').toUpperCase();
  } catch (_) { return null; }
}

// A dark colour takes the light label (the design's `dk`).
const isDark = hex => HEX.test(hex) && (0.299 * parseInt(hex.slice(1, 3), 16) + 0.587 * parseInt(hex.slice(3, 5), 16) + 0.114 * parseInt(hex.slice(5, 7), 16)) < 110;

// A card without `framing` hangs in the house mat on the TV (34 px of 1080, compose.py MAT): the form starts there, so a mat of 0 is a change that gets saved (#431).
const HOUSE_MAT = 0.03;

const startFraming = card => {
  const stored = card.framing;
  return {
    mode: stored ? stored.mode : 'fit', zoom: stored ? stored.zoom : 1, mat: stored ? stored.mat : HOUSE_MAT,
    colour: stored ? stored.mat_colour : '', focus: [num(card.focus && card.focus[0], 0.5), num(card.focus && card.focus[1], 0.5)],
  };
};

const SITES = { commons: 'Wikimedia Commons' };
const siteName = site => (Object.hasOwn(SITES, site) ? SITES[site] : String(site || ''));
const safe = url => typeof url === 'string' && /^https:\/\//.test(url) ? url : null;
const outside = (text, url) => safe(url) ? html`<a class="link" href=${safe(url)} target="_blank" rel="noopener noreferrer">${text}</a>` : text;
const fromArtSource = card => !!card.source && typeof card.source === 'object';  // #301: its source is provenance, not a text field

const startDraft = card => ({
  title: card.title || '', artist: card.artist || '', year: card.year || '', technique: card.technique || '', source: fromArtSource(card) ? '' : card.source || '',
  kind: card.kind || '', family: card.family || 'ok', utility: !!card.utility, words: [...(card.words || [])], also: [...(card.also || [])],
  framing: startFraming(card), framingTouched: false,
});

// The fields that differ from the card, as the PUT body.
export function changes(card, draft) {
  const body = {};
  for (const name of ['title', 'artist', 'year', 'technique', 'source']) if (!(name === 'source' && fromArtSource(card)) && draft[name] !== (card[name] || '')) body[name] = draft[name];
  if (draft.kind !== (card.kind || '')) body.kind = draft.kind || null;
  if (draft.family !== card.family) body.family = draft.family;
  if (draft.utility !== !!card.utility) body.utility = draft.utility;
  if (draft.words.join('\n') !== (card.words || []).join('\n')) body.words = draft.words;
  if (draft.also.join('\n') !== (card.also || []).join('\n')) body.also = draft.also;
  const now = draft.framing;
  const was = startFraming(card);
  if (now.focus[0] !== was.focus[0] || now.focus[1] !== was.focus[1]) body.focus = now.focus;
  if (draft.framingTouched && HEX.test(now.colour)) {
    const same = card.framing && card.framing.mode === now.mode && card.framing.zoom === now.zoom && card.framing.mat === now.mat && card.framing.mat_colour.toLowerCase() === now.colour.toLowerCase();
    if (!same) body.framing = { mode: now.mode, zoom: now.zoom, mat: now.mat, mat_colour: now.colour.toLowerCase() };
  }
  return body;
}

const sizeWords = card => {
  const w = num(card.w, 0);
  const h = num(card.h, 0);
  if (!w || !h) return '';
  return `${w === h ? 'Square' : w > h ? 'Landscape' : 'Portrait'}, ${w} × ${h}`;
};

function Slider({ id, label, value, min, max, unit = ' %', disabled, onInput }) {
  return html`<div class="sld"><label class="f" for=${id}>${label}</label><output for=${id}>${value}${unit}</output>
    <input type="range" id=${id} min=${min} max=${max} value=${value} disabled=${disabled} style=${`--at:${(value - min) / (max - min)}`}
      onInput=${event => onInput(Number(event.target.value))} /></div>`;
}

export function Picture({ token, id, canEdit }) {
  const [card, setCard] = useState(null);
  const [topics, setTopics] = useState([]);
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState('');
  const [gone, setGone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(null);   // which group a tag is being added to: 'words' (main) or 'also' (other)
  const [pressed, setPressed] = useState(null);  // the tag whose Move button is open
  const [asking, setAsking] = useState(false);
  const [hexText, setHexText] = useState(null);
  const [fromPicture, setFromPicture] = useState('');
  const [loadTry, setLoadTry] = useState(0);
  const image = useRef(null);
  const current = useRef(id);
  const deleteButton = useRef(null);
  const dialog = useRef(null);
  current.current = id;
  const thumb = useThumb(token, id);

  useEffect(() => {
    let live = true;
    setCard(null); setDraft(null); setError(''); setGone(false); setAsking(false); setAdding(null); setPressed(null); setFromPicture(''); setHexText(null);
    Promise.all([api(token, `/pictures/${encodeURIComponent(id)}`), api(token, '/topics')]).then(([found, grouped]) => {
      if (!live) return;
      if (!found || typeof found.picture !== 'object' || !Array.isArray(grouped.topics)) throw new Error('The server sent a picture that cannot be read.');
      setCard(found.picture); setDraft(startDraft(found.picture)); setTopics(grouped.topics);
    }).catch(failure => { if (!live) return; if (failure.status === 404) setGone(true); else setError(say(failure)); });
    return () => { live = false; };
  }, [token, id, loadTry]);

  useEffect(() => { if (asking && dialog.current) dialog.current.focus(); }, [asking]);

  const back = html`<a class="btn sm" href=${`#/art/vault`}>Back to the vault</a>`;
  const head = title => html`<div class="ad-h"><h1>${title}</h1>${back}</div>`;
  if (gone) return html`<div class="wb"><div class="ad-main">${head('Picture')}<p class="note">This picture is no longer in the vault.</p></div></div>`;
  if (!card || !draft) {
    return html`<div class="wb"><div class="ad-main">${head('Picture')}${error ? html`<p class="error" role="alert">${error} <button class="btn sm" onClick=${() => setLoadTry(n => n + 1)}>Try again</button></p>` : html`<p class="muted">Loading</p>`}</div></div>`;
  }

  const colourOf = {};
  topics.forEach(topic => topic.tags.forEach(item => { colourOf[item.name] = topic.colour; }));
  const allTags = topics.flatMap(topic => topic.tags.map(item => item.name));
  const set = patch => setDraft(before => ({ ...before, ...patch }));
  const aim = focus => setDraft(before => ({ ...before, framing: { ...before.framing, focus } }));  // the card's focal point is not a framing
  const frame = patch => setDraft(before => ({ ...before, framingTouched: true, framing: { ...before.framing, ...patch } }));
  const f = draft.framing;
  const colour = HEX.test(f.colour) ? f.colour : (fromPicture || '#F4EFE6');
  const edit = changes(card, { ...draft, framing: { ...f, colour } });
  const dirty = Object.keys(edit).length > 0;
  const place = layout({ w: num(card.w, 4), h: num(card.h, 3), mode: f.mode, zoom: f.zoom, focus: f.focus, mat: f.mat });
  const title = card.title || 'Picture';
  const fileSentence = card.file_shared ? '' : card.origin === 'app' ? ' Its picture file is deleted too.' : ' Its picture file stays in the folder.';

  async function save() {
    setBusy(true); setError('');
    try {
      const answer = await api(token, `/pictures/${encodeURIComponent(id)}`, { method: 'PUT', body: edit });
      if (current.current !== id) return;  // the page moved to another picture meanwhile
      const next = { ...answer.picture, shown: card.shown, file_shared: card.file_shared };  // the answer is the card whole: a cleared kind stays cleared
      setCard(next); setDraft(startDraft(next)); setHexText(null);
    } catch (failure) { setError(say(failure)); }
    setBusy(false);
  }
  // The question is asked with the file's state as it is now: the delete decides again on the server.
  async function ask() {
    setError('');
    try {
      const found = await api(token, `/pictures/${encodeURIComponent(id)}`);
      if (current.current === id && found.picture) setCard(before => ({ ...before, file_shared: found.picture.file_shared, origin: found.picture.origin }));
    } catch (failure) { if (failure.status === 404) { setGone(true); return; } }
    setAsking(true);
  }
  const keep = () => { setAsking(false); setTimeout(() => deleteButton.current && deleteButton.current.focus(), 0); };
  async function remove() {
    setBusy(true); setError('');
    try {
      await api(token, `/pictures/${encodeURIComponent(id)}`, { method: 'DELETE' });
      location.hash = '#/art/vault';
    } catch (failure) { setError(say(failure)); setBusy(false); }
  }
  const addTag = name => {
    if (name && !draft.words.includes(name) && !draft.also.includes(name))
      set(adding === 'also' ? { also: [...draft.also, name] } : { words: [...draft.words, name] });
    setAdding(null);
  };
  const uniq = list => [...new Set(list)];
  const mains = uniq(draft.words), others = uniq(draft.also).filter(name => !mains.includes(name));  // a tag in both lists shows once, as main
  const shown = { words: mains, also: others };
  const lastMain = (group, name) => group === 'words' && mains.length === 1 && mains[0] === name;  // a picture needs one main tag
  const dropTag = (group, name) => { if (!lastMain(group, name)) set({ words: draft.words.filter(item => item !== name), also: draft.also.filter(item => item !== name) }); setPressed(null); };
  const moveTag = (group, name) => {
    if (group === 'words') { if (!lastMain(group, name)) set({ words: draft.words.filter(item => item !== name), also: uniq([...draft.also, name]) }); }
    else set({ also: draft.also.filter(item => item !== name), words: uniq([...draft.words, name]) });
    setPressed(null);
  };
  const choices = allTags.filter(name => !draft.words.includes(name) && !draft.also.includes(name));
  const field = (name, label, inputId) => html`<label class="f" for=${inputId}>${label}</label>
    <input type="text" id=${inputId} value=${draft[name]} disabled=${!canEdit} onInput=${event => set({ [name]: event.target.value })} />`;
  const range = (label, list, current, choose) => html`<label class="f">${label}</label><div class="range" role="group" aria-label=${label}>
    ${list.map(([value, text]) => html`<button type="button" key=${value} aria-pressed=${current === value} disabled=${!canEdit} onClick=${() => choose(value)}>${text}</button>`)}</div>`;

  return html`<div class="wb"><div class="ad-main">
    ${head(title)}
    ${error && html`<p class="error" role="alert">${error}</p>`}
    <div class="two" style="align-items:start">
      <div>
        <section class="frm" aria-label="Framing">
          <h2 class="first">Framing</h2>
          <div class="frm-view"><div class="tv"><div class="frm-scr" style=${`--m:${colour}`} data-testid="preview">
            ${thumb && html`<div style=${place.area}><img ref=${image} src=${thumb} alt=${title + ', as the TV shows it'} style=${place.img}
              onLoad=${event => setFromPicture(before => before || edgeColour(event.target) || '')} /></div>`}
          </div></div></div>
          <p class="muted">Live preview in the shape of the display. The original file is never changed.</p>
          ${range('Picture', [['fit', 'Fit: whole picture'], ['fill', 'Fill: crop to the screen']], f.mode, mode => frame({ mode }))}
          <${Slider} id="fz" label="Zoom" value=${Math.round(f.zoom * 100)} min=${100} max=${150} disabled=${!canEdit} onInput=${value => frame({ zoom: value / 100 })} />
          <div class="two">
            <${Slider} id="fx" label="Focal point, left to right" value=${Math.round(f.focus[0] * 100)} min=${0} max=${100} disabled=${!canEdit} onInput=${value => aim([value / 100, f.focus[1]])} />
            <${Slider} id="fy" label="Focal point, top to bottom" value=${Math.round(f.focus[1] * 100)} min=${0} max=${100} disabled=${!canEdit} onInput=${value => aim([f.focus[0], value / 100])} />
          </div>
          <${Slider} id="fm" label="Mat width" value=${Math.round(f.mat * 100)} min=${0} max=${10} disabled=${!canEdit} onInput=${value => frame({ mat: value / 100 })} />
          <label class="f" for="fc">Mat colour</label>
          <div class="pal mats" role="group" aria-label="Mat colour">
            ${[fromPicture && ['From the picture', fromPicture], ...SWATCHES].filter(Boolean).map(([name, value, dark]) => html`<button type="button" key=${name} class=${'c' + (dark || isDark(value) ? ' dk' : '')} style=${`--c:${value}`}
              aria-pressed=${colour.toLowerCase() === value.toLowerCase()} disabled=${!canEdit} onClick=${() => { setHexText(null); frame({ colour: value }); }}>${name}${colour.toLowerCase() === value.toLowerCase() && CHECK}</button>`)}
          </div>
          <div class="row tight" style="margin-top:var(--tw-s-2)">
            <input type="color" value=${colour.toLowerCase()} aria-label="Pick a mat colour" disabled=${!canEdit} onInput=${event => { setHexText(null); frame({ colour: event.target.value.toUpperCase() }); }} />
            <input type="text" id="fc" value=${hexText ?? colour} disabled=${!canEdit} aria-invalid=${hexText !== null && !HEX.test(hexText)}
              onInput=${event => { const text = event.target.value; setHexText(text); if (HEX.test(text)) frame({ colour: text.toUpperCase() }); }}
              onBlur=${() => setHexText(null)} />
          </div>
        </section>
        <h2>On the wall</h2>
        <p class="muted">${card.shown && card.shown.count > 0 ? `Shown on ${card.shown.count} ${card.shown.count === 1 ? 'day' : 'days'} · last ${dayName(card.shown.last)}` : 'Not shown yet.'}</p>
        <${PicturePin} key=${'pin' + id} token=${token} id=${id} canEdit=${canEdit} />
        ${canEdit && html`<${ShowCard} key=${id} token=${token} id=${id} unsaved=${dirty} />`}
        <h2>About the file</h2>
        <dl class="meta">
          ${sizeWords(card) && html`<dt>Size</dt><dd>${sizeWords(card)}</dd>`}
          <dt>Origin</dt><dd>${card.origin === 'app' ? 'Added in Wandbild' : 'From a folder'}</dd>
          ${card.edited_at && html`<dt>Edited</dt><dd>${card.edited_at.slice(0, 10)}</dd>`}
        </dl>
      </div>
      <section class="panel">
        <h2 class="first">Card</h2>
        ${range('Kind', KINDS, draft.kind, value => set({ kind: draft.kind === value ? '' : value }))}
        ${field('title', 'Title', 'ti')}
        ${field('artist', 'Artist', 'ar')}
        <div class="two yt"><div>${field('year', 'Year', 'yr')}</div><div>${field('technique', 'Technique', 'te')}</div></div>
        ${fromArtSource(card) ? html`<dl class="meta ro credit"><dt>Source</dt><dd>${outside(siteName(card.source.site), card.source.url)}</dd>
          ${card.licence && String(card.licence.name || '').trim() && html`<dt>Licence</dt><dd>${outside(String(card.licence.name), card.licence.url)}</dd>`}
          ${typeof card.credit === 'string' && card.credit.trim() && html`<dt>Credit</dt><dd>${card.credit.trim()}</dd>`}</dl>` : field('source', 'Source', 'so')}
        ${[['words', 'Main tags', 'Wandbild picks the picture for these tags. Press a tag to move it.', 'Move to other tags'],
          ['also', 'Other tags', 'You can see these in the picture, but Wandbild does not pick it for them.', 'Move to main tags']].map(([group, heading, hint, moveLabel]) => html`<h3 class="tgh" key=${group}>${heading}</h3><p class="muted">${hint}</p>
        <div class="chips" key=${group + '-chips'}>
          ${shown[group].map(name => html`<span class=${'tg ' + (group === 'also' ? 'oth ' : '') + shade(colourOf[name])} key=${name}>
            ${canEdit ? html`<button type="button" class="tgb" aria-expanded=${pressed === group + ':' + name} onClick=${() => setPressed(pressed === group + ':' + name ? null : group + ':' + name)}>${name}</button>
              <button type="button" class="icbtn" aria-label=${'Remove ' + name} disabled=${lastMain(group, name)} onClick=${() => dropTag(group, name)}>${CROSS}</button>` : name}</span>`)}
          ${canEdit && adding !== group && html`<button type="button" class="chip add" onClick=${() => { setAdding(group); setPressed(null); }}>${PLUS} Add a tag</button>`}
        </div>
        ${canEdit && pressed && pressed.startsWith(group + ':') && shown[group].includes(pressed.slice(group.length + 1)) && html`<div class="bulk inl"><b>${pressed.slice(group.length + 1)}</b>
          <button type="button" class="btn sm" disabled=${lastMain(group, pressed.slice(group.length + 1))} onClick=${() => moveTag(group, pressed.slice(group.length + 1))}>${moveLabel}</button>
          ${lastMain(group, pressed.slice(group.length + 1)) && html`<span class="muted" role="status">A picture needs at least one main tag.</span>`}</div>`}
        ${canEdit && adding === group && html`<div class="bulk inl"><label class="f" for="pt-add">Tag</label>
          <select id="pt-add" onChange=${event => addTag(event.target.value)}><option value="">Choose a tag</option>${choices.map(name => html`<option value=${name} key=${name}>${name}</option>`)}</select>
          <button type="button" class="btn sm" onClick=${() => setAdding(null)}>Cancel</button></div>`}`)}
        ${range('Family friendly', FAMILY, draft.family, value => set({ family: value }))}
        <label class="chk" style="margin-top:var(--tw-s-2)"><input type="checkbox" checked=${draft.utility} disabled=${!canEdit} onChange=${event => set({ utility: event.target.checked })} /> Screenshot or order template (never shown)</label>
        ${canEdit && !asking && html`<div class="foot">
          <button type="button" class="btn pri" disabled=${!dirty || busy} onClick=${save}>Save</button>
          <a class="btn" href=${`#/art/vault`}>Cancel</a>
          <button type="button" class="btn del" ref=${deleteButton} disabled=${busy} onClick=${ask}>Delete from the vault</button></div>`}
        ${canEdit && asking && html`<div class="note err" role="alertdialog" aria-label=${'Remove ' + title} tabindex="-1" ref=${dialog} onKeyDown=${event => { if (event.key === 'Escape') keep(); }} style="margin-top:var(--tw-s-6)">
          <p><b>Remove ${title}?</b></p>
          <p>It leaves the vault and is not shown on any display again. This cannot be undone.${fileSentence}</p>
          <div class="row" style="margin-top:var(--tw-s-2)">
            <button type="button" class="btn del" disabled=${busy} onClick=${remove}>Remove</button>
            <button type="button" class="btn" disabled=${busy} onClick=${keep}>Keep</button></div></div>`}
      </section>
    </div></div></div>`;
}
