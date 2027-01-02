// Suggested tags: the service that looks at pictures, and the page where a person accepts or leaves out what it saw.
import { html, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { api, image, useLoad } from './api.js';
import { Button, Confirm, Empty, Field, Group, Icon, Loading, Row, SettingsForm, Sheet, SwitchRow, attempt, go, say } from './ui.js';
import { label } from './words.js';

const many = (number, word) => `${number.toLocaleString()} ${word}${number === 1 ? '' : 's'}`;
const dollars = value => value > 0 && value < 0.01 ? 'less than 1 cent' : `$${value.toFixed(2)}`;
const PAGE = 24;

export const askFor = ids => attempt(async () => {
  const { asked } = await api('POST', '/suggestions/ask', { ids });
  const left = ids.length - asked;
  say(!asked ? 'Nothing new to look at. Private pictures stay at home.' : `Looking at ${many(asked, 'picture')}.${left ? ` ${left} left out: private, or already waiting.` : ''}`);
});

function summary(data) {
  if (data.error) return data.error;
  if (data.waiting) return `${many(data.waiting, 'picture')} to look at`;
  return data.new ? 'Looks at new pictures' : 'Ready. Nothing to look at.';
}

export function Tagging({ open: wanted }) {
  const [data, error, reload, put] = useLoad('/suggestions', 4000);
  if (!data) return html`<${Loading} error=${error} reload=${reload} />`;
  const used = data.services.find(item => item.id === data.service);
  const service = data.services.find(item => item.id === wanted);
  const close = () => go('setup/tags');
  const choose = values => attempt(async () => { const next = await api('PATCH', '/suggestions/service', values); put(() => next); });
  return html`<header class="top inner"><a class="back" href="#/setup"><${Icon} name="back" />Setup</a><h1>Suggested tags</h1></header>
    ${data.service && !used && html`<p class="alert" role="alert">The connected service is no longer installed, so no picture is looked at. Put its file back, or disconnect it.</p>
      <${Button} kind="danger" onClick=${() => attempt(async () => { await api('DELETE', '/suggestions/service'); await reload(); })}>Disconnect<//>`}
    ${used ? html`<${Chosen} data=${data} service=${used} choose=${choose} reload=${reload} />`
      : html`<p class="note">A service can look at your pictures and suggest tags such as Winter or Sea. You decide which ones are added. Without a service, no picture is looked at.</p>`}
    <${Group} title=${used ? 'Another service' : ''}>${data.services.filter(item => item !== used).map(item => html`<${Row} key=${item.id} icon=${item.icon} title=${item.name} text=${item.about} onClick=${() => go(`setup/tags/${item.id}`)} />`)}<//>
    ${service && html`<${Connect} key=${service.id} service=${service} values=${service === used ? data.settings : {}} connected=${service === used} reload=${reload} onClose=${close} />`}`;
}

function Connect({ service, values: saved, connected, reload, onClose }) {
  const [values, setValues] = useState(saved);
  const [error, setError] = useState('');
  const save = async () => {
    setError('');
    try { await api('PUT', `/suggestions/service/${service.id}`, { settings: values }); await reload(); onClose(); } catch (problem) { setError(problem.message); }
  };
  return html`<${Sheet} title=${service.name} onClose=${onClose} action=${html`<${Button} kind="text strong" onClick=${save}>${connected ? 'Save' : 'Connect'}<//>`}>
    ${error && html`<p class="alert" role="alert">${error}</p>`}<${SettingsForm} fields=${service.settings} values=${values} kept=${service.secrets} onChange=${setValues} />
    <p class="note">${service.about} Nothing is sent before you ask for it.</p><//>`;
}

function Chosen({ data, service, choose, reload }) {
  const [asking, setAsking] = useState('');
  const [limit, setLimit] = useState(data.limit);
  const outside = !data.stays;
  const older = data.older - (outside && !data.private ? data.older_private : 0);
  const leaves = 'For each picture, a small copy without its title, people, place or file name';
  return html`<${Group} title=${service.name} note=${outside ? `${leaves} is sent to ${service.name}, over the internet.` : `${leaves} is sent to the model in your home. Nothing leaves the house.`}>
      <${Row} icon="tag" title=${summary(data)} alert=${Boolean(data.error)} />
      ${data.open.length > 0 && html`<${Row} icon="check" title=${`${many(data.open.length, 'picture')} with suggestions`} text="Accept them or leave them out" onClick=${() => go('art/tags')} />`}
      ${data.waiting > 0 && html`<${Row} icon="off" title="Stop looking" text=${data.new ? 'Also turns off new pictures' : null} onClick=${() => attempt(async () => { await api('POST', '/suggestions/stop'); await reload(); })} />`}<//>
    <${Group}>
      <${SwitchRow} icon="plus" title="Look at new pictures" text="As soon as they are added" on=${data.new} onChange=${on => choose({ new: on })} />
      ${outside && html`<${SwitchRow} icon="lock" title="Send private pictures, too" text=${data.private ? `Your private photos are sent to ${service.name}` : 'Off: they stay at home and get no suggestions'} on=${data.private} onChange=${on => on ? setAsking('private') : choose({ private: false })} />`}
      ${older > 0 && html`<${Row} icon="art" title=${`Look at ${many(older, 'older picture')}`} text=${data.each ? `Costs at most ${dollars(older * data.each)}` : 'Free, and it can take a while'} onClick=${() => setAsking('older')} />`}<//>
    ${data.each > 0 && html`<div class="form"><${Field} label="Most to spend in a month, in dollars" type="number" min="0" max="1000" step="1" value=${limit} onInput=${setLimit}
      onChange=${() => limit !== '' && choose({ limit: Number(limit) })} help=${`This month: ${dollars(data.spent)}. One picture costs at most ${dollars(data.each)}. It stops at the limit. ${service.name} sends the bill, so set a limit there, too.`} /></div>`}
    <${Group}><${Row} icon="key" title="Connection" onClick=${() => go(`setup/tags/${service.id}`)} /><//>
    <${Button} kind="danger" onClick=${() => setAsking('leave')}>Disconnect ${service.name}<//>
    ${asking === 'private' && html`<${Confirm} title="Send private pictures?" text=${`Small copies of your private photos, also of children, leave your home and go to ${service.name}. Its own terms say how long it keeps them.`} verb="Send them" onYes=${() => choose({ private: true })} onClose=${() => setAsking('')} />`}
    ${asking === 'older' && html`<${Confirm} title=${`Look at ${many(older, 'picture')}?`} text=${`${data.each ? `It costs at most ${dollars(older * data.each)}. ` : ''}${outside ? `Small copies are sent to ${service.name}. ` : ''}Nothing changes before you accept a tag.`} verb="Look" onYes=${() => attempt(async () => { await api('POST', '/suggestions/ask', { older: true }); await reload(); })} onClose=${() => setAsking('')} />`}
    ${asking === 'leave' && html`<${Confirm} title=${`Disconnect ${service.name}?`} text="The key is deleted and no more pictures are looked at. Your tags stay." verb="Disconnect" onYes=${() => attempt(async () => { await api('DELETE', '/suggestions/service'); await reload(); })} onClose=${() => setAsking('')} />`}`;
}

/** Every tag starts as chosen; a tap leaves it out. */
export function Suggestions() {
  const [data, error, reload, put] = useLoad('/suggestions', 10000);
  const [out, setOut] = useState(new Set());
  const [size, setSize] = useState(PAGE);
  const [asking, setAsking] = useState(false);
  const [library, libraryError, reloadLibrary] = useLoad('/pictures');
  if (!data || !library) return html`<${Loading} error=${error || libraryError} reload=${() => { if (!data) reload(); if (!library) reloadLibrary(); }} />`;
  const pictures = new Map(library.pictures.map(picture => [picture.id, picture]));
  const open = data.open.filter(one => pictures.has(one.picture));
  const key = (one, tag) => `${one.picture} ${tag}`;
  const flip = name => { const next = new Set(out); if (!next.delete(name)) next.add(name); setOut(next); };
  const decide = (some, none) => attempt(async () => {
    await api('POST', '/suggestions/decide', { decisions: some.map(one => ({ picture: one.picture, tags: none ? [] : one.tags.map(item => item.tag).filter(tag => !out.has(key(one, tag))) })) });
    const done = new Set(some.map(one => one.picture));
    put(old => ({ ...old, open: old.open.filter(one => !done.has(one.picture)) }));
  });
  return html`<header class="top inner"><a class="back" href="#/art"><${Icon} name="back" />Art</a><h1>Suggested tags</h1></header>
    ${!open.length ? html`<${Empty} icon="tag" title="Nothing to decide"><p>${data.waiting ? `${many(data.waiting, 'picture')} still to look at.` : 'New suggestions appear here.'}</p><//>`
    : html`<div class="review"><p>Tap a tag to leave it out. It is not suggested again for that picture.</p><div><${Button} kind="main" onClick=${() => setAsking(true)}>Accept all ${open.length}<//></div></div>
      <ul class="suggestions">${open.slice(0, size).map(one => { const picture = pictures.get(one.picture); const name = picture.title || 'Untitled picture'; return html`<li key=${one.picture} aria-label=${name}>
        <img src=${image(picture)} alt=${name} loading="lazy" />
        <div><div class="chips" role="group" aria-label=${`Tags for ${name}`}>${one.tags.map(({ tag, side }) => html`<button type="button" key=${tag} class="chip ${side ? 'side' : ''}" aria-pressed=${String(!out.has(key(one, tag)))} onClick=${() => flip(key(one, tag))}>${label(tag)}${side && html`<small> in the background</small>`}</button>`)}</div>
          <div class="acts"><${Button} onClick=${() => decide([one], true)}>None<//><${Button} kind="main" onClick=${() => decide([one])}>Add<//></div></div></li>`; })}</ul>
      ${open.length > size && html`<${Button} onClick=${() => setSize(size + PAGE)}>Show more<//>`}`}
    ${asking && html`<${Confirm} title=${`Accept tags for ${many(open.length, 'picture')}?`} text="Tags you left out stay out. The others are added, also for the pictures further down." verb="Accept all" onYes=${() => decide(open)} onClose=${() => setAsking(false)} />`}`;
}
