import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';

// Art settings (#23 slice 4, frame 64, AD51): how a picture hangs on the TV. One screen holds the wall, the frame, the
// frame colour, the shadow box, the Art 100 percent choice and the museum label per kind, with a miniature that follows
// the choices. An Admin changes and saves them; Family reads. The server checks every change and says why it refuses.
// The wall textures, the Wood frame and the three Carved frames (#24).
const WALLS = [['white', 'White'], ['warm-grey', 'Warm grey'], ['slot', 'Slot colour']];
const TEXTURES = [['plaster', 'Plaster', 'wt-plaster'], ['brick', 'Brick', 'wt-brick'], ['wood-panel', 'Wood panel', 'wt-panel']];
const LOOK = { wood: ['wood-frame.jpg', '128'], 'carved-walnut': ['carved-walnut.png', '118 120 119 120'], 'carved-black': ['carved-black.png', '113'], 'carved-gilt': ['carved-gilt.png', '137 141 137 140'] };  // the moulding files and their nine-slice insets, as compose draws them
const CARVED = [['carved-walnut', 'Walnut'], ['carved-black', 'Black lacquer'], ['carved-gilt', 'Gilded']];  // frame 149: the choice under Carved
const KINDS = [['artworks', 'Artworks'], ['drawings', 'Drawings'], ['photos', 'Photos'], ['posters', 'Posters']];
const PREVIEW = [['artworks', 'Artwork'], ['drawings', 'Drawing'], ['posters', 'Poster']];
const WALL_PAINT = { white: '#FFFFFF', 'warm-grey': '#E4E0DA', slot: 'var(--wb-day)' };  // the walls of design/components/components.css
const MAT = '#E8E2D4';  // the miniature's mat colour, as drawn in frame 64
// A display the address named is gone or unreadable: the address becomes the shared view too (replaced, no new history entry), so a reload or a bookmark does not meet the dead id again.
const sharedAddress = path => { try { if (location.hash.startsWith(path + '/')) { history.replaceState(null, '', path); window.dispatchEvent(new HashChangeEvent('hashchange')); } } catch (_) { /* the screen already shows the shared view */ } };
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const whole = found => ({ ...found, label: { ...found.label } });

