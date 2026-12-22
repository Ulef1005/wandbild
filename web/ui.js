// The parts every screen is made of. Behaviour follows Apple's Human Interface Guidelines; the look is our own.
import { h, html, useEffect, useRef, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { TOPICS, label } from './words.js';

export const ICONS = { // more come from the server: the add-ons' own (see learn)
  today: '<path d="M3.4 4.4h17.2v11.4H3.4zM12 15.8v2.6M8.4 20.2h7.2"/><path d="m3.4 13 4.4-4 4 3.6 2.8-2.4 6 4.4"/>',
  day: '<circle cx="12" cy="12" r="8.6"/><path d="M12 6.8V12l3.6 2.2"/>',
  art: '<path d="M3 4.4h18v15.2H3zM6.6 8h10.8v8H6.6z"/>',
  down: '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>',
  up: '<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M5 19.5h14"/>',
  setup: '<path d="M4 7h9M17.4 7H20M4 17h2.6M11 17h9"/><circle cx="15.2" cy="7" r="2.2"/><circle cx="8.8" cy="17" r="2.2"/>',
  plus: '<path d="M12 4.6v14.8M4.6 12h14.8"/>', close: '<path d="m6 6 12 12M18 6 6 18"/>', check: '<path d="m5 12.6 4.6 4.6L19.4 7"/>',
  next: '<path d="m9 5 7 7-7 7"/>', back: '<path d="m15 5-7 7 7 7"/>', search: '<circle cx="10.6" cy="10.6" r="6.4"/><path d="m15.4 15.4 5 5"/>',
  lock: '<path d="M5.4 10.4h13.2v9.8H5.4zM8.2 10.4V7.6a3.8 3.8 0 0 1 7.6 0v2.8"/>', shuffle: '<path d="M4 7.4h3.4c5 0 4.4 9.2 9.4 9.2H20M4 16.6h3.4c1.6 0 2.6-1 3.3-2.2M13.4 9.6c.7-1.3 1.8-2.2 3.4-2.2H20M17.4 4.8 20 7.4 17.4 10M17.4 14l2.6 2.6-2.6 2.6"/>',
  phone: '<rect x="6.6" y="2.8" width="10.8" height="18.4" rx="2"/><path d="M10.8 18.4h2.4"/>', key: '<circle cx="8" cy="15.6" r="4"/><path d="m10.9 12.7 8-8M16 7.6l2.6 2.6"/>',
  globe: '<circle cx="12" cy="12" r="8.6"/><path d="M3.4 12h17.2M12 3.4c5 5.4 5 11.8 0 17.2M12 3.4c-5 5.4-5 11.8 0 17.2"/>', undo: '<path d="M8.4 5 4.4 9l4 4M4.8 9h9.4a5 5 0 0 1 0 10H9"/>',
  rule: '<path d="M4 6h9M4 12h16M4 18h6"/><path d="m16 4.6 1.6 1.6L20.4 3.4"/>', off: '<path d="M12 3.6v8M7 6.6a7.6 7.6 0 1 0 10 0"/>', tag: '<path d="M4 4.6h7.4l8.4 8.4-6.6 6.6L4.8 11.2z"/><circle cx="8.2" cy="8.4" r="1.2"/>', people: '<circle cx="12" cy="8" r="3.8"/><path d="M4.6 20.4c.6-4.4 3.4-6.6 7.4-6.6s6.8 2.2 7.4 6.6"/>',
};
export const learn = more => Object.assign(ICONS, { ...more, ...ICONS });
export const Icon = ({ name }) => h('svg', { viewBox: '0 0 24 24', class: 'icon', 'aria-hidden': 'true', dangerouslySetInnerHTML: { __html: ICONS[name] || ICONS.art } });

/** A button that shows at once that it was pressed, and stays busy until its work is done. */
export function Button({ kind = 'plain', icon, onClick, children, disabled, busy, ...rest }) {
  const [working, setWorking] = useState(false);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  const press = async event => {
    const result = onClick?.(event);
    if (!result?.then) return;
    setWorking(true);
    try { await result; } catch (error) { say(error.message, { bad: true }); }
    if (alive.current) setWorking(false);
  };
  return html`<button type="button" class="button ${kind}" ...${rest} disabled=${disabled || working || busy} onClick=${press}>
    ${working || busy ? html`<span class="spinner" />` : icon && html`<${Icon} name=${icon} />`}${children && html`<span>${children}</span>`}</button>`;
}

/** Runs something and tells the person when it fails. */
export const attempt = async work => { try { return await work(); } catch (error) { say(error.message, { bad: true }); return undefined; } };

// --- a short message at the bottom, with Undo where there is a way back -----------------------------------------
let showMessage = () => {};
export const say = (text, more = {}) => showMessage({ text, ...more });
export function Messages() {
  const [message, set] = useState(null);
  useEffect(() => { showMessage = set; }, []);
  useEffect(() => {
    if (!message) return undefined;
    const timer = setTimeout(() => set(null), message.undo ? 8000 : message.bad ? 7000 : 3500);
    return () => clearTimeout(timer);
  }, [message]);
  const box = useRef();
  useEffect(() => { if (message && box.current?.showPopover) { box.current.hidePopover(); box.current.showPopover(); } }, [message]);
  return html`<div class="message ${message?.bad ? 'bad' : ''}" ref=${box} popover="manual" role="status">
    ${message && html`<span>${message.text}</span>
      ${message.undo && html`<button type="button" onClick=${() => { const { undo } = message; set(null); attempt(undo); }}>Undo</button>`}`}</div>`;
}

// --- a sheet: closes with its button, Escape or a tap beside it; the focus returns to where it was ----------------
export function Sheet({ title, onClose, action, children, wide }) {
  const box = useRef();
  useEffect(() => {
    const dialog = box.current;
    dialog.showModal();
    return () => dialog.open && dialog.close();
  }, []);
  return html`<dialog class="sheet ${wide ? 'wide' : ''}" ref=${box} aria-label=${title} onCancel=${event => { if (event.target === box.current) { event.preventDefault(); onClose(); } }}
      onMouseDown=${event => event.target === box.current && onClose()}>
    <div class="sheet-in">
      <header><${Button} kind="text" onClick=${onClose}>${action ? 'Cancel' : 'Close'}<//><h2>${title}</h2>${action || html`<span class="spare" />`}</header>
      <div class="sheet-body">${children}</div>
    </div></dialog>`;
}

/** Asks before something that cannot be taken back. */
export function Confirm({ title, text, verb, onYes, onClose }) {
  const box = useRef();
  useEffect(() => { box.current.showModal(); }, []);
  return html`<dialog class="confirm" ref=${box} role="alertdialog" aria-label=${title} onCancel=${event => { event.preventDefault(); onClose(); }}>
    <h2>${title}</h2><p>${text}</p>
    <div><${Button} onClick=${onClose}>Cancel<//><${Button} kind="danger" onClick=${async () => { await onYes(); onClose(); }}>${verb}<//></div></dialog>`;
}

// --- grouped lists ------------------------------------------------------------------------------------------------
export const Group = ({ title, note, children, action }) => html`<section class="group">
  ${(title || action) && html`<div class="group-head"><h2>${title}</h2>${action}</div>`}<div class="rows">${children}</div>${note && html`<p class="note">${note}</p>`}</section>`;

export function Row({ icon, image, title, text, value, onClick, end, alert, disabled }) {
  const inside = html`${icon && html`<span class="row-icon"><${Icon} name=${icon} /></span>`}${image && html`<img src=${image} alt="" loading="lazy" />`}
    <span class="row-text"><b>${title}</b>${text && html`<small class=${alert ? 'alert' : ''}>${text}</small>`}</span>
    ${value && html`<span class="row-value">${value}</span>`}${end}${onClick && !end && html`<${Icon} name="next" />`}`;
  return onClick ? html`<button type="button" class="row" onClick=${onClick} disabled=${disabled}>${inside}</button>` : html`<div class="row">${inside}</div>`;
}

export const Switch = ({ on, onChange, label: text, disabled }) => html`<input type="checkbox" role="switch" class="switch" checked=${on} disabled=${disabled}
  aria-label=${text} onChange=${event => onChange(event.target.checked)} />`;
export const SwitchRow = ({ title, text, on, onChange, icon }) => html`<label class="row">${icon && html`<span class="row-icon"><${Icon} name=${icon} /></span>`}
  <span class="row-text"><b>${title}</b>${text && html`<small>${text}</small>`}</span><${Switch} on=${on} onChange=${onChange} label=${title} /></label>`;

/** A value that is left as it is until someone turns it on; then a slider. */
export const Dial = ({ title, off, value, start, min, max, ends, onChange }) => html`<div class="dial"><${SwitchRow} title=${title} text=${value == null ? off : ends ? '' : `${value} of ${max}`} on=${value != null} onChange=${on => onChange(on ? start : null)} />
  ${value != null && html`<div class="slide"><input type="range" min=${min} max=${max} step="1" value=${value} aria-label=${`${title}, from ${ends ? ends.join(' to ') : `${min} to ${max}`}`} onInput=${event => onChange(Number(event.target.value))} />${ends && html`<div aria-hidden="true"><small>${ends[0]}</small><small>${ends[1]}</small></div>`}</div>`}</div>`;

export const Segmented = ({ options, value, onChange, label: name }) => html`<div class="segmented" role="radiogroup" aria-label=${name}>
  ${options.map(([key, text]) => html`<label key=${key}><input type="radio" name=${name} checked=${value === key} onChange=${() => onChange(key)} /><span>${text}</span></label>`)}</div>`;

export const Field = ({ label: text, help, children, value, onInput, type = 'text', ...rest }) => html`<label class="field"><span>${text}</span>
  ${children || html`<input type=${type} value=${value} onInput=${event => onInput(event.target.value)} ...${rest} />`}${help && html`<small>${help}</small>`}</label>`;

export const Select = ({ label: text, value, options, onChange, help }) => html`<${Field} label=${text} help=${help}><select value=${String(value)}
  onChange=${event => onChange(event.target.value)}>${options.map(([key, name]) => html`<option value=${key} selected=${String(value) === String(key)}>${name}</option>`)}</select><//>`;

export const Empty = ({ icon = 'art', title, children }) => html`<div class="empty"><${Icon} name=${icon} /><h2>${title}</h2>${children}</div>`;
export const Loading = ({ error, reload }) => error ? html`<${Empty} icon="off" title="No connection"><p>${error}</p><${Button} kind="main" onClick=${reload}>Try again<//><//>`
  : html`<div class="loading" role="status" aria-label="Loading"><span class="spinner" /></div>`;

/** The form an add-on described: one field for each of its settings. Secrets are never sent back to the page. */
export function SettingsForm({ fields, values, onChange, kept = [], tags = [] }) {
  const set = (key, value) => onChange({ ...values, [key]: value });
  if (!fields.length) return null;
  return html`<div class="form">${fields.map(field => {
    const value = values[field.key] ?? field.default ?? '';
    const props = { key: field.key, label: field.label + (field.required || field.type === 'toggle' ? '' : ' (optional)'), help: field.help };
    if (field.type === 'toggle') return html`<${SwitchRow} key=${field.key} title=${field.label} text=${field.help} on=${Boolean(value)} onChange=${on => set(field.key, on)} />`;
    if (field.type === 'choice') return html`<${Select} ...${props} value=${value} options=${field.choices} onChange=${next => set(field.key, next)} />`;
    if (field.type === 'number') return html`<${Field} ...${props} type="number" min=${field.low} max=${field.high} step="any" value=${value} onInput=${next => set(field.key, next === '' ? null : Number(next))} />`;
    if (field.type === 'tags') return html`<section class="group" key=${field.key}><div class="group-head"><h2>${props.label}</h2></div>${field.help && html`<p class="note">${field.help}</p>`}
      <${TagPicker} tags=${tags} value=${value || []} topics=${['shape', ...Object.keys(TOPICS).filter(topic => topic !== 'shape')]} onToggle=${(name, on) => set(field.key, on ? [...(value || []), name] : value.filter(old => old !== name))} /></section>`;
    if (field.type === 'secret') return html`<${Field} ...${props} type="password" autocomplete="off" value=${values[field.key] ?? ''} placeholder=${kept.includes(field.key) ? 'Saved. Type to replace it' : ''} onInput=${next => set(field.key, next)} />`;
    return html`<${Field} ...${props} type=${field.type === 'day' ? 'date' : 'text'} value=${value} onInput=${next => set(field.key, next)} />`;
  })}</div>`;
}

/** Tags by topic; the shape is left out, because Wandbild knows it. `mixed` are those that only some of the chosen pictures have. */
export function TagPicker({ tags, value, mixed = [], side = [], onToggle, topics = Object.keys(TOPICS).filter(topic => topic !== 'shape'), onAdd }) {
  const [text, setText] = useState({});
  const names = topic => tags.filter(tag => tag.topic === topic).map(tag => tag.name);
  const known = new Set(tags.map(tag => tag.name));
  return html`<div class="tags">${topics.map(topic => html`<fieldset key=${topic}><legend>${TOPICS[topic]}</legend><div class="chips">
    ${[...names(topic), ...(topic === 'subject' ? value.filter(name => !known.has(name)) : [])].map(name => html`<button type="button" key=${name} class="chip ${mixed.includes(name) ? 'mixed' : side.includes(name) ? 'side' : ''}"
      aria-pressed=${value.includes(name) ? 'true' : mixed.includes(name) ? 'mixed' : 'false'} onClick=${() => onToggle(name, !value.includes(name), topic)}>${label(name)}</button>`)}
    ${onAdd && ['people', 'occasion', 'subject'].includes(topic) && html`<form class="chip-add" onSubmit=${event => { event.preventDefault(); const name = (text[topic] || '').trim(); if (name) onAdd(name, topic); setText({ ...text, [topic]: '' }); }}>
      <input aria-label=${`New in ${TOPICS[topic]}`} placeholder=${topic === 'people' ? 'Add a name' : 'Add your own'} maxlength="40" value=${text[topic] || ''} onInput=${event => setText({ ...text, [topic]: event.target.value })} />
      <button type="submit" aria-label="Add" disabled=${!(text[topic] || '').trim()}><${Icon} name="plus" /></button></form>`}
  </div></fieldset>`)}</div>`;
}

/** Which of the tags are only in the background. Offered when there are at least two tags, because one is what the picture is about. */
export function Background({ tags, value, side, mixed = [], onToggle }) {
  const topic = name => tags.find(tag => tag.name === name)?.topic;
  const can = value.filter(name => name !== 'adult' && ['subject', 'people', 'weather', 'time'].includes(topic(name)));
  if (!can.length || value.filter(name => topic(name) !== 'shape').length < 2) return null;
  return html`<section class="group"><div class="group-head"><h2>Only in the background</h2></div><p class="note">Tap what is small or far away. Wandbild then doesn’t choose the picture for it.</p>
    <div class="chips" role="group" aria-label="Only in the background">${can.map(name => html`<button type="button" key=${name} class="chip ${mixed.includes(name) ? 'mixed' : ''}" aria-pressed=${side.includes(name) ? 'true' : mixed.includes(name) ? 'mixed' : 'false'} onClick=${() => onToggle(name, !side.includes(name))}>${label(name)}</button>`)}</div></section>`;
}

export const go = place => { location.hash = `#/${place}`; };
