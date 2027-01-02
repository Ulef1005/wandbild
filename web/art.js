// Art: every picture, found by what is on it, and edited alone or many together.
import { html, useEffect, useMemo, useRef, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { api, image, useLoad } from './api.js';
import { Add } from './add.js';
import { ORDERS, PictureWall, matcher, sorted } from './wall.js';
import { Background, Button, Confirm, Empty, Field, Group, Icon, Loading, Select, Sheet, SwitchRow, TagPicker, attempt, go, say } from './ui.js';
import { Suggestions, askFor } from './suggest.js';
import { label } from './words.js';

export const Art = ({ path }) => path[0] === 'tags' ? html`<${Suggestions} />` : html`<${Gallery} path=${path} />`;

function Gallery({ path }) {
  const [data, error, reload, put] = useLoad('/pictures');
  const [seen] = useLoad('/suggestions', 10000);
  const [order, setOrder] = useState(() => localStorage.getItem('art-order') || 'new');
  const [text, setText] = useState('');
  const [tag, setTag] = useState(null);
  const [adding, setAdding] = useState(path[0] === 'add');
  const [open, setOpen] = useState(null);
  const [chosen, setChosen] = useState(null); // null: not selecting; else a Set of ids
  const [editing, setEditing] = useState(false);
  const only = path[0] === 'new' ? 'new' : null;
  const all = useMemo(() => sorted(data?.pictures || [], order), [data, order]);
  const matches = matcher(text);
  const found = useMemo(() => all.filter(picture => (!only || (!picture.reviewed && picture.origin !== 'starter'))
    && (!tag || (tag === 'private' ? picture.private : tag === 'never' ? picture.never : picture.tags.includes(tag)))
    && matches(picture)), [all, tag, text, only]);
  // Only what changed comes back from the server, not the whole collection.
  const changed = ({ pictures, tags }) => { const news = new Map(pictures.map(picture => [picture.id, picture])); put(old => ({ ...old, tags, pictures: old.pictures.map(picture => news.get(picture.id) || picture) })); };
  const hints = seen?.open.length || 0;
  const sort = next => { setOrder(next); localStorage.setItem('art-order', next); scrollTo(0, 0); };
  useEffect(() => { setChosen(null); }, [only]);
  if (!data) return html`<${Loading} error=${error} reload=${reload} />`;
  const fresh = data.pictures.filter(picture => !picture.reviewed && picture.origin !== 'starter');
  const used = data.tags.filter(item => item.pictures > 0).sort((a, b) => (b.topic === 'people') - (a.topic === 'people') || (a.topic === 'shape') - (b.topic === 'shape') || b.pictures - a.pictures);
  const tap = picture => {
    if (!chosen) { setOpen(picture.id); return; }
    const next = new Set(chosen);
    if (!next.delete(picture.id)) next.add(picture.id);
    setChosen(next);
  };
  const picked = chosen ? data.pictures.filter(picture => chosen.has(picture.id)) : [];
  const added = async ids => { await reload(); if (ids.length) { setAdding(false); go('art/new'); } };
  const reviewed = async ids => { changed(await change(ids, { reviewed: true })); setChosen(null); go('art'); };
  const current = data.pictures.find(picture => picture.id === open);
  return html`<header class="top"><h1>${only ? 'New pictures' : 'Art'}</h1><div class="tools">
      ${data.pictures.length > 0 && html`<${Button} kind="text" onClick=${() => setChosen(chosen ? null : new Set())}>${chosen ? 'Done' : 'Select'}<//>`}
      <${Button} kind="main" icon="plus" onClick=${() => setAdding(true)}>Add<//></div></header>
    ${only ? html`<div class="review"><p>${found.length ? 'Say who or what is on them, and they hang at the right time. Choose several to do it together.' : 'All done. Every picture is in the plan.'}</p>
      <div>${found.length > 0 && html`<${Button} onClick=${() => { setChosen(new Set(found.map(picture => picture.id))); setEditing(true); }}>Describe all ${found.length}<//><${Button} kind="main" onClick=${() => reviewed(found.map(picture => picture.id))}>Looks good<//>`}
      ${hints > 0 && html`<${Button} icon="tag" onClick=${() => go('art/tags')}>${hints} with suggestions<//>`}<${Button} kind="text" onClick=${() => go('art')}>All pictures<//></div></div>`
    : html`${data.pictures.length > 0 && html`<label class="search"><${Icon} name="search" /><input type="search" placeholder="Title, artist, person or tag" aria-label="Search" value=${text} onInput=${event => setText(event.target.value)} /></label>
      <div class="chips scroll" role="group" aria-label="Filter">${fresh.length > 0 && html`<button type="button" class="chip new" onClick=${() => go('art/new')}>${fresh.length} new</button>`}${hints > 0 && html`<button type="button" class="chip new" onClick=${() => go('art/tags')}>${hints} with suggestions</button>`}
        ${[...used.map(item => item.name), ...['private', 'never'].filter(key => data.pictures.some(picture => picture[key]))].map(name => html`<button type="button" class="chip" key=${name} aria-pressed=${tag === name ? 'true' : 'false'} onClick=${() => setTag(tag === name ? null : name)}>${name === 'never' ? 'Not shown' : label(name)}</button>`)}</div>
      <div class="sorting"><span class="note" role="status">${found.length.toLocaleString()} ${found.length === 1 ? 'picture' : 'pictures'}</span>
        <label>Sort by <select value=${order} onChange=${event => sort(event.target.value)}>${Object.entries(ORDERS).map(([key, [name]]) => html`<option key=${key} value=${key} selected=${order === key}>${name}</option>`)}</select></label></div>`}`}
    ${!data.pictures.length ? html`<${Empty} title="Bring your own art"><p>Family photos, children’s drawings, paintings you love.</p><${Button} kind="main" icon="plus" onClick=${() => setAdding(true)}>Add pictures<//><//>`
    : html`<${PictureWall} pictures=${found} tile=${(picture, style) => html`<button type="button" class="tile ${picture.never ? 'never' : ''}" key=${picture.id} aria-pressed=${chosen ? String(chosen.has(picture.id)) : null} onClick=${() => tap(picture)}
        style=${style}><img src=${image(picture)} alt=${picture.title || picture.tags.map(label).join(', ') || 'Untitled picture'} decoding="async" />
        ${picture.private && html`<i class="badge" title="Private"><${Icon} name="lock" /></i>`}${chosen && html`<i class="tick"><${Icon} name="check" /></i>`}</button>`} />
      ${!found.length && !only && html`<p class="note">Nothing found.</p>`}`}
    ${chosen && html`<div class="bar" role="toolbar" aria-label="Chosen pictures"><span>${chosen.size ? `${chosen.size} chosen` : 'Choose pictures'}</span>
      <${Button} disabled=${!found.length} onClick=${() => setChosen(new Set(found.map(picture => picture.id)))}>All<//><${Button} kind="main" disabled=${!chosen.size} onClick=${() => setEditing(true)}>Describe<//></div>`}
    ${adding && html`<${Add} tags=${data.tags} onDone=${added} onClose=${() => { setAdding(false); reload(); }} />`}
    ${editing && picked.length > 0 && html`<${Many} helped=${Boolean(seen?.service)} pictures=${picked} tags=${data.tags} onChanged=${changed} onGone=${async () => { setEditing(false); setChosen(null); await reload(); }} onClose=${() => { setEditing(false); setChosen(null); }} />`}
    ${current && html`<${One} key=${current.id} picture=${current} tags=${data.tags} onChanged=${changed} onGone=${async () => { setOpen(null); await reload(); }} onClose=${() => setOpen(null)} />`}`;
}

const change = (ids, values) => api('PATCH', '/pictures', { ids, change: values });

function Many({ helped, pictures, tags, onChanged, onGone, onClose }) {
  const ids = pictures.map(picture => picture.id);
  const [now, setNow] = useState({ pictures, tags });
  const [asking, setAsking] = useState(false);
  const all = now.pictures[0].tags.filter(tag => now.pictures.every(picture => picture.tags.includes(tag)));
  const some = [...new Set(now.pictures.flatMap(picture => picture.tags))].filter(tag => !all.includes(tag));
  const side = all.filter(tag => now.pictures.every(picture => picture.side.includes(tag)));
  const partly = all.filter(tag => !side.includes(tag) && now.pictures.some(picture => picture.side.includes(tag)));
  const put = values => attempt(async () => { const next = await change(ids, { ...values, reviewed: true }); setNow(next); onChanged(next); });
  const every = key => now.pictures.every(picture => picture[key]);
  return html`<${Sheet} title=${ids.length === 1 ? 'One picture' : `${ids.length} pictures`} onClose=${onClose} wide>
    <div class="pile">${pictures.slice(0, 8).map(picture => html`<img key=${picture.id} src=${image(picture)} alt="" />`)}</div>
    <p class="note">Every change is saved at once, for all of them.</p>
    ${helped && html`<${Button} icon="tag" onClick=${() => askFor(ids)}>Suggest tags<//>`}
    <${TagPicker} tags=${now.tags} value=${all} mixed=${some} side=${side} onToggle=${(name, on) => put(on ? { add_tags: [name] } : { remove_tags: [name] })} onAdd=${(name, topic) => put({ add_tags: [name], topic })} />
    <${Background} tags=${now.tags} value=${all} side=${side} mixed=${partly} onToggle=${(name, on) => put(on ? { side_tags: [name] } : { main_tags: [name] })} />
    <${Group}><${SwitchRow} icon="lock" title="Private" text="Never on a display that guests see" on=${every('private')} onChange=${value => put({ private: value })} />
      <${SwitchRow} icon="off" title="Do not show" text="Keep them, but never hang them" on=${every('never')} onChange=${value => put({ never: value })} /><//>
    <${Dates} value=${now.pictures[0]} onChange=${put} />
    <${Button} kind="danger" onClick=${() => setAsking(true)}>Delete ${ids.length === 1 ? 'this picture' : `these ${ids.length} pictures`}<//>
    ${asking && html`<${Remove} ids=${ids} onGone=${onGone} onClose=${() => setAsking(false)} />`}<//>`;
}

const Remove = ({ ids, onGone, onClose }) => html`<${Confirm} title=${ids.length === 1 ? 'Delete this picture?' : `Delete ${ids.length} pictures?`} text="Wandbild’s copy is deleted. Your original stays where it is."
  verb="Delete" onYes=${async () => { await api('POST', '/pictures/remove', { ids }); onGone(); }} onClose=${onClose} />`;

function Dates({ value, onChange }) {
  const year = new Date().getFullYear();
  const [starts, setStarts] = useState(value.starts || '');
  const [ends, setEnds] = useState(value.ends || '');
  const put = (first, last) => { setStarts(first); setEnds(last); if (Boolean(first) === Boolean(last)) onChange({ starts: first || null, ends: last || null }); };
  return html`<details open=${Boolean(value.starts)}><summary>Only at a certain time of year</summary><div class="form two">
    <${Field} label="From" type="date" value=${starts ? `${year}-${starts}` : ''} onInput=${text => put(text.slice(5), ends)} /><${Field} label="To" type="date" value=${ends ? `${year}-${ends}` : ''} onInput=${text => put(starts, text.slice(5))} /></div>
    <p class="note">Every year. In a span of two weeks or less, it comes before everything else, such as a birthday picture.</p>
    ${(starts || ends) && html`<${Button} kind="text" onClick=${() => put('', '')}>Any time<//>`}</details>`;
}

const LOOKS = { fit: [['whole', 'Whole picture'], ['fill', 'Fill the screen']], frame: [['none', 'No frame'], ['black', 'Black'], ['oak', 'Oak'], ['gilt', 'Gilt']], label: [['off', 'No label'], ['on', 'Museum label']] };
const CUTS = [['', 'Nothing'], ...[1, 2, 3, 5, 8].map(size => [size, `${size} % on each side`])];
/** Fit, frame, mat and label, and for one picture its edges. An empty value means: as set one level up. */
export function LookForm({ look, base, onChange, house, edges }) {
  const put = (key, value) => { const next = { ...look }; if (value === '') delete next[key]; else next[key] = value; onChange(next); };
  const same = text => house ? [] : [['', `As usual (${text})`]];
  const pick = (key, name) => html`<${Select} label=${name} value=${look[key] ?? (house ? base[key] : '')} options=${[...same(LOOKS[key].find(([id]) => id === base[key])[1].toLowerCase()), ...LOOKS[key]]} onChange=${value => put(key, value)} />`;
  const mats = [[0, 'None'], [4, 'Narrow'], [8, 'Medium'], [12, 'Wide']];
  return html`<div class="form two">${pick('fit', 'Picture')}${pick('frame', 'Frame')}
    <${Select} label="Mat" value=${look.mat ?? (house ? base.mat : '')} options=${[...same(mats.find(([size]) => size === base.mat)?.[1].toLowerCase() || `${base.mat} %`), ...mats]} onChange=${value => put('mat', value === '' ? '' : Number(value))} />
    ${pick('label', 'Label')}
    ${edges && html`<${Select} label="Cut off the edges" value=${look.trim || ''} options=${CUTS} onChange=${value => put('trim', value === '' ? '' : Number(value))} />`}</div>`;
}

function One({ picture, tags, onChanged, onGone, onClose }) {
  const [facts, setFacts] = useState({ title: picture.title, artist: picture.artist, date: picture.date, note: picture.note });
  const [settings] = useLoad('/settings');
  const [displays] = useLoad('/displays');
  const [asking, setAsking] = useState(false);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);
  const put = values => attempt(async () => onChanged(await change([picture.id], { ...values, reviewed: true })));
  const show = async (look, mine = ++latest.current) => {
    if (mine !== latest.current) return;
    setBusy(true);
    try {
      const got = await api('POST', '/preview', { picture: picture.id, look });
      if (mine === latest.current) { setBusy(false); setPreview(got.image); }
    } catch (problem) {
      if (mine !== latest.current) return;
      setBusy(false);
      await attempt(() => Promise.reject(problem));
    }
  };
  const relook = async look => { const mine = ++latest.current; await put({ look }); await show(look, mine); };
  const text = (key, name) => html`<${Field} label=${name} value=${facts[key]} onInput=${value => setFacts({ ...facts, [key]: value })} onChange=${() => facts[key] !== picture[key] && put({ [key]: facts[key] })} />`;
  const hang = display => async () => { await api('POST', `/displays/${display.id}/hold`, { picture: picture.id }); say(`It hangs in a moment on ${display.name}.`); onClose(); go('today'); };
  return html`<${Sheet} title=${picture.title || 'Picture'} onClose=${onClose} wide>
    <div class="exhibit ${busy ? 'busy' : ''}"><img src=${preview || image(picture, 'large')} alt=${picture.title || 'The picture'} /></div>
    <div class="acts">${(displays?.displays || []).filter(display => display.enabled && (display.shows_private || !picture.private)).map(display => html`<${Button} key=${display.id} icon="today" onClick=${hang(display)}>Hang on ${display.name}<//>`)}</div>
    <div class="form two">${text('title', 'Title')}${text('artist', 'Artist')}${text('date', 'Date')}${text('note', 'Note')}</div>
    <${TagPicker} tags=${tags} value=${picture.tags} side=${picture.side} onToggle=${(name, on) => put(on ? { add_tags: [name] } : { remove_tags: [name] })} onAdd=${(name, topic) => put({ add_tags: [name], topic })} />
    <${Background} tags=${tags} value=${picture.tags} side=${picture.side} onToggle=${(name, on) => put(on ? { side_tags: [name] } : { main_tags: [name] })} />
    <${Group}><${SwitchRow} icon="lock" title="Private" text="Never on a display that guests see" on=${picture.private} onChange=${value => put({ private: value })} />
      <${SwitchRow} icon="off" title="Do not show" text="Keep it, but never hang it" on=${picture.never} onChange=${value => put({ never: value })} /><//>
    <${Dates} value=${picture} onChange=${put} />
    ${settings && html`<details onToggle=${event => event.target.open && !preview && !busy && show(picture.look)}><summary>How it hangs</summary><${LookForm} look=${picture.look} base=${settings.look} onChange=${relook} edges /></details>`}
    ${picture.licence && html`<p class="note">${picture.credit}, ${picture.licence}. ${picture.url && html`<a href=${picture.url} target="_blank" rel="noreferrer">About this work</a>`}</p>`}
    <${Button} kind="danger" onClick=${() => setAsking(true)}>Delete this picture<//>
    ${asking && html`<${Remove} ids=${[picture.id]} onGone=${onGone} onClose=${() => setAsking(false)} />`}<//>`;
}
