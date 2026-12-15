import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';

// Templates (AD05, frame 42): where the art and the data sit on a screen. An Admin saves, changes and removes his own
// templates; Family reads. A template shipped with Wandbild is read-only. The server enforces all of it.
const ARTS = [['1', 'Art 100 %'], ['3/4', 'Art 3/4 · Data 1/4'], ['2/3', 'Art 2/3 · Data 1/3'], ['1/2', 'Art 1/2 · Data 1/2'], ['1/3', 'Art 1/3 · Data 2/3']];
const SHARE = { '1': 1, '3/4': 3, '2/3': 2, '1/2': 1, '1/3': 0.5 };  // the art's flex beside a data area of 1
const BLANK = { name: '', art: '2/3', side: 'left', columns: 1 };
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';

// 2 data columns need a data share of 1/2 or more.
export const canHaveTwo = art => art === '1/2' || art === '1/3';
// The form of a template: whole-screen art has no side and no data columns.
export const formOf = item => ({ name: item.name, art: item.body.art, side: item.body.side || 'left', columns: item.body.columns || (item.body.art === '1' ? 0 : 1) });
// The body to send: the keys the template check reads, keeping any other key the stored body had (wall).
export function bodyOf(form, kept = {}) {
  const { art, side, columns, area, ...rest } = kept;
  if (form.art === '1') return { ...rest, art: '1' };
  return { ...rest, art: form.art, side: form.side, columns: canHaveTwo(form.art) ? form.columns : 1 };
}
export const slotCount = used => (used || []).reduce((sum, use) => sum + use.slots.length, 0);
const label = slot => `${slot.day_type} › ${slot.slot}`;
export const usedLine = used => [...new Set((used || []).flatMap(use => use.slots.map(label)))].join(', ');
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
// "Hallway plan: Free day › Day, Public holiday › Day", plans apart by a semicolon.
export const usedByPlan = (used, word = '') => [...new Map((used || []).map(use => [use.plan, []])).keys()]
  .map(plan => `${plan}${word}: ${[...new Set(used.filter(use => use.plan === plan).flatMap(use => use.slots.map(label)))].join(', ')}`).join('; ');

// The little picture of a template: art and data areas, as in the frames.
function Sketch({ art, side, columns }) {
  if (art === '1') return html`<div class="tv"><div class="scr mat" style="background:#F1EDE4"><span class="fr" style="--m:#F1EDE4"><span class="pic"></span></span></div></div>`;
  const two = canHaveTwo(art) && columns === 2;
  return html`<div class="tv"><div class="scr tpv" style=${side === 'right' ? 'flex-direction:row-reverse' : ''}>
    <div style=${`flex:${SHARE[art]};display:flex;justify-content:center`}><span class="fr" style="--m:#D9D3C6"><span class="pic"></span></span></div>
    <div class=${two ? 'tpa cols2' : 'tpa'}>${(two ? [1, 2] : [1]).map(n => html`<div class="d"><span>Data ${n}</span><i></i><i></i><i></i></div>`)}</div></div></div>`;
}

function Choice({ label: name, options, value, onPick, disabled, off = () => false }) {
  return html`<div class="range wrap" role="group" aria-label=${name}>${options.map(([key, text]) => html`<button type="button" aria-pressed=${String(value === key)}
    disabled=${disabled || off(key)} onClick=${() => onPick(key)}>${text}</button>`)}</div>`;
}

