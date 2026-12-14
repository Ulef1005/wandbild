import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';

// Tags (AD49, AD50): the topics and the tags under them. An Admin changes them; Family reads. The server enforces both.
// A topic's colour is one of eight design tokens (--wb-tag-1 to -8); a tag shows in its topic's colour.
const TOKENS = ['tag-1', 'tag-2', 'tag-3', 'tag-4', 'tag-5', 'tag-6', 'tag-7', 'tag-8'];
const shade = colour => 'tg-' + (TOKENS.includes(colour) ? colour.slice(4) : '8');
const icon = path => html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d=${path} /></svg>`;
const PLUS = icon('M12 5v14M5 12h14');
const PENCIL = icon('M14.5 5.5l4 4L9 19H5v-4z');
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const pictures = count => `${count} ${count === 1 ? 'picture' : 'pictures'}`;

export function Tags({ token, canEdit }) {
  const [topics, setTopics] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState(null);    // a tag's id
  const [tool, setTool] = useState(null);        // the open form: {kind, id?}: topic-new, topic-edit, topic-colour, topic-delete, tag-new, tag-rename, tag-merge, tag-remove
  const [text, setText] = useState('');
  const [target, setTarget] = useState('');      // the tag a merge folds into
  const [asked, setAsked] = useState(null);      // the counts a remove answered with
  const [loadTry, setLoadTry] = useState(0);
  const newest = useRef(0);

  async function load() {
    const mine = ++newest.current;  // only the newest answer counts
    try {
      const found = (await api(token, '/topics')).topics;
      if (!Array.isArray(found)) throw new Error('The server sent a topic list that cannot be read.');
      if (mine === newest.current) { setTopics(found); setError(''); }
      return found;
    } catch (failure) { if (mine === newest.current) setError(say(failure)); return null; }
  }
  useEffect(() => { load(); }, [token, loadTry]);

  useEffect(() => { if (asked) document.getElementById('tg-keep')?.focus(); }, [asked, busy]);  // the question has the focus
  const all = (topics || []).flatMap(topic => topic.tags.map(tag => ({ ...tag, topic })));
  const tag = all.find(item => item.id === picked) || null;
  const open = (kind, id = null, value = '') => { setTool({ kind, id }); setText(value); setTarget(''); setAsked(null); setError(''); };
  const close = () => { setTool(null); setText(''); setAsked(null); setError(''); };
  const choose = id => { setPicked(id); close(); setError(''); };

  // One call, then the list again; a refused call keeps the form open with the server's sentence.
  async function run(path, options, after) {
    if (busy) return;
    setBusy(true);
    try {
      const answer = await api(token, path, options);
      const found = await load();
      if (after) after(answer, found);
      if (found === null) setError('Done, but the list could not be reloaded. Reload the page.');
    } catch (failure) { setError(say(failure)); }
    setBusy(false);
  }
  const addTopic = () => run('/topics', { method: 'POST', body: { name: text.trim() } }, close);
  const changeTopic = body => run(`/topics/${tool.id}`, { method: 'PUT', body }, close);
  const removeTopic = () => run(`/topics/${tool.id}`, { method: 'DELETE' }, close);
  const addTag = () => run('/tags', { method: 'POST', body: { name: text.trim(), topic_id: tool.id } }, answer => { close(); setPicked(answer.id); });
  const renameTag = () => run(`/tags/${tag.id}`, { method: 'PUT', body: { name: text.trim() } }, close);
  const mergeTag = () => run(`/tags/${tag.id}/merge`, { method: 'POST', body: { into: Number(target) } }, (answer) => { close(); setPicked(answer.into.id); });
  // Remove asks first: a tag in use answers with the counts, and goes only on a second, confirmed call.
  async function removeTag(confirm) {
    if (busy) return;
    setBusy(true);
    try {
      const answer = await api(token, `/tags/${tag.id}${confirm ? '?confirm=true' : ''}`, { method: 'DELETE' });
      if (answer.removed) { close(); setPicked(null); if (!(await load())) setError('Done, but the list could not be reloaded. Reload the page.'); } else { setAsked(answer); setTool({ kind: 'tag-remove' }); }
    } catch (failure) { setError(say(failure)); }
    setBusy(false);
  }

  const head = html`<div class="ad-h"><h1>Tags</h1>${canEdit && topics && html`<button class="btn sm" disabled=${busy} onClick=${() => open('topic-new')}>Add a topic</button>`}</div>`;
  const problem = error && html`<p class="error" role="alert">${error}${topics === null && html` <button class="btn sm" onClick=${() => setLoadTry(n => n + 1)}>Try again</button>`}</p>`;
  if (topics === null) return html`<div class="wb"><div class="ad-main">${head}${problem}${!error && html`<p class="muted">Loading</p>`}</div></div>`;

  const field = (label, submit, word) => html`<form class="row inl" onSubmit=${event => { event.preventDefault(); if (text.trim()) submit(); }}>
    <label class="f" for="tg-text">${label}</label><input type="text" id="tg-text" value=${text} maxlength="60" ref=${el => el && !el.dataset.f && (el.dataset.f = 1, el.focus())}
      onInput=${e => setText(e.target.value)} /><button class="btn sm pri" type="submit" disabled=${busy || !text.trim()}>${word}</button>
    <button class="btn sm" type="button" onClick=${close}>Cancel</button></form>`;
  const is = (kind, id) => tool && tool.kind === kind && tool.id === id;
  const others = all.filter(item => tag && item.id !== tag.id);

  const topicPanel = topic => html`<div class="panel" key=${topic.id} style="margin-bottom:var(--tw-s-2)"><div class="row" style="justify-content:space-between">
      <h3 style="margin:0">${topic.name}</h3>
      ${canEdit && html`<div class="row"><button class=${'chip tg ' + shade(topic.colour)} aria-label=${'Colour of ' + topic.name} disabled=${busy} onClick=${() => open('topic-colour', topic.id)}>Colour</button>
        <button class="btn sm" aria-label=${'Edit ' + topic.name} disabled=${busy} onClick=${() => open('topic-edit', topic.id, topic.name)}>${PENCIL} Edit</button>
        <button class="btn sm" aria-label=${'Delete ' + topic.name} disabled=${busy} onClick=${() => open('topic-delete', topic.id)}>Delete</button></div>`}</div>
    ${is('topic-edit', topic.id) && field('Topic name', () => changeTopic({ name: text.trim() }), 'Save')}
    ${is('topic-colour', topic.id) && html`<div class="tgs" role="group" aria-label=${'Colour of ' + topic.name} style="margin-top:var(--tw-s-2)">${TOKENS.map(token_ =>
      html`<button type="button" class=${'chip tg ' + shade(token_)} key=${token_} aria-pressed=${topic.colour === token_} disabled=${busy} onClick=${() => changeTopic({ colour: token_ })}>${'Colour ' + token_.slice(4)}</button>`)}</div>`}
    ${is('topic-delete', topic.id) && html`<p role="status">Delete ${topic.name}? <button class="btn sm del" disabled=${busy} onClick=${removeTopic}>Yes, delete</button> <button class="btn sm" onClick=${close}>Keep</button></p>`}
    <div class="tgs" style="margin-top:var(--tw-s-2)">${topic.tags.map(item => html`<button type="button" key=${item.id} class=${'chip tg ' + shade(topic.colour)} aria-pressed=${picked === item.id}
        onClick=${() => choose(item.id)}>${item.name}</button>`)}
      ${canEdit && html`<button type="button" class="chip add" aria-label=${'Add a tag to ' + topic.name} disabled=${busy} onClick=${() => open('tag-new', topic.id)}>${PLUS}</button>`}</div>
    ${is('tag-new', topic.id) && field('New tag', addTag, 'Add')}
    ${topic.tags.length === 0 && !is('tag-new', topic.id) && html`<p class="muted">No tags yet.</p>`}</div>`;

  const side = tag ? html`<div class="panel"><h3 class="first">${tag.name}</h3>
      <p class="muted">${pictures(tag.pictures)}${tag.few ? ' · Few: add more pictures with this tag' : ''}${tool && tool.kind === 'tag-remove' && asked && asked.rules ? ` · used in ${asked.rules} art selection ${asked.rules === 1 ? 'rule' : 'rules'}` : ''}</p>
      ${canEdit && !(tool && tool.kind === 'tag-remove') && html`<div class="row"><button class="btn sm" disabled=${busy} onClick=${() => open('tag-rename', null, tag.name)}>Rename</button>
        <button class="btn sm" disabled=${busy || !others.length} onClick=${() => open('tag-merge')}>Merge into</button>
        <button class="btn sm" disabled=${busy} onClick=${() => removeTag(false)}>Remove</button></div>`}
      ${tool && tool.kind === 'tag-rename' && field('New name', renameTag, 'Rename')}
      ${tool && tool.kind === 'tag-merge' && html`<form class="row inl" onSubmit=${event => { event.preventDefault(); if (target) mergeTag(); }}>
        <label class="f" for="tg-into">Merge ${tag.name} into</label><select id="tg-into" value=${target} onChange=${e => setTarget(e.target.value)}><option value="">Choose a tag</option>
          ${others.map(item => html`<option key=${item.id} value=${item.id}>${item.name} (${item.topic.name})</option>`)}</select>
        <button class="btn sm pri" type="submit" disabled=${busy || !target}>Merge</button><button class="btn sm" type="button" onClick=${close}>Cancel</button></form>`}
      ${tool && tool.kind === 'tag-remove' && asked && asked.rules && html`<div class="note err" role="alert"><p><b>${tag.name} cannot be removed yet</b></p>
        <p class="muted">${asked.rules === 1 ? '1 rule or exception' : asked.rules + ' rules or exceptions'} in Art selection ${asked.rules === 1 ? 'uses' : 'use'} it. ${asked.rules === 1 ? 'Take the tag out of it first, or merge it into another tag: it then uses that tag.' : 'Take it out of them first, or merge it into another tag: they then use that tag.'}</p>
        <div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" disabled=${busy || !others.length} onClick=${() => open('tag-merge')}>Merge into</button>
          <a class="btn sm" href="#/art/selection">Open Art selection</a><button class="btn sm" id="tg-keep" onClick=${close}>Keep it</button></div></div>`}
      ${tool && tool.kind === 'tag-remove' && asked && !asked.rules && html`<div class="note err" role="status"><h3 class="first">Remove ${tag.name}?</h3>
        <p>It comes off ${pictures(asked.pictures)}.${asked.plans ? ` ${asked.plans === 1 ? '1 plan screen uses' : asked.plans + ' plan screens use'} it for art.` : ''}${asked.holds ? ` ${asked.holds === 1 ? '1 display is' : asked.holds + ' displays are'} showing it now.` : ''}${asked.plans || asked.holds ? ' Merge it into another tag instead.' : ''}</p>
        <div class="row">${!asked.plans && !asked.holds && html`<button class="btn sm del" disabled=${busy} onClick=${() => removeTag(true)}>Remove the tag</button>`}
          <button class="btn sm" id="tg-keep" onClick=${close}>Keep it</button></div></div>`}</div>`
    : html`<p class="muted">Pick a tag to see where it is used${canEdit ? ', and to rename, merge or remove it' : ''}.</p>`;

  return html`<div class="wb"><div class="ad-main">${head}${problem}
    ${tool && tool.kind === 'topic-new' && html`<div class="panel" style="margin-bottom:var(--tw-s-2)">${field('Topic name', addTopic, 'Add')}</div>`}
    <div class="two"><section><h2 class="first">Topics and their tags</h2>${topics.map(topicPanel)}
        <p class="muted">Each topic has its own colour, and its tags show in that colour everywhere: art review, art selection, the vault. A renamed tag stays on every picture that has it.</p></section>
      <section><h2 class="first">Where tags are used</h2><p>Art import tags every new picture from this list and asks in the art review when it is unsure.</p>
        <p>Art selection picks pictures by their main tags.</p>${side}</section></div></div></div>`;
}
