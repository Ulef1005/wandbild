import { html, render, useCallback, useEffect, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { get } from './api.js';
import { Icon, Loading, Messages, learn } from './ui.js';
import { Welcome } from './welcome.js';
import { Today } from './today.js';
import { Day } from './day.js';
import { Art } from './art.js';
import { Setup } from './setup.js';

const PLACES = [['today', 'Today', Today], ['day', 'Day', Day], ['art', 'Art', Art], ['setup', 'Setup', Setup]];
const here = () => location.hash.replace(/^#\/?/, '').split('/').filter(Boolean);

function App() {
  const [door, setDoor] = useState(null);
  const [error, setError] = useState(null);
  const [path, setPath] = useState(here());
  const enter = useCallback(async () => {
    try {
      const state = await get('/state');
      if (state.signed_in) learn((await get('/settings')).icons);
      setError(null);
      setDoor(state);
    } catch (problem) { setError(problem.message); }
  }, []);
  useEffect(() => {
    enter();
    const move = () => { setPath(here()); scrollTo(0, 0); };
    addEventListener('hashchange', move);
    addEventListener('signed-out', enter);
    return () => { removeEventListener('hashchange', move); removeEventListener('signed-out', enter); };
  }, []);
  if (!door) return html`<main><${Loading} error=${error} reload=${enter} /></main>`;
  if (!door.signed_in) return html`${error && html`<p class="alert" role="alert">${error}</p>`}<${Welcome} state=${door} onDone=${enter} /><${Messages} />`;
  const [id, name, Screen] = PLACES.find(place => place[0] === path[0]) || PLACES[0];
  document.title = `${name} · Wandbild`;
  return html`<nav class="places" aria-label="Main"><a class="brand" href="#/today"><img src="/brand/mark.svg" alt="" width="34" height="34" /><span>Wandbild</span></a>
      ${PLACES.map(([key, text]) => html`<a key=${key} href=${`#/${key}`} aria-current=${key === id ? 'page' : null}><${Icon} name=${key} /><span>${text}</span></a>`)}</nav>
    <main key=${id} class=${id}><${Screen} path=${path.slice(1)} /></main><${Messages} />`;
}
render(html`<${App} />`, document.getElementById('app'));

if ('serviceWorker' in navigator) {
  const had = Boolean(navigator.serviceWorker.controller);
  let reloaded = false;
  let pending = null;
  const apply = () => {
    if (!reloaded && !document.querySelector('dialog[open]')) {
      reloaded = true;
      pending?.disconnect();
      pending = null;
      location.reload();
    }
  };
  navigator.serviceWorker.register('/sw.js').then(worker => document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && worker.update().catch(() => {}))).catch(() => {});
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (!had || reloaded) return;
    if (!document.querySelector('dialog[open]')) apply();
    else if (!pending) {
      pending = new MutationObserver(apply);
      pending.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['open'] });
    }
  });
}
