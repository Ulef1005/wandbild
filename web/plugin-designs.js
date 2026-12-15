// A plug-in's own designs on the Plug-ins page (#27, frame 117): per design a server-drawn preview at each size it fits, the
// plain text the TV shows instead, its state, and "Approve this version", which sends the hash of the file that was previewed.
// The design's file never reaches this page: only the pictures the server drew and the text of the plain block.
import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';

const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const CHECK = () => html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;
const NEEDS = { cell: 'Fits any area.', wide: 'Needs a wide area or the full area.', full: 'Needs the full area.' };
const SIZES = { cell: 'Cell area', wide: 'Wide area', full: 'Full area' };
const sentence = text => /[.!?]$/.test(text) ? text : `${text}.`;

function Previews({ design, preview }) {
  if (!preview || !preview.shown) return null;
  return html`<div class="dpvs">${preview.shown.map(item => html`<div class="dpv" key=${item.size}><div class="dpv-box dpv-${item.size}" role="img" aria-label=${`Preview of ${design.name}, ${item.size} area, with sample data`}><img src=${item.image} alt="" /></div><span class="dpv-cap">${SIZES[item.size] || item.size}</span></div>`)}
    ${preview.plain.length > 0 && html`<div class="dpv"><div class="dpv-box dpv-plain">${preview.plain.map((line, at) => html`<div key=${at}>${line}</div>`)}</div><span class="dpv-cap">Plain text</span></div>`}</div>`;
}

function State({ design, preview, canEdit, approve, busy }) {
  if (preview && preview.error) return html`<p class="err">${preview.error}</p>`;
  if (preview && preview.refused && preview.reason !== 'sample') {
    return html`<p class="err">Refused: ${sentence(preview.refused)}</p><p class="muted">Wandbild does not show this design and draws no preview of it. The TV shows the plain text. Only the plug-in's author can change the file.</p>`;
  }
  const trouble = preview && preview.refused ? html`<p class="err">${sentence(preview.refused)}</p>` : null;  // the sample cannot fill the design: the server's words
  if (design.approved) return html`<p class="ok"><${CHECK} />Approved. The TV shows this version.</p>${trouble}`;
  const button = canEdit && preview && preview.sha256 && !preview.refused && html`<div class="row" style="margin-top:var(--tw-s-1)"><button class="btn sm" disabled=${busy} onClick=${approve}>Approve this version</button></div>`;
  if (design.changed) return html`<p><b>Changed since approval.</b> The plug-in changed this design. Until you approve the new version, the TV shows the plain text.</p>${trouble}${button}`;
  return html`<p><b>Waiting for your approval.</b> Until then the TV shows the plain text.</p>${trouble}${button}`;
}

export function Designs({ token, plugin, canEdit }) {
  const [designs, setDesigns] = useState(null);
  const [previews, setPreviews] = useState({});   // design id -> {shown, plain, sha256, refused} | {error}
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const run = useRef(0);                          // the newest plug-in opened; a slower answer for an earlier one is dropped

  async function preview(mine, design) {
    try {
      const got = await api(token, `/plugins/${encodeURIComponent(plugin.id)}/designs/${encodeURIComponent(design.id)}/preview`);
      if (mine !== run.current) return;
      const shown = (Array.isArray(got.previews) ? got.previews : []).filter(item => item && typeof item.image === 'string' && item.image.startsWith('data:image/jpeg;base64,'));
      setPreviews(old => ({ ...old, [design.id]: { shown, plain: Array.isArray(got.plain) ? got.plain.map(String) : [], sha256: got.sha256, refused: got.refused || '', reason: got.reason || '' } }));
    } catch (failure) { if (mine === run.current) setPreviews(old => ({ ...old, [design.id]: { error: say(failure) } })); }
  }
  useEffect(() => {
    const mine = ++run.current;
    setDesigns(null); setPreviews({}); setError('');
    (async () => {
      try {
        const got = await api(token, `/plugins/${encodeURIComponent(plugin.id)}/designs`);
        if (mine !== run.current) return;
        const list = Array.isArray(got && got.designs) ? got.designs : [];
        setDesigns(list);
        if (canEdit) for (const design of list) { if (mine !== run.current) return; await preview(mine, design); }   // the server draws one at a time
      } catch (failure) { if (mine === run.current) { setDesigns([]); setError(say(failure)); } }
    })();
  }, [token, plugin.id, canEdit]);

  async function approve(design) {
    const seen = previews[design.id];
    if (busy || !seen || !seen.sha256) return;
    const mine = run.current;
    setBusy(design.id); setError('');
    try {
      const kept = await api(token, `/plugins/${encodeURIComponent(plugin.id)}/designs/${encodeURIComponent(design.id)}/approve`, { method: 'POST', body: { sha256: seen.sha256 } });
      if (mine === run.current && kept && kept.id) setDesigns(old => old.map(item => item.id === kept.id ? kept : item));
    } catch (failure) {
      if (mine === run.current) { setError(say(failure)); try { const again = await api(token, `/plugins/${encodeURIComponent(plugin.id)}/designs`); if (mine === run.current) setDesigns(again.designs); } catch (ignore) { /* the message above stands */ } await preview(mine, design); }
    } finally { setBusy(''); }
  }

  if (!designs) return null;
  if (designs.length === 0) return error ? html`<p class="error" role="alert">${error}</p>` : null;
  return html`<h3>Its own designs</h3>${error && html`<p class="error" role="alert">${error}</p>`}
    ${designs.map(design => html`<article class="dsg text" key=${design.id} aria-label=${`Design: ${design.name}`}><div><b>${design.name}</b>
      <p class="muted">${NEEDS[design.needs] || ''} ${design.used_in && design.used_in.length ? `Used in: ${design.used_in.map(item => item.name).join(', ')}.` : 'Not placed in a template yet.'}</p>
      <${Previews} design=${design} preview=${previews[design.id]} />
      <${State} design=${design} preview=${previews[design.id]} canEdit=${canEdit} busy=${busy !== ''} approve=${() => approve(design)} /></div></article>`)}
    <p class="muted" style="margin-top:var(--tw-s-2)">A design comes with the plug-in. Wandbild checks it and draws the preview with sample data. Approve approves exactly the version you see; if the plug-in changes the design, it needs your approval again. Until then, and where an area is too small, the TV shows the plain text.</p>
    <p class="muted" style="margin-top:var(--tw-s-3)">A template places a design in its custom area: Look › Templates.</p>`;
}
