// Preview (WF09, frames 45 to 48): what each slot of one display shows on one date, and why. Read-only: it only GETs
// /displays, /displays/{id}/now and /preview, and the slot pictures, which are read with the token (an <img src> cannot
// send it) one after the other: the server draws one picture at a time.
import { html, useState, useEffect } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { heldWords } from './show-now.js';

const time = iso => iso.slice(11, 16);
const viennaParts = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Vienna', year: 'numeric', month: '2-digit', day: '2-digit' });
const vienna = { format: date => { const p = Object.fromEntries(viennaParts.formatToParts(date).map(x => [x.type, x.value])); return `${p.year}-${p.month}-${p.day}`; } };  // 2026-12-14
const plus = (day, n) => { const d = new Date(day + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
const longDate = day => {
  const d = new Date(day + 'T12:00:00Z');
  const f = o => d.toLocaleDateString('en-GB', { timeZone: 'UTC', ...o });
  return `${f({ weekday: 'long' })}, ${f({ day: 'numeric' })} ${f({ month: 'long' })}`;
};
// The token goes only to this app's own origin.
const ours = src => { if (typeof src !== 'string' || !src) return false; try { return new URL(src, location.origin).origin === location.origin; } catch { return false; } };

function Shot({ token, src, turn, settle }) {
  const [url, setUrl] = useState(null);  // null: waiting or loading; '': it could not be read
  useEffect(() => {
    if (!turn) return undefined;
    setUrl(null);
    if (!ours(src)) { setUrl(''); settle(); return undefined; }
    const controller = new AbortController();
    let made = null;
    let live = true;
    fetch(src, { headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', signal: controller.signal })
      .then(response => { if (!response.ok) throw new Error('No picture'); return response.blob(); })
      .then(blob => { if (live) { made = URL.createObjectURL(blob); setUrl(made); } })
      .catch(() => { if (live) setUrl(''); })
      .finally(() => { if (live) settle(); });
    return () => { live = false; controller.abort(); if (made) URL.revokeObjectURL(made); };
  }, [token, src, turn]);
  if (url) return html`<div class="tv"><img src=${url} alt="" /></div>`;
  return html`<div class="tv"><div class="tv-off" style="aspect-ratio:16/9">${url === '' ? 'No picture' : 'Loading'}</div></div>`;
}

// The sentences of frame 46 (a sent picture) and frame 75 (a held plan screen).
const holdNote = hold => html`<p class="note" style="margin:0"><b>Hold.</b> The display shows ${heldWords(hold, 'the picture you sent', 'the screen you chose')} until ${time(hold.until)}. This screen follows after it.</p>`;

function Slot({ entry, name, hold, now, token, turn, settle }) {
  const off = entry.kind === 'off';
  const art = entry.kind === 'art-mode';
  const empty = entry.empty && typeof entry.empty.rule === 'string' ? entry.empty : null;  // no picture left (frame 47)
  const own = !off && !art && !empty;
  useEffect(() => { if (!own) settle(); }, [own]);
  const held = hold && new Date(entry.end) > now && new Date(entry.start) < new Date(hold.until);
  const quiet = !held && entry.gate;
  return html`<li class=${off ? 'pv off' : 'pv'}>
    <div class="pvs">${off ? html`<div class="tv"><div class="tv-off" style="aspect-ratio:16/9">Off</div></div>`
      : art ? html`<div class="tv"><div class="art-mode" style="aspect-ratio:16/9">The TV shows its own art</div></div>`
      : empty ? html`<div class="tv"><div class="tv-off" style="aspect-ratio:16/9">No picture</div></div>`
      : html`<${Shot} token=${token} src=${entry.picture} turn=${turn} settle=${settle} />`}</div>
    <div class="pvt">
      <h3><span class="muted">${time(entry.start)}</span> ${entry.slot} · ${entry.title}</h3>
      ${entry.why && html`<p><b>Why:</b> ${entry.why}</p>`}
      ${empty && html`<p class="errt"><b>No picture:</b> the rule ${empty.rule} finds none ${empty.reason}.</p>`}
      ${held && holdNote(hold)}
      ${quiet && html`<p class="note" style="margin:0"><b>Quiet hours.</b> ${name} stays off until ${time(entry.gate.until)}. This screen shows from then on.</p>`}
    </div>
  </li>`;
}

// Pictures load in order: slot i waits until every earlier slot's picture is settled. Keyed by display and date.
function Slots({ token, name, entries, hold, now }) {
  const [settled, setSettled] = useState(() => new Set());
  const settle = key => () => setSettled(old => (old.has(key) ? old : new Set(old).add(key)));
  return html`<ol class="pvl">${entries.map((entry, i) => html`<${Slot} key=${entry.start} entry=${entry} name=${name}
    hold=${hold} now=${now} token=${token} settle=${settle(entry.start)}
    turn=${entries.slice(0, i).every(e => settled.has(e.start))} />`)}</ol>`;
}

// `hash` may carry a display and a day (#/plan/preview/<display>/<day>), from the slot plan's Open in Preview.
const fromHash = hash => { const [, , id, day] = String(hash || '').replace(/^#\/?/, '').split('/'); return { id: /^\d+$/.test(id || '') ? id : '', day: /^\d{4}-\d\d-\d\d$/.test(day || '') ? day : '' }; };

export function PreviewPane({ token, hash }) {
  const start = fromHash(hash);
  const [displays, setDisplays] = useState(null);
  const [displayId, setDisplayId] = useState(start.id);
  const [day, setDay] = useState(() => start.day || vienna.format(new Date()));
  const [data, setData] = useState(null);
  const [hold, setHold] = useState(null);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const today = vienna.format(new Date());

  useEffect(() => {
    let live = true;
    api(token, '/displays').then(body => {
      if (!live) return;
      const list = Array.isArray(body?.displays) ? body.displays : [];
      setDisplays(list);
      setFailed(false);
      setDisplayId(id => id || (list[0] ? String(list[0].id) : ''));
    }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [token, retry]);

  useEffect(() => {  // the hold belongs to the display, not to the date
    let live = true;
    setHold(null);
    if (displayId) api(token, `/displays/${displayId}/now`).then(body => { if (live) setHold(body?.hold || null); }).catch(() => {});
    return () => { live = false; };
  }, [token, displayId, retry]);

  useEffect(() => {
    if (displays === null) return undefined;
    let live = true;
    setFailed(false);
    const query = new URLSearchParams({ date: day, ...(displayId ? { display: displayId } : {}) });
    api(token, `/preview?${query}`).then(body => { if (live) setData({ ...body, key: `${displayId}|${day}` }); })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [token, displays, displayId, day, retry]);

  const shown = data && data.key === `${displayId}|${day}` ? data : null;  // never another request's slots
  const name = (displays || []).find(d => String(d.id) === displayId)?.name || 'The display';
  const entries = (shown && shown.timeline) || [];
  return html`<div class="wb"><div class="ad-main">
    <div class="ad-h"><h1>Preview</h1>
      ${displays && displays.length > 0 && html`<div class="row"><label for="pd" class="muted">Display</label>
        <select id="pd" style="width:auto" value=${displayId} onChange=${e => setDisplayId(e.target.value)}>
          ${displays.map(d => html`<option value=${String(d.id)}>${d.name}</option>`)}</select></div>`}
    </div>
    <p class="muted">Each display has its own plan.</p>
    <div class="row" style="margin:var(--tw-s-3) 0">
      <div class="range" role="group" aria-label="Day">
        <button aria-pressed=${day === today ? 'true' : 'false'} onClick=${() => setDay(today)}>Today</button>
        <button aria-pressed=${day === plus(today, 1) ? 'true' : 'false'} onClick=${() => setDay(plus(today, 1))}>Tomorrow</button>
      </div>
      <label for="pdate" class="muted">Or a date</label>
      <input type="date" id="pdate" value=${day} min=${plus(today, -1)} max=${plus(today, 62)} style="width:11em"
        onChange=${e => { if (e.target.value) setDay(e.target.value); }} />
    </div>
    <p><b>${longDate(day)}</b>${entries[0] ? ` · ${entries[0].day_type}` : ''}</p>
    <div class="note" style="margin:var(--tw-s-3) 0"><p>Preview follows the plan and the rules. Sensors can still turn the display off; Displays › Now on this display shows why.</p></div>
    ${failed && html`<div class="note err" role="alert"><p><b>The preview cannot be loaded.</b></p>
      <button class="btn" onClick=${() => setRetry(n => n + 1)}>Try again</button></div>`}
    ${shown ? html`<${Slots} key=${shown.key} token=${token} name=${name} entries=${entries} hold=${hold} now=${new Date()} />`
      : !failed && html`<ol class="pvl">${[0, 1, 2].map(i => html`<li class="pv" key=${i}><div class="pvs"><div class="tv"><div class="tv-off" style="aspect-ratio:16/9">Loading</div></div></div>
        <div class="pvt"><p class="muted">Loading…</p></div></li>`)}</ol>`}
  </div></div>`;
}