export function Templates({ token, canEdit }) {
  const [items, setItems] = useState(null);   // [{id, name, shipped, body, used_by}]
  const [error, setError] = useState('');
  const [picked, setPicked] = useState(null); // an id, 'new' or null (the first one)
  const [form, setForm] = useState(BLANK);
  const [formFor, setFormFor] = useState(null);  // the template the form was filled for: Save waits until it is the shown one
  const [confirm, setConfirm] = useState(null);  // the id whose remove is being asked
  const [blocked, setBlocked] = useState(null); // the 409 of a save: the slots that would break
  const [busy, setBusy] = useState(false);
  const asked = useRef(0);

  async function load() {
    const mine = ++asked.current;  // only the newest answer counts
    try {
      const listed = (await api(token, '/templates')).templates;
      if (!Array.isArray(listed)) throw Object.assign(new Error('The server answered with something unexpected.'), { status: 200 });
      const full = await Promise.all(listed.map(item => api(token, `/templates/${encodeURIComponent(item.id)}`)));
      if (mine !== asked.current) return false;
      setItems(full); setError('');
      return full;
    } catch (failure) { if (mine === asked.current) setError(say(failure)); return false; }
  }
  useEffect(() => { load(); }, [token]);

  const adding = picked === 'new';
  const current = adding ? null : (items || []).find(item => item.id === picked) || (items && items[0]) || null;
  const shown = adding ? 'new' : current ? current.id : null;
  useEffect(() => { setForm(adding || !current ? BLANK : formOf(current)); setFormFor(shown); setBlocked(null); }, [picked, current && current.id, items]);

  const choose = id => { setPicked(id); setError(''); };
  const readOnly = !canEdit || (current && current.shipped && !adding);
  const change = values => setForm(old => {
    const next = { ...old, ...values };
    if (next.art === '1') return next;
    if (!canHaveTwo(next.art)) next.columns = 1;
    if (next.columns === 0) next.columns = 1;
    return next;
  });
  const filled = formFor === shown;  // the effect above has run for this template
  const dirty = filled && (adding ? true : !!current && JSON.stringify(form) !== JSON.stringify(formOf(current)));

  async function save() {
    if (busy || readOnly || !filled || !form.name.trim() || (!adding && !current)) return;
    setBusy(true); setError(''); setBlocked(null);
    try {
      const body = { name: form.name.trim(), body: bodyOf(form, adding ? {} : current.body) };
      const made = adding ? await api(token, '/templates', { method: 'POST', body })
                          : await api(token, `/templates/${current.id}`, { method: 'PUT', body });
      if (made && made.id) setPicked(made.id);
      if (!await load()) setError('Saved. The list could not be reloaded: try again when connected.');
    } catch (failure) {
      if (failure.status === 409 && failure.detail && Array.isArray(failure.detail.used_by)) setBlocked(failure.detail.used_by);
      setError(say(failure));
    }
    setBusy(false);
  }
  async function remove() {
    if (busy || !current) return;
    setBusy(true); setError('');
    try {
      await api(token, `/templates/${current.id}`, { method: 'DELETE' });
      setConfirm(null); setPicked(null);
      setItems(old => old && old.filter(item => item.id !== current.id));  // gone, whatever the reload answers
      if (!await load()) setError('Removed. The list could not be reloaded: try again when connected.');
    } catch (failure) { setError(say(failure)); }
    setBusy(false);
  }

  const head = html`<div class="ad-h"><h1>Templates</h1>${canEdit && html`<button class="btn sm" onClick=${() => choose('new')}>New template</button>`}</div>`;
  if (!items) return html`<div class="wb"><div class="ad-main"><section aria-label="Templates">${head}${error ? html`<p class="note err" role="alert">${error} <button class="btn sm" onClick=${load}>Try again</button></p>` : html`<p class="muted">Loading.</p>`}</section></div></div>`;

  const used = adding ? [] : current ? current.used_by : [];
  const count = slotCount(used);
  return html`<div class="wb"><div class="ad-main"><section aria-label="Templates">${head}
    ${error && html`<p class="note err" role="alert">${error}${blocked && blocked.length ? ` Used by ${usedByPlan(blocked)}.` : ''}</p>`}
    ${confirm && current && confirm === current.id && html`<div class="note err" role="alertdialog" aria-label=${`Remove ${current.name}`} style="margin-bottom:var(--tw-s-4)">
      <p><b>Remove ${current.name}?</b></p>
      <p>${count ? `It is used by ${plural(count, 'slot')} in ${usedByPlan(used, ' plan')}. They change to Art only and lose their information blocks. You can add the template again, but the slots stay on Art only.` : 'No slot uses it.'}</p>
      <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn del" disabled=${busy} onClick=${remove}>${count ? `Remove and change ${plural(count, 'slot')}` : 'Remove'}</button>
        <button class="btn" ref=${element => element && element.focus()} onClick=${() => setConfirm(null)}>Keep it</button></div></div>`}
    <div class="plan"><section class="panel ed" aria-label="Edit a template"><h2 class="first">${adding ? 'New template' : current ? current.name : 'Templates'}</h2>
      <label class="f" for="tn">Name</label><input type="text" id="tn" value=${form.name} maxlength="60" disabled=${readOnly} onInput=${event => change({ name: event.target.value })} />
      <label class="f">Art and data</label><${Choice} label="Art and data" options=${ARTS} value=${form.art} disabled=${readOnly} onPick=${art => change({ art })} />
      ${form.art !== '1' && html`<div class="two"><div><label class="f">Art on the</label>
        <${Choice} label="Art on the" options=${[['left', 'Left'], ['right', 'Right']]} value=${form.side} disabled=${readOnly} onPick=${side => change({ side })} /></div>
        <div><label class="f">Data columns</label><div class="range" role="group" aria-label="Data columns">${[1, 2].map(n => html`<button type="button" aria-pressed=${String(form.columns === n)}
          disabled=${readOnly || (n === 2 && !canHaveTwo(form.art))} onClick=${() => change({ columns: n })}>${n}</button>`)}</div><p class="muted">2 columns from Art 1/2 on.</p></div></div>`}
      <h2>Preview</h2><${Sketch} art=${form.art} side=${form.side} columns=${form.columns} />
      <p class="muted" style="margin-top:var(--tw-s-2)">A template only sets where art and data sit. What goes into Data 1 or Data 2 is set per slot, in Slot plan.${count ? ` Used by: ${usedLine(used)}.` : ''}${current && current.shipped && !adding ? ' Shipped with Wandbild, it cannot be removed.' : ''} A saved template counts as approved and shows on the TV.</p>
      ${canEdit && html`<div class="foot"><button class="btn pri" disabled=${busy || readOnly || !form.name.trim() || !dirty} onClick=${save}>Save</button>
        <button class="btn" disabled=${busy || !dirty} onClick=${() => { setForm(adding || !current ? BLANK : formOf(current)); setError(''); setBlocked(null); if (adding) setPicked(null); }}>Cancel</button></div>`}</section>
      <aside aria-label="All templates"><h2 class="first">All templates</h2>
        ${items.map(item => html`<div class=${item.id === (current && current.id) && !adding ? 'tpl cur' : 'tpl'}>
          <${Sketch} ...${formOf(item)} />
          <div class="row" style="justify-content:space-between"><div><b>${item.name}</b><div class="muted">Used by ${plural(slotCount(item.used_by), 'slot')}${item.shipped ? ' · Shipped with Wandbild' : ''}</div></div>
            <div class="row tight"><button class="btn sm" onClick=${() => choose(item.id)}>Edit</button>
              ${canEdit && html`<button class=${item.shipped ? 'btn sm' : 'btn sm del'} disabled=${item.shipped || busy} onClick=${() => { choose(item.id); setConfirm(item.id); }}><svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M6 6l12 12M18 6L6 18"/></svg>Remove</button>`}</div></div></div>`)}
      </aside></div></section></div></div>`;
}
