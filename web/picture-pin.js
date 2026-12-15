import { html, useState, useEffect } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { rangeText } from './selection.js';
import { slotsOf, typesOf } from './plan-model.js';

// The Picture page's "Next up" line and "Pin to a day" (#451, frames 15, 121, 122): when this picture is next a candidate
// or pinned, from GET /pictures/{id}/next over the coming WINDOW days for the first display's plan, the form that pins
// it (POST /pictures/{id}/pin) and the live pins with Unpin (DELETE /pins/{id}). An Admin pins; Family reads the line.
const WINDOW = 14;
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const dayWords = iso => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-GB', { timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short' });
const today = () => new Date().toLocaleDateString('sv-SE');

export function PicturePin({ token, id, canEdit }) {
  const [found, setFound] = useState(null);   // the route's answer, null until it is read or when it cannot be
  const [form, setForm] = useState(null);     // {from, to, slot}
  const [slots, setSlots] = useState([]);     // the slot names of the asked display's plan, for the form
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const read = async (live = () => true) => {
    try {
      const answer = await api(token, `/pictures/${encodeURIComponent(id)}/next?days=${WINDOW}`);
      if (live() && answer && typeof answer === 'object' && Array.isArray(answer.pins) && 'next' in answer) { setFound(answer); setError(''); }
      else if (live()) setError('The server sent an answer that cannot be read.');
    } catch (failure) { if (live() && failure.status !== 404) setError(say(failure)); }  // an answer already read stays on screen
  };
  useEffect(() => {
    let live = true;
    setFound(null); setForm(null); setError(''); setSlots([]);
    read(() => live);
    return () => { live = false; };
  }, [token, id]);

  async function open() {
    setForm({ from: today(), to: '', slot: '' }); setError('');
    try {  // the plan's slots; without them the form still pins all day
      const shown = found && found.display;
      const houses = shown && await api(token, '/displays');
      const mine = houses && (houses.displays || []).find(item => String(item.id) === String(shown.id));
      const plan = mine && mine.plan ? await api(token, '/plans/' + encodeURIComponent(mine.plan)) : null;
      if (plan) setSlots([...new Set(typesOf(plan).flatMap(type => slotsOf(plan, type).map(item => item.slot)))]);
    } catch (_) { /* All day stays */ }
  }
  async function pin() {
    if (busy || !form || !form.from) return;
    setBusy(true);
    try {
      await api(token, `/pictures/${encodeURIComponent(id)}/pin`, { method: 'POST', body: { from: form.from, ...(form.to ? { to: form.to } : {}), ...(form.slot ? { slot: form.slot } : {}) } });
      setForm(null); setError('');
      await read();
    } catch (failure) { setError(say(failure)); }
    finally { setBusy(false); }
  }
  async function unpin(pinId) {
    if (busy) return;
    setBusy(true);
    try {
      await api(token, `/pins/${encodeURIComponent(pinId)}`, { method: 'DELETE' });
      setError('');
      await read();
    } catch (failure) { setError(say(failure)); if (failure.status === 404) await read(); }  // the pin is gone already: show what is left
    finally { setBusy(false); }
  }

  const name = found && found.display ? found.display.name : '';
  const next = found && found.next;
  const pins = found && Array.isArray(found.pins) ? found.pins : [];
  let line = null, why = null;
  if (name && found) {
    if (!next) line = `Not in any rule on ${name} in the next ${WINDOW} days.`;
    else if (next.pinned) {  // a pin with no slot holds all day
      const covers = pins.filter(item => item.from <= next.date && next.date <= item.to);  // the server prefers a pin for the slot to an all-day one
      const held = covers.find(item => item.slot === next.slot) || covers.find(item => !item.slot);
      line = `Next up on ${name}: ${dayWords(next.date)}, ${held && !held.slot ? 'all day' : next.slot}, pinned.`;
    } else if (next.rule) { line = `Next up on ${name}: ${dayWords(next.date)}, ${next.slot}, by the rule ${next.rule.name}.`; why = 'The rule lets it show then; Wandbild picks among the pictures that fit.'; }
    else { line = `Next up on ${name}: ${dayWords(next.date)}, ${next.slot}, from the Slot plan.`; why = 'Its tag in the Slot plan lets it show then; Wandbild picks among the pictures that fit.'; }  // the screen's own word holds it: no rule to name
  }
  return html`<div class="pinpanel">
    ${line && html`<p style="margin-top:var(--tw-s-2)"><b>${line}</b></p>`}${why && html`<p class="muted">${why}</p>`}
    ${canEdit && pins.map(item => html`<div class="panel row" style="justify-content:space-between;margin-top:var(--tw-s-2)" key=${item.id}><div><b>Pinned</b><br /><span class="muted">${rangeText(item.from, item.to)} · ${item.slot || 'All day'}</span></div>
      <button class="btn sm" type="button" aria-label=${'Unpin ' + rangeText(item.from, item.to)} disabled=${busy} onClick=${() => unpin(item.id)}>Unpin</button></div>`)}
    ${canEdit && found && !form && html`<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" type="button" disabled=${busy} onClick=${open}>Pin to a day</button></div>`}
    ${canEdit && form && html`<div class="panel" style="margin-top:var(--tw-s-2)"><h3 class="first">Pin to a day</h3><p class="muted">A pin wins over every rule, on every display.</p>
      <div class="two" style="gap:0 var(--tw-s-3)"><div><label class="f" for="pp-start">From</label><input type="date" id="pp-start" value=${form.from} onInput=${event => setForm({ ...form, from: event.target.value })} /></div>
        <div><label class="f" for="pp-end">To</label><input type="date" id="pp-end" value=${form.to} onInput=${event => setForm({ ...form, to: event.target.value })} /></div></div><p class="muted">Leave To open for one day.</p>
      <label class="f" for="pp-slot">Slot</label><select id="pp-slot" value=${form.slot} onChange=${event => setForm({ ...form, slot: event.target.value })}><option value="">All day</option>${slots.map(slot => html`<option value=${slot}>${slot}</option>`)}</select>
      ${error && html`<p class="error" role="alert">${error}</p>`}
      <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri" type="button" disabled=${busy || !form.from} onClick=${pin}>Pin it</button><button class="btn" type="button" onClick=${() => { setForm(null); setError(''); }}>Cancel</button></div></div>`}
    ${!form && error && html`<p class="error" role="alert">${error} <button class="btn sm" type="button" onClick=${() => read()}>Try again</button></p>`}
  </div>`;
}
