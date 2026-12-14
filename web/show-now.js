import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api, when } from './api.js';

// Show now (AD38 to AD44, frames 54 to 57): one screen of the plan or one uploaded picture on a display by hand, held for
// a chosen time, and End hold. An Admin only; the server enforces it. Quiet hours do not stop it and do not end a hold.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const MAX = 20 * 1024 * 1024;
const pad = n => String(n).padStart(2, '0');
// What a hold shows, in words: a held vault picture is named (#361), an uploaded one is "the picture you sent".
export const heldWords = (hold, sent, chosen) => hold.card ? (hold.card.title ? `the picture ${hold.card.title}` : 'a picture from the vault') : hold.kind === 'picture' ? sent : chosen;

// A time that always shows: HH:MM, with the day first when it is not today (a hold can end after midnight).
export const at = iso => {
  const date = new Date(iso);
  if (!iso || Number.isNaN(date.getTime())) return '';
  const time = `${pad(date.getHours())}:${pad(date.getMinutes())}`;
  return date.toDateString() === new Date().toDateString() ? time : `${when(iso)} ${time}`;
};
// The kind of a chosen file: its type, or its ending when the system reports none.
const kindOf = file => file.type || (/\.jpe?g$/i.test(file.name) ? 'image/jpeg' : /\.png$/i.test(file.name) ? 'image/png' : '');
const WRONG_KIND = 'Only JPEG and PNG. Convert it first, then choose it again.';