export function ArtSettings({ token, canEdit, first = '' }) {
  const [displays, setDisplays] = useState(null);
  const [own, setOwn] = useState({});            // display id -> whether it has its own settings
  const [target, setTarget] = useState(first);   // '' is the house's settings, else a display id; `first` is the display the Display page's button named
  const [saved, setSaved] = useState(null);      // the settings the server holds for the target
  const [draft, setDraft] = useState(null);      // what the page shows and Save sends
  const [kind, setKind] = useState('artworks');  // the miniature's kind of picture
  const [loaded, setLoaded] = useState(null);    // the target the draft belongs to: edits wait until it is the one shown
  const [lost, setLost] = useState(false);        // the last load failed
  const [colour, setColour] = useState('#8b5a2b');
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ask, setAsk] = useState(false);          // the question before a display goes back to the shared settings
  const [loadTry, setLoadTry] = useState(0);
  const newest = useRef(0);

  const path = id => id ? `/displays/${id}/art-settings` : '/art-settings';

  async function load(id) {
    const mine = ++newest.current;
    try {
      const list = (await api(token, '/displays')).displays;
      if (!Array.isArray(list)) throw new Error('The server sent a list that cannot be read.');
      // The shown target must answer; another display's failure only leaves it marked shared.
      const answers = await Promise.all([api(token, path(id)), ...list.map(item => api(token, path(item.id)).catch(() => null))]);
      if (mine !== newest.current) return;
      const found = answers[0]?.settings;
      if (!found || typeof found !== 'object' || !found.label) throw new Error('The server sent settings that cannot be read.');
      setDisplays(list);
      setOwn(Object.fromEntries(list.map((item, at) => [item.id, !!answers[at + 1]?.own])));
      setSaved(found); setDraft(whole(found)); setLoaded(id); setLost(false);
      setColour(/^#[0-9a-fA-F]{6}$/.test(found.frame_colour) ? found.frame_colour : '#8b5a2b');
      setError('');
    } catch (failure) { if (mine === newest.current) { setError(say(failure)); setLost(true); if (id && loaded === null) { setTarget(''); sharedAddress('#/look/art-settings'); } } }  // a display the address named that cannot be read: the shared view, which can
  }
  useEffect(() => { load(target); }, [token, target, loadTry]);

  async function save() {
    if (busy || !draft || loaded !== target) return;
    const shownFor = loaded;
    setBusy(true); setDone(false);
    try {
      const kept = await api(token, path(shownFor), { method: 'PUT', body: draft });
      if (!kept?.settings?.label) throw Object.assign(new Error('The server sent settings that cannot be read.'), { status: 200 });
      setSaved(kept.settings); setDraft(whole(kept.settings)); setError(''); setDone(true);
      if (shownFor) setOwn(old => ({ ...old, [shownFor]: true }));
    } catch (failure) { setError(say(failure)); }
    finally { setBusy(false); }
  }
  async function useShared() {
    if (busy || !loaded) return;
    const shownFor = loaded;
    setBusy(true); setDone(false);
    try {
      await api(token, path(shownFor), { method: 'PUT', body: null });
      setAsk(false); setError('');
      await load(shownFor);
    } catch (failure) { setError(say(failure)); }
    finally { setBusy(false); }
  }
  const cancel = () => {
    setDraft(whole(saved)); setError(''); setDone(false);
    setColour(/^#[0-9a-fA-F]{6}$/.test(saved.frame_colour) ? saved.frame_colour : '#8b5a2b');
  };
  const wait = busy || loaded !== target;  // a save or a load is under way: nothing can be changed
  const shown = (displays || []).find(item => String(item.id) === String(target));
  const set = changes => { setDraft(old => ({ ...old, ...changes })); setDone(false); };

  const head = html`<div class="ad-h"><h1>Art settings</h1></div>`;
  if (!draft) return html`<div class="wb"><div class="ad-main">${head}${error ? html`<p class="error" role="alert">${error}</p><button class="btn" style="margin-top:var(--tw-s-3)" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>` : html`<p class="muted">Loading</p>`}</div></div>`;

  const picked = /^#[0-9a-fA-F]{6}$/.test(draft.frame_colour);
  const textured = TEXTURES.some(([id]) => id === draft.wall);
  const carved = CARVED.some(([id]) => id === draft.frame);
  const ownColour = draft.frame === 'wood' || carved;  // these frames keep their own colour
  const frame = picked ? draft.frame_colour : MAT;
  const approved = draft.art_full === 'approved';
  const wallPaint = approved ? MAT : WALL_PAINT[draft.wall] || WALL_PAINT.white;
  const range = (label, children) => html`<div class="range" role="group" aria-label=${label}>${children}</div>`;
  const pick = (value, current, text, onPick, extra = {}) => html`<button type="button" key=${value} aria-pressed=${current === value} disabled=${!canEdit || wait || extra.disabled}
    onClick=${onPick}>${text}</button>`;

  return html`<div class="wb"><div class="ad-main">${head}
    <div class="row"><label for="ad" class="muted">Display</label><select id="ad" style="width:auto" value=${target} disabled=${busy} onChange=${event => { setTarget(event.target.value); setDone(false); setAsk(false); setError(''); }}>
      <option value="">All displays (shared)</option>${(displays || []).map(item => html`<option value=${item.id} key=${item.id}>${item.name} · ${own[item.id] ? 'own' : 'shared'}</option>`)}</select>
      <span class="muted">Each display can have its own wall and frame, or share one.</span></div>
    ${target === '' ? html`<p class="muted" style="margin-top:var(--tw-s-2)">Every display without its own settings uses these.</p>`
      : !shown ? null
      : ask ? html`<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>Use the shared settings for ${shown.name}?</b></p><p class="muted">This deletes its own settings.</p>
          <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${busy} onClick=${useShared}>Use the shared settings</button><button class="btn sm" disabled=${busy} onClick=${() => setAsk(false)}>Keep its own settings</button></div></div>`
      : own[shown.id] ? html`<div class="note row" style="justify-content:space-between;margin-top:var(--tw-s-3)"><p><b>${shown.name} has its own settings</b>Changes to the shared settings do not reach it.</p>
          ${canEdit && html`<button class="btn" disabled=${wait} onClick=${() => setAsk(true)}>Use the shared settings</button>`}</div>`
      : html`<div class="note" style="margin-top:var(--tw-s-3)"><p><b>${shown.name} uses the shared settings</b>${canEdit ? 'Saving here gives it its own.' : ''}</p></div>`}
    ${error && html`<p class="error" role="alert" style="margin-top:var(--tw-s-2)">${error}</p>${lost && html`<button class="btn" style="margin-top:var(--tw-s-2)" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>`}`}
    <div class="two" style="margin-top:var(--tw-s-4)"><section>
      <h2 class="first">Wall</h2>${range('Wall', html`${pick(false, textured, 'Colour', () => set({ wall: 'white' }))}${pick(true, textured, 'Wall texture', () => set({ wall: 'plaster' }))}`)}
      <div style="margin-top:var(--tw-s-2)">${textured ? range('Wall texture', TEXTURES.map(([id, text]) => pick(id, draft.wall, text, () => set({ wall: id })))) : range('Wall colour', WALLS.map(([id, text]) => pick(id, draft.wall, text, () => set({ wall: id }))))}</div>
      <h2>Frame</h2>${range('Frame', html`${pick('solid', draft.frame, 'Solid', () => set({ frame: 'solid' }))}${pick('wood', draft.frame, 'Wood', () => set({ frame: 'wood' }))}${pick('carved', carved ? 'carved' : draft.frame, 'Carved', () => { if (!carved) set({ frame: 'carved-walnut' }); })}`)}
      ${carved && html`<div style="margin-top:var(--tw-s-2)">${range('Carved frame', CARVED.map(([id, text]) => pick(id, draft.frame, text, () => set({ frame: id }))))}</div>`}
      <p class="muted" style="margin-top:var(--tw-s-1)">Wood is a plain moulding. A picture always hangs in a frame.</p>
      <label class="f" id="lfc">Frame colour</label>${range('Frame colour', html`${pick('mat', picked ? 'colour' : 'mat', 'From the picture (mat colour)', () => set({ frame_colour: 'mat' }), { disabled: ownColour })}${pick('colour', picked ? 'colour' : 'mat', 'Pick a colour', () => set({ frame_colour: colour }), { disabled: ownColour })}`)}
      ${ownColour && html`<p class="muted" style="margin-top:var(--tw-s-1)">Wood and carved frames keep their own colour.</p>`}
      ${picked && !ownColour && html`<input type="color" aria-label="Frame colour" value=${draft.frame_colour} disabled=${!canEdit || wait} onInput=${event => { setColour(event.target.value); set({ frame_colour: event.target.value }); }} style="margin-left:var(--tw-s-2)" />`}
      <label class="chk" style="margin-top:var(--tw-s-2)"><input type="checkbox" checked=${draft.shadow_box} disabled=${!canEdit || wait} onChange=${event => set({ shadow_box: event.target.checked })} /> Shadow box (the picture set back)</label>
      <h2>Art 100 percent</h2><p class="muted">The screens that show only a picture.</p>
      <div style="margin-top:var(--tw-s-2)">${range('Art 100 percent', html`${pick('approved', draft.art_full, 'Keep the approved look', () => set({ art_full: 'approved' }))}${pick('white-wall', draft.art_full, 'Hang framed on the white wall', () => set({ art_full: 'white-wall' }))}`)}</div>
      <p class="muted" style="margin-top:var(--tw-s-1)">The approved look has a coloured mat and a dark Evening. The white wall is the one the school morning uses.</p>
      <h2>Museum label</h2><p class="muted">Show a label under:</p>
      ${KINDS.map(([id, text]) => html`<label class="chk" key=${id}><input type="checkbox" checked=${draft.label[id] !== false} disabled=${!canEdit || wait} onChange=${event => set({ label: { ...draft.label, [id]: event.target.checked } })} /> ${text}</label>`)}
      <p class="muted">Without a label, the picture hangs alone.</p></section>
    <section><h2 class="first">Preview</h2><div class="panel"><div class="tv"><div class=${`scr mat${!approved && textured ? ' ' + TEXTURES.find(([id]) => id === draft.wall)[2] : ''}`} id="preview-screen" data-wall=${approved ? 'approved' : draft.wall} style=${!approved && textured ? `background:url(/design/textures/walls/${draft.wall}.jpg) 0 0/160px 160px repeat` : `background:${wallPaint}`}>
        <span class=${`fr${draft.frame === 'wood' ? ' wood' : carved ? ' carved' : ''}`} style=${`--m:${frame};${LOOK[draft.frame] ? `padding:0;background:none;border:12px solid #6b3a1e;border-image:url(/design/textures/frames/${LOOK[draft.frame][0]}) ${LOOK[draft.frame][1]} / 12px stretch;` : ''}${draft.shadow_box ? 'box-shadow:inset 0 0 0 1px rgba(0,0,0,.2), 0 6px 10px rgba(0,0,0,.25)' : ''}`}><span style="display:block;height:100%;aspect-ratio:3/2;background:linear-gradient(160deg,#6d7f94,#c9b9a2)"></span></span>
        ${draft.label[kind] !== false && html`<span id="preview-label" style="align-self:flex-end;width:14%;height:12%;background:#FBFAF6;border:1px solid #D8D4CA"></span>`}</div></div></div>
      <div class="range" role="group" aria-label="Preview kind">${PREVIEW.map(([id, text]) => html`<button type="button" key=${id} aria-pressed=${kind === id} onClick=${() => setKind(id)}>${text}</button>`)}</div></section></div>
    ${canEdit && html`<div class="foot"><button class="btn pri" disabled=${wait} onClick=${save}>Save</button><button class="btn" disabled=${wait} onClick=${cancel}>Cancel</button>${done && html`<span class="done" role="status"><svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>Saved</span>`}</div>`}</div></div>`;
}
