import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';

// Getting started (AD10 and AD19): the seven set-up steps from GET /api/v1/setup, each with Done or Start. The server
// works the steps out from what exists; this page only shows them. An Admin follows the links; Family reads along.
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const ART = '#/art/';  // the Import page; built apart so the precache scan does not read a route as a module
const STEPS = {
  plugins: ['Secrets', 'Type the tokens and keys once', '#/setup/settings'],
  'home-assistant': ['Home Assistant', 'Connect it for the calendar', '#/setup/settings'],
  ai: ['AI for tagging', 'Pick a provider and a model', '#/setup/settings'],
  display: ['A display', 'Pair the TV with its remote, or open a web screen', '#/setup/displays'],
  people: ['People', 'Add the family; give a token to whoever signs in', '#/setup/people'],
  pictures: ['Pictures', 'Import the first pictures', ART + 'imports'.slice(0, 6)],
  'day-types': ['Day types and slot plan', 'Check what the TV shows when; the defaults work', '#/plan/day-types'],
};
const check = () => html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;

export function Start({ token, canEdit }) {
  const [found, setFound] = useState(null);
  const [error, setError] = useState('');
  const [again, setAgain] = useState(0);
  const asked = useRef(0);
  useEffect(() => {
    const mine = ++asked.current;  // only the newest answer counts
    api(token, '/setup').then(data => {
      if (!data || !Array.isArray(data.steps) || typeof data.done !== 'number' || typeof data.total !== 'number') throw Object.assign(new Error('The server answered with something unexpected.'), { status: 502 });
      if (mine === asked.current) { setFound(data); setError(''); }
    }).catch(failure => { if (mine === asked.current) setError(say(failure)); });
    return () => { asked.current += 1; };
  }, [token, again]);

  const problem = error && html`<p class="error" role="alert">${error}${found === null && html` <button class="btn sm" onClick=${() => setAgain(n => n + 1)}>Try again</button>`}</p>`;
  if (found === null) return html`<div class="wb"><div class="ad-main"><div class="ad-h"><h1>Getting started</h1></div>${problem}${!error && html`<p class="muted">Loading</p>`}</div></div>`;
  const steps = found.steps;  // a step the page does not know is shown with the server's own title, with no link
  const first = steps.find(step => !step.done);
  return html`<div class="wb"><div class="ad-main"><div class="ad-h"><h1>Getting started</h1><small>${found.done} of ${found.total} done</small></div>${problem}
    <div class="two"><ol class="steps">${steps.map(step => {
        const [title, hint, link] = STEPS[step.id] || [step.title, '', null];
        const action = step.done ? html`<span class="row tight"><span class="muted done">${check()}Done</span>${canEdit && link && html`<a class="btn sm" href=${link}>Change</a>`}</span>`
          : canEdit && link ? html`<a class=${'btn sm' + (step === first ? ' pri' : '')} href=${link}>Start</a>` : html`<span class="muted">Open</span>`;
        return html`<li key=${step.id}><span><b>${title}</b><span class="src">${hint}</span>${!step.done && step.detail && html`<span class="src">${step.detail}</span>`}</span>${action}</li>`;
      })}</ol>
      <div><h2 class="first">What you need</h2><p>A Samsung The Frame or any screen with a browser on the home network, Home Assistant for the calendar, a key for the AI, and a few pictures.</p>
        <p class="muted" style="margin-top:var(--tw-s-3)">${canEdit ? 'This page stays under Setup › Start.' : 'An Admin does these steps; you can follow along here.'}</p></div></div></div></div>`;
}
