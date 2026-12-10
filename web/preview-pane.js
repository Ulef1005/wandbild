// The preview pane (wandbild-private#10): the coming slots, the screen showing now and a large preview in a TV frame.
// Read-only: it only GETs /preview, and the TV status on top (tv-status.js) only GETs /tv. Its own module, so the admin PWA (wandbild-private#21) can embed it.
// Art Mode and the switched-off TV have no picture of ours: their rooms draw the approved states of CO03 and CO04 (wandbild-private#63).
// Only a slot with the TV switched off cannot be chosen (wandbild-private#12).
import { html, useState, useEffect } from './vendor/htm-preact-3.1.1.module.js';
import { TvStatus } from './tv-status.js';

const RANGES = [3, 12, 24];
const time = iso => iso.slice(11, 16);
const dayOf = (iso, opts) => new Date(iso.slice(0, 10) + 'T12:00:00Z').toLocaleDateString('en-GB', { timeZone: 'UTC', ...opts });
const headDate = iso => `${dayOf(iso, { weekday: 'short' })}, ${dayOf(iso, { day: 'numeric', month: 'short' })}`;

function Picture({ src, alt, words }) {
  // The result belongs to one src: a cached picture can load before any effect runs, so nothing resets it.
  const [result, setResult] = useState({ src: null, state: 'loading' });
  const state = result.src === src ? result.state : 'loading';
  if (!src) return html`<span class="ph">${words}</span>`;
  return html`
    ${state !== 'loaded' && html`<span class="ph">${state === 'failed' ? 'No picture' : 'Loading'}</span>`}
    <img src=${src} alt=${alt} style=${state === 'loaded' ? '' : 'display:none'}
      onLoad=${() => setResult({ src, state: 'loaded' })} onError=${() => setResult({ src, state: 'failed' })} />`;
}

function slotLabel(entry, today) {
  return entry.date === today ? entry.slot : `${entry.slot}, ${dayOf(entry.date, { weekday: 'long' })}`;
}

function OpenRoom({ entry, today }) {
  const slot = html`<div><dt>Slot</dt><dd>${slotLabel(entry, today)}</dd></div>`;
  if (entry.kind === 'off') {
    return html`<section class=${`open wall-${entry.slot.toLowerCase()}`} aria-label="Preview">
      <p>Until ${time(entry.end)}</p>
      <h2>${entry.title}</h2>
      <div class="tv"><span class="tv-off">Off</span></div>
      <dl class="facts">${slot}</dl>
    </section>`;
  }
  const tag = entry.now ? `Showing now, until ${time(entry.end)}` : `${time(entry.start)} to ${time(entry.end)}`;
  const art = entry.kind === 'art-mode';
  return html`<section class=${`open wall-${entry.slot.toLowerCase()}`} aria-label="Preview">
    <span class="tag">${tag}</span>
    <h2>${entry.title}</h2>
    <div class="tv">${art ? html`<span class="art-mode">The TV shows its own art</span>`
      : html`<${Picture} src=${entry.picture} alt=${entry.title} words=${entry.title} />`}</div>
    <dl class="facts">
      ${slot}
      ${art ? html`<div><dt>Source</dt><dd>The TV's Art Mode</dd></div>` : html`
      <div><dt>Day type</dt><dd>${entry.day_type}</dd></div>
      <div><dt>Sources</dt><dd>${entry.sources.join(', ') || '—'}</dd></div>`}
    </dl>
  </section>`;
}

function ClosedRoom({ entry, today, choose }) {
  const label = html`<span><b>${time(entry.start)}</b><strong>${entry.title}</strong><small>${slotLabel(entry, today)}</small></span>`;
  const wall = `room wall-${entry.slot.toLowerCase()}`;
  if (entry.kind === 'off') return html`<div class=${`${wall} is-off`}>${label}</div>`;
  const box = entry.kind === 'art-mode' ? html`<span class="art-mode">${entry.title}</span>`
    : html`<${Picture} src=${entry.picture} alt="" words=${entry.title} />`;
  return html`<button class=${wall} onClick=${choose}>${label}<span class="mount">${box}</span></button>`;
}

export function PreviewPane({ token, at = '' }) {
  const [hours, setHours] = useState(12);
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [chosen, setChosen] = useState(null);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    const query = new URLSearchParams({ hours: String(hours), ...(at ? { at } : {}) });
    fetch(`/preview?${query}`, { headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', signal: controller.signal })
      .then(response => { if (!response.ok) throw new Error('Preview failed'); return response.json(); })
      .then(body => { setData({ ...body, asked: at }); setFailed(false); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [token, at, hours, retry]);

  const shown = data && data.hours === hours && data.asked === at ? data : null;  // never another request's rooms
  const timeline = shown ? shown.timeline : [];
  const today = shown ? shown.at.slice(0, 10) : '';
  const open = timeline.find(e => e.start === chosen) || timeline[0];
  const titles = Object.fromEntries(timeline.map(e => [e.screen, e.title]));
  return html`<div class="wb pane">
    <${TvStatus} token=${token} titles=${titles} previewFailed=${failed} />
    <header class="head">
      <h1>${shown ? headDate(shown.at) : 'Preview'}</h1>
      <div class="range" role="group" aria-label="Time range">
        ${RANGES.map(h => html`<button aria-pressed=${h === hours ? 'true' : 'false'} onClick=${() => setHours(h)}>${h} h</button>`)}
      </div>
    </header>
    ${failed && html`<div class="note err" role="alert"><p><b>The preview cannot be loaded.</b></p>
      <button class="btn" onClick=${() => setRetry(n => n + 1)}>Try again</button></div>`}
    <div class="rooms" key=${retry}>
      ${open ? html`<${OpenRoom} entry=${open} today=${today} />`
        : !failed && html`<section class="open" aria-label="Preview"><div class="tv"><span class="ph">Loading</span></div></section>`}
      ${timeline.filter(e => e !== open).map(e => html`<${ClosedRoom} key=${e.start} entry=${e} today=${today} choose=${() => setChosen(e.start)} />`)}
    </div>
  </div>`;
}
