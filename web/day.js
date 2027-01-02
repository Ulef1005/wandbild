// Day: the plan of a weekday and a free day, the week ahead, and what changes the pictures.
import { html, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { api, image, useLoad } from './api.js';
import { Button, Confirm, Dial, Empty, Field, Group, Icon, Loading, Row, Segmented, SettingsForm, Sheet, Switch, SwitchRow, TagPicker, attempt, go, say } from './ui.js';
import { RULES, SHOWS, dayName, label, list, ruleSentence, time, why } from './words.js';

const every = minutes => minutes % 60 ? `every ${minutes} minutes` : minutes === 60 ? 'every hour' : `every ${minutes / 60} hours`;
const ART = ['art', 'art_info', 'collage'];
const TABS = [['plan', 'Plan'], ['week', 'This week'], ['rules', 'Rules']];

export function Day({ path }) {
  const tab = TABS.some(([key]) => key === path[0]) ? path[0] : 'plan';
  return html`<header class="top"><h1>Day</h1></header><${Segmented} label="View" options=${TABS} value=${tab} onChange=${key => go(`day/${key}`)} />
    ${tab === 'plan' ? html`<${Plan} />` : tab === 'week' ? html`<${Week} />` : html`<${Rules} />`}`;
}

function Plan() {
  const today = new Date().getDay();
  const [day, setDay] = useState(today === 0 || today === 6 ? 'free' : 'weekday');
  const [data, error, reload] = useLoad('/plan');
  const [pictures, picturesError, reloadPictures] = useLoad('/tags');
  const [displays, displaysError, reloadDisplays] = useLoad('/displays');
  const [editing, setEditing] = useState(null);
  const [asking, setAsking] = useState(false);
  if (!data || !pictures || !displays) return html`<${Loading} error=${error || picturesError || displaysError} reload=${() => { if (!data) reload(); if (!pictures) reloadPictures(); if (!displays) reloadDisplays(); }} />`;
  const rows = data.moments.filter(moment => moment.day === day);
  const save = async moment => {
    const { id, ...value } = moment;
    await api(id ? 'PATCH' : 'POST', `/plan/moments${id ? `/${id}` : ''}`, value);
    setEditing(null);
    await reload();
  };
  const remove = async moment => {
    await api('DELETE', `/plan/moments/${moment.id}`);
    setEditing(null);
    await reload();
    const { id, ...value } = moment;
    say(`“${moment.name}” was removed.`, { undo: async () => { await api('POST', '/plan/moments', value); await reload(); } });
  };
  return html`<${Segmented} label="Day" options=${[['weekday', 'Weekday'], ['free', 'Free day']]} value=${day} onChange=${setDay} />
    <${Group} note=${day === 'weekday' ? 'Monday to Friday, unless you mark a date as free in This week.' : 'Saturday and Sunday, holidays, and every date you mark as free.'}>
      ${rows.map(moment => html`<button type="button" class="row moment" key=${moment.id} onClick=${() => setEditing(moment)}><time>${moment.start}</time>
        <span class="row-text"><b>${moment.name}</b><small>${describe(moment, data.cards)}</small></span><${Icon} name="next" /></button>`)}
      <${Row} icon="plus" title="Add a moment" onClick=${() => setEditing({ day, start: '', name: '', show: 'art', tags: [], cards: [], displays: null, before_weekday: false, every: 0, layout: '', light: {} })} /><//>
    <${Button} kind="text" onClick=${() => setAsking(true)}>Reset both days<//>
    ${editing && html`<${Moment} moment=${editing} tags=${pictures.tags} cards=${data.cards} layouts=${data.layouts} displays=${displays.displays} onSave=${save} onRemove=${remove} onClose=${() => setEditing(null)} />`}
    ${asking && html`<${Confirm} title="Reset both days?" text="Your own moments are removed and the suggested ones come back." verb="Reset" onYes=${async () => { await api('POST', '/plan/reset'); await reload(); }} onClose=${() => setAsking(false)} />`}`;
}

const lit = light => [light.brightness != null && `brightness ${light.brightness} of 10`, light.tone > 0 ? 'warmer' : light.tone < 0 && 'cooler'];

function describe(moment, cards) {
  if (moment.show === 'rest' || moment.show === 'leave') return SHOWS[moment.show][1];
  const names = moment.cards.map(id => cards.find(card => card.id === id)?.name).filter(Boolean);
  const art = moment.show === 'info' ? '' : moment.tags.length ? `Art: ${list(moment.tags.map(tag => label(tag).toLowerCase()))}` : 'Any art that fits the season';
  const info = ['art', 'collage'].includes(moment.show) ? '' : names.length ? `with ${list(names)}` : 'no cards yet';
  return [moment.show === 'collage' && 'Collage', art, moment.every > 0 && moment.show !== 'info' && `new ${every(moment.every)}`, info, ...lit(moment.light)].filter(Boolean).join(', ');
}

function Moment({ moment, tags, cards, layouts, displays, onSave, onRemove, onClose }) {
  const [value, set] = useState(moment);
  const [error, setError] = useState('');
  const change = more => { setError(''); set({ ...value, ...more }); };
  const save = async () => { try { await onSave(value); } catch (problem) { setError(problem.message); } };
  const flip = (key, item, on) => change({ [key]: on ? [...value[key], item] : value[key].filter(old => old !== item) });
  const everywhere = !value.displays;
  const own = Object.keys(value.light).length > 0;
  const dims = !['rest', 'leave'].includes(value.show) && (own || displays.some(display => display.dims && (everywhere || value.displays.includes(display.id))));
  const shine = (key, next) => { const { [key]: old, ...rest } = value.light; change({ light: next == null ? rest : { ...rest, [key]: next } }); };
  return html`<${Sheet} title=${moment.id ? moment.name : 'New moment'} onClose=${onClose} action=${html`<${Button} kind="text strong" disabled=${!value.start || !value.name.trim()} onClick=${save}>Save<//>`}>
    ${error && html`<p class="alert" role="alert">${error}</p>`}
    <div class="form two"><${Field} label="Name" maxlength="40" value=${value.name} onInput=${name => change({ name })} placeholder="Lunch" /><${Field} label="Starts at" type="time" value=${value.start} onInput=${start => change({ start })} /></div>
    <${Group} title="Show">${Object.entries(SHOWS).map(([key, [name, text]]) => html`<label class="row" key=${key}><span class="row-text"><b>${name}</b><small>${text}</small></span><input type="radio" class="radio" name="show" checked=${value.show === key} onChange=${() => change({ show: key })} /></label>`)}<//>
    ${['art_info', 'info'].includes(value.show) && html`<${Group} title="Cards" note=${cards.length ? 'Up to three stand beside a picture, up to six alone.' : ''}>
      ${cards.map(card => html`<${SwitchRow} key=${card.id} title=${card.name} on=${value.cards.includes(card.id)} onChange=${on => flip('cards', card.id, on)} />`)}
      ${!cards.length && html`<${Row} icon="puzzle" title="Add your first card" text="Weather, calendar, birthdays and more" onClick=${() => go('setup/cards')} />`}<//>`}
    ${value.show === 'collage' && html`<${Group} title="Layout" note="All pictures share one tag. When too few have it, one picture hangs.">
      ${[['', 'Wandbild chooses', 'The layout that suits the pictures best'], ...layouts.map(item => [item.id, item.name, item.about])].map(([id, name, text]) => html`<label class="row" key=${id}><span class="row-text"><b>${name}</b><small>${text}</small></span><input type="radio" class="radio" name="layout" checked=${value.layout === id} onChange=${() => change({ layout: id })} /></label>`)}<//>`}
    ${ART.includes(value.show) && html`<section class="group"><div class="group-head"><h2>Which pictures</h2></div><p class="note">${value.show === 'collage' ? 'Each collage takes one of these tags, another one each time. Choose nothing, and Wandbild finds a subject.' : 'Choose nothing for any picture that fits the season.'}</p>
      <${TagPicker} tags=${tags} value=${value.tags} topics=${['time', 'subject', 'people', 'weather', 'season', 'shape']} onToggle=${(name, on) => flip('tags', name, on)} /></section>`}
    <details open=${moment.every > 0 || Object.keys(moment.light).length > 0}><summary>More</summary>
      ${ART.includes(value.show) && html`<div class="form"><${Field} label="Minutes until the next picture" type="number" inputmode="numeric" min="5" max="1440" step="1" value=${value.every || ''} placeholder="Empty: one picture for the whole moment"
        help="At least 5. A Samsung Frame can go dark for a few seconds about a minute after each new picture." onInput=${minutes => change({ every: Number(minutes) })} /></div>`}
      ${dims && html`<${Group} title="Light" note=${`The display gets its own values back in the next moment that changes nothing here. ${displays.some(display => display.sensor) ? 'Where a display has a light sensor, the sensor decides on the brightness.' : ''}`}>
        <${Dial} title="Brightness" off="As it is" value=${value.light.brightness} start=${3} min="0" max="10" onChange=${next => shine('brightness', next)} />
        <${Dial} title="Colour tone" off="As it is" value=${value.light.tone} start=${2} min="-5" max="5" ends=${['Cooler', 'Warmer']} onChange=${next => shine('tone', next)} /><//>`}
      <${Group}>
      <${SwitchRow} title="Only before a weekday" text="For example an earlier night before school" on=${value.before_weekday} onChange=${before_weekday => change({ before_weekday })} />
      ${displays.length > 1 && html`<${SwitchRow} title="On every display" on=${everywhere} onChange=${on => change({ displays: on ? null : displays.map(display => display.id) })} />`}
      ${!everywhere && displays.map(display => html`<${SwitchRow} key=${display.id} title=${display.name} on=${value.displays.includes(display.id)} onChange=${on => flip('displays', display.id, on)} />`)}<//></details>
    ${moment.id && html`<${Button} kind="danger" onClick=${() => onRemove(moment)}>Remove this moment<//>`}<//>`;
}

function Week() {
  const [displays, displaysError, reloadDisplays] = useLoad('/displays');
  const [chosen, setChosen] = useState(null);
  const display = chosen || displays?.displays[0]?.id;
  const [data, error, reload] = useLoad(display ? `/plan/week?display=${display}` : null, 15000);
  if (displays && !displays.displays.length) return html`<${Empty} icon="today" title="No display yet"><p>Add one to see your week.</p><${Button} kind="main" onClick=${() => go('setup/displays/new')}>Add a display<//><//>`;
  if (!data) return html`<${Loading} error=${displays ? error : displaysError} reload=${displays ? reload : reloadDisplays} />`;
  const mark = async day => {
    const natural = [0, 6].includes(new Date(`${day.date}T12:00`).getDay()) ? 'free' : 'weekday';
    const next = day.day === 'free' ? 'weekday' : 'free';
    await api('PUT', `/plan/days/${day.date}`, { day: next === natural ? null : next, name: '' });
    await reload();
  };
  return html`${displays.displays.length > 1 && html`<${Segmented} label="Display" options=${displays.displays.map(item => [item.id, item.name])} value=${display} onChange=${setChosen} />`}
    <p class="note">What will hang, as far as it is known now. Weather and birthdays can still change it.</p>
    ${data.days.map(day => html`<section class="weekday" key=${day.date}><header><h2>${dayName(day.date)}</h2><span>${day.name}</span>
      <label>Free day<${Switch} on=${day.day === 'free'} label=${`${dayName(day.date)} is a free day`} onChange=${() => attempt(() => mark(day))} /></label></header>
      <div class="strip" tabindex="0" role="group" aria-label=${`Pictures of ${dayName(day.date)}`}>${day.moments.map(row => { const picture = data.pictures[row.picture]; const members = row.pictures.map(id => data.pictures[id]).filter(Boolean); return html`<figure key=${row.start} class=${picture ? '' : 'plain'}>
        ${members.length > 1 ? html`<div class="several" role="img" aria-label=${`A collage of ${members.length} pictures`}>${members.slice(0, 3).map(member => html`<img key=${member.id} src=${image(member)} alt="" loading="lazy" />`)}</div>`
          : picture ? html`<img src=${image(picture)} alt=${picture.title || 'A picture of yours'} loading="lazy" />` : html`<div><${Icon} name=${row.show === 'rest' ? 'moon' : 'note'} /></div>`}
        <figcaption><b>${time(row.start)}</b> ${row.name}${members.length > 1 && html`<small>Collage of ${members.length} pictures${row.tag && `: ${label(row.tag)}`}</small>`}${row.every > 0 && picture && html`<small>${members.length > 1 ? 'First collage' : 'First picture'}, then new ${every(row.every)}</small>`}${row.why?.kind === 'rule' && html`<small>${why(row.why, row.name)}</small>`}</figcaption></figure>`; })}</div></section>`)}`;
}

function Rules() {
  const [data, error, reload] = useLoad('/plan');
  const [pictures, picturesError, reloadPictures] = useLoad('/tags');
  const [editing, setEditing] = useState(null);
  const [custom, setCustom] = useState(null);
  if (!data || !pictures) return html`<${Loading} error=${error || picturesError} reload=${() => { if (!data) reload(); if (!pictures) reloadPictures(); }} />`;
  const count = Object.fromEntries(pictures.tags.map(tag => [tag.name, tag.main]));
  const flip = (rule, enabled) => attempt(async () => { await api('PATCH', `/plan/rules/${rule.id}`, { enabled }); await reload(); });
  const done = async () => { setEditing(null); setCustom(null); await reload(); };
  const flipCustom = (rule, enabled) => attempt(async () => { await api('PATCH', `/plan/custom-rules/${rule.id}`, { enabled }); await reload(); });
  const group = (title, note, rules) => html`<${Group} title=${title} note=${note}>${rules.map(rule => { const have = rule.tags.reduce((sum, tag) => sum + (count[tag] || 0), 0);
    return html`<div class="row rule" key=${rule.id}><button type="button" onClick=${() => setEditing(rule)}><span class="row-text"><b>${RULES[rule.id] || rule.tags.map(label).join(', ')}</b><small>${ruleSentence(rule)}.</small>
      <small >${have ? `${have} ${have === 1 ? 'picture' : 'pictures'}` : 'No picture has this tag yet, so nothing changes'}</small></span></button>
      <${Switch} on=${rule.enabled} label=${`Use ${RULES[rule.id] || 'this rule'}`} onChange=${on => flip(rule, on)} /></div>`; })}<//>`;
  const facts = data.rules.filter(rule => rule.group === 'fact');
  return html`<p class="note">A rule replaces the picture of a moment while it applies. The first one that has a picture wins, from top to bottom.</p>
    ${group('Occasions', '', data.rules.filter(rule => rule.group === 'occasion'))}
    ${group('Weather', 'Needs the Weather card.', facts)}
    ${group('Your own dates', '', data.rules.filter(rule => rule.group === 'dates'))}
    <${Button} icon="plus" onClick=${() => setEditing({ from: '', to: '', tags: [] })}>Add a rule<//>
    <${Group} title="Custom rules" note="They choose which pictures may hang at all, before everything above. A rule that would leave no picture is passed over, so even a “never” picture can hang then.">
      ${data.custom_rules.map(rule => html`<div class="row rule" key=${rule.id}><button type="button" onClick=${() => setCustom(rule)}><span class="row-text"><b>${rule.name}</b><small>${rule.error || `${rule.sentence}.`}</small></span></button>
        <${Switch} on=${rule.enabled} label=${`Use: ${rule.sentence || rule.name}`} onChange=${on => flipCustom(rule, on)} /></div>`)}
      ${data.rule_kinds.map(kind => html`<${Row} key=${kind.id} icon="plus" title=${kind.id === 'custom' ? 'Add a custom rule' : `Add “${kind.name}”`} text=${kind.about} onClick=${() => setCustom({ rule: kind.id, settings: {} })} />`)}<//>
    ${custom && html`<${CustomRule} rule=${custom} kind=${data.rule_kinds.find(kind => kind.id === custom.rule)} tags=${pictures.tags} onDone=${done} onClose=${() => setCustom(null)} />`}
    ${editing && html`<${Rule} rule=${editing} tags=${pictures.tags} onDone=${done} onClose=${() => setEditing(null)} />`}`;
}

function Rule({ rule, tags, onDone, onClose }) {
  const [value, set] = useState(rule);
  const [error, setError] = useState('');
  const year = new Date().getFullYear();
  const save = async () => {
    const body = rule.id ? { tags: value.tags, ...(rule.from ? { from: value.from, to: value.to } : {}) } : value;
    try { await api(rule.id ? 'PATCH' : 'POST', `/plan/rules${rule.id ? `/${rule.id}` : ''}`, body); await onDone(); } catch (problem) { setError(problem.message); }
  };
  const dates = !rule.fact && !rule.easter;
  return html`<${Sheet} title=${RULES[rule.id] || (rule.id ? 'Your rule' : 'New rule')} onClose=${onClose} action=${html`<${Button} kind="text strong" onClick=${save}>Save<//>`}>
    ${error && html`<p class="alert" role="alert">${error}</p>`}
    ${dates ? html`<div class="form two">${[['from', 'From'], ['to', 'To']].map(([key, name]) => html`<${Field} key=${key} label=${name} type="date" value=${value[key] ? `${year}-${value[key]}` : ''} onInput=${text => set({ ...value, [key]: text.slice(5) })} />`)}</div><p class="note">Every year.</p>` : html`<p>${ruleSentence(rule).split(', show')[0]}:</p>`}
    <section class="group"><div class="group-head"><h2>Show pictures tagged</h2></div><${TagPicker} tags=${tags} value=${value.tags} onToggle=${(name, on) => set({ ...value, tags: on ? [...value.tags, name] : value.tags.filter(old => old !== name) })} /></section>
    ${rule.id && (rule.shipped ? rule.changed : true) && html`<${Button} kind=${rule.shipped ? 'text' : 'danger'} onClick=${async () => { await api('DELETE', `/plan/rules/${rule.id}`); await onDone(); }}>${rule.shipped ? 'Reset to default' : 'Remove this rule'}<//>`}<//>`;
}

function CustomRule({ rule, kind, tags, onDone, onClose }) {
  const [settings, set] = useState(rule.settings);
  const [error, setError] = useState('');
  const send = async (...request) => { try { await api(...request); await onDone(); } catch (problem) { setError(problem.message); } };
  const path = `/plan/custom-rules${rule.id ? `/${rule.id}` : ''}`;
  return html`<${Sheet} title=${rule.id ? rule.name : kind.name} onClose=${onClose} action=${kind && html`<${Button} kind="text strong" onClick=${() => send(rule.id ? 'PATCH' : 'POST', path, rule.id ? { settings } : { rule: rule.rule, settings })}>Save<//>`}>
    ${error && html`<p class="alert" role="alert">${error}</p>`}
    ${kind ? html`<${SettingsForm} fields=${kind.settings} values=${settings} tags=${tags} onChange=${next => { setError(''); set(next); }} />` : html`<p>${rule.error}</p>`}
    ${rule.id && html`<${Button} kind="danger" onClick=${() => send('DELETE', path)}>Remove this rule<//>`}<//>`;
}
