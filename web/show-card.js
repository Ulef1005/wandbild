import { html, useState, useEffect } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { at } from './show-now.js';

// "Show it now" on the Picture page (frames 15, 81 and 82, #353): one vault picture on a display by hand, held for a chosen
// time. "Show on" appears with two or more displays; "How long" has the options of Show now. Admin only; the server enforces it.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const TICK = html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;

// The sentences of frame 82 by what the server answered; its own wording differs for a card.
function problemOf(failure) {
  if (failure.status === 404 && /vault/i.test(failure.message || '')) return 'This picture is no longer in the vault.';
  if (failure.status === 503 && /engine is off/i.test(failure.message || '')) return 'The engine is off.';
  if (failure.status === 409) return /no plan/i.test(failure.message || '') ? 'The display has no plan to show a picture in.' : 'The display is switched off in this slot.';
  return say(failure);
}

export function ShowCard({ token, id, unsaved, onDisplay = null, always = false }) {
  const [displays, setDisplays] = useState(null);
  const [display, setDisplay] = useState('');
  const [options, setOptions] = useState(null);
  const [length, setLength] = useState('slot');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState('');
  const [problem, setProblem] = useState('');

  useEffect(() => {
    let live = true;
    api(token, '/displays').then(body => {
      if (!live) return;
      const list = Array.isArray(body && body.displays) ? body.displays.filter(row => row && !row.retired_at) : [];
      setDisplays(list); setDisplay(before => before || (list[0] ? String(list[0].id) : ''));
    }).catch(() => { if (live) setDisplays([]); });  // no list, no button: the page works without it
    return () => { live = false; };
  }, [token]);
  useEffect(() => {
    let live = true;
    setOptions(null); setDone(''); setProblem('');
    if (!display) return () => { live = false; };
    api(token, `/displays/${display}/now`).then(body => { if (live) setOptions((body && body.hold_options) || {}); })
      .catch(() => { if (live) setOptions({}); });
    return () => { live = false; };
  }, [token, display]);

  useEffect(() => { if (onDisplay && display) onDisplay(display); }, [display]);  // the Vault's preview follows the display chosen here
  if (!displays || displays.length === 0) return null;
  const mine = displays.find(row => String(row.id) === display) || displays[0];
  const choices = [
    options && options.slot_end && { value: 'slot', label: `Until this slot ends (${at(options.slot_end)})` },
    { value: '30', label: '30 minutes' }, { value: '60', label: '1 hour' }, { value: '120', label: '2 hours' },
    options && options.tonight && { value: 'tonight', label: `Until tonight (${at(options.tonight)})` },
  ].filter(Boolean);
  const chosen = choices.some(choice => choice.value === length) ? length : choices[0].value;

  async function send() {
    if (busy) return;
    setBusy(true); setDone(''); setProblem('');
    try {
      const body = { card: id, ...(chosen === 'slot' ? {} : { hold: chosen === 'tonight' ? 'tonight' : Number(chosen) }) };
      const answer = await api(token, `/displays/${mine.id}/show`, { method: 'POST', body });
      setDone(`Showing on ${mine.name} until ${at(answer && answer.hold_until)}.`);
    } catch (failure) { setProblem(problemOf(failure)); }
    setBusy(false);
  }
  return html`<div>
    <div class=${'two yt'}>
      ${(displays.length > 1 || always) && html`<div><label class="f" for="sd">Show on</label><select id="sd" value=${display} onChange=${event => setDisplay(event.target.value)}>
        ${displays.map(row => html`<option key=${row.id} value=${String(row.id)}>${row.name}</option>`)}</select></div>`}
      <div><label class="f" for="pl">How long</label><select id="pl" value=${chosen} onChange=${event => setLength(event.target.value)}>
        ${choices.map(choice => html`<option key=${choice.value} value=${choice.value}>${choice.label}</option>`)}</select></div></div>
    <div class="row" style="margin-top:var(--tw-s-3)"><button type="button" class="btn sm" disabled=${busy || unsaved || options === null} onClick=${send}>Show it now</button></div>
    ${done && html`<p class="done" role="status" style="margin-top:var(--tw-s-2)">${TICK}${done}</p>`}
    ${problem && html`<p class="errt" role="alert" style="margin-top:var(--tw-s-2)">${problem}</p>`}</div>`;
}