export function ShowNow({ token, tv, plan, now, onChange }) {
  const [screens, setScreens] = useState([]);   // [{id, title}] of the display's own plan
  const [mode, setMode] = useState('screen');   // 'screen' | 'picture'
  const [screen, setScreen] = useState('');
  const [file, setFile] = useState(null);
  const [fileError, setFileError] = useState('');
  const [length, setLength] = useState('slot');  // 'slot' | 'tonight' | minutes
  const [again, setAgain] = useState(false);     // "Show something else" opens the form beside a hold
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [planProblem, setPlanProblem] = useState('');
  const chooser = useRef(null);

  useEffect(() => {
    let live = true;
    setScreens([]); setScreen(''); setPlanProblem('');
    if (!plan) return () => { live = false; };
    api(token, `/plans/${encodeURIComponent(plan)}`).then(found => {
      const list = Object.entries((found && found.screens) || {}).filter(([, s]) => s && s.kind === 'screen').map(([id, s]) => ({ id, title: s.title || id }));
      if (live) { setScreens(list); setScreen(list.length ? list[0].id : ''); }
    }).catch(failure => { if (live) setPlanProblem(say(failure)); });
    return () => { live = false; };
  }, [token, plan, tv.id]);

  const hold = now && now.hold;
  const options = (now && now.hold_options) || {};
  const choices = [
    options.slot_end && { value: 'slot', label: `Until this slot ends (${at(options.slot_end)})` },
    { value: '30', label: '30 minutes' }, { value: '60', label: '1 hour' }, { value: '120', label: '2 hours' },
    options.tonight && { value: 'tonight', label: `Until tonight (${at(options.tonight)})` },
  ].filter(Boolean);
  const chosen = choices.some(c => c.value === length) ? length : choices[0].value;
  const query = chosen === 'slot' ? '' : `hold=${chosen}`;

  function pick(event) {
    const chosenFile = event.target.files && event.target.files[0];
    event.target.value = '';
    if (!chosenFile) return;
    setFile(chosenFile);
    setFileError(kindOf(chosenFile) !== 'image/jpeg' && kindOf(chosenFile) !== 'image/png' ? WRONG_KIND : chosenFile.size > MAX ? 'Up to 20 MB. Choose a smaller picture.' : '');
  }
  async function send() {
    if (busy) return;
    setBusy(true); setProblem('');
    try {
      if (mode === 'picture') {
        const response = await fetch(`/api/v1/displays/${tv.id}/show/picture${query ? `?${query}` : ''}`, {
          method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': kindOf(file) }, body: file, cache: 'no-store' });
        if (!response.ok) {
          let data = null; try { data = await response.json(); } catch (_) { /* no body */ }
          const detail = data && data.detail;
          const text = typeof detail === 'string' ? detail : detail && typeof detail.message === 'string' ? detail.message : '';
          const error = new Error(text || `The server answered ${response.status}`); error.status = response.status; throw error;
        }
      } else {
        const body = { screen, ...(chosen === 'slot' ? {} : { hold: chosen === 'tonight' ? 'tonight' : Number(chosen) }) };
        await api(token, `/displays/${tv.id}/show`, { method: 'POST', body });
      }
      setFile(null); setFileError('');
      await onChange();
      setAgain(false);
    } catch (failure) { setProblem(say(failure)); }
    setBusy(false);
  }
  async function end() {
    if (busy) return;
    setBusy(true); setProblem('');
    try { await api(token, `/displays/${tv.id}/show`, { method: 'DELETE' }); await onChange(); setAgain(false); }
    catch (failure) { setProblem(say(failure)); }
    setBusy(false);
  }

  const form = html`<div class="panel" style="margin-top:var(--tw-s-4)"><h3 class="first">Show now</h3><p class="muted">Sends one picture by hand. Quiet hours do not stop it.</p>
    <label class="f">What to show</label><div class="range" role="group" aria-label="What to show">
      <button type="button" aria-pressed=${mode === 'screen'} onClick=${() => { setMode('screen'); setFileError(''); }}>A screen of the plan</button>
      <button type="button" aria-pressed=${mode === 'picture'} onClick=${() => setMode('picture')}>Your picture</button></div>
    ${mode === 'screen' ? html`<label class="f" for="ps">Screen</label>
        <select id="ps" value=${screen} onChange=${event => setScreen(event.target.value)}>${screens.map(s => html`<option key=${s.id} value=${s.id}>${s.title}</option>`)}</select>
        ${planProblem ? html`<p class="error" role="alert">${planProblem}</p>`
          : screens.length === 0 && html`<p class="muted">This display has no screens of a plan to show.</p>`}`
      : html`<label class="f" for="pf">Picture</label>
        <div class="row"><button class="btn sm" id="pf" type="button" onClick=${() => chooser.current && chooser.current.click()}>Choose a picture</button>
          <input id="pf-file" ref=${chooser} type="file" accept="image/jpeg,image/png" onChange=${pick} style="display:none" tabindex="-1" aria-hidden="true" />
          ${file && html`<span class="muted">${file.name} · ${(file.size / 1048576).toFixed(1)} MB</span>`}</div>
        ${fileError && html`<p class="errt" id="perr" role="alert">${fileError}</p>`}
        <p class="muted">JPEG or PNG, up to 20 MB. It is shown whole, with black bars if it does not fit, never cropped.</p>`}
    <label class="f" for="pl">How long</label>
    <select id="pl" value=${chosen} onChange=${event => setLength(event.target.value)}>${choices.map(c => html`<option key=${c.value} value=${c.value}>${c.label}</option>`)}</select>
    <div class="row" style="margin-top:var(--tw-s-3)"><button class="btn" disabled=${busy || (mode === 'picture' ? !file || !!fileError : !screen)} onClick=${send}>Show now</button></div></div>`;

  if (!now) return null;  // the hold and its choices are not known yet
  return html`${problem && html`<p class="error" role="alert">${problem}</p>`}
    ${hold && !again ? html`<div class="note" style="margin-top:var(--tw-s-4)" role="status"><p><b>Held until ${at(hold.until)}</b></p>
        <p class="muted">The display shows ${heldWords(hold, 'the picture you sent', 'the screen you chose')}. The plan follows after it. Quiet hours do not end a hold.</p>
        <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${busy} onClick=${end}>End hold</button><button class="btn sm" onClick=${() => setAgain(true)}>Show something else</button></div></div>`
      : form}`;
}
