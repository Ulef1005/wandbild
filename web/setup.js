// Setup: displays, cards, how pictures hang, and the few settings of the house.
import { html, useEffect, useRef, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { api, get, useLoad } from './api.js';
import { Albums } from './albums.js';
import { LookForm } from './art.js';
import { Backup } from './backup.js';
import { Tagging } from './suggest.js';
import { Button, Confirm, Field, Group, Icon, Loading, Row, Segmented, Select, SettingsForm, Sheet, SwitchRow, attempt, go, say } from './ui.js';
import { status } from './words.js';

export function Setup({ path }) {
  if (path[0] === 'displays') return html`<${Displays} open=${path[1]} />`;
  if (path[0] === 'cards') return html`<${Cards} />`;
  if (path[0] === 'albums') return html`<${Albums} open=${path[1]} />`;
  if (path[0] === 'tags') return html`<${Tagging} open=${path[1]} />`;
  if (path[0] === 'look') return html`<${House} />`;
  if (path[0] === 'home') return html`<${Home} />`;
  return html`<${Start} />`;
}
const Head = ({ title, action }) => html`<header class="top inner"><a class="back" href="#/setup"><${Icon} name="back" />Setup</a><h1>${title}</h1>${action && html`<div class="tools">${action}</div>`}</header>`;

function Start() {
  const [displays] = useLoad('/displays');
  const [cards] = useLoad('/cards');
  const [settings, error, reload] = useLoad('/settings');
  if (!settings) return html`<${Loading} error=${error} reload=${reload} />`;
  const names = items => items?.map(item => item.name).join(', ');
  return html`<header class="top"><h1>Setup</h1></header>
    <${Group}><${Row} icon="display" title="Displays" text=${names(displays?.displays) || 'Add your first one'} onClick=${() => go('setup/displays')} />
      <${Row} icon="puzzle" title="Cards" text=${names(cards?.cards) || 'Weather, calendar, birthdays and more'} onClick=${() => go('setup/cards')} />
      <${Row} icon="people" title="Photo albums" text="Show albums from Immich" onClick=${() => go('setup/albums')} />
      <${Row} icon="tag" title="Suggested tags" text="Let a service look at your pictures" onClick=${() => go('setup/tags')} />
      <${Row} icon="frame" title="How pictures hang" text="Frame, mat and label" onClick=${() => go('setup/look')} /><//>
    <${Group}><${Row} icon="house" title="Your home" text="Language, holidays, password and access" onClick=${() => go('setup/home')} /><//>
    <${Group}><${Row} icon="globe" title="Help and guides" onClick=${() => open('https://ulef1005.github.io/wandbild/', '_blank', 'noreferrer')} /><//>
    <p class="note">Wandbild ${settings.version} · Open source, MIT</p>`;
}

// --- displays -----------------------------------------------------------------------------------------------------
function Displays({ open: wanted }) {
  const [data, error, reload] = useLoad('/displays', 5000);
  if (!data) return html`<${Loading} error=${error} reload=${reload} />`;
  const current = data.displays.find(display => String(display.id) === wanted);
  const close = () => go('setup/displays');
  return html`<${Head} title="Displays" action=${html`<${Button} kind="main" icon="plus" onClick=${() => go('setup/displays/new')}>Add<//>`} />
    ${data.displays.length > 0 && html`<${Group} note="A display that is in use or was switched off by hand is left alone.">${data.displays.map(display => { const [state, , tone] = status(display); return html`<${Row} key=${display.id} icon=${display.icon} title=${display.name} text=${`${display.kind_name} · ${state}`} alert=${tone === 'alert'} onClick=${() => go(`setup/displays/${display.id}`)} />`; })}<//>`}
    ${!data.displays.length && html`<p class="note">No display yet. A tablet or an old laptop is the quickest way to try it.</p>`}
    ${wanted === 'new' && html`<${NewDisplay} kinds=${data.kinds} onClose=${close} onDone=${async made => { await reload(); go(`setup/displays/${made.id}`); }} />`}
    ${current && html`<${Display} key=${current.id} display=${current} kind=${data.kinds.find(kind => kind.id === current.kind)} reload=${reload} onClose=${close} />`}`;
}

function NewDisplay({ kinds, onClose, onDone }) {
  const [kind, setKind] = useState(null);
  const [name, setName] = useState('');
  const [settings, setSettings] = useState({});
  const [error, setError] = useState('');
  const save = async () => { try { await onDone(await api('POST', '/displays', { kind: kind.id, name, settings })); } catch (problem) { setError(problem.message); } };
  if (!kind) return html`<${Sheet} title="Add a display" onClose=${onClose}><${Group}>${kinds.map(item => html`<${Row} key=${item.id} icon=${item.icon} title=${item.name} text=${item.about} onClick=${() => setKind(item)} />`)}<//>
    <p class="note">Another kind? <a href="https://ulef1005.github.io/wandbild/docs/developer/displays/" target="_blank" rel="noreferrer">One file adds it.</a></p><//>`;
  return html`<${Sheet} title=${kind.name} onClose=${onClose} action=${html`<${Button} kind="text strong" disabled=${!name.trim()} onClick=${save}>Add<//>`}>${error && html`<p class="alert" role="alert">${error}</p>`}
    <div class="form"><${Field} label="Where does it hang?" value=${name} onInput=${setName} placeholder="Living room" maxlength="40" /></div>
    ${kind.finds && html`<${Nearby} kind=${kind} settings=${settings} onPick=${setSettings} />`}<${SettingsForm} fields=${kind.settings} values=${settings} onChange=${setSettings} /><//>`;
}

/** The devices of this kind that answer in the home network. Picking one fills in the form and does nothing else. */
function Nearby({ kind, settings, onPick }) {
  const [found, setFound] = useState(null);
  const look = async () => {
    setFound(null);
    try { setFound((await api('POST', '/displays/find', { kind: kind.id })).found); } catch { setFound([]); }
  };
  useEffect(() => { look(); }, []);
  const picked = item => Object.entries(item.settings).every(([key, value]) => settings[key] === value);
  const nothing = found && !found.length && 'Nothing answered. Turn the display on and search again, or fill in the form below. From a Docker container the search often finds nothing.';
  return html`<${Group} title="In your home network" note=${nothing} action=${found && html`<${Button} kind="text" onClick=${look}>Search again<//>`}>
    ${!found && html`<div class="row" role="status"><span class="spinner" /><span class="row-text">Looking for it…</span></div>`}
    ${found?.map(item => html`<${Row} key=${JSON.stringify(item.settings)} icon=${kind.icon} title=${item.name} text=${item.display ? `${item.about}. Already here as ${item.display}` : item.about}
      value=${picked(item) ? 'Selected' : ''} onClick=${() => onPick({ ...settings, ...item.settings })} />`)}<//>`;
}

function Display({ display, kind, reload, onClose }) {
  const [name, setName] = useState(display.name);
  const [settings, setSettings] = useState(display.settings);
  const [asking, setAsking] = useState(false);
  const [house] = useLoad('/settings');
  const put = values => attempt(async () => { await api('PATCH', `/displays/${display.id}`, values); await reload(); });
  const [state, sentence, tone] = status(display);
  const address = display.screen && location.origin + display.screen;
  return html`<${Sheet} title=${display.name} onClose=${onClose}>
    ${display.needs === 'pairing' ? html`<${Pair} display=${display} reload=${reload} />` : html`<p class="state"><i class="dot ${tone}" /><b>${state}.</b> ${sentence}</p>`}
    ${address && html`<${Group} title="Open on that screen" note="Open it in the browser there and tap once for the full screen. Whoever has the address sees the picture."><div class="row address"><code>${address}</code>
      <${Button} onClick=${async () => { await navigator.clipboard.writeText(address); say('Copied.'); }}>Copy<//></div><${Row} icon="browser" title="Open it here" onClick=${() => open(address, '_blank', 'noreferrer')} /><//>`}
    <div class="form"><${Field} label="Name" value=${name} maxlength="40" onInput=${setName} onChange=${() => name.trim() && name !== display.name && put({ name })} /></div>
    ${kind && kind.settings.length > 0 && html`<${SettingsForm} fields=${kind.settings} values=${settings} kept=${display.secrets} onChange=${setSettings} />
      ${JSON.stringify(settings) !== JSON.stringify(display.settings) && html`<${Button} kind="main" onClick=${() => put({ settings })}>Save<//>`}`}
    <${Group}><${SwitchRow} icon="lock" title="Private pictures" text="Turn it off where guests look" on=${display.shows_private} onChange=${shows_private => put({ shows_private })} />
      <${SwitchRow} icon="display" title="Use this display" on=${display.enabled} onChange=${enabled => put({ enabled })} /><//>
    ${display.dims && html`<${LightSensor} sensor=${display.sensor} onSave=${sensor => put({ sensor })} />`}
    ${house && html`<details><summary>Pictures hang differently here</summary><${LookForm} look=${display.look} base=${house.look} onChange=${look => put({ look })} /></details>`}
    ${display.needs !== 'pairing' && kind?.pairs && html`<details><summary>Connect again</summary><${Pair} display=${display} reload=${reload} /></details>`}
    <${Button} kind="danger" onClick=${() => setAsking(true)}>Remove this display<//>
    ${asking && html`<${Confirm} title=${`Remove ${display.name}?`} text="Your pictures and your plan stay." verb="Remove" onYes=${async () => { await api('DELETE', `/displays/${display.id}`); onClose(); await reload(); }} onClose=${() => setAsking(false)} />`}<//>`;
}

const ENDS = [['dark', 'Dark room, in lux'], ['low', 'Brightness then, 0 to 10'], ['bright', 'Bright room, in lux'], ['high', 'Brightness then, 0 to 10']];

/** A sensor in Home Assistant that sets the brightness. Its value comes from a Home Assistant card. */
function LightSensor({ sensor, onSave }) {
  const [data] = useLoad('/cards');
  const [value, set] = useState(sensor);
  if (!data) return null;
  const cards = data.cards.filter(card => card.plugin === 'home_assistant' && (card.enabled || card.id === sensor?.card));
  const start = { card: cards[0]?.id, dark: 5, low: 1, bright: 300, high: 8 };
  return html`<details open=${Boolean(sensor)}><summary>Brightness from a light sensor</summary>
    ${!cards.length && !sensor ? html`<p class="note">Add a Home Assistant card with your light sensor first. You can take the card out of your moments again, and the sensor still works.</p><${Button} onClick=${() => go('setup/cards')}>Open Cards<//>`
      : html`<${Group}><${SwitchRow} title="Use a sensor" text="It decides instead of the moments" on=${Boolean(value)} onChange=${on => { set(on ? start : null); if (!on && sensor) onSave(null); }} /><//>
      ${value && html`<div class="form"><${Select} label="Sensor" value=${value.card} options=${cards.map(card => [card.id, card.name])} onChange=${card => set({ ...value, card: Number(card) })} /></div>
        <div class="form two">${ENDS.map(([key, name]) => html`<${Field} key=${key} label=${name} type="number" inputmode="decimal" min="0" value=${value[key] ?? ''} onInput=${text => set({ ...value, [key]: text === '' ? null : Number(text) })} />`)}</div>
        ${JSON.stringify(value) !== JSON.stringify(sensor) && html`<${Button} kind="main" onClick=${() => onSave(value)}>Save<//>`}`}`}</details>`;
}

function Pair({ display, reload }) {
  const [state, setState] = useState(null);
  const running = state?.state === 'running';
  useEffect(() => {
    if (!running) return undefined;
    let active = true;
    let asked = 0;
    let seen = 0;
    const timer = setInterval(() => attempt(async () => {
      const mine = ++asked;
      const next = await get(`/displays/${display.id}/pair`);
      if (!active || mine < seen) return;
      seen = mine;
      setState(next);
      if (next.state === 'done') { active = false; say('Connected.'); reload(); }
    }), 1000);
    return () => { active = false; clearInterval(timer); };
  }, [running]);
  return html`<div class="pair"><h2>Connect the TV</h2><ol><li>Turn the TV on, so that it shows normal TV.</li><li class=${running && state.step < 2 ? 'now' : ''}>Press Start here, then <b>Allow</b> on the TV.</li><li class=${running && state.step === 2 ? 'now' : ''}>Press <b>Allow</b> a second time, for the art.</li></ol>
    ${state?.state === 'failed' && html`<p class="alert" role="alert">${state.error}</p>`}<${Button} kind="main" busy=${running} onClick=${async () => setState(await api('POST', `/displays/${display.id}/pair`))}>${running ? 'Waiting for the TV' : 'Start'}<//></div>`;
}

// --- cards --------------------------------------------------------------------------------------------------------
export function CardView({ card }) {
  if (!card) return html`<div class="card-view"><p>Nothing to say right now, so it is left out.</p></div>`;
  return html`<div class="card-view">${card.title && html`<p class="head"><${Icon} name=${card.icon} />${card.title}</p>`}${card.value && html`<p class="big">${card.value}${card.unit === '°' ? '°' : html`<small>${card.unit}</small>`}</p>`}${card.text && html`<p>${card.text}</p>`}
    ${card.items.length > 0 && html`<ul>${card.items.map((item, number) => html`<li key=${number}><span>${item.when}</span><b>${item.text}</b><span>${item.note}</span></li>`)}</ul>`}</div>`;
}

function Cards() {
  const [data, error, reload] = useLoad('/cards');
  const [adding, setAdding] = useState(false);
  const [open_, setOpen] = useState(null); // {card?, plugin}
  if (!data) return html`<${Loading} error=${error} reload=${reload} />`;
  const plugin = id => data.plugins.find(item => item.id === id);
  const done = async () => { setOpen(null); setAdding(false); await reload(); };
  return html`<${Head} title="Cards" action=${html`<${Button} kind="main" icon="plus" onClick=${() => setAdding(true)}>Add<//>`} />
    <p class="note">Cards are the information beside your art. A card with nothing to say is left out.</p>
    ${data.cards.length > 0 && html`<${Group}>${data.cards.map(card => html`<${Row} key=${card.id} icon=${plugin(card.plugin)?.icon || 'puzzle'} title=${card.name} alert=${Boolean(card.error)} text=${card.error || (!card.enabled ? 'Off' : summary(card.result))} onClick=${() => setOpen({ card, plugin: plugin(card.plugin) })} />`)}<//>`}
    ${data.problems.length > 0 && html`<${Group} title="Add-ons with a mistake">${data.problems.map(item => html`<${Row} key=${item.file} icon="puzzle" title=${`${item.folder}/${item.file}`} text=${item.error} alert />`)}<//>`}
    ${adding && !open_ && html`<${Sheet} title="Add a card" onClose=${() => setAdding(false)} wide><div class="shelf">${data.plugins.map(item => html`<button type="button" key=${item.id} onClick=${() => setOpen({ plugin: item })}>
      <${CardView} card=${item.sample || { title: item.name, icon: item.icon, value: '', text: '', items: [] }} /><b>${item.name}</b><small>${item.about}</small></button>`)}</div>
      <p class="note">Your own: put one file into <code>${data.folder}</code> and it appears here. <a href="https://ulef1005.github.io/wandbild/docs/developer/plugins/" target="_blank" rel="noreferrer">How it works</a></p><//>`}
    ${open_ && html`<${CardSheet} ...${open_} onDone=${done} onClose=${() => setOpen(null)} />`}`;
}
const summary = card => !card ? 'Nothing to say right now' : [card.value && `${card.value}${card.unit}`, card.text, card.items[0]?.text].filter(Boolean).join(' · ') || card.title;

function CardSheet({ card, plugin, onDone, onClose }) {
  const [name, setName] = useState(card?.name || plugin?.name || '');
  const [settings, setSettings] = useState(card?.settings || {});
  const [enabled, setEnabled] = useState(card?.enabled ?? true);
  const [preview, setPreview] = useState(card ? card.result : plugin?.sample);
  const [tried, setTried] = useState(Boolean(card));
  const [error, setError] = useState(card?.error || '');
  const filled = () => Object.fromEntries(Object.entries(settings).filter(([, value]) => value !== null));
  const test = async () => { setError(''); try { setPreview((await api('POST', '/cards/try', { plugin: plugin.id, settings: filled(), id: card?.id })).card); setTried(true); } catch (problem) { setError(problem.message); } };
  const save = async () => {
    setError('');
    try {
      if (!card) await api('POST', '/cards/try', { plugin: plugin.id, settings: filled() }); // a card starts out working
      await api(card ? 'PATCH' : 'POST', `/cards${card ? `/${card.id}` : ''}`, { plugin: plugin.id, name, settings: filled(), enabled });
      if (!card) say('It is shown wherever your day has art and information.');
      await onDone();
    } catch (problem) { setError(problem.message); }
  };
  const remove = html`<${Button} kind="danger" onClick=${async () => { await api('DELETE', `/cards/${card?.id}`); await onDone(); }}>Remove this card<//>`;
  if (!plugin) return html`<${Sheet} title=${name} onClose=${onClose}><p class="alert">The plug-in’s file is missing.</p>${remove}<//>`;
  return html`<${Sheet} title=${card ? card.name : plugin.name} onClose=${onClose} action=${html`<${Button} kind="text strong" onClick=${save}>${card ? 'Save' : 'Add'}<//>`}>
    <figure class="sample"><${CardView} card=${preview} /><figcaption>${tried ? 'Now' : 'An example'}</figcaption></figure>
    ${error && html`<p class="alert" role="alert">${error}</p>`}
    <${SettingsForm} fields=${plugin.settings} values=${settings} kept=${card?.secrets} onChange=${setSettings} />
    ${plugin.settings.length > 0 && html`<${Button} onClick=${test}>Try it<//>`}
    <details><summary>More</summary><div class="form"><${Field} label="Name in this app" value=${name} maxlength="60" onInput=${setName} /></div>${card && html`<${Group}><${SwitchRow} title="Use this card" on=${enabled} onChange=${setEnabled} /><//>`}</details>
    ${card && remove}<//>`;
}

// --- how pictures hang --------------------------------------------------------------------------------------------
function House() {
  const [settings, error, reload] = useLoad('/settings');
  const [preview, setPreview] = useState(null);
  const [look, setLook] = useState(null);
  const latest = useRef(0);
  const sample = settings?.sample;
  const draw = async (value, mine = ++latest.current) => {
    if (!sample || mine !== latest.current) return;
    setPreview(old => ({ ...old, busy: true, error: null }));
    try {
      const got = await api('POST', '/preview', { picture: sample, house: value, look: {} });
      if (mine === latest.current) setPreview({ image: got.image });
    } catch (problem) {
      if (mine !== latest.current) return;
      setPreview(old => ({ ...old, busy: false, error: problem.message }));
      await attempt(() => Promise.reject(problem));
    }
  };
  useEffect(() => { if (settings && sample && !preview) { setLook(settings.look); draw(settings.look); } }, [settings, sample]);
  if (!settings || !look) return html`<${Loading} error=${error} reload=${reload} />`;
  const put = value => { setLook(value); const mine = ++latest.current; return attempt(async () => { await api('PATCH', '/settings', { look: value }); await draw(value, mine); }); };
  return html`<${Head} title="How pictures hang" /><div class="exhibit ${preview?.busy ? 'busy' : ''}">${preview?.image ? html`<img src=${preview.image} alt="Example of a picture on the wall" />` : html`<${Loading} error=${preview?.error} reload=${() => draw(look)} />`}</div>
    <${LookForm} look=${look} base=${settings.look_default} house onChange=${put} /><p class="note">For every picture. A display or a picture can differ.</p>
    ${JSON.stringify(look) !== JSON.stringify(settings.look_default) && html`<${Button} kind="text" onClick=${() => put(settings.look_default)}>Reset to default<//>`}`;
}

// --- your home ----------------------------------------------------------------------------------------------------
function Home() {
  const [settings, error, reload] = useLoad('/settings');
  const [link, setLink] = useState(null);
  const [passwords, setPasswords] = useState(null);
  const [key, setKey] = useState(null);
  if (!settings) return html`<${Loading} error=${error} reload=${reload} />`;
  const put = values => attempt(async () => { await api('PATCH', '/settings', values); await reload(); });
  return html`<${Head} title="Your home" />
    <${Group} title="Language on the wall"><${Segmented} label="Language on the wall" options=${[['en', 'English'], ['de', 'Deutsch']]} value=${settings.language} onChange=${language => put({ language })} /><//>
    <section class="group"><div class="group-head"><h2>Holidays</h2></div><div class="form"><${Field} label="iCal link" value=${link ?? settings.holidays} onInput=${setLink} placeholder="https://" help="Every day in it is a free day. Search for “public holidays iCal” and your country, or use your school’s link." /></div>
      ${link !== null && link !== settings.holidays && html`<${Button} kind="main" onClick=${async () => { await api('PATCH', '/settings', { holidays: link }); setLink(null); await reload(); say('Saved.'); }}>Save<//>`}</section>
    <${Group}><${SwitchRow} title="Southern half of the earth" text="Summer is in December" on=${settings.southern} onChange=${southern => put({ southern })} /><//>
    <${Group} title="Access"><${Row} icon="lock" title="Change the password" text="Everyone signs in again" onClick=${() => setPasswords({ old: '', new: '' })} />
      <${Row} icon="key" title="Key for programs" text=${settings.api_key ? 'In use, for example by Home Assistant' : 'Lets Home Assistant or a script use Wandbild'} onClick=${() => setKey({})} />
      <${Row} icon="phone" title="Sign out on this device" onClick=${() => attempt(async () => { await api('DELETE', '/session'); dispatchEvent(new Event('signed-out')); })} /><//>
    <${Backup} />
    <p class="note">Everything is kept in <code>${settings.folder}</code>.</p>
    ${passwords && html`<${Sheet} title="Password" onClose=${() => setPasswords(null)} action=${html`<${Button} kind="text strong" disabled=${passwords.new.length < 8} onClick=${async () => { await api('POST', '/password', passwords); setPasswords(null); say('The password was changed.'); }}>Save<//>`}>
      <div class="form"><${Field} label="Now" type="password" autocomplete="current-password" value=${passwords.old} onInput=${old => setPasswords({ ...passwords, old })} /><${Field} label="New" type="password" autocomplete="new-password" value=${passwords.new} onInput=${text => setPasswords({ ...passwords, new: text })} help="At least 8 characters." /></div><//>`}
    ${key && html`<${Sheet} title="Key for programs" onClose=${() => setKey(null)}>${key.key ? html`<p>Copy it now. It is not shown again.</p><${Group}><div class="row address"><code>${key.key}</code><${Button} onClick=${async () => { await navigator.clipboard.writeText(key.key); say('Copied.'); }}>Copy<//></div><//>`
      : html`<p>A program with this key can do what you can do here.${settings.api_key ? ' A new key replaces the old one.' : ''}</p><${Button} kind="main" onClick=${async () => { setKey(await api('POST', '/key')); await reload(); }}>Make a key<//>`}
      ${settings.api_key && !key.key && html`<${Button} kind="danger" onClick=${async () => { await api('DELETE', '/key'); await reload(); setKey(null); }}>Remove the key<//>`}<//>`}`;
}
