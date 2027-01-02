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
        onAdd=${(name, topic) => { const clean = name.toLowerCase().replace(/\s+/g, '-'); if (!tags.some(tag => tag.name === clean) && !own.some(tag => tag.name === clean)) setOwn([...own, { name: clean, topic }]); if (!chosen.includes(clean)) setChosen([...chosen, clean]); }} /></details>
    <${Places} />`;
}

const PLACES = [['Unsplash, photos', 'https://unsplash.com/s/photos/art-wallpaper', 'Free to use, except Unsplash+'], ['Unsplash, illustrations', 'https://unsplash.com/s/illustrations/art-wallpaper', 'Free to use, except Unsplash+'],
  ['Reframed Gallery', 'https://www.reframed.gallery/', 'Paintings that fill a TV, for personal use']];
const Places = () => html`<${Group} title="Find pictures elsewhere" note="Download what you like there, then choose it above.">${PLACES.map(([name, address, text]) => html`<a class="row" key=${name} href=${address} target="_blank" rel="noreferrer"><span class="row-text"><b>${name}</b><small>${text}</small></span><${Icon} name="next" /></a>`)}<//>`;

const key = work => `${work.source}/${work.id}`;

function Museum() {
  const [data, error, reload] = useLoad('/museums');
  const [text, setText] = useState('');
  const [found, setFound] = useState(null); // what was asked, and for each source its next page, or null when it has no more
  const [works, setWorks] = useState([]);
  const [busy, setBusy] = useState([]);
  const [silent, setSilent] = useState([]);
  const [chosen, setChosen] = useState([]);
  const [adding, setAdding] = useState(null);
  const [choosing, setChoosing] = useState(false);
  const [hideSmall, setHideSmall] = useState(false);
  const last = useRef(0);
  if (!data) return html`<${Loading} error=${error} reload=${reload} />`;
  const on = data.museums.filter(museum => museum.on);
  const named = source => data.museums.find(museum => museum.source === source)?.from;
  const shown = hideSmall ? works.filter(work => work.small !== true) : works;

  // Every source is asked at the same time, and shows its works as soon as it answers.
  const ask = async (words, pages) => {
    const mine = ++last.current;
    const next = { ...pages };
    setBusy(Object.keys(pages));
    setSilent([]);
    await Promise.all(Object.entries(pages).map(async ([source, page]) => {
      let got = null;
      try { got = await get(`/museums/${source}?q=${encodeURIComponent(words)}&page=${page}`); } catch { /* the others still answer */ }
      if (mine !== last.current) return; // other words were asked meanwhile
      if (got) { next[source] = got.more ? page + 1 : null; setWorks(old => [...old, ...got.works.filter(work => !old.some(seen => key(seen) === key(work)))]); } else setSilent(old => [...old, source]);
      setBusy(old => old.filter(item => item !== source));
    }));
    if (mine === last.current) setFound({ words, pages: next });
  };
  const search = (words, museums = on) => {
    if (!words.trim()) return;
    setText(words); setWorks([]); setChosen([]); setFound({ words, pages: {} });
    ask(words, Object.fromEntries(museums.map(museum => [museum.source, 0])));
  };
  const further = Object.entries(found?.pages || {}).filter(([, page]) => page !== null);
  const add = async () => {
    const list = hideSmall ? chosen.filter(work => work.small !== true) : chosen;
    if (!list.length) return;
    const [added, known] = [[], []];
    for (const [index, work] of list.entries()) {
      setAdding({ done: index, total: list.length });
      const got = await attempt(() => api('POST', `/museums/${key(work)}`));
      if (got) (got.new ? added : known).push(key(work));
    }
    setAdding(null);
    const here = [...added, ...known];
    setWorks(old => old.map(work => here.includes(key(work)) ? { ...work, here: true } : work));
    setChosen(old => old.filter(work => !here.includes(key(work)))); // other words may have been searched meanwhile
    if (here.length) say([added.length && `${added.length} ${added.length === 1 ? 'picture' : 'pictures'} added.`, known.length && `${known.length} already here.`].filter(Boolean).join(' '));
  };
  const toggle = work => setChosen(old => old.some(item => key(item) === key(work)) ? old.filter(item => key(item) !== key(work)) : [...old, work]);

  return html`<form class="find" onSubmit=${event => { event.preventDefault(); search(text); }}><label class="search"><${Icon} name="search" /><input type="search" placeholder="Monet, winter, ships…" aria-label="Search the museums" value=${text} onInput=${event => setText(event.target.value)} /></label></form>
    <${Group}><${Row} icon="museum" title="Museums" value=${on.length === data.museums.length ? `All ${on.length}` : `${on.length} of ${data.museums.length}`} onClick=${() => setChoosing(true)} />
      <${SwitchRow} title="Hide works under 4K" on=${hideSmall} onChange=${yes => { setHideSmall(yes); if (yes) setChosen(old => old.filter(work => work.small !== true)); }} /><//>
    ${!on.length ? html`<p class="note">Turn on a museum first.</p>` : !found && html`<div class="chips">${['Monet', 'Winter', 'Flowers', 'Sea', 'Japan', 'Klimt'].map(word => html`<button type="button" class="chip" key=${word} onClick=${() => search(word)}>${word}</button>`)}</div><p class="note">Only works that are free to use.</p>`}
    ${shown.length > 0 && html`<div class="works">${shown.map(work => { const picked = chosen.some(item => key(item) === key(work)); return html`<button type="button" class="work ${picked ? 'on' : ''}" key=${key(work)} aria-pressed=${picked} disabled=${work.here || Boolean(adding)} onClick=${() => toggle(work)}>
      <img src=${work.thumb} alt="" loading="lazy" /><span><b>${work.title}</b><span>${[work.artist, work.date].filter(Boolean).join(', ')}</span><small>${[...(work.here ? ['Already here'] : [work.museum, work.licence]), work.small === true && 'Under 4K'].filter(Boolean).join(', ')}</small></span>${(picked || work.here) && html`<i><${Icon} name="check" /></i>`}</button>`; })}</div>`}
    ${silent.length > 0 && html`<p class="alert" role="alert">No answer from ${silent.map(named).join(', ')}. Try again in a minute.</p>`}
    ${busy.length > 0 ? html`<p class="note" role="status"><span class="spinner" /> Asking the museums…</p>` : found && !shown.length && !silent.length && !further.length ? html`<p class="note">${works.length ? 'Nothing 4K or larger found.' : 'Nothing found. Try one word, such as an artist or a season.'}</p>`
      : further.length > 0 && html`${!shown.length && html`<p class="note">${works.length ? 'Nothing 4K or larger among these works.' : 'Nothing free to use among the first works.'}</p>`}<${Button} onClick=${() => ask(found.words, Object.fromEntries(further))}>Show more<//>`}
    ${chosen.length > 0 && html`<div class="bar inside" role="toolbar" aria-label="Chosen works"><span role="status">${adding ? `Adding ${adding.done + 1} of ${adding.total}` : `${chosen.length} chosen`}</span>${!adding && html`<${Button} onClick=${() => setChosen([])}>Clear<//>`}<${Button} kind="main" icon="plus" busy=${Boolean(adding)} onClick=${add}>Add<//></div>`}
    ${choosing && html`<${Museums} museums=${data.museums} onClose=${async off => { setChoosing(false); await reload(); if (found && off) search(found.words, data.museums.filter(museum => !off.includes(museum.id))); }} />`}`;
}

function Museums({ museums, onClose }) {
  const [off, setOff] = useState(museums.filter(museum => !museum.on).map(museum => museum.id));
  const saving = useRef(null);
  const kept = useRef(off); // what the server has
  const wanted = useRef(off); // what the person chose last
  // One after the other until the last choice is saved. A failure takes back only a choice that no newer one replaced.
  const settle = async () => {
    while (wanted.current !== kept.current) {
      const list = wanted.current;
      if (await attempt(() => api('PUT', '/museums', { off: list }))) kept.current = list;
      else if (wanted.current === list) { wanted.current = kept.current; setOff(kept.current); }
    }
    saving.current = null;
  };
  const save = list => { wanted.current = list; setOff(list); saving.current ||= settle(); };
  const countries = [...new Set(museums.map(museum => museum.country))].sort();
  const before = museums.filter(museum => !museum.on).map(museum => museum.id);
  const close = async () => { await saving.current; const now = kept.current; onClose(now.length !== before.length || now.some(id => !before.includes(id)) ? now : null); }; // only a change asks again
  return html`<${Sheet} title="Museums" onClose=${close}>
    <${Button} onClick=${() => save(off.length ? [] : museums.map(museum => museum.id))}>${off.length ? 'Turn all on' : 'Turn all off'}<//>
    ${countries.map(country => html`<${Group} key=${country} title=${country || 'Other'}>${museums.filter(museum => museum.country === country).map(museum => html`<${SwitchRow} key=${museum.id} title=${museum.name} on=${!off.includes(museum.id)} onChange=${yes => save(yes ? off.filter(id => id !== museum.id) : [...off, museum.id])} />`)}<//>`)}<//>`;
}
