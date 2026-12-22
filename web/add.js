// Adding pictures: your own, many at once, or a painting from a museum.
import { html, useRef, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { api, get, send, useLoad } from './api.js';
import { Button, Group, Icon, Loading, Row, Segmented, Sheet, SwitchRow, TagPicker, attempt, go, say } from './ui.js';

const TYPES = 'image/jpeg,image/png,image/webp'; // an iPhone turns its own format into JPEG for this list
const AT_ONCE = 3;

export function Add({ tags, onDone, onClose }) {
  const [from, setFrom] = useState('own');
  return html`<${Sheet} title="Add pictures" onClose=${onClose} wide><${Segmented} label="From" options=${[['own', 'Your own'], ['museum', 'From a museum']]} value=${from} onChange=${setFrom} />
    ${from === 'own' ? html`<${Own} tags=${tags} onDone=${onDone} />` : html`<${Museum} />`}<//>`;
}

function Own({ tags, onDone }) {
  const [isPrivate, setPrivate] = useState(true);
  const [chosen, setChosen] = useState([]);
  const [own, setOwn] = useState([]);
  const [state, setState] = useState(null);
  const [over, setOver] = useState(false);
  const input = useRef();
  const stop = useRef(false);
  const toggle = (name, on) => setChosen(on ? [...chosen, name] : chosen.filter(old => old !== name));

  async function start(files) {
    const waiting = [...files].filter(file => file.type.startsWith('image/') || /\.(jpe?g|png|webp|heic)$/i.test(file.name));
    if (!waiting.length) { say('Choose pictures: JPEG, PNG or WebP.', { bad: true }); return; }
    const total = waiting.length;
    const parts = new Map();
    const result = { ids: [], known: 0, refused: [] };
    stop.current = false;
    const tell = () => setState({ total, done: result.ids.length + result.known + result.refused.length, part: [...parts.values()].reduce((sum, part) => sum + part, 0), refused: result.refused });
    tell();
    const lane = async () => {
      while (waiting.length && !stop.current) {
        const file = waiting.shift();
        try {
          const picture = await send(file, { tags: chosen.map(name => { const mine = own.find(item => item.name === name); return mine ? `${mine.topic}:${name}` : name; }), isPrivate }, part => { parts.set(file, part * 0.9); tell(); });
          if (picture.new) result.ids.push(picture.id); else result.known += 1;
        } catch (error) { result.refused.push(`${file.name}: ${error.message}`); }
        parts.delete(file);
        tell();
      }
    };
    await Promise.all(Array.from({ length: AT_ONCE }, lane));
    say([`${result.ids.length} ${result.ids.length === 1 ? 'picture' : 'pictures'} added.`, result.known && `${result.known} already here.`].filter(Boolean).join(' '));
    if (result.refused.length) setState({ total, done: total, part: 0, refused: result.refused, ended: true, ids: result.ids });
    else { setState(null); await onDone(result.ids); }
  }

  if (state) return html`<div class="sending"><h2>${state.ended ? `${state.refused.length} not added` : `Picture ${Math.min(state.done + 1, state.total)} of ${state.total}`}</h2>
    ${!state.ended && html`<progress max=${state.total} value=${state.done + state.part} aria-label="Progress" /><p class="note">Wandbild reads the date, the title and the size. The place where a photo was taken is thrown away.</p>`}
    ${state.refused.length > 0 && html`<ul class="alert">${state.refused.slice(0, 20).map(text => html`<li key=${text}>${text}</li>`)}</ul>`}
    ${state.ended ? html`<${Button} kind="main" onClick=${() => { setState(null); return onDone(state.ids); }}>Continue<//>` : html`<${Button} onClick=${() => { stop.current = true; }}>Stop after these<//>`}</div>`;

  return html`<div class="drop ${over ? 'over' : ''}" onDragOver=${event => { event.preventDefault(); setOver(true); }} onDragLeave=${() => setOver(false)} onDrop=${event => { event.preventDefault(); setOver(false); start(event.dataTransfer.files); }}>
      <${Icon} name="art" /><h2>Photos, drawings, paintings</h2><p>As many as you like. Drop them here, or</p>
      <${Button} kind="main" onClick=${() => input.current.click()}>Choose pictures<//><input ref=${input} type="file" accept=${TYPES} multiple hidden onChange=${event => { const files = [...event.target.files]; event.target.value = ''; if (files.length) start(files); }} /></div>
    <${Group} note="Paintings and drawings for everyone: turn it off."><${SwitchRow} icon="lock" title="Private" text="Never on a display that guests see" on=${isPrivate} onChange=${setPrivate} />
      <${Row} icon="people" title="Photos from Immich" text="Choose albums, and new photos follow" onClick=${() => go('setup/albums')} /><//>
    <details open><summary>Who or what is on all of them? (optional)</summary>
      <${TagPicker} tags=${[...tags, ...own.map(item => ({ ...item, pictures: 0 }))]} value=${chosen} topics=${['people', 'occasion', 'subject']} onToggle=${toggle}
        onAdd=${(name, topic) => { const clean = name.toLowerCase().replace(/\s+/g, '-'); if (!tags.some(tag => tag.name === clean) && !own.some(tag => tag.name === clean)) setOwn([...own, { name: clean, topic }]); if (!chosen.includes(clean)) setChosen([...chosen, clean]); }} /></details>`;
}

function Museum() {
  const [data, error, reload] = useLoad('/museums');
  const [museum, setMuseum] = useState(null);
  const [text, setText] = useState('');
  const [works, setWorks] = useState(null);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState({});
  if (!data) return html`<${Loading} error=${error} reload=${reload} />`;
  const source = museum || data.museums[0]?.id;
  const last = useRef(0);
  const search = async (words = text, id = source) => {
    if (!words.trim()) return;
    const mine = ++last.current;
    setBusy(true);
    setText(words);
    const got = await attempt(() => get(`/museums/${id}?q=${encodeURIComponent(words)}`));
    if (mine !== last.current) return; // another museum or word was asked meanwhile
    if (got) setWorks(got.works);
    setBusy(false);
  };
  const add = async work => {
    setAdding(old => ({ ...old, [work.id]: 'busy' }));
    const got = await attempt(() => api('POST', `/museums/${source}/${work.id}`));
    setAdding(old => ({ ...old, [work.id]: got ? 'here' : null }));
  };
  return html`<form class="find" onSubmit=${event => { event.preventDefault(); search(); }}><label class="search"><${Icon} name="search" /><input type="search" placeholder="Monet, winter, ships…" aria-label="Search the museum" value=${text} onInput=${event => setText(event.target.value)} /></label></form>
    <${Segmented} label="Museum" options=${data.museums.map(item => [item.id, item.name])} value=${source} onChange=${id => { setMuseum(id); setWorks(null); last.current += 1; setBusy(false); search(text, id); }} />
    ${busy ? html`<p class="note" role="status"><span class="spinner" /> Asking the museum…</p>` : works === null ? html`<div class="chips">${['Monet', 'Winter', 'Flowers', 'Sea', 'Japan', 'Abstract'].map(word => html`<button type="button" class="chip" key=${word} onClick=${() => search(word)}>${word}</button>`)}</div><p class="note">Only works that are free to use.</p>`
    : !works.length ? html`<p class="note">Nothing found. Try one word, in English.</p>` : html`<div class="works">${works.map(work => { const state = work.here ? 'here' : adding[work.id]; return html`<figure key=${work.id}><img src=${work.thumb} alt=${work.title} loading="lazy" />
      <figcaption><b>${work.title}</b><span>${[work.artist, work.date].filter(Boolean).join(', ')}</span></figcaption>
      <${Button} icon=${state === 'here' ? 'check' : 'plus'} disabled=${state === 'here'} busy=${state === 'busy'} onClick=${() => { add(work); }}>${state === 'here' ? 'Added' : 'Add'}<//></figure>`; })}</div>`}`;
}
